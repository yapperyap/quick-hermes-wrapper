// setup-mock.js - Must be loaded FIRST before any MathJax requires
global.document = {
    createElement: () => ({ style: {}, appendChild: () => {}, setAttribute: () => {}, getElementsByTagName: () => [] }),
    createElementNS: () => ({ style: {}, appendChild: () => {}, setAttribute: () => {}, getElementsByTagName: () => [] }),
    createTextNode: (text) => ({ nodeValue: text }),
    head: { appendChild: () => {} },
    body: { appendChild: () => {} },
    documentElement: { appendChild: () => {} },
    querySelectorAll: () => [],
    getElementsByTagName: () => [],
    getElementsByTagNameNS: () => [],
    defaultView: { addEventListener: () => {} },
    readyState: 'complete',
    location: { href: '' },
    doctype: { name: 'html' }
};
global.window = global;
global.navigator = { userAgent: 'node' };
global.HTMLElement = function() {};
global.Element = function() {};
global.Node = function() {};

// Debug: check what's happening
const mathjax = require('mathjax-full/js/mathjax.js').mathjax;
console.log('mathjax:', typeof mathjax);
console.log('mathjax.handlers:', mathjax.handlers);

const { TeX } = require('mathjax-full/js/input/tex.js');
console.log('TeX:', typeof TeX);

const { SVG } = require('mathjax-full/js/output/svg.js');
console.log('SVG:', typeof SVG);

const { liteAdaptor } = require('mathjax-full/js/adaptors/liteAdaptor.js');
console.log('liteAdaptor:', typeof liteAdaptor);

const { RegisterHTMLHandler } = require('mathjax-full/js/handlers/html.js');
console.log('RegisterHTMLHandler:', typeof RegisterHTMLHandler);

const allPackages = require('mathjax-full/js/input/tex/AllPackages.js').AllPackages;
console.log('AllPackages:', allPackages.length);

const adaptor = liteAdaptor();
console.log('adaptor:', adaptor);
RegisterHTMLHandler(adaptor);
console.log('Handler registered');

const tex = new TeX({ packages: allPackages });
console.log('TeX created');

const svg = new SVG({ fontCache: 'none' });
console.log('SVG created');

const html = adaptor.parse('<html><head></head><body></body></html>', 'text/html');
console.log('html parsed');

const document = mathjax.document(html, { InputJax: tex, OutputJax: svg });
console.log('document created');

const math = { math: 'E=mc^2', display: false };
console.log('compiling...');
const mathNode = tex.compile(math, document);
console.log('mathNode:', mathNode);

console.log('outerHTML:', adaptor.outerHTML(mathNode));