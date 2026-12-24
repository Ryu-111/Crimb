import unittest

import numpy as np

from planar import planar_depth

H, W, F = 240, 320, 300.
CX, CY = W / 2, H / 2
yy, xx = np.mgrid[0:H, 0:W]
RAY = np.stack([(xx - CX) / F, (yy - CY) / F, np.ones((H, W))], -1)


def plane_depth(n, d):
    n = np.asarray(n, float) / np.linalg.norm(n)
    return d / (RAY @ n), n


class PlanarTest(unittest.TestCase):
    def test_noisy_tilted_plane_is_flattened(self):
        true, _ = plane_depth([0, np.sin(np.radians(15)), np.cos(np.radians(15))], 4.)
        noisy = true * (1 + np.random.default_rng(0).normal(0, .01, true.shape))
        out, labels, planes = planar_depth(noisy.astype(np.float32), np.zeros((H, W), int), F, CX, CY)
        self.assertEqual(len(planes), 1)
        err = np.abs(out - true) / true
        self.assertLess(np.median(err), .003)
        self.assertLess(np.median(err) * 3, np.median(np.abs(noisy - true) / true))

    def test_volume_faces_are_separate_planes(self):
        wall, _ = plane_depth([0, 0, 1], 4.)
        depth = wall.copy()
        # a frustum 0.4 m out from the wall: flat top plus four sloped faces
        X = RAY * depth[..., None]
        u, v = np.abs(X[..., 0]), np.abs(X[..., 1])
        top = np.maximum(u, v) < .3
        slope = (np.maximum(u, v) >= .3) & (np.maximum(u, v) < .7)
        out_by = np.where(top, .4, np.where(slope, .4 * (.7 - np.maximum(u, v)) / .4, 0))
        # depth of a surface z = 4 - out_by along the ray (z is the depth)
        depth = (4 - out_by).astype(np.float32)
        out, labels, planes = planar_depth(depth, np.zeros((H, W), int), F, CX, CY, tol=.01, min_frac=.005)
        self.assertGreaterEqual(len(planes), 5)
        assigned = labels >= 0
        self.assertGreater(assigned.mean(), .8)
        self.assertLess(np.median(np.abs(out - depth)[assigned] / depth[assigned]), .01)

    def test_holds_keep_their_depth(self):
        wall, _ = plane_depth([0, 0, 1], 4.)
        bump = .05 * np.exp(-((xx - 160) ** 2 + (yy - 120) ** 2) / (2 * 6 ** 2))
        depth = (wall - bump).astype(np.float32)
        out, labels, _ = planar_depth(depth, np.zeros((H, W), int), F, CX, CY, tol=.005)
        self.assertEqual(labels[120, 160], -1)
        self.assertLess(abs(out[120, 160] / depth[120, 160] - 1), .005)   # shape kept
        self.assertAlmostEqual(out[20, 20], 4., places=3)

    def test_facets_do_not_mix(self):
        a, _ = plane_depth([0, 0, 1], 4.)
        b, _ = plane_depth([.3, 0, 1], 4.)
        facets = (xx >= W // 2).astype(int)
        depth = np.where(facets == 0, a, b).astype(np.float32)
        out, labels, planes = planar_depth(depth, facets, F, CX, CY)
        self.assertEqual(len(planes), 2)
        self.assertEqual(len(set(labels[facets == 0])), 1)
        self.assertNotEqual(labels[5, 5], labels[5, W - 5])

    def test_unknown_and_non_wall_pass_through(self):
        depth = np.full((H, W), 4., np.float32)
        depth[:10] = np.nan
        facets = np.zeros((H, W), int)
        facets[:, :20] = -1
        depth[50, 5] = 7.
        out, labels, _ = planar_depth(depth, facets, F, CX, CY)
        self.assertTrue(np.isnan(out[:10]).all())
        self.assertEqual(out[50, 5], 7.)
        self.assertEqual(labels[50, 5], -1)

    def test_hold_follows_the_plane_correction_without_a_step(self):
        wall, _ = plane_depth([0, 0, 1], 4.)
        noise = 1 + .02 * np.sin(xx / 7.)                     # bumpy plane
        bump = .3 * np.exp(-((xx - 160) ** 2 + (yy - 120) ** 2) / (2 * 15 ** 2))
        depth = ((wall - bump) * noise).astype(np.float32)
        out, labels, _ = planar_depth(depth, np.zeros((H, W), int), F, CX, CY, tol=.03)
        row = out[120, 100:220]
        self.assertLess(np.max(np.abs(np.diff(row))), .05)     # no step at the bump edge
        self.assertLess(out[120, 160], 3.9)                    # bump still sticks out


if __name__ == "__main__":
    unittest.main()
