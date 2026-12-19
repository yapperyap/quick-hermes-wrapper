#!/usr/bin/env python3
"""
Tests for math_render module - RED phase (tests written first, should fail initially).
Tests actual rendered output including alpha channel and real math typesetting.
"""

import unittest
import cairo
import os
import sys

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from math_render import render_text


class TestMathRender(unittest.TestCase):
    """Test cases for render_text function."""

    def test_plain_text_returns_cairo_surface(self):
        """Plain text should return a valid cairo.ImageSurface."""
        surface = render_text("Hello World", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        self.assertEqual(surface.get_format(), cairo.Format.ARGB32)
        self.assertGreater(surface.get_width(), 0)
        self.assertGreater(surface.get_height(), 0)

    def test_transparent_background(self):
        """Surface should have transparent background (alpha=0 for background pixels)."""
        surface = render_text("Test", font_size=32, max_width=800)
        # Check corner pixels are transparent (background)
        data = surface.get_data()
        stride = surface.get_stride()
        width = surface.get_width()
        height = surface.get_height()
        
        # Top-left corner should be transparent
        idx = 0 * stride + 0 * 4 + 3  # Alpha channel
        self.assertEqual(data[idx], 0, "Top-left should be transparent")
        
        # Bottom-right corner should be transparent
        idx = (height - 1) * stride + (width - 1) * 4 + 3
        self.assertEqual(data[idx], 0, "Bottom-right should be transparent")

    def test_yellow_text_with_black_outline(self):
        """Visible content should be yellow with black outline."""
        surface = render_text("Test", font_size=32, max_width=800)
        data = surface.get_data()
        stride = surface.get_stride()
        width = surface.get_width()
        height = surface.get_height()
        
        # Scan for non-transparent pixels
        found_yellow = False
        found_black_outline = False
        
        for y in range(height):
            for x in range(width):
                idx = y * stride + x * 4
                alpha = data[idx + 3]
                if alpha > 0:
                    r, g, b = data[idx + 2], data[idx + 1], data[idx]  # BGRA
                    # Yellow-ish: high R, high G, low B
                    if r > 200 and g > 200 and b < 100:
                        found_yellow = True
                    # Black outline: low R, low G, low B
                    if r < 50 and g < 50 and b < 50:
                        found_black_outline = True
        
        self.assertTrue(found_yellow, "Should have yellow text pixels")
        self.assertTrue(found_black_outline, "Should have black outline pixels")

    def test_inline_math_dollar_delimiters(self):
        """Inline math with $...$ should be rendered."""
        surface = render_text("Equation: $E=mc^2$ is famous", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        self.assertGreater(surface.get_width(), 200)  # Should be wide enough for equation
        # Should have non-transparent pixels (the rendered content)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_inline_math_paren_delimiters(self):
        """Inline math with \(...\) should be rendered."""
        surface = render_text("Equation: \\(E=mc^2\\) is famous", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_display_math_dollar_delimiters(self):
        """Display math with $$...$$ should be rendered."""
        surface = render_text("$$\\int_0^\\infty e^{-x} dx = 1$$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_display_math_bracket_delimiters(self):
        """Display math with \\[...\\] should be rendered."""
        surface = render_text("\\[\\sum_{i=1}^n i = \\frac{n(n+1)}{2}\\]", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_fraction_rendering(self):
        """Fractions like \\frac{a}{b} should render properly."""
        surface = render_text("$\\frac{a}{b}$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_greek_letters(self):
        """Greek letters like \\alpha, \\beta, \\Gamma should render."""
        surface = render_text("$\\alpha + \\beta = \\Gamma$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_superscripts_subscripts(self):
        """Superscripts and subscripts should render."""
        surface = render_text("$x^2 + y_i$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_integrals_and_sums(self):
        """Integrals and sums should render."""
        surface = render_text("$\\int_0^1 x dx = \\frac{1}{2}$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")
        
        surface = render_text("$\\sum_{i=1}^n i$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_aligned_matrix_math(self):
        """Aligned and matrix environments should render."""
        surface = render_text(
            "$\\begin{aligned} x &= y \\\\ y &= z \\end{aligned}$", 
            font_size=32, max_width=800
        )
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")
        
        surface = render_text(
            "$\\begin{matrix} a & b \\\\ c & d \\end{matrix}$", 
            font_size=32, max_width=800
        )
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_multiline_mixed_text(self):
        """Multiline text with mixed plain text and math should wrap and be readable."""
        text = "Line 1: $E=mc^2$\nLine 2: \\(a^2 + b^2 = c^2\\)\nLine 3: $$\\int x dx$$"
        surface = render_text(text, font_size=24, max_width=600)
        self.assertIsInstance(surface, cairo.ImageSurface)
        self.assertGreater(surface.get_height(), 100)  # Multiple lines
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should have visible content")

    def test_invalid_incomplete_math_no_crash(self):
        """Invalid or incomplete math should not crash, leave readable text."""
        # Unclosed delimiter
        surface = render_text("Bad math: $E=mc^2", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should still render readable text")
        
        # Unclosed brace
        surface = render_text("$\\frac{a}{b", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should still render readable text")
        
        # Unknown command
        surface = render_text("$\\unknowncommand{x}$", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        data = surface.get_data()
        has_content = any(data[i + 3] > 0 for i in range(0, len(data), 4))
        self.assertTrue(has_content, "Should still render readable text")

    def test_no_global_opacity(self):
        """Surface should have no global opacity (parent applies 0.5)."""
        surface = render_text("Test", font_size=32, max_width=800)
        data = surface.get_data()
        stride = surface.get_stride()
        width = surface.get_width()
        height = surface.get_height()
        
        # Find text pixels (non-transparent)
        max_alpha = 0
        for y in range(height):
            for x in range(width):
                idx = y * stride + x * 4
                alpha = data[idx + 3]
                max_alpha = max(max_alpha, alpha)
        
        # Text pixels should have full opacity (255), not pre-multiplied by 0.5
        self.assertEqual(max_alpha, 255, "Text should be fully opaque (parent applies 0.5)")

    def test_custom_font_size(self):
        """Custom font_size parameter should affect output size."""
        surface_small = render_text("Test", font_size=16, max_width=800)
        surface_large = render_text("Test", font_size=48, max_width=800)
        
        self.assertLess(surface_small.get_height(), surface_large.get_height())
        self.assertLess(surface_small.get_width(), surface_large.get_width())

    def test_max_width_wrapping(self):
        """Text should wrap at max_width."""
        long_text = "This is a very long line of text that should wrap at the specified maximum width because it exceeds the limit"
        surface_narrow = render_text(long_text, font_size=24, max_width=300)
        surface_wide = render_text(long_text, font_size=24, max_width=800)
        
        self.assertLessEqual(surface_narrow.get_width(), 300)
        self.assertLess(surface_narrow.get_width(), surface_wide.get_width())
        self.assertGreater(surface_narrow.get_height(), surface_wide.get_height())

    def test_caching_repeated_formulas(self):
        """Repeated formulas should be cached (same output, faster)."""
        # First render
        surface1 = render_text("$E=mc^2$", font_size=32, max_width=800)
        # Second render (should use cache)
        surface2 = render_text("$E=mc^2$", font_size=32, max_width=800)
        
        self.assertEqual(surface1.get_width(), surface2.get_width())
        self.assertEqual(surface1.get_height(), surface2.get_height())
        # Compare pixel data
        self.assertEqual(surface1.get_data()[:], surface2.get_data()[:])

    def test_empty_string(self):
        """Empty string should return minimal valid surface."""
        surface = render_text("", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        self.assertEqual(surface.get_format(), cairo.Format.ARGB32)

    def test_whitespace_only(self):
        """Whitespace-only string should return minimal valid surface."""
        surface = render_text("   \n\t  ", font_size=32, max_width=800)
        self.assertIsInstance(surface, cairo.ImageSurface)
        self.assertEqual(surface.get_format(), cairo.Format.ARGB32)


if __name__ == '__main__':
    unittest.main(verbosity=2)