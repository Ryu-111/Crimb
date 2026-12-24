import unittest

import numpy as np

import selfcal

W, H = 900, 1600


def rot(yaw, pitch):
    a, b = np.radians(yaw), np.radians(pitch)
    Ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    return Ry @ Rx


def K(f):
    return np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1.]])


class SelfCalTest(unittest.TestCase):
    def test_recovers_reference_focal_and_per_frame_zoom(self):
        rng = np.random.default_rng(0)
        f_ref = 2000.
        zooms = rng.uniform(.6, 1.8, 30)
        Gs = []
        for z in zooms:
            R = rot(rng.uniform(-15, 15), rng.uniform(-20, 20))
            G = K(f_ref) @ R @ np.linalg.inv(K(f_ref * z))
            Gs.append(G * (1 + rng.normal(0, 1e-3, (3, 3))))
        f, fs, info = selfcal.calibrate(Gs, (W, H), 1250.)
        self.assertLess(abs(f / f_ref - 1), .05, info)
        self.assertLess(np.median(np.abs(np.array(fs) / (f_ref * zooms) - 1)), .05)

    def test_no_rotation_falls_back(self):
        Gs = [K(1500.) @ np.linalg.inv(K(1500. * z)) for z in np.linspace(.8, 1.5, 10)]   # zoom only
        f, fs, info = selfcal.calibrate(Gs, (W, H), 1250.)
        self.assertEqual(f, 1250.)
        self.assertIsNone(fs)


if __name__ == "__main__":
    unittest.main()
