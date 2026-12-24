import unittest

import numpy as np

from support_load import add_support_loads, interpolate_pose, observed_velocity, solve_load


def _static_pose():
    pose = [None] * 33
    pose[0] = [0, 1.4, 0]
    pose[11], pose[12] = [-.25, 1, 0], [.25, 1, 0]
    pose[13], pose[15] = [-.4, .7, 0], [-.4, 1, 0]
    pose[14], pose[16] = [.4, .7, 0], [.4, 1, 0]
    pose[23], pose[24] = [-.15, 0, 0], [.15, 0, 0]
    pose[25], pose[27] = [-.3, .3, 0], [-.4, 0, 0]
    pose[26], pose[28] = [.3, .3, 0], [.4, 0, 0]
    return pose


def _static_data(count, fps=15):
    walls = [[-.4, 1, 0], [.4, 1, 0], [-.4, 0, 0], [.4, 0, 0]]
    frames = [_static_pose() for _ in range(count)]
    contacts = [[{"video": [0, 0], "wall": list(w)} for w in walls] for _ in frames]
    return {"contacts": contacts, "frames": frames, "fps": fps,
            "hipDistanceM": [.5] * count}


class SupportLoadTests(unittest.TestCase):
    def test_eccentric_center_shifts_vertical_load(self):
        result = solve_load(np.array([[-1, 0, 0], [1, 0, 0]]), np.array([.5, 0, 0]), np.array([0, 1, 0]))
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.sum(), 1, delta=.03)
        self.assertGreater(result[1] - result[0], .45)

    def test_rejects_unbalanceable_moment(self):
        result = solve_load(np.array([[0, 0, 0], [0, 1, 0]]), np.array([2, 0, 0]), np.array([0, 1, 0]))
        self.assertIsNone(result)

    def test_interpolates_cardinal_short_gap_only(self):
        data = {"fps": 15, "frames": [[[0, 0, 2]], [None], [[.2, 0, 2]], [None]]}
        xyz = interpolate_pose(data, [.2] * 4)
        np.testing.assert_allclose(xyz[1, 0], [.1, 0, 2])
        self.assertTrue(np.isnan(xyz[-1]).all())

    def test_keeps_contact_but_reports_unknown_without_calibrated_pose(self):
        contact = {"video": [.2, .3], "wall": [0, 0, 2]}
        data = {"contacts": [[contact, None, None, None]], "frames": [[[0, 0, 2]] * 33], "fps": 15}
        add_support_loads(data)
        self.assertIsNone(contact["verticalLoadBodyWeight"])
        self.assertEqual(contact["wall"], [0, 0, 2])

    def test_missing_arm_static_four_contacts_marks_reference(self):
        frames = []
        for _ in range(5):
            pose = [None] * 33
            pose[0] = [0, 1.4, 0]
            pose[11], pose[12] = [-.25, 1, 0], [.25, 1, 0]
            pose[13], pose[15] = [-.4, .7, 0], [-.4, 1, 0]
            pose[14], pose[16] = [.4, .7, 0], [.4, 1, 0]
            pose[23], pose[24] = [-.15, 0, 0], [.15, 0, 0]
            pose[25], pose[27] = [-.3, .3, 0], [-.4, 0, 0]
            pose[26], pose[28] = [.3, .3, 0], [.4, 0, 0]
            frames.append(pose)
        frames[2][14] = None
        frames[2][16] = None
        walls = [[-.4, 1, 0], [.4, 1, 0], [-.4, 0, 0], [.4, 0, 0]]
        contacts = [[{"video": [0, 0], "wall": list(w)} for w in walls] for _ in frames]
        data = {"contacts": contacts, "frames": frames, "fps": 4,
                "hipDistanceM": [.5] * len(frames)}
        add_support_loads(data)
        for contact in contacts[2]:
            self.assertIsNotNone(contact["verticalLoadBodyWeight"])
            self.assertEqual(contact["verticalLoadQuality"], "reference")

    def test_neighbor_missing_joint_does_not_force_reference(self):
        data = _static_data(11)
        data["frames"][1][15] = None
        add_support_loads(data)
        contact = data["contacts"][5][0]
        self.assertIsNotNone(contact["verticalLoadBodyWeight"])
        self.assertNotIn("verticalLoadQuality", contact)

    def test_bilateral_regression_covers_missing_endpoint_centers(self):
        data = _static_data(11)
        for index in (0, 1, 9, 10):
            data["frames"][index][27] = None
        add_support_loads(data)
        contact = data["contacts"][5][0]
        self.assertIsNotNone(contact["verticalLoadBodyWeight"])
        self.assertNotIn("verticalLoadQuality", contact)

    def test_unverifiable_motion_falls_back_to_reference(self):
        data = _static_data(3, fps=4)
        data["frames"][0][14] = None
        data["frames"][2][14] = None
        add_support_loads(data)
        contact = data["contacts"][1][0]
        self.assertIsNotNone(contact["verticalLoadBodyWeight"])
        self.assertEqual(contact["verticalLoadQuality"], "reference")

    def test_observed_velocity_requires_bilateral_observed_samples(self):
        centers = [np.array([0., 0., 0.]), None, np.array([0., 1., 0.]),
                   None, np.array([0., 2., 0.])]
        raw = [True, False, True, False, True]
        self.assertAlmostEqual(observed_velocity(centers, raw, 2, 2, .1), 5.)
        self.assertIsNone(observed_velocity(centers, raw, 0, 2, .1))
        self.assertAlmostEqual(observed_velocity(centers, raw, 2, 2, 1.), .5)

    def test_fast_movement_rejects_load(self):
        data = _static_data(11)
        for i in range(len(data["frames"])):
            data["frames"][i] = [
                [value + .5 * i for value in point] if point is not None else None
                for point in _static_pose()
            ]
        add_support_loads(data)
        for frame in data["contacts"]:
            for contact in frame:
                self.assertIsNone(contact["verticalLoadBodyWeight"])

    def test_observed_center_with_missing_peripheral_frame_stays_primary(self):
        data = _static_data(11)
        data["frames"][1] = [None] * 33
        add_support_loads(data)
        contact = data["contacts"][5][0]
        self.assertIsNotNone(contact["verticalLoadBodyWeight"])
        self.assertNotIn("verticalLoadQuality", contact)


if __name__ == "__main__":
    unittest.main()
