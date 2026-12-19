// Setup mock before loading MathJax
global.document = { 
    createElement: () => ({}), 
    location: { href: '' },
    head: { appendChild: () => {} },
    body: { appendChild: () => {} }
};
global.window = global;
global.navigator = { userAgent: 'node' };
global.HTMLElement = function() {};
global.Element = function() {};
global.Node = function() {};

// Now load MathJax
const mathjax = require('mathjax-full/js/mathjax.js').mathjax;
const { TeX } = require('mathjax-full/js/input/tex.js');
const { SVG } = require('mathjax-full/js/output/svg.js');
const { liteAdaptor } = require('mathjax-full/js/adaptors/liteAdaptor.js');
const { RegisterHTMLHandler } = require('mathjax-full/js/handlers/html.js');
require('mathjax-full/js/input/tex/AllPackages.js');

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

const tex = new TeX({ packages: require('mathjax-full/js/input/tex/AllPackages.js').AllPackages });
const svg = new SVG({ fontCache: 'none' });

const html = adaptor.parse('<html><head></head><body></body></html>', 'text/html');
const document = mathjax.document(html, { InputJax: tex, OutputJax: svg });

const math = { math: 'E=mc^2', display: false };
const mathNode = tex.compile(math, document);
console.log('mathNode:', mathNode);
console.log('outerHTML:', adaptor.outerHTML(mathNode));