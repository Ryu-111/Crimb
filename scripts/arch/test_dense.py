import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2 as cv
import numpy as np

import pose


class DenseRegistrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wall = Path(self.tmp.name)
        self.rng = np.random.default_rng(7)
        self.fw, self.fh = pose.FRAME_W, pose.FRAME_H
        self.pw, self.ph = 900, 1600
        self.cx, self.cy = self.pw / 2, self.ph / 2
        self.zoom = 1.8

    def base_h(self):
        return np.array([[self.pw / self.fw, 0, 0],
                         [0, self.ph / self.fh, 0],
                         [0, 0, 1]], dtype=float)

    def zoom_h(self, pan):
        z = self.zoom
        s = np.array([[1 / z, 0, self.cx * (1 - 1 / z)],
                      [0, 1 / z, self.cy * (1 - 1 / z)],
                      [0, 0, 1]], dtype=float)
        t = np.array([[1, 0, pan[0]], [0, 1, pan[1]], [0, 0, 1]], dtype=float)
        return t @ s @ self.base_h()

    def make_pano(self):
        pano = np.full((self.ph, self.pw, 3), 128, dtype=np.uint8)
        x0, x1, y0, y1 = 330, 570, 640, 960
        h, w = y1 - y0, x1 - x0
        noise = self.rng.normal(0, 1, (h + 40, w + 40))
        tex = cv.GaussianBlur(noise, (0, 0), 2.0)[20:-20, 20:-20]
        tex = np.clip(tex / tex.std() * 55 + 128, 0, 255).astype(np.uint8)
        pano[y0:y1, x0:x1] = np.repeat(tex[:, :, None], 3, axis=2)
        cv.imwrite(str(self.wall / "pano.jpg"), pano,
                   [cv.IMWRITE_JPEG_QUALITY, 95])
        return pano

    def test_register_recovers_zoom_pan(self):
        pano = self.make_pano()
        pans = [(0, 0), (20, 26), (28, 36), (12, 16), (0, 0)]
        truths = [self.base_h() if k in (0, 4) else self.zoom_h(pans[k])
                  for k in range(5)]
        frames = [cv.warpPerspective(pano, np.linalg.inv(h),
                                     (self.fw, self.fh))
                  for h in truths]
        np.savez(self.wall / "transforms.npz",
                 ids=np.array([0, 4]),
                 hs=np.tile(np.eye(3), (2, 1, 1)),
                 origin=np.array([0.0, 0.0]))

        with mock.patch.object(pose, "_frames", new=lambda video: iter(frames)), \
             mock.patch.object(pose, "STRIDE", 1):
            H = pose.register("in-memory.mp4", np.zeros((5, 4), np.float32),
                              self.wall, log=lambda *_: None)

        self.assertEqual(H.shape, (5, 3, 3))
        xs = np.linspace(340, 560, 13)
        ys = np.linspace(650, 950, 13)
        grid = np.array([[x, y] for y in ys for x in xs], float)
        grid_h = np.column_stack([grid, np.ones(len(grid))])

        errors, per_frame = [], []
        for k, truth in enumerate(truths):
            frame_pts = (np.linalg.inv(truth) @ grid_h.T).T
            frame_pts = frame_pts[:, :2] / frame_pts[:, 2, None]
            visible = ((frame_pts[:, 0] > 10) & (frame_pts[:, 0] < self.fw - 10) &
                       (frame_pts[:, 1] > 10) & (frame_pts[:, 1] < self.fh - 10))
            fp = frame_pts[visible]
            q = grid[visible]
            est = (H[k] @ np.column_stack([fp, np.ones(len(fp))]).T).T
            est = est[:, :2] / est[:, 2, None]
            err = np.linalg.norm(est - q, axis=1)
            errors.extend(err.tolist())
            per_frame.append(float(np.median(err)))
            print(f"frame {k}: visible={len(q)} median_reproj_px={per_frame[-1]:.2f} "
                  f"max={err.max():.2f}")
        median = float(np.median(errors))
        print(f"overall median reprojection error: {median:.2f} px over {len(errors)} points")
        self.assertLess(median, 6.0)
        self.assertLess(max(per_frame), 6.0)


if __name__ == "__main__":
    unittest.main()
