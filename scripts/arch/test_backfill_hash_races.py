#!/usr/bin/env python3
import contextlib
import hashlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
MODULE_FILE = os.path.join(TEST_DIR, "backfill_failed_video_hash.py")
TEMP_MARK = ".video.sha256."


def load_module():
    spec = importlib.util.spec_from_file_location(
        "backfill_failed_video_hash_under_test", MODULE_FILE
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = load_module()


def new_fixture_dir():
    for directory in (None, TEST_DIR, os.curdir):
        try:
            return os.path.realpath(
                tempfile.mkdtemp(prefix="backfill-race-", dir=directory)
            )
        except OSError:
            continue
    raise RuntimeError("cannot create fixture directory")


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def write_bytes(path, payload):
    with open(path, "wb") as handle:
        handle.write(payload)


def leftover_temp_names(directory):
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return sorted(name for name in names if name.startswith(TEMP_MARK))


class RaceRegressionTests(unittest.TestCase):
    def setUp(self):
        self.root = new_fixture_dir()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.job = os.path.join(self.root, "job")
        os.mkdir(self.job)
        self.state_path = os.path.join(self.job, "state")
        self.input_path = os.path.join(self.job, "input.mp4")
        self.hash_path = os.path.join(self.job, "video.sha256")
        self.log_path = os.path.join(self.job, "log.txt")
        self.state_bytes = b"  failed \r\n"
        self.input_bytes = b"synthetic-video-" + bytes(range(64))
        self.log_bytes = b"== wall\n== failed wall\n"
        write_bytes(self.state_path, self.state_bytes)
        write_bytes(self.input_path, self.input_bytes)
        write_bytes(self.log_path, self.log_bytes)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = mod.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def assert_no_hash_or_temp(self, directory):
        self.assertFalse(os.path.exists(os.path.join(directory, "video.sha256")))
        self.assertEqual(leftover_temp_names(directory), [])

    def assert_original_files(self, directory):
        self.assertEqual(read_bytes(os.path.join(directory, "state")), self.state_bytes)
        self.assertEqual(
            read_bytes(os.path.join(directory, "input.mp4")), self.input_bytes
        )
        self.assertEqual(read_bytes(os.path.join(directory, "log.txt")), self.log_bytes)

    def test_clean_apply_creates_hash_and_no_temp(self):
        code, out, err = self.run_cli(self.job, "--apply")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("created video.sha256", out)
        expected = hashlib.sha256(self.input_bytes).hexdigest().encode("ascii")
        self.assertEqual(read_bytes(self.hash_path), expected)
        self.assertEqual(leftover_temp_names(self.job), [])
        self.assert_original_files(self.job)

    def test_state_mutated_during_fsync_fails_before_publish(self):
        ran = []
        real_fsync = os.fsync

        def racing_fsync(fd):
            real_fsync(fd)
            if not ran:
                ran.append(True)
                write_bytes(self.state_path, b"running\n")

        with mock.patch("os.fsync", racing_fsync), mock.patch.object(
            mod, "revalidate", wraps=mod.revalidate
        ) as revalidate:
            code, out, err = self.run_cli(self.job, "--apply")

        self.assertEqual(ran, [True])
        self.assertEqual(code, 1)
        self.assertEqual(revalidate.call_count, 1)
        self.assertIn("state file changed during processing", err)
        self.assertEqual(out, "")
        self.assert_no_hash_or_temp(self.job)
        self.assertEqual(read_bytes(self.input_path), self.input_bytes)
        self.assertEqual(read_bytes(self.log_path), self.log_bytes)

    def test_input_mutated_during_fsync_fails_before_publish(self):
        ran = []
        real_fsync = os.fsync

        def racing_fsync(fd):
            real_fsync(fd)
            if not ran:
                ran.append(True)
                write_bytes(self.input_path, b"mutated-input-bytes-not-the-same")

        with mock.patch("os.fsync", racing_fsync), mock.patch.object(
            mod, "revalidate", wraps=mod.revalidate
        ) as revalidate:
            code, out, err = self.run_cli(self.job, "--apply")

        self.assertEqual(ran, [True])
        self.assertEqual(code, 1)
        self.assertEqual(revalidate.call_count, 1)
        self.assertIn("input file changed during processing", err)
        self.assertEqual(out, "")
        self.assert_no_hash_or_temp(self.job)
        self.assertEqual(read_bytes(self.log_path), self.log_bytes)

    def test_job_dir_renamed_during_fsync_fails_before_publish(self):
        moved = self.job + ".moved"
        ran = []
        real_fsync = os.fsync

        def racing_fsync(fd):
            real_fsync(fd)
            if not ran:
                ran.append(True)
                os.rename(self.job, moved)

        with mock.patch("os.fsync", racing_fsync), mock.patch.object(
            mod, "revalidate", wraps=mod.revalidate
        ) as revalidate:
            code, out, err = self.run_cli(self.job, "--apply")

        self.assertEqual(ran, [True])
        self.assertEqual(code, 1)
        self.assertEqual(revalidate.call_count, 1)
        self.assertIn("job directory disappeared", err)
        self.assertEqual(out, "")
        self.assertFalse(os.path.exists(self.job))
        self.assert_no_hash_or_temp(moved)
        self.assert_original_files(moved)

    def test_job_dir_replaced_during_fsync_fails_before_publish(self):
        original = self.job + ".original"
        decoy = os.path.join(self.root, "decoy")
        os.mkdir(decoy)
        decoy_bytes = b"decoy-job\n"
        write_bytes(os.path.join(decoy, "marker.txt"), decoy_bytes)
        ran = []
        real_fsync = os.fsync

        def racing_fsync(fd):
            real_fsync(fd)
            if not ran:
                ran.append(True)
                os.rename(self.job, original)
                os.rename(decoy, self.job)

        with mock.patch("os.fsync", racing_fsync), mock.patch.object(
            mod, "revalidate", wraps=mod.revalidate
        ) as revalidate:
            code, out, err = self.run_cli(self.job, "--apply")

        self.assertEqual(ran, [True])
        self.assertEqual(code, 1)
        self.assertEqual(revalidate.call_count, 1)
        self.assertIn("job directory changed", err)
        self.assertEqual(out, "")
        self.assert_no_hash_or_temp(self.job)
        self.assertEqual(read_bytes(os.path.join(self.job, "marker.txt")), decoy_bytes)
        self.assert_no_hash_or_temp(original)
        self.assert_original_files(original)

    def test_competing_hash_at_link_is_preserved_without_created_claim(self):
        rival = hashlib.sha256(b"competing-writer").hexdigest().encode("ascii")
        real_link = os.link

        def racing_link(src, dst, **kwargs):
            write_bytes(self.hash_path, rival)
            return real_link(src, dst, **kwargs)

        with mock.patch("os.link", racing_link), mock.patch.object(
            mod, "revalidate", wraps=mod.revalidate
        ) as revalidate:
            code, out, err = self.run_cli(self.job, "--apply")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(revalidate.call_count, 1)
        self.assertIn("already exists", out)
        self.assertNotIn("created", out)
        self.assertEqual(read_bytes(self.hash_path), rival)
        self.assertEqual(leftover_temp_names(self.job), [])
        self.assert_original_files(self.job)


if __name__ == "__main__":
    unittest.main()
