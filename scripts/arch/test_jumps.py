import unittest
from pose import reject_jumps

class TestRejectJumps(unittest.TestCase):
    def test_reject_jumps(self):
        distance = [0.3, 0.31, 0.85, 0.32, None, 1.5]
        frames = [[1] for _ in distance]
        reject_jumps(distance, frames)
        self.assertEqual(distance, [0.3, 0.31, None, 0.32, None, None])
        self.assertEqual(frames[2], [None])
        self.assertEqual(frames[5], [None])

