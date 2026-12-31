import math
import unittest

from preview import frame_rate


class FrameRateTests(unittest.TestCase):
    def test_positive_finite_ratio_priority_ntsc(self):
        stream = {"avg_frame_rate": "30000/1001", "r_frame_rate": "60/1"}
        self.assertAlmostEqual(frame_rate(stream), 30000 / 1001)

    def test_avg_ratio_priority_with_integer_ratio(self):
        stream = {"avg_frame_rate": "25/1", "r_frame_rate": "50/1"}
        self.assertEqual(frame_rate(stream), 25.0)

    def test_falls_back_from_non_finite_average(self):
        for avg in ("inf/1", "1/0", "nan/1"):
            with self.subTest(avg=avg):
                stream = {"avg_frame_rate": avg, "r_frame_rate": "24000/1001"}
                self.assertAlmostEqual(frame_rate(stream), 24000 / 1001)

    def test_falls_back_from_malformed_average(self):
        for avg in ("abc/def", "30000", "", "30000/"):
            with self.subTest(avg=avg):
                stream = {"avg_frame_rate": avg, "r_frame_rate": "24/1"}
                self.assertEqual(frame_rate(stream), 24.0)

    def test_falls_back_from_non_string_average(self):
        for avg in (30000, 29.97, ["24/1"], {"rate": "24/1"}):
            with self.subTest(avg=avg):
                stream = {"avg_frame_rate": avg, "r_frame_rate": "25/1"}
                self.assertEqual(frame_rate(stream), 25.0)

    def test_non_finite_nominal_falls_back_to_default(self):
        stream = {"avg_frame_rate": "inf/1", "r_frame_rate": "nan/1"}
        self.assertEqual(frame_rate(stream), 30.0)

    def test_default_when_both_missing_or_unusable(self):
        cases = (
            {},
            {"avg_frame_rate": "", "r_frame_rate": ""},
            {"avg_frame_rate": "0/1", "r_frame_rate": "abc/1"},
            {"avg_frame_rate": "nan/0", "r_frame_rate": None},
            {"avg_frame_rate": 25, "r_frame_rate": "inf/1"},
        )
        for stream in cases:
            with self.subTest(stream=stream):
                result = frame_rate(stream)
                self.assertTrue(math.isfinite(result))
                self.assertEqual(result, 30.0)


if __name__ == "__main__":
    unittest.main()
