#!/usr/bin/env python3
"""Cross-platform Hermes Overlay using tkinter (stdlib).

Works on Windows, macOS, and Linux without a Wayland session or GTK4.
Creates a borderless, transparent, always-on-top question bar at the
bottom-left of the screen. Uses the Hermes CLI for answers and Node.js
+ MathJax for local math rendering.

Data (chats, settings, history) is stored in ./data next to the project
by default, making the whole project portable.
"""
import ctypes
import json
import logging
import math
import os
import signal
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

from overlay_settings import DEFAULTS, LIMITS, CHOICES, clean, config_dir, state_dir, \
    settings_path, load_settings, save_settings
from hermes_query import ask, load_catalog, HermesUnavailable, SessionMissing
from chat_sessions import SessionStore
from math_render import render_text, _node

GUTTER = DEFAULTS['scrollbar_width']
ANSWER_FONT_SIZE = DEFAULTS['font_size']
QUERY_HISTORY_LIMIT = 500
QUESTION_LENGTH_LIMIT = 4000
DEFAULT_TEXT_OPACITY = DEFAULTS['text_opacity']
MIN_TEXT_OPACITY = 5
SETTINGS_WIDTH = 600
POPUP_WIDTH = 340
BAR_GAP = 4

logger = logging.getLogger('hermes-overlay')


def _is_windows():
    return os.name == 'nt'


def _is_macos():
    return sys.platform == 'darwin'


def _make_transparent(root):
    """Make a toplevel window transparent/click-through where supported."""
    if _is_windows():
        # Windows: layered window with transparency + click-through
        try:
            root.attributes('-transparentcolor', 'white')
            root.attributes('-topmost', True)
            root.overrideredirect(True)
            # Click-through via WS_EX_TRANSPARENT / WS_EX_LAYERED
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            style |= 0x00080000  # WS_EX_LAYERED
            style |= 0x00000020  # WS_EX_TRANSPARENT
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style)
        except Exception as error:
            logger.warning('Could not set Windows transparency: %s', error)
    elif _is_macos():
        root.attributes('-topmost', True)
        root.overrideredirect(True)
        try:
            root.attributes('-alpha', 0.85)
        except Exception:
            pass
    else:
        # Linux without Wayland: fallback to X11 override-redirect
        root.attributes('-topmost', True)
        root.overrideredirect(True)
        try:
            root.attributes('-alpha', 0.85)
        except Exception:
            pass


class OverlayApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title('Hermes Overlay')
        self.root.withdraw()  # hidden until needed

        self.settings = load_settings()
        self.text = ''
        self.visible = False
        self.prompt_window = None
        self._query_running = False
        self._rendering = False
        self._scroll_offset = 0.0
        self._sessions = None
        self._show_history = True
        self._pending_turn = None
        self._photo = None  # keep reference to rendered image

        self._setup_root()
        self._setup_bindings()

    def _setup_root(self):
        _make_transparent(self.root)
        self.root.configure(bg='white')  # transparent color key on Windows
        self.root.geometry('400x30+50+50')

        # Answer canvas
        self.canvas = tk.Canvas(
            self.root, bg='white', highlightthickness=0, bd=0
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # Scroll strip
        self.scroll_strip = tk.Canvas(
            self.root, width=GUTTER, bg='#cccccc', highlightthickness=0, bd=0
        )
        self.scroll_strip.pack(side=tk.RIGHT, fill=tk.Y)
        self.scroll_strip.bind('<Button-1>', self._on_scroll_click)
        self.scroll_strip.bind('<B1-Motion>', self._on_scroll_drag)
        self.scroll_strip.bind('<MouseWheel>', self._on_scroll_wheel)
        self.scroll_strip.bind('<Button-4>', lambda e: self._scroll_by(-36))
        self.scroll_strip.bind('<Button-5>', lambda e: self._scroll_by(36))

        self.canvas.bind('<MouseWheel>', self._on_scroll_wheel)
        self.canvas.bind('<Button-4>', lambda e: self._scroll_by(-36))
        self.canvas.bind('<Button-5>', lambda e: self._scroll_by(36))

        # Escape to hide
        self.root.bind('<Escape>', lambda e: self.hide_overlay())

    def _setup_bindings(self):
        self.root.protocol('WM_DELETE_WINDOW', self.hide_overlay)

    # ----- rendering -------------------------------------------------------

    def _text_width(self):
        return 400  # fixed width for cross-platform simplicity

    def update_text(self, text, anchor=''):
        self.text = text
        self._scroll_offset = 0.0
        self._render_answer(text, anchor)

    def _render_answer(self, text, anchor=''):
        if not text.strip():
            self.canvas.delete('all')
            self.root.geometry('1x1+0+0')
            return

        width = self._text_width()
        size = self.settings['font_size']

        # Render via math_render (cairo surface -> PNG temp file -> PhotoImage)
        try:
            surface = render_text(text, size, width, True)
        except Exception as error:
            logger.warning('Render failed: %s', error)
            surface = render_text('Could not display this answer.', size, width, True)

        # RecordedAnswer wraps a .surface attribute
        cairo_surface = surface.surface if hasattr(surface, 'surface') else surface

        # Convert cairo surface to PNG temp file, then to PhotoImage
        try:
            import io, tempfile
            buf = io.BytesIO()
            cairo_surface.write_to_png(buf)
            buf.seek(0)
            # Write PNG to a temp file so PhotoImage can load it
            with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
                tmp.write(buf.read())
                tmp_path = tmp.name
            self._photo = tk.PhotoImage(file=tmp_path)
            # Clean up the temp file after loading
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        except Exception:
            # Fallback: just draw text on canvas
            self.canvas.delete('all')
            self.canvas.create_text(4, 4, anchor='nw', text=text, fill='black',
                                    font=('TkDefaultFont', size), width=width)
            w = self.canvas.winfo_reqwidth()
            h = self.canvas.winfo_reqheight()
            self.root.geometry(f'{w + GUTTER}x{h}+50+50')
            self._update_scroll_strip(h)
            return

        self.canvas.delete('all')
        self.canvas.create_image(4, 4, anchor='nw', image=self._photo)
        img_w = self._photo.width()
        img_h = self._photo.height()
        self.canvas.config(width=img_w + 8, height=img_h + 8)
        self.root.geometry(f'{img_w + 8 + GUTTER}x{img_h + 8}+50+50')
        self._update_scroll_strip(img_h)

    def _update_scroll_strip(self, content_height):
        viewport = self.canvas.winfo_height()
        if content_height <= viewport:
            self.scroll_strip.delete('all')
            self.scroll_strip.configure(bg='#cccccc')
            return
        self.scroll_strip.delete('all')
        thumb_h = max(12, viewport * viewport / content_height)
        y = self._scroll_offset / max(1, content_height - viewport) * (viewport - thumb_h)
        self.scroll_strip.create_rectangle(
            GUTTER // 4, y, GUTTER * 3 // 4, y + thumb_h,
            fill='#666666', outline=''
        )

    def _scroll_by(self, delta):
        self._scroll_offset = max(0, self._scroll_offset + delta)
        self.canvas.yview_scroll(delta // 36, 'units')  # approximate
        # We redraw on scroll via the canvas binding below

    def _on_scroll_wheel(self, event):
        delta = -1 if event.num == 4 or event.delta > 0 else 1
        self._scroll_by(delta * 36)

    def _on_scroll_click(self, event):
        pass  # jump to position

    def _on_scroll_drag(self, event):
        pass

    # ----- window management ----------------------------------------------

    def show_overlay(self):
        if self.visible:
            return
        self.root.deiconify()
        self.visible = True
        self.root.lift()
        self.root.focus_force()

    def hide_overlay(self):
        if not self.visible:
            return
        self.root.withdraw()
        self.visible = False

    def toggle_overlay(self):
        if self.visible:
            self.hide_overlay()
        else:
            self.show_overlay()

    def dismiss_overlay(self):
        self.hide_overlay()

    # ----- sessions -------------------------------------------------------

    def sessions(self):
        if self._sessions is None:
            self._sessions = SessionStore(state_dir() / 'sessions.json')
        return self._sessions

    # ----- prompt (question bar) ------------------------------------------

    def open_prompt(self, show_history=None):
        if self.prompt_window is not None and self.prompt_window.winfo_exists():
            self.prompt_window.lift()
            return
        self.prompt_window = PromptWindow(self)
        if show_history is None:
            show_history = self.settings['show_history']
        self._show_history = show_history
        if show_history:
            self.show_chat_history()

    def toggle_prompt(self, show_history=None):
        if self.visible or (self.prompt_window is not None and self.prompt_window.winfo_visible()):
            self.hide_overlay()
            if self.prompt_window is not None:
                self.prompt_window.withdraw()
            return
        self.open_prompt(show_history)

    def toggle_prompt_clean(self):
        self.toggle_prompt(show_history=False)

    def show_chat_history(self):
        store = self.sessions()
        chat = store.active_id
        text = store.transcript(chat)
        if not text:
            return
        self.update_text(text, anchor=store.last_turn(chat))
        self.show_overlay()

    def chat_changed(self):
        if self._show_history and self.prompt_window is not None:
            self.show_chat_history()

    # ----- question submission --------------------------------------------

    def submit_question(self, question, provider='', model='', resume=''):
        question = question.strip()
        if not question or self._query_running:
            return
        self.prompt_window.remember_question(question)
        self.prompt_window.entry.delete(0, tk.END)
        if not self.settings['keep_prompt_open']:
            self.prompt_window.withdraw()
        self._query_running = True
        chat = self.sessions().active()
        self._pending_turn = (chat['id'], question, 'Asking Hermes…')
        if self._show_history:
            self.show_chat_history()
        else:
            self.update_text('Asking Hermes…')
            self.show_overlay()

        def work():
            try:
                text, session_id = ask(question, provider, model,
                                       chat.get('hermes_session_id', ''))
            except Exception as error:  # noqa: BLE001
                self.root.after(0, lambda: self._answer_failed(str(error)))
                return
            self.root.after(0, lambda: self._answer_ready(text, session_id, chat['id'], question))

        threading.Thread(target=work, daemon=True).start()

    def _answer_ready(self, text, session_id, chat_id, question):
        self._query_running = False
        self._pending_turn = None
        self.sessions().record_turn(chat_id, question, session_id, text)
        if self.prompt_window is not None:
            self.prompt_window.refresh_placeholder()
        if not self._show_history:
            self.update_text(text)
        else:
            self.update_text(self.sessions().transcript(chat_id),
                             anchor=self.sessions().last_turn(chat_id))
        self.show_overlay()

    def _answer_failed(self, error_text):
        self._query_running = False
        self._pending_turn = None
        self.update_text(error_text)
        self.show_overlay()

    def quit_app(self):
        save_settings(self.settings)
        self.root.quit()

    def update_settings(self, **changes):
        """Apply validated settings live and save."""
        applied = {}
        for key, value in changes.items():
            value = clean(key, value)
            if value is not None and self.settings.get(key) != value:
                self.settings[key] = value
                applied[key] = value
        if not applied:
            return
        save_settings(self.settings)
        # Re-render current answer if text opacity changed
        if 'text_opacity' in applied and self.text:
            self.update_text(self.text)

    def run(self):
        self.root.mainloop()


class PromptWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title('Ask Hermes')
        self.provider = ''
        self.model = ''
        self._history = []
        self._history_index = None
        self._history_draft = ''

        _make_transparent(self)
        self.configure(bg='white')
        self.attributes('-topmost', True)

        frame = tk.Frame(self, bg='white')
        frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        self.entry = tk.Entry(frame, font=('TkDefaultFont', 12),
                              bg='#fafbfd', fg='#151921')
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entry.bind('<Return>', self._on_enter)
        self.entry.bind('<Up>', self._on_history_up)
        self.entry.bind('<Down>', self._on_history_down)
        self.entry.focus_set()

        btn = tk.Button(frame, text='Settings', command=self._open_settings, width=10)
        btn.pack(side=tk.RIGHT, padx=4)

        self.geometry('420x30+50+50')

    def _on_enter(self, event=None):
        text = self.entry.get()
        if text.strip():
            self.app.submit_question(text)
        return 'break'

    def _on_history_up(self, event=None):
        if not self._history:
            return 'break'
        if self._history_index is None:
            self._history_draft = self.entry.get()
            self._history_index = len(self._history)
        self._history_index = max(0, self._history_index - 1)
        self.entry.delete(0, tk.END)
        self.entry.insert(0, self._history[self._history_index])
        return 'break'

    def _on_history_down(self, event=None):
        if self._history_index is None:
            return 'break'
        self._history_index += 1
        if self._history_index >= len(self._history):
            self._history_index = None
            self.entry.delete(0, tk.END)
            self.entry.insert(0, self._history_draft)
        else:
            self.entry.delete(0, tk.END)
            self.entry.insert(0, self._history[self._history_index])
        return 'break'

    def remember_question(self, question):
        self._history_index = None
        self._history_draft = ''
        if self._history and self._history[-1] == question:
            return
        self._history.append(question)
        del self._history[:-QUERY_HISTORY_LIMIT]

    def refresh_placeholder(self):
        chat = self.app.sessions().active()
        parts = ['Ask Hermes', chat['title']]
        if self.model:
            parts.append(self.model)
        self.entry.configure(placeholder_text='  ·  '.join(parts))

    def _open_settings(self):
        PrefsDialog(self.app, self)


class PrefsDialog(tk.Toplevel):
    def __init__(self, app, prompt):
        super().__init__(app.root)
        self.app = app
        self.prompt = prompt
        self.title('Hermes Overlay Preferences')
        self.attributes('-topmost', True)
        self.geometry('500x400+100+100')

        frame = tk.Frame(self, padx=14, pady=14)
        frame.pack(fill=tk.BOTH, expand=True)

        row = 0
        for key, label, kind in self._rows():
            if label is None:
                tk.Label(frame, text=key, font=('TkDefaultFont', 10, 'bold')).grid(
                    row=row, column=0, columnspan=2, sticky='w', pady=(8, 2))
                row += 1
                continue
            tk.Label(frame, text=label, anchor='w').grid(row=row, column=0, sticky='w')
            widget = self._make_control(frame, key, kind)
            widget.grid(row=row, column=1, sticky='ew', padx=(8, 0))
            row += 1

        frame.columnconfigure(1, weight=1)

        btn_frame = tk.Frame(frame)
        btn_frame.grid(row=row, column=0, columnspan=2, pady=(10, 0), sticky='e')
        tk.Button(btn_frame, text='Reset to defaults', command=self._reset).pack(side=tk.RIGHT, padx=4)
        tk.Button(btn_frame, text='Close', command=self.destroy).pack(side=tk.RIGHT)

    def _rows(self):
        return [
            ('Appearance', None, None),
            ('theme', 'Theme', 'choice'),
            ('text_opacity', 'Answer text opacity', 'percent'),
            ('prompt_opacity', 'Prompt input opacity', 'percent'),
            ('button_opacity', 'Button opacity', 'percent'),
            ('font_size', 'Answer text size', 'pixels'),
            ('prompt_font_size', 'Question bar text size', 'pixels'),
            ('Size and position', None, None),
            ('width_percent', 'Answer width (% of screen)', 'percent'),
            ('height_percent', 'Answer height (% of screen)', 'percent'),
            ('prompt_width', 'Question bar width', 'pixels'),
            ('offset_x', 'Offset from left edge', 'pixels'),
            ('offset_y', 'Offset from bottom edge', 'pixels'),
            ('Behaviour', None, None),
            ('keep_prompt_open', 'Keep bar open after sending', 'bool'),
            ('show_history', 'Show chat history on open', 'bool'),
        ]

    def _make_control(self, parent, key, kind):
        if kind == 'choice':
            var = tk.StringVar(value=self.settings[key])
            cb = tk.OptionMenu(parent, var, *CHOICES[key])
            cb.configure(command=lambda v: self._changed(key, v))
            return cb
        if kind == 'bool':
            var = tk.BooleanVar(value=self.settings[key])
            cb = tk.Checkbutton(parent, variable=var, bg='white')
            cb.configure(command=lambda v: self._changed(key, var.get()))
            return cb
        if kind == 'percent':
            low, high = LIMITS[key]
            var = tk.IntVar(value=self.settings[key])
            sc = tk.Scale(parent, from_=low, to=high, orient=tk.HORIZONTAL,
                          variable=var, command=lambda v: self._changed(key, int(v)))
            return sc
        if kind == 'pixels':
            low, high = LIMITS[key]
            var = tk.IntVar(value=self.settings[key])
            sp = tk.Spinbox(parent, from_=low, to=high, textvariable=var,
                            command=lambda: self._changed(key, var.get()))
            return sp
        return tk.Label(parent, text='?')

    def _changed(self, key, value):
        self.app.update_settings(**{key: value})

    def _reset(self):
        self.app.update_settings(**DEFAULTS)


def main():
    app = OverlayApp()
    app.run()


if __name__ == '__main__':
    main()
