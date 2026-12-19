'use strict';
// Local MathJax only: stdin JSON -> a bounded batch of self-contained SVGs.
const {mathjax}=require('mathjax-full/js/mathjax.js');
const {TeX}=require('mathjax-full/js/input/tex.js');
const {SVG}=require('mathjax-full/js/output/svg.js');
const {liteAdaptor}=require('mathjax-full/js/adaptors/liteAdaptor.js');
const {RegisterHTMLHandler}=require('mathjax-full/js/handlers/html.js');
require('mathjax-full/js/input/tex/AllPackages.js');
const adaptor=liteAdaptor(); RegisterHTMLHandler(adaptor);
const doc=mathjax.document('',{InputJax:new TeX({packages:['base','ams','newcommand','noundefined','noerrors'],maxBuffer:10000,maxMacros:1000}),OutputJax:new SVG({fontCache:'none'})});
let input='';
process.stdin.setEncoding('utf8');
process.stdin.on('data',s=>{input+=s;if(input.length>30000){process.stderr.write('Input too large');process.exit(2);}});
process.stdin.on('end',()=>{
 try{
  const data=JSON.parse(input);if(!Array.isArray(data.items)||data.items.length>64)throw Error('Invalid batch');
  const size=Math.min(96,Math.max(8,Number(data.font_size)||32));
  const results=data.items.map(item=>{
   try{
    const tex=String(item.tex);if(tex.length>10000||/\\(?:href|url|include\w*|input|write\w*|read|openin|openout|require|html\w*|style|class|cssId|csname|catcode|directlua|shell)\b/i.test(tex))throw Error('Unsupported external/unsafe command');
    const node=doc.convert(tex,{display:Boolean(item.display),em:size,ex:size/2,containerWidth:800});
    const svg=adaptor.firstChild(node);const original=adaptor.outerHTML(svg);
    if(/data-mjx-error|data-mml-node="merror"/.test(original))throw Error('Invalid math');
    const width=parseFloat(adaptor.getAttribute(svg,'width'))*size/2;
    const height=parseFloat(adaptor.getAttribute(svg,'height'))*size/2;
    const va=String(adaptor.getAttribute(svg,'style')).match(/vertical-align:\s*(-?[\d.]+)ex/);
    const descent=va?Math.max(0,-Number(va[1])*size/2):0;
    if(!Number.isFinite(width+height)||width>20000||height>8000)throw Error('Formula too large');
    adaptor.setAttribute(svg,'width',width+'px');adaptor.setAttribute(svg,'height',height+'px');adaptor.setAttribute(svg,'style','color:#ffff00;');
    return {svg:adaptor.outerHTML(svg),width,height,baseline:height-descent};
   }catch(e){return {error:String(e.message||e)};}
  });
  process.stdout.write(JSON.stringify(results));
 }catch(e){process.stderr.write(String(e));process.exitCode=2;}
});
