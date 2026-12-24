import tempfile
import unittest
from pathlib import Path

import numpy as np

from pose import contact


class ContactTest(unittest.TestCase):
    def test_recovers_colored_holds_with_missing_relief_or_facet(self):
        pano = np.full((100, 180, 3), 150, dtype=np.uint8)
        side = np.full(pano.shape[:2], -1, dtype=np.int8)
        side[:, 75:120] = 0
        relief = np.zeros(pano.shape[:2], dtype=np.float32)
        for x in (30, 95, 155):
            pano[45:56, x - 5:x + 6] = [0, 210, 240]
        relief[45:56, 25:36] = .025
        uv = np.zeros((20, 33, 2))
        lm = np.zeros((20, 33, 3))
        for x, anchor, tip in [(30, 15, 19), (95, 16, 20), (155, 27, 31)]:
            uv[:, [anchor, tip]] = [x, 50]
            lm[:, [anchor, tip], 2] = 1
        with tempfile.TemporaryDirectory() as directory:
            wall = Path(directory)
            (wall / "wide").mkdir()
            np.save(wall / "wide/DA3METRIC-LARGE.npy", relief)
            np.savez(wall / "facets.npz", side=side)
            on, _, _ = contact(pano, uv, lm, wall)
        self.assertTrue(on[3:-3, :2].all())
        self.assertFalse(on[:, 2:].any())

    def test_stationary_tip_needs_a_candidate_on_the_wall(self):
        pano = np.zeros((80, 140, 3), dtype=np.uint8)
        pano[:, :, 0] = 255
        side = np.full(pano.shape[:2], -1, dtype=np.int8)
        side[:, 80:] = 0
        uv = np.zeros((20, 33, 2))
        uv[:, [15, 19]] = [20, 40]
        uv[:, [16, 20]] = [100, 40]
        lm = np.zeros((20, 33, 3))
        lm[:, [15, 16, 19, 20], 2] = 1
        with tempfile.TemporaryDirectory() as directory:
            np.savez(Path(directory) / "facets.npz", side=side)
            on, _, _ = contact(pano, uv, lm, directory)
        self.assertFalse(on[:, 0].any())
        self.assertTrue(on[3:-3, 1].all())

    def test_low_anchor_confidence_does_not_count(self):
        pano = np.zeros((80, 140, 3), dtype=np.uint8)
        pano[:, :, 0] = 255
        side = np.full(pano.shape[:2], -1, dtype=np.int8)
        side[:, 80:] = 0
        uv = np.zeros((20, 33, 2))
        uv[:, [16, 20]] = [100, 40]
        lm = np.zeros((20, 33, 3))
        lm[:, 20, 2] = 1  # tip visible, anchor (16) not
        with tempfile.TemporaryDirectory() as directory:
            np.savez(Path(directory) / "facets.npz", side=side)
            on, _, _ = contact(pano, uv, lm, directory)
        self.assertFalse(on[:, 1].any())
