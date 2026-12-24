import json
import tempfile
import unittest
from pathlib import Path

import cv2 as c
import numpy as np

import wallmesh

H, W = 120, 160


def make_wall(d):
    d = Path(d)
    pano = np.full((H, W, 3), (150, 180, 200), np.uint8)   # plywood
    pano[50:62, 70:82] = (255, 0, 0)                       # saturated hold
    c.imwrite(str(d / "pano.jpg"), pano, [c.IMWRITE_JPEG_QUALITY, 100])
    side = np.full((H, W), -1, np.int32)
    side[20:100, 30:130] = 0
    np.savez(d / "facets.npz", side=side)
    np.savez(d / "depth.npz", depth=np.full((H, W), 3.0, np.float32))
    (d / "camera.json").write_text(json.dumps({"f": 100, "cx": W / 2, "cy": H / 2}))


class WallMeshTextureTest(unittest.TestCase):
    def test_uv_spans_the_texture_crop(self):
        with tempfile.TemporaryDirectory() as d:
            make_wall(d)
            wall = wallmesh.build(d)
            uv = np.array(wall["uv"])
            self.assertEqual(len(uv), len(wall["vertices"]))
            self.assertAlmostEqual(uv.min(), 0)
            self.assertLessEqual(uv.max(), 1)
            self.assertGreater(uv.max(), .9)

    def test_hold_keeps_colour_and_wall_is_grey(self):
        with tempfile.TemporaryDirectory() as d:
            make_wall(d)
            wall = wallmesh.build(d)
            out = Path(d) / "texture.jpg"
            self.assertTrue(wallmesh.texture(d, wall["box"], out))
            img = c.imread(str(out))
            x0, y0 = wall["box"][:2]
            hold = img[56 - y0, 76 - x0].astype(int)
            plywood = img[30 - y0, 40 - x0].astype(int)
            self.assertGreater(hold[0] - hold[2], 150)                 # still blue
            self.assertLess(plywood.max() - plywood.min(), 25)         # desaturated


if __name__ == "__main__":
    unittest.main()
