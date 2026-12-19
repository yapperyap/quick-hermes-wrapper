import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from math_render import render_text

class AnswerPaletteTests(unittest.TestCase):
    def test_black_glyphs_use_thin_gray_outline(self):
        surface = render_text('Response', 24, 180, answer_style=True)
        data = bytes(surface.get_data())
        opaque = {int.from_bytes(data[i:i+4], sys.byteorder) & 0xffffff
                  for i in range(0, len(data), 4)
                  if int.from_bytes(data[i:i+4], sys.byteorder) >> 24 == 255}
        self.assertIn(0x000000, opaque)
        self.assertIn(0x9a9a9a, opaque)
        self.assertNotIn(0xffff00, opaque)

class RealMathRegression(unittest.TestCase):
 def test_fraction_is_typeset_taller_than_single_symbol(self):
  x=render_text('$x$',font_size=32)
  frac=render_text(r'$\frac{1}{2}$',font_size=32)
  self.assertGreater(frac.get_height(),x.get_height()*1.25,'A real stacked fraction, not a square placeholder, must be rendered')
 def test_formula_geometry_is_not_a_fixed_placeholder(self):
  a=render_text('$x$',font_size=32)
  b=render_text(r'$\frac{123456789}{987654321}$',font_size=32)
  self.assertGreater(b.get_width(),a.get_width()*2)

if __name__=='__main__':unittest.main()
