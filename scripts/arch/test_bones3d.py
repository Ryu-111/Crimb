import unittest

import numpy as np

import bones3d

F, CX, CY = 100., 100., 100.
H = W = 200
WALL_Z = 4.0


def wall():
    return np.full((H, W), WALL_Z), np.zeros((H, W), int)


def body(z=3.5, dx=0.):
    """A standing figure (y up) at depth z, about 1 unit tall."""
    p = np.full((33, 3), np.nan)
    pts = {11: (-.15, .4), 12: (.15, .4), 13: (-.25, .15), 14: (.25, .15), 15: (-.3, -.05), 16: (.3, -.05),
           19: (-.32, -.1), 20: (.32, -.1), 23: (-.1, 0), 24: (.1, 0), 25: (-.12, -.3), 26: (.12, -.3),
           27: (-.12, -.6), 28: (.12, -.6), 31: (-.12, -.65), 32: (.12, -.65)}
    for j, (x, y) in pts.items():
        p[j] = (x + dx, y, z)
    return [[q.tolist() if np.isfinite(q).all() else None for q in p]]


def run(frames, contacts=None):
    depth, facets = wall()
    return bones3d.refine(frames, contacts or [[None] * 4 for _ in frames], depth, facets, F, CX, CY)[0]


class RefineTest(unittest.TestCase):
    def test_no_joint_behind_the_wall_and_projection_kept(self):
        frames = body(z=4.6) * 6
        out = run(frames)
        for frame in out:
            for p in frame:
                if p is not None:
                    self.assertLessEqual(p[2], WALL_Z * bones3d.FRONT + 1e-6)
        # scaling along the rays keeps the image position
        a, b = np.array(frames[0][11]), np.array(out[0][11])
        self.assertAlmostEqual(a[0] / a[2], b[0] / b[2], places=4)

    def test_single_frame_jump_is_removed(self):
        frames = body() * 5 + body(dx=1.5) + body() * 5
        out = run(frames)
        hips = [np.mean([f[23][0], f[24][0]]) for f in out if f[23] is not None]
        self.assertLess(max(abs(h) for h in hips), .05)

    def test_tip_on_contact_and_wrist_within_reach(self):
        frames = body(z=3.0) * 7
        contact = {"video": [0, 0], "wall": [-.3 * WALL_Z / 3.0, -.05 * WALL_Z / 3.0 + .05, WALL_Z]}
        out = run(frames, [[contact, None, None, None] for _ in frames])
        for frame in out:
            self.assertEqual(frame[19], [round(v, 4) for v in contact["wall"]])
            torso = np.linalg.norm(np.mean([frame[11], frame[12]], 0) - np.mean([frame[23], frame[24]], 0))
            self.assertLessEqual(np.linalg.norm(np.array(frame[15]) - contact["wall"]), .2 * torso + 1e-3)

    def test_bone_lengths_fixed_and_elbow_not_folded_flat(self):
        rng = np.random.default_rng(0)
        frames = []
        for t in range(12):
            fr = body(z=3.5)[0]
            fr[13] = (np.array(fr[13]) * (1 + rng.normal(0, .08))).tolist()   # noisy elbow depth
            frames.append(fr)
        out = run(frames)
        upper = [np.linalg.norm(np.array(f[11]) - f[13]) for f in out]
        fore = [np.linalg.norm(np.array(f[13]) - f[15]) for f in out]
        self.assertLess(np.std(upper) / np.mean(upper), .01)
        self.assertLess(np.std(fore) / np.mean(fore), .01)
        for fr in out:
            u, v = np.array(fr[11]) - fr[13], np.array(fr[15]) - fr[13]
            self.assertGreaterEqual(np.degrees(np.arccos(u @ v / np.linalg.norm(u) / np.linalg.norm(v))), 24.9)

    def test_unreachable_hold_is_detached_and_two_peel_the_frame(self):
        frames = body(z=3.0) * 7
        far = {"video": [0, 0], "wall": [-3.0, 2.0, WALL_Z]}     # metres away from the left shoulder
        near = {"video": [0, 0], "wall": [.13, -.85, WALL_Z]}
        depth, facets = wall()
        out, contacts = bones3d.refine(frames, [[far, None, None, near] for _ in frames], depth, facets, F, CX, CY)
        self.assertTrue(all(row[0] is None and row[3] is not None for row in contacts))
        self.assertTrue(all(fr[23] is not None for fr in out))
        both = [[far, dict(far, wall=[3.0, 2.0, WALL_Z]), None, None] for _ in frames]
        out, _ = bones3d.refine(frames, both, depth, facets, F, CX, CY)
        self.assertTrue(all(fr[23] is None for fr in out))

    def test_dropped_frames_and_joints_are_filled(self):
        frames = body() * 12
        frames[4] = [None] * 33                              # whole body missing
        for t in (7, 8, 9):
            frames[t] = list(frames[t]); frames[t][13] = frames[t][15] = None   # left arm missing
        out = run(frames)
        self.assertTrue(all(fr[23] is not None and fr[13] is not None and fr[15] is not None for fr in out))
        self.assertAlmostEqual(out[8][15][0], out[0][15][0], places=2)

    def test_long_gap_is_left_empty(self):
        frames = body() * 6 + [[None] * 33] * 20 + body() * 6
        out = run(frames)
        self.assertTrue(all(fr[23] is None for fr in out[8:24]))

    def test_range_of_motion(self):
        axes = (np.array([1., 0, 0]), np.array([0, 1., 0]), np.array([0, 0, 1.]))   # facing the wall
        self.assertTrue(bones3d.in_range(axes, 0, np.array([-.3, .9, .3])))          # left arm up
        self.assertFalse(bones3d.in_range(axes, 0, np.array([0, 0, -1.])))           # straight backwards
        self.assertFalse(bones3d.in_range(axes, 0, np.array([.8, 0, -.6])))          # behind and across
        self.assertTrue(bones3d.in_range(axes, 2, np.array([0, -1., 0])))            # thigh hanging
        self.assertTrue(bones3d.in_range(axes, 2, np.array([-.3, .3, .9])))          # high step
        self.assertFalse(bones3d.in_range(axes, 2, np.array([0, -.5, -.87])))        # leg 60 deg behind
        self.assertFalse(bones3d.in_range(axes, 2, np.array([.7, -.7, 0])))          # left leg 45 deg across

    def test_elbow_chooses_a_position_inside_the_shoulder_range(self):
        fr = body(z=3.0)[0]
        fr[13], fr[15] = [-.18, .36, 2.75], [-.22, .3, 2.5]   # arm reaching straight back towards the camera
        out = run([fr] * 7)
        for f in out:
            axes = bones3d._torso_axes(np.array([p if p else [np.nan] * 3 for p in f], float))
            self.assertTrue(bones3d.in_range(axes, 0, np.array(f[13]) - f[11]))

    def test_drop_is_not_bridged(self):
        frames = body() * 6 + [[None] * 33] * 4 + body(dx=3.0) * 6    # 3 units in 5 frames
        out = run(frames)
        self.assertTrue(all(fr[23] is None for fr in out[6:10]))

    def test_foot_hold_needing_an_impossible_hip_is_dropped(self):
        frames = body(z=3.0) * 7
        across = {"video": [0, 0], "wall": [.75, -.5, 3.4]}            # left foot far across the right side
        depth, facets = wall()
        _, contacts = bones3d.refine(frames, [[None, None, across, None] for _ in frames], depth, facets, F, CX, CY)
        self.assertTrue(all(row[2] is None for row in contacts))

    def test_hand_missing_for_long_but_on_a_hold_is_placed_there(self):
        frames = []
        for t in range(30):
            fr = list(body(z=3.0)[0]); fr[13] = fr[15] = fr[19] = None
            frames.append(fr)
        hold = {"video": [0, 0], "wall": [-.45, .1, 3.3]}
        out = run(frames, [[hold, None, None, None] for _ in frames])
        for fr in out:
            self.assertIsNotNone(fr[15]); self.assertIsNotNone(fr[13])
            self.assertEqual(fr[19], hold["wall"])

    def test_balance_picks_a_depth_the_holds_can_carry(self):
        # Still on two footholds on a volume in front of the body: among the depths that
        # reach them, balance prefers the one closer to standing above them.
        P0 = np.array([[p if p else [np.nan] * 3 for p in body(z=3.0)[0]]] * 9, float)
        feet = [{"wall": [-.13, -.35, 3.6]}, {"wall": [.13, -.35, 3.6]}]
        contacts = [[None, None, *feet] for _ in range(9)]
        depth, facets = wall()
        lengths = bones3d._lengths(P0, np.ones(9, bool), .4)

        def unbalance(weight):
            old, bones3d.BALANCE_W = bones3d.BALANCE_W, weight
            P = P0.copy()
            try:
                bones3d._reach(P, np.ones(9, bool), contacts, lengths, depth, facets, F, CX, CY, .4, np.array([0, 1., 0]))
            finally:
                bones3d.BALANCE_W = old
            return bones3d._unbalance(P, 4, 1., contacts, depth, F, CX, CY, np.array([0, 1., 0]), .4)

        self.assertLess(unbalance(.5), unbalance(0.) * .8)

if __name__ == "__main__":
    unittest.main()
