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

// Main implementation
const mathjax = require('mathjax-full/js/mathjax.js').mathjax;
const { TeX } = require('mathjax-full/js/input/tex.js');
const { SVG } = require('mathjax-full/js/output/svg.js');
const { liteAdaptor } = require('mathjax-full/js/adaptors/liteAdaptor.js');
const { RegisterHTMLHandler } = require('mathjax-full/js/handlers/html.js');
const allPackages = require('mathjax-full/js/input/tex/AllPackages.js').AllPackages;
const fs = require('fs');

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

const tex = new TeX({ packages: allPackages });
const svg = new SVG({ fontCache: 'none' });

const html = adaptor.parse('<html><head></head><body></body></html>', 'text/html');
const document = mathjax.document(html, { InputJax: [tex], OutputJax: svg });

// Read LaTeX from stdin
const latex = fs.readFileSync(0, 'utf-8').trim();

if (!latex) {
    console.error('No LaTeX input provided');
    process.exit(1);
}

try {
    // Convert LaTeX to SVG
    const mathNode = document.convert(latex, { format: 'TeX', display: false });
    
    // Get SVG output
    const output = adaptor.outerHTML(mathNode);
    
    // Extract just the SVG element (it's inside mjx-container)
    const svgMatch = output.match(/<svg[^>]*>[\s\S]*<\/svg>/);
    if (svgMatch) {
        console.log(svgMatch[0]);
    } else {
        // Fallback: output the whole thing
        console.log(output);
    }
} catch (err) {
    console.error('MathJax error:', err.message);
    process.exit(1);
}