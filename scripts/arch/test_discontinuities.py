import unittest

import pose


class DiscontinuityTests(unittest.TestCase):
    def test_removes_both_endpoints(self):
        distance = [0.5, 0.5, 0.75, 0.75, 0.75]
        frames = [[[0, 0, 1]] * 2 for _ in distance]
        pose.reject_discontinuities(distance, frames)
        self.assertEqual(distance, [0.5, None, None, 0.75, 0.75])
        self.assertEqual(frames[1], [None, None])
        self.assertEqual(frames[2], [None, None])
        self.assertEqual(frames[0], [[0, 0, 1]] * 2)

    def test_measured_before_mutation(self):
        distance = [0.1, 0.4, 0.7, 0.72]
        frames = [[[0, 0, 1]] for _ in distance]
        pose.reject_discontinuities(distance, frames)
        self.assertEqual(distance, [None, None, None, 0.72])

    def test_small_steps_and_none_kept(self):
        distance = [0.5, 0.6, None, 0.9, 0.7]
        frames = [[[0, 0, 1]] for _ in distance]
        pose.reject_discontinuities(distance, frames)
        self.assertEqual(distance, [0.5, 0.6, None, 0.9, 0.7])


if __name__ == "__main__":
    unittest.main()
