#!/usr/bin/env python3
"""Tests for the tile-origin densification used by adaptive_relief_maps."""
import unittest

from wallrun import _dense_origins


class DenseOriginsTests(unittest.TestCase):
    def assert_dense(self, origins, stride):
        dense = _dense_origins(origins, stride)

        self.assertEqual(dense, sorted(set(dense)))
        self.assertEqual(dense[0], min(origins))
        self.assertEqual(dense[-1], max(origins))
        self.assertTrue(set(origins).issubset(set(dense)))

        for start, end in zip(dense, dense[1:]):
            self.assertGreater(end, start)
            self.assertLessEqual(end - start, stride)

        return dense

    def test_large_width(self):
        w = 20000
        self.assert_dense({0, max(0, (w - 900) // 2), w - 900}, 780)

    def test_large_height(self):
        h = 12000
        self.assert_dense({0, max(0, (h - 506) // 2), h - 506}, 430)

    def test_large_many_origins(self):
        origins = set(range(0, 100000, 7777)) | {99999}
        self.assert_dense(origins, 780)


if __name__ == "__main__":
    unittest.main()
