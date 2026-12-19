#!/usr/bin/env node
/**
 * render_math.mjs - Local MathJax SVG renderer using dynamic import
 * Takes LaTeX math string on stdin, outputs self-contained SVG on stdout.
 */

import path from 'path';
import { fileURLToPath } from 'url';
import { JSDOM } from 'jsdom';
import fs from 'fs';

// Create a JSDOM window/document
const dom = new JSDOM('<!DOCTYPE html><html><head></head><body></body></html>', {
    pretendToBeVisual: true
});
global.window = dom.window;
global.document = dom.window.document;
// Don't set navigator - it's read-only
global.HTMLElement = dom.window.HTMLElement;
global.Element = dom.window.Element;
global.Node = dom.window.Node;

// Set MathJax root path
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const MATHJAX_ROOT = path.resolve(__dirname, 'node_modules/mathjax-full');

async function main() {
    // Dynamic import the node-main init function
    const { init } = await import('mathjax-full/components/src/node-main/node-main.js');
    
    // Initialize MathJax
    const MathJax = await init({
        loader: {
            load: ['input/tex', 'output/svg', 'adaptors/liteDOM'],
            paths: { mathjax: MATHJAX_ROOT }
        },
        startup: {
            ready: () => {},
            pageReady: () => {}
        },
        tex: {
            packages: {'[+]': ['base', 'ams', 'newcommand', 'noerrors', 'noundefined', 'physics', 'mathtools']}
        },
        svg: {
            fontCache: 'none'
        }
    });

    // Read LaTeX from stdin
    const latex = fs.readFileSync(0, 'utf-8').trim();

    if (!latex) {
        console.error('No LaTeX input provided');
        process.exit(1);
    }

    try {
        // Convert TeX to SVG
        const svg = MathJax.tex2svg(latex, { display: false });
        
        // Get the SVG element
        const svgElement = svg.querySelector('svg');
        if (svgElement) {
            if (!svgElement.hasAttribute('xmlns')) {
                svgElement.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
            }
            console.log(svgElement.outerHTML);
        } else {
            console.error('No SVG output generated');
            process.exit(1);
        }
    } catch (err) {
        console.error('MathJax error:', err.message);
        process.exit(1);
    }
}

main().catch(err => {
    console.error('Fatal error:', err.message);
    process.exit(1);
});