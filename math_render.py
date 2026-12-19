"""Transparent, local-only Pango text + MathJax SVG composition for GTK4."""
import json
import math
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
import xml.etree.ElementTree as ET
import cairo
import gi
gi.require_version('Pango','1.0')
gi.require_version('PangoCairo','1.0')
gi.require_version('Rsvg','2.0')
from gi.repository import Pango, PangoCairo, Rsvg

_SCRIPT=Path(__file__).with_name('render_math.cjs')

def _node():
    """Bundled Node inside the AppImage, otherwise the system one."""
    return os.environ.get('SCREEN_OVERLAY_NODE') or shutil.which('node') or '/usr/bin/node'

_PATTERN=re.compile(r'(?<!\\)(\$\$.*?(?<!\\)\$\$|\\\[.*?\\\]|\$(?!\$).*?(?<!\\)\$|\\\(.*?\\\))',re.S)
_OFFSETS=[(-1,-1),(-1,1),(1,-1),(1,1),(-2,0),(2,0),(0,-2),(0,2)]
_ANSWER_OFFSETS=((-1,0),(1,0),(0,-1),(0,1))
_ANSWER_GRAY=0x9a

def _segments(text):
    result=[];end=0
    for match in _PATTERN.finditer(text):
        if match.start()>end:result.append((False,text[end:match.start()],False))
        raw=match.group();display=raw.startswith(('$$',r'\['))
        result.append((True,raw[2:-2] if raw.startswith(('$$',r'\[',r'\(')) else raw[1:-1],display))
        end=match.end()
    if end<len(text):result.append((False,text[end:],False))
    return result

@lru_cache(maxsize=128)
def _batch(formulas,font_size):
    payload=json.dumps({'items':[{'tex':t,'display':d} for t,d in formulas],'font_size':font_size})
    p=subprocess.run([_node(),str(_SCRIPT)],input=payload.encode(),capture_output=True,timeout=8,check=True)
    if len(p.stdout)>5_000_000:raise ValueError('Math output too large')
    data=json.loads(p.stdout)
    if len(data)!=len(formulas):raise ValueError('Invalid renderer result')
    return data

def _handle(svg,color):
    # MathJax fontCache:none emits only local paths; do not allow external SVG assets.
    root=ET.fromstring(svg)
    for node in root.iter():
        if node.tag.rsplit('}',1)[-1] in {'image','script','foreignObject'}:raise ValueError('Unsafe SVG element')
        for key,val in node.attrib.items():
            if key.rsplit('}',1)[-1]=='href' and not val.startswith('#'):raise ValueError('External SVG reference')
    return Rsvg.Handle.new_from_data(svg.replace('#ffff00',color).encode())

class RecordedAnswer:
    """A bounded vector recording that can be painted into a short viewport."""

    def __init__(self, width, height):
        self._width, self._height = width, height
        self.surface = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, (0, 0, width, height))

    def get_width(self):
        return self._width

    def get_height(self):
        return self._height


def render_text(text: str,font_size: int=32,max_width: int=800,answer_style: bool=False):
    if answer_style and isinstance(text,str) and len(text)>2000:
        return _render_text(text,font_size,max_width,answer_style)
    return _cached_render(text,font_size,max_width,answer_style)


@lru_cache(maxsize=32)
def _cached_render(text,font_size,max_width,answer_style):
    return _render_text(text,font_size,max_width,answer_style)


