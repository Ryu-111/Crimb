"""Synthetic integration test for pose.calibrate_wall_bones local correction.

Scene: a fronto-parallel wall plane at z = 3 m. The climber's hips are 0.25 m
in front of it, and all four limbs touch the wall in every frame (stable,
mocked contacts). Monocular depth drifts like a zoom: every observed frame is the
true body scaled about the camera by a slowly varying factor k_i (0.94..1.06,
median exactly 1). Some frames have no pose, and one has no hips.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import pose

F, CX, CY = 400.0, 120.0, 120.0
SIZE = 240
WALL_Z = 3.0
HIP_GAP = 0.25
T = 41
FPS = 15
NO_POSE = {8, 9, 10}
NO_HIPS = {25}
LIMBS = {19: (-0.5, 0.6), 20: (0.5, 0.6), 31: (-0.2, -0.6), 32: (0.2, -0.6)}


def project(point):
    x, y, z = point
    return np.array([x * F / z + CX, CY - y * F / z])


class CalibrateWallBonesLocalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wall = Path(tmp.name)
        (self.wall / "camera.json").write_text(json.dumps({"f": F, "cx": CX, "cy": CY}))
        np.savez(self.wall / "depth.npz", depth=np.full((SIZE, SIZE), WALL_Z))
        np.savez(self.wall / "facets.npz", side=np.zeros((SIZE, SIZE), int))

        self.k = np.linspace(.94, 1.06, T)
        self.truth, frames = [], []
        for i in range(T):
            hx = .02 * np.sin(i / 5)
            joints = {23: (hx - .15, 0., WALL_Z - HIP_GAP), 24: (hx + .15, 0., WALL_Z - HIP_GAP)}
            joints.update({j: (x, y, WALL_Z) for j, (x, y) in LIMBS.items()})
            self.truth.append(joints)
            frame = [None] * 33
            if i not in NO_POSE:
                for j, p in joints.items():
                    if i in NO_HIPS and j in (23, 24):
                        continue
                    frame[j] = (np.array(p) * self.k[i]).tolist()  # zoom drift
            frames.append(frame)
        self.data = {"fps": FPS, "frames": frames}
        self.flags = [i not in NO_POSE for i in range(T)]

        on = np.ones((T, 4), bool)
        points = np.zeros((T, 4, 2))
        for i in range(T):
            for n, j in enumerate((19, 20, 31, 32)):
                points[i, n] = project((*LIMBS[j], WALL_Z))
        self.contact_result = (on, None, points)

    def run_calibration(self):
        with mock.patch.object(pose, "contact", return_value=self.contact_result), \
                mock.patch.object(pose.c, "imread", return_value=np.zeros((4, 4, 3), np.uint8)):
            return pose.calibrate_wall_bones(self.data, self.wall, self.flags)

    def test_local_correction_recovers_physical_hip_distance_and_reprojection(self):
        self.assertTrue(self.run_calibration())
        distance = self.data["hipDistanceM"]
        frames = self.data["frames"]
        self.assertEqual(len(distance), T)

        for i in range(T):
            if i in NO_POSE or i in NO_HIPS:
                self.assertIsNone(distance[i], f"frame {i}")
                continue
            self.assertIsNotNone(distance[i], f"frame {i}")
            # Uncorrected drift would be off by 0.165 m or more.
            self.assertAlmostEqual(distance[i], HIP_GAP, delta=.03, msg=f"frame {i}")

            # Output is in physical (scale-1) metres, so hip depth is the true depth.
            hip = np.mean([frames[i][23], frames[i][24]], axis=0)
            self.assertAlmostEqual(hip[2], WALL_Z - HIP_GAP, delta=.03, msg=f"frame {i}")

            # Zoom scales about the camera, so pixels must be unchanged.
            for j, p in self.truth[i].items():
                self.assertIsNotNone(frames[i][j], f"frame {i} joint {j}")
                error = np.linalg.norm(project(frames[i][j]) - project(p))
                self.assertLess(error, .5, f"frame {i} joint {j}")

    def test_missing_pose_frames_are_blank_and_do_not_break_neighbours(self):
        self.run_calibration()
        for i in NO_POSE:
            self.assertTrue(all(p is None for p in self.data["frames"][i]))
        for i in (7, 11):
            self.assertAlmostEqual(self.data["hipDistanceM"][i], HIP_GAP, delta=.03)


if __name__ == "__main__":
    unittest.main()
