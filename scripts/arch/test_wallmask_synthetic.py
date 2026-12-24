import tempfile
import unittest

from test_wallmask import make
from wallmask import recover


class SyntheticRegressionTest(unittest.TestCase):
    def test_colored_strip_not_mistaken_for_mat(self):
        with tempfile.TemporaryDirectory() as d:
            side, depth = make(d)
            out = recover(d, side, depth)
            self.assertTrue((out[:298, 100:500] >= 0).all())
            self.assertTrue((out[300:] < 0).all())

    def test_saturated_mat_never_included(self):
        for color in [(0, 200, 0), (200, 0, 0), (0, 0, 255)]:
            with self.subTest(color=color), tempfile.TemporaryDirectory() as d:
                side, depth = make(d, seam_color=color)
                self.assertTrue((recover(d, side, depth)[300:] < 0).all())


if __name__ == "__main__":
    unittest.main()
