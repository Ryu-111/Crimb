import tempfile
import unittest
from pathlib import Path

import cv2 as c
import numpy as np

from wallmask import recover

H, W = 400, 600


def make(dirpath, seam_color=(200, 200, 200), depth_value=3.0):
    pano = np.zeros((H, W, 3), np.uint8)
    rng = np.random.default_rng(0)
    pano[:250] = rng.integers(60, 200, (250, W, 3))      # textured wall
    pano[250:290] = (150, 170, 190)                      # plain wall
    pano[290:300] = (0, 0, 255)                          # strongly colored strip above seam
    pano[300:] = seam_color                              # grey mat below seam y=300
    c.imwrite(str(Path(dirpath) / "pano.jpg"), pano, [c.IMWRITE_JPEG_QUALITY, 100])
    side = np.full((H, W), -1, np.int32)
    side[:250, 50:550] = 1
    depth = np.full((H, W), depth_value, np.float32)
    np.savez(Path(dirpath) / "depth.npz", depth=depth)
    return side, depth


class WallMaskTest(unittest.TestCase):
    def test_extends_to_seam_not_past(self):
        with tempfile.TemporaryDirectory() as d:
            side, depth = make(d)
            out = recover(d, side, depth)
            self.assertTrue((out[:298, 100:500] >= 0).all())  # 2px Canny uncertainty
            self.assertTrue((out[300:] < 0).all())
            self.assertTrue((out[:, :50] < 0).all() and (out[:, 550:] < 0).all())
            self.assertTrue((side[250:] < 0).all())  # input untouched

    def test_saturated_mat_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            side, depth = make(d, seam_color=(0, 200, 0))
            out = recover(d, side, depth)
            self.assertTrue((out[300:] < 0).all())

    def test_depth_discontinuity_no_change(self):
        with tempfile.TemporaryDirectory() as d:
            side, depth = make(d)
            depth[250:] = 8.0
            np.testing.assert_array_equal(recover(d, side, depth), side)

    def test_no_seam_no_change(self):
        with tempfile.TemporaryDirectory() as d:
            side, depth = make(d)
            c.imwrite(str(Path(d) / "pano.jpg"), np.full((H, W, 3), 128, np.uint8))
            np.testing.assert_array_equal(recover(d, side, depth), side)

    def test_missing_files_no_change(self):
        with tempfile.TemporaryDirectory() as d:
            side = np.full((H, W), -1, np.int32)
            np.testing.assert_array_equal(recover(d, side), side)


if __name__ == "__main__":
    unittest.main()
