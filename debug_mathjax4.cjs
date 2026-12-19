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
const { TeX } = require('mathjax-full/js/input/tex.js');
const { SVG } = require('mathjax-full/js/output/svg.js');
const { liteAdaptor } = require('mathjax-full/js/adaptors/liteAdaptor.js');
const { RegisterHTMLHandler } = require('mathjax-full/js/handlers/html.js');
const allPackages = require('mathjax-full/js/input/tex/AllPackages.js').AllPackages;

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

const tex = new TeX({ packages: allPackages });
console.log('TeX name:', tex.name);
console.log('TeX NAME:', TeX.NAME);

const svg = new SVG({ fontCache: 'none' });

const html = adaptor.parse('<html><head></head><body></body></html>', 'text/html');
// Pass inputJax as array
const document = mathjax.document(html, { InputJax: [tex], OutputJax: svg });

console.log('document.inputJax:', document.inputJax);
console.log('document.inputJax[0].name:', document.inputJax[0]?.name);

// Use document.convert instead of tex.compile directly
const math = 'E=mc^2';
try {
    const mathNode = document.convert(math, { format: 'tex', display: false });
    console.log('mathNode:', mathNode);
    console.log('outerHTML:', adaptor.outerHTML(mathNode));
} catch (err) {
    console.error('Error:', err.message);
    console.error(err.stack);
}