import unittest

import numpy as np

import balance

UP = np.array([0, 1., 0])
OUT = np.array([0, 0, -1.])      # wall at larger z, normal towards the camera


class BalanceTest(unittest.TestCase):
    def test_standing_on_two_footholds_under_the_com_is_balanced(self):
        feet = [[-.15, -1, 3], [.15, -1, 3]]
        r = balance.residual(feet, [OUT, OUT], [True, True], np.array([0, 0, 3.0]), UP, 1.)   # COM right above
        self.assertLess(r, .02)

    def test_feet_only_far_from_the_wall_cannot_hold(self):
        # COM 0.8 away from the wall above two footholds: it tips backwards
        feet = [[-.15, -1, 3], [.15, -1, 3]]
        r = balance.residual(feet, [OUT, OUT], [True, True], np.array([0, 0, 2.2]), UP, 1.)
        self.assertGreater(r, .2)

    def test_a_hand_above_makes_the_same_pose_hold(self):
        pts = [[-.15, -1, 3], [.15, -1, 3], [0, .8, 3]]
        r = balance.residual(pts, [OUT] * 3, [True, True, False], np.array([0, 0, 2.6]), UP, 1.)
        self.assertLess(r, .05)

    def test_hanging_from_one_hand_is_balanced_but_not_from_one_foot_on_a_roof(self):
        roof = np.array([0, -1., 0])  # surface facing down
        self.assertLess(balance.residual([[0, 1, 3]], [roof], [False], np.array([0, 0, 3.]), UP, 1.), .02)
        self.assertGreater(balance.residual([[0, 1, 3]], [roof], [True], np.array([0, 0, 3.]), UP, 1.), .5)

    def test_wall_normal_of_a_flat_wall(self):
        depth = np.full((100, 100), 4.0)
        n = balance.wall_normal([0, 0, 4.], depth, 100., 50., 50.)
        self.assertGreater(n @ OUT, .99)


if __name__ == "__main__":
    unittest.main()
