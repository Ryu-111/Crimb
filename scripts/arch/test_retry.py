#!/usr/bin/env python3
"""Synthetic tests for the planes() fragmented-normals retry in wallrun.py.

No shell, no real video and no experiment directory are needed: wall_build is
faked with a tiny in-process module and every plane fit is a stub recording its
arguments.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

import cv2 as c
import numpy as np

import wallrun

WALL_NOT_FOUND = "壁の面を見つけられませんでした"


class _CallRecorder:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.calls = []

    def planes(self, Z, cover, f, cx, cy, s, texture):
        self.calls.append((Z, cover, f, cx, cy, s, texture))
        outcome = next(self.outcomes)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class PlanesRetryTests(unittest.TestCase):
    def setUp(self):
        self.Z = np.arange(48, dtype=np.float32).reshape(6, 8)
        self.cover = np.ones((6, 8), np.uint8)
        self.args = (self.cover, 800.0, 0, 0, 1, "texture")

    def _run(self, recorder, quiet=True):
        wrapped = wallrun.planes_with_retry(recorder.planes)
        if quiet:
            with contextlib.redirect_stdout(io.StringIO()):
                return wrapped(self.Z, *self.args)
        return wrapped(self.Z, *self.args)

    def test_success_on_original_depth_is_not_retried(self):
        sentinel = object()
        rec = _CallRecorder([sentinel])
        self.assertIs(self._run(rec), sentinel)
        self.assertEqual(len(rec.calls), 1)
        np.testing.assert_array_equal(rec.calls[0][0], self.Z)

    def test_retries_with_blur_sigma_6_then_12_in_order(self):
        sentinel = object()
        rec = _CallRecorder([SystemExit(WALL_NOT_FOUND), SystemExit(WALL_NOT_FOUND), sentinel])
        self.assertIs(self._run(rec), sentinel)
        self.assertEqual(len(rec.calls), 3)
        for (Z, cover, f, cx, cy, s, texture), sigma in zip(rec.calls[1:], (6, 12)):
            np.testing.assert_allclose(Z, c.GaussianBlur(self.Z, (0, 0), sigma))
            self.assertIs(cover, self.cover)
            self.assertEqual((f, cx, cy, s, texture), self.args[1:])

    def test_all_three_sigmas_are_tried_then_failure_propagates(self):
        rec = _CallRecorder([SystemExit(WALL_NOT_FOUND)] * 4)
        with self.assertRaises(SystemExit) as ctx:
            self._run(rec)
        self.assertEqual(str(ctx.exception), WALL_NOT_FOUND)
        self.assertEqual(len(rec.calls), 4)
        for (Z, _cover, *_rest), sigma in zip(rec.calls[1:], (6, 12, 20)):
            np.testing.assert_allclose(Z, c.GaussianBlur(self.Z, (0, 0), sigma))

    def test_other_systemexit_is_not_retried(self):
        rec = _CallRecorder([SystemExit("some other failure")])
        with self.assertRaises(SystemExit) as ctx:
            self._run(rec)
        self.assertEqual(str(ctx.exception), "some other failure")
        self.assertEqual(len(rec.calls), 1)

    def test_non_systemexit_exception_is_not_retried(self):
        rec = _CallRecorder([RuntimeError("boom")])
        with self.assertRaises(RuntimeError):
            self._run(rec)
        self.assertEqual(len(rec.calls), 1)

    def test_different_exit_on_retry_is_propagated_immediately(self):
        rec = _CallRecorder([SystemExit(WALL_NOT_FOUND), SystemExit("different")])
        with self.assertRaises(SystemExit) as ctx:
            self._run(rec)
        self.assertEqual(str(ctx.exception), "different")
        self.assertEqual(len(rec.calls), 2)

    def test_detection_helper(self):
        self.assertTrue(wallrun._is_fragmented_normals_exit(SystemExit(WALL_NOT_FOUND)))
        self.assertFalse(wallrun._is_fragmented_normals_exit(SystemExit("other")))
        self.assertFalse(wallrun._is_fragmented_normals_exit(RuntimeError(WALL_NOT_FOUND)))

    def test_attempts_are_logged(self):
        rec = _CallRecorder([SystemExit(WALL_NOT_FOUND)] * 4)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                self._run(rec, quiet=False)
        logs = buf.getvalue()
        for token in ("original depth", "sigma=6", "sigma=12", "sigma=20", "no geometry fabricated"):
            self.assertIn(token, logs)


class MainWrapperTests(unittest.TestCase):
    def test_main_installs_retry_wrapper_before_calling_wall_build(self):
        exp = Path(tempfile.mkdtemp())
        (exp / "wall_build.py").write_text(
            "import numpy as np\n"
            "calls = []\n"
            "def stack(*a, **k):\n"
            "    pass\n"
            "def relief_maps(*a, **k):\n"
            "    pass\n"
            "def planes(Z, cover, f, cx, cy, s, texture):\n"
            "    calls.append(float(np.asarray(Z).sum()))\n"
            "    if len(calls) < 3:\n"
            "        raise SystemExit('" + WALL_NOT_FOUND + "')\n"
            "    return 'OK'\n"
            "def main():\n"
            "    Z = np.arange(48, dtype=np.float32).reshape(6, 8)\n"
            "    result = planes(Z, np.ones((6, 8), np.uint8), 800.0, 0, 0, 1, 't')\n"
            "    with open('marker.txt', 'w') as fh:\n"
            "        fh.write(result + '|' + ','.join(map(str, calls)))\n",
            encoding="utf-8",
        )

        old = (os.getcwd(), sys.argv[:], sys.path[:], sys.stdout,
               os.environ.get("CRIMB_ARCH_EXP"))
        sys.modules.pop("wall_build", None)
        try:
            os.environ["CRIMB_ARCH_EXP"] = str(exp)
            sys.argv = ["wallrun.py", "video", str(exp / "wall")]
            wallrun.main()
        finally:
            os.chdir(old[0])
            sys.argv = old[1]
            sys.path[:] = old[2]
            sys.stdout = old[3]
            sys.modules.pop("wall_build", None)
            if old[4] is None:
                os.environ.pop("CRIMB_ARCH_EXP", None)
            else:
                os.environ["CRIMB_ARCH_EXP"] = old[4]

        result, _, counts = (exp / "marker.txt").read_text(encoding="utf-8").partition("|")
        self.assertEqual(result, "OK")
        self.assertEqual(len(counts.split(",")), 3)


if __name__ == "__main__":
    unittest.main()