def _render_text(text,font_size,max_width,answer_style):
    r"""Return an ARGB32 surface or a vector recording for long answers.

    Invalid math remains readable as literal input. This is math typesetting, not
    a general LaTeX document compiler. No shell/TeX engine or network is used.
    """
    if not isinstance(text,str):raise TypeError('text must be a string')
    if answer_style and len(text)>50000:
        text=text[:50000]+'\n\n[This answer is too long to show in full.]'
    elif not answer_style and len(text)>10000:
        raise ValueError('Overlay text is limited to 10000 characters')
    if not 8<=font_size<=96 or not 16<=max_width<=2048:raise ValueError('Invalid font size or width')
    if not text.strip():return cairo.ImageSurface(cairo.FORMAT_ARGB32,1,1)
    segments=_segments(text)
    formulas=tuple((t,d) for is_math,t,d in segments if is_math)
    if len(formulas)>64 and not answer_style:raise ValueError('At most 64 formulas per overlay')
    try:
        rendered=iter(_batch(formulas[:64],font_size) if formulas else [])
    except (OSError,ValueError,subprocess.SubprocessError):
        if not answer_style:raise
        rendered=iter(())
    layout_text='';placements=[];attributes=Pango.AttrList()
    padding=4;available=max_width-padding*2
    fill='#000000' if answer_style else '#ffff00'
    outline='#'+f'{_ANSWER_GRAY:02x}'*3 if answer_style else '#000000'
    # A one-pixel edge without fractional shifts or a shadow blur.
    offsets=_ANSWER_OFFSETS if answer_style else _OFFSETS
    for is_math,content,display in segments:
        if not is_math:
            layout_text+=content.replace(r'\$','$');continue
        item=next(rendered,None)
        try:
            if item is None or 'error' in item:raise ValueError('Math unavailable')
            glyph=_handle(item['svg'],fill);border=_handle(item['svg'],outline)
            ratio=min(1,(available-6)/max(item['width'],1))
            w=item['width']*ratio+6;h=item['height']*ratio+6;baseline=item['baseline']*ratio+3
            if display and layout_text and not layout_text.endswith('\n'):layout_text+='\n'
            offset=len(layout_text.encode());layout_text+='\ufffc'
            rect=Pango.Rectangle();rect.x=0;rect.y=-round(baseline*Pango.SCALE);rect.width=math.ceil(w*Pango.SCALE);rect.height=math.ceil(h*Pango.SCALE)
            shape=Pango.attr_shape_new(rect,rect);shape.start_index=offset;shape.end_index=offset+3;attributes.insert(shape)
            hidden=Pango.attr_foreground_alpha_new(0);hidden.start_index=offset;hidden.end_index=offset+3;attributes.insert(hidden)
            placements.append((offset,glyph,border,item['width']*ratio,item['height']*ratio))
            if display:layout_text+='\n'
        except (ValueError,ET.ParseError):
            layout_text+=('$$'+content+'$$') if display else ('$'+content+'$')
    measure=cairo.ImageSurface(cairo.FORMAT_ARGB32,1,1);ctx=cairo.Context(measure)
    layout=PangoCairo.create_layout(ctx);font=Pango.FontDescription('Noto Sans Bold');font.set_absolute_size(font_size*Pango.SCALE)
    layout.set_font_description(font);layout.set_width(available*Pango.SCALE);layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_text(layout_text.rstrip('\n'),-1);layout.set_attributes(attributes)
    _,logical=layout.get_pixel_extents();width=min(max_width,max(1,logical.width+padding*2));height=max(1,logical.height+padding*2)
    if height>8192 and not answer_style:raise ValueError('Overlay is too tall')
    answer=RecordedAnswer(width,height) if answer_style and height>2048 else None
    surface=answer.surface if answer is not None else cairo.ImageSurface(cairo.FORMAT_ARGB32,width,height)
    ctx=cairo.Context(surface)
    gray=_ANSWER_GRAY/255 if answer_style else 0
    for dx,dy in offsets:
        ctx.save();ctx.translate(padding+dx,padding+dy);ctx.set_source_rgb(gray,gray,gray);PangoCairo.show_layout(ctx,layout);ctx.restore()
    primary=0 if answer_style else 1
    ctx.save();ctx.translate(padding,padding);ctx.set_source_rgb(primary,primary,0);PangoCairo.show_layout(ctx,layout);ctx.restore()
    for offset,glyph,border,w,h in placements:
        rect=layout.index_to_pos(offset);x=padding+rect.x/Pango.SCALE+3;y=padding+rect.y/Pango.SCALE+3
        for dx,dy in offsets:
            box=Rsvg.Rectangle();box.x=x+dx;box.y=y+dy;box.width=w;box.height=h;border.render_document(ctx,box)
        box=Rsvg.Rectangle();box.x=x;box.y=y;box.width=w;box.height=h;glyph.render_document(ctx,box)
    surface.flush();return answer if answer is not None else surface
