import tempfile
import unittest

import numpy as np

import pose


def make_pano(chip=False):
    pano = np.zeros((200, 300, 3), np.uint8)
    pano[:] = (150, 180, 200)  # plywood: not a colour candidate
    pano[90:110, 90:110] = (255, 0, 0)    # hold A
    pano[90:110, 130:150] = (255, 0, 0)   # hold B
    if chip:
        pano[118:122, 84:88] = (255, 0, 0)  # small fragment C below A
    return pano


def run(tip_xy, low_conf=(), chip=False):
    T = len(tip_xy)
    uv = np.repeat(np.asarray(tip_xy, float)[:, None, :], 33, axis=1)
    lm = np.ones((T, 33, 3), np.float32)
    for index in low_conf:
        lm[:, index, 2] = .4
    with tempfile.TemporaryDirectory() as wall_dir:
        return pose.contact(make_pano(chip), uv, lm, wall_dir)


class ContactRetentionTest(unittest.TestCase):
    def test_true_anchor_kept(self):
        on, _, pos = run([(100, 100)] * 20)
        self.assertTrue(on[5:15, 0].all())

    def test_drift_between_holds_not_fused_into_one(self):
        # Tip slowly slides from hold A to hold B; frames must not all be
        # credited to a single hold.
        on, _, pos = run([(100 + 2 * t, 100) for t in range(21)])
        self.assertTrue(on[:, 0].any())
        for t in np.flatnonzero(on[:, 0]):
            if 100 + 2 * t < 120:
                self.assertLessEqual(pos[t, 0, 0], 110)
            else:
                self.assertGreaterEqual(pos[t, 0, 0], 130)

    def test_adjacent_holds_get_distinct_ids(self):
        # Holds A and B are 40px apart (< 52) but are separate components.
        on, ids, _ = run([(100, 100)] * 15 + [(140, 100)] * 15)
        first, second = ids[on[:, 0]][:, 0][:1], ids[on[:, 0]][:, 0][-1:]
        self.assertTrue(first[0] > 0 and second[0] > 0)
        self.assertNotEqual(first[0], second[0])

    def test_poor_tip_or_anchor_confidence_not_contact(self):
        self.assertFalse(run([(100, 100)] * 20, low_conf=[19])[0][:, 0].any())
        self.assertFalse(run([(100, 100)] * 20, low_conf=[15])[0][:, 0].any())

    def test_brief_nearest_fragment_flicker_does_not_split_hold(self):
        # A still foot near hold A; for 3 frames the nearest candidate is C.
        tip = [(100, 113)] * 12 + [(93, 117)] * 3 + [(100, 113)] * 12
        on, ids, _ = run(tip, chip=True)
        self.assertTrue(on[4:23, 0].all())
        self.assertEqual(len(set(ids[4:23, 0])), 1)


class ReplacementTest(unittest.TestCase):
    def diagnose(self, gap_tip):
        T = 40
        uv = np.zeros((T, 33, 2))
        uv[:, [23, 24]] = (0, 100)               # torso length 100 px
        uv[:, 31] = (50, 200)
        uv[10:17, 31] = gap_tip
        lm = np.ones((T, 33, 3))
        on = np.zeros((T, 4), bool)
        on[:10, 2] = on[17:, 2] = True
        ids = np.where(on, 1, 0).astype(np.int32)
        return pose.diagnose(uv, lm, on, ids, 15)["feet"]["replacements"]

    def test_foot_that_never_left_is_not_a_replacement(self):
        self.assertEqual(self.diagnose((52, 203)), 0)

    def test_lifted_and_returned_foot_is_a_replacement(self):
        self.assertEqual(self.diagnose((50, 140)), 1)


if __name__ == "__main__":
    unittest.main()
