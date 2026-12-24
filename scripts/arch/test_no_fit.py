import json
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np

import pose

T = 5


def make_wall(d):
    (d / "camera.json").write_text(json.dumps({"f": 100.0, "cx": 50.0, "cy": 50.0}))
    np.savez(d / "depth.npz", depth=np.full((100, 100), 3.0))
    np.savez(d / "facets.npz", side=np.zeros((100, 100), int))


def inputs():
    uv = np.tile([50.0, 50.0], (T, 33, 1))
    return uv, np.ones((T, 33)), np.zeros((T, 33, 3))


def check(out):
    data = json.loads(out.read_text())
    assert len(data["frames"]) == T
    assert all(len(f) == 33 and all(p is None for p in f) for f in data["frames"])
    assert data["hipDistanceM"] == [None] * T


def run(fit, calibrate):
    with tempfile.TemporaryDirectory() as tmp:
        wall = Path(tmp)
        make_wall(wall)
        out = wall / "bones.json"
        uv, vis, world = inputs()
        with mock.patch.object(pose, "fit_body", return_value=fit), \
                mock.patch.object(pose, "calibrate_wall_bones", side_effect=calibrate) as cal:
            pose.save_wall_bones(wall, uv, vis, 15, out, world=world, height_cm=170)
        check(out)
        return cal


def test_no_fit():
    cal = run(None, lambda *a: True)
    cal.assert_not_called()


def test_failed_calibration():
    fitted = np.tile([0.0, 0.0, 3.0], (33, 1))
    cal = run(fitted, lambda *a: False)
    assert cal.call_count == 1  # no recursive legacy retry


def test_legacy_without_world_unchanged():
    with tempfile.TemporaryDirectory() as tmp:
        wall = Path(tmp)
        make_wall(wall)
        out = wall / "bones.json"
        uv, vis, _ = inputs()
        pose.save_wall_bones(wall, uv, vis, 15, out)
        data = json.loads(out.read_text())
        assert abs(data["frames"][0][0][2] - 3.0 * .985) < 1e-3


if __name__ == "__main__":
    test_no_fit()
    test_failed_calibration()
    test_legacy_without_world_unchanged()
    print("ok")
