"""Tests for camera.register using synthetic textured plane frames."""
import unittest

import cv2
import numpy as np

from camera import register

WIDTH, HEIGHT = 480, 360
CENTER = np.array([(WIDTH - 1) / 2.0, (HEIGHT - 1) / 2.0])


def _texture(seed, extra_width=0):
    rng = np.random.default_rng(seed)
    w = WIDTH + extra_width
    coarse = rng.integers(0, 256, (max(1, HEIGHT // 15), max(1, w // 15), 3), dtype=np.uint8)
    tex = cv2.resize(coarse, (w, HEIGHT), interpolation=cv2.INTER_NEAREST)
    fine = rng.integers(0, 256, (HEIGHT, w, 3), dtype=np.uint8)
    tex = cv2.addWeighted(tex, 0.7, fine, 0.3, 0)
    for _ in range(max(6, w // 50)):
        x = int(rng.integers(10, w - 10))
        y = int(rng.integers(10, HEIGHT - 10))
        r = int(rng.integers(6, 20))
        color = tuple(int(v) for v in rng.integers(0, 256, 3))
        cv2.circle(tex, (x, y), r, color, -1, cv2.LINE_AA)
    return tex


def _zoom(scale):
    s = float(scale)
    return np.array([[s, 0, CENTER[0] * (1 - s)],
                     [0, s, CENTER[1] * (1 - s)],
                     [0, 0, 1]], dtype=np.float64)


def _perspective_pan(tx, ty):
    return np.array([[1.0, 0.0, float(tx)],
                     [0.0, 1.0, float(ty)],
                     [2.5e-4, -1.5e-4, 1.0]], dtype=np.float64)


def _apply(matrix, points):
    m = np.asarray(matrix, dtype=np.float64)
    hom = np.concatenate([points, np.ones((len(points), 1))], axis=1) @ m.T
    return hom[:, :2] / hom[:, 2:3]


def _grid(step=40, margin=50):
    xs = np.arange(margin, WIDTH - margin, step)
    ys = np.arange(margin, HEIGHT - margin, step)
    return np.array(np.meshgrid(xs, ys)).reshape(2, -1).T.astype(np.float64)


class TestCameraRegister(unittest.TestCase):
    def _masks(self, count):
        return [np.zeros((HEIGHT, WIDTH), np.uint8) for _ in range(count)]

    def _check(self, frames, truth, label):
        frames = [self.ref] + list(frames)
        truth = [np.eye(3, dtype=np.float64)] + list(truth)
        result = register(frames, self._masks(len(frames)), 0)
        print(f"\n[{label}] frames={len(frames)} returned={None if result is None else len(result)}")
        self.assertIsNotNone(result, f"{label}: register returned None")
        self.assertEqual(len(result), len(frames), f"{label}: wrong result length")
        pts = _grid()
        for i, (matrix, expected_map) in enumerate(zip(result, truth)):
            self.assertIsNotNone(matrix, f"{label}: frame {i} returned None")
            matrix = np.asarray(matrix, dtype=np.float64)
            self.assertEqual(matrix.shape, (3, 3), f"{label}: frame {i} bad shape")
            want = _apply(expected_map, pts)
            got = _apply(matrix, pts)
            errors = np.linalg.norm(got - want, axis=1)
            median = float(np.median(errors))
            p90 = float(np.percentile(errors, 90))
            print(f"[{label}] frame {i}: median={median:.3f}px p90={p90:.3f}px max={errors.max():.3f}px")
            self.assertLess(median, 4.0,
                            f"{label}: frame {i} median reprojection {median:.2f}px >= 4px")

    def test_zoom_up_to_2(self):
        self.ref = _texture(11)
        frames, truth = [], []
        for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
            forward = _zoom(scale)
            frames.append(cv2.warpPerspective(self.ref, forward, (WIDTH, HEIGHT)))
            truth.append(np.linalg.inv(forward))
        self._check(frames, truth, "zoom")

    def test_perspective_pan(self):
        self.ref = _texture(22)
        frames, truth = [], []
        for tx, ty in ((80, 40), (-90, 60), (120, -70), (60, 90)):
            forward = _perspective_pan(tx, ty)
            frames.append(cv2.warpPerspective(self.ref, forward, (WIDTH, HEIGHT)))
            truth.append(np.linalg.inv(forward))
        self._check(frames, truth, "perspective_pan")

    def test_chained_sequence(self):
        step = 170
        count = 3
        world = _texture(33, extra_width=step * count)
        self.ref = world[:, :WIDTH].copy()
        frames, truth = [], []
        for k in range(1, count + 1):
            frames.append(world[:, k * step:k * step + WIDTH].copy())
            truth.append(np.array([[1.0, 0.0, k * step],
                                   [0.0, 1.0, 0.0],
                                   [0.0, 0.0, 1.0]], dtype=np.float64))
        print(f"\n[chained] final offset={count * step}px width={WIDTH}px (no direct overlap)")
        self._check(frames, truth, "chained")

    def test_blank_rejection(self):
        self.ref = _texture(44)
        good = _texture(45)
        blank_black = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
        blank_white = np.full((HEIGHT, WIDTH, 3), 255, np.uint8)
        frames = [good, blank_black, blank_white]
        result = register(frames, self._masks(len(frames)), 0)
        print(f"\n[blank] returned={None if result is None else len(result)}")
        self.assertIsNotNone(result, "blank: register returned None")
        self.assertEqual(len(result), len(frames), "blank: wrong result length")
        self.assertIsNotNone(result[0], "blank: textured frame was rejected")
        self.assertIsNone(result[1], "blank: black frame was not rejected")
        self.assertIsNone(result[2], "blank: white frame was not rejected")


if __name__ == "__main__":
    unittest.main()
