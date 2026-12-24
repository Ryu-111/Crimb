import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("backfill_failed_video_hash.py")
STATE_NAME = "state"
HASH_NAME = "video.sha256"
SUPPORTED = ("input.mp4", "input.mov", "input.webm")
CLIP = b"synthetic-clip-bytes-0123456789-not-a-real-video\n"
MARKERS = {
    "notes.log": b"== stage one\n== done\n",
    "run.log": b"tail line\n",
    "results.json": b'{"wall":{"vertices":[],"triangles":[]},"advice":[]}\n',
    "marker.txt": b"keep me\n",
    "sub/inner.dat": b"\x00marker\x01",
}


def make_root():
    return Path(tempfile.mkdtemp()).resolve()


def write_tree(base, mapping):
    for rel, data in mapping.items():
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def snapshot(root):
    entries = {}
    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        base = Path(dirpath)
        for name in list(dirnames) + list(filenames):
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                entries[rel] = ("link", os.readlink(str(path)))
            elif path.is_dir():
                entries[rel] = ("dir", None)
            elif path.is_file():
                entries[rel] = ("file", path.read_bytes())
            else:
                entries[rel] = ("other", None)
    return entries


class Base(unittest.TestCase):
    def setUp(self):
        self.root = make_root()
        self.addCleanup(shutil.rmtree, self.root, True)

    def make_job(self, name="job", state=b"failed", inputs=("input.mp4",),
                 extras=None, hash_bytes=None, content=CLIP):
        job = self.root / name
        job.mkdir(parents=True)
        if state is not None:
            (job / STATE_NAME).write_bytes(state)
        for input_name in inputs:
            (job / input_name).write_bytes(content)
        if extras:
            write_tree(job, extras)
        if hash_bytes is not None:
            (job / HASH_NAME).write_bytes(hash_bytes)
        return job

    def run_script(self, target, *extra, timeout=40):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(target), *extra],
            capture_output=True,
            text=True,
            cwd=str(self.root),
            timeout=timeout,
        )

    def assert_rejected(self, target, timeout=40):
        before = snapshot(self.root)
        for extra in ((), ("--apply",)):
            with self.subTest(extra=extra):
                proc = self.run_script(target, *extra, timeout=timeout)
                self.assertNotEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(snapshot(self.root), before)


class DryRunTests(Base):
    def test_dry_run_writes_nothing(self):
        job = self.make_job(extras=MARKERS)
        before = snapshot(self.root)
        root_mtime = self.root.stat().st_mtime_ns
        job_mtime = job.stat().st_mtime_ns
        proc = self.run_script(job)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(job.stat().st_mtime_ns, job_mtime)
        self.assertEqual(self.root.stat().st_mtime_ns, root_mtime)

    def test_dry_run_accepts_whitespace_padded_failed_state(self):
        for index, raw in enumerate((b"failed", b" failed\n", b"  failed  ", b"\tfailed\t\n")):
            with self.subTest(state=raw):
                job = self.make_job(name="job%d" % index, state=raw, extras=MARKERS)
                before = snapshot(self.root)
                proc = self.run_script(job)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(snapshot(self.root), before)

    def test_dry_run_keeps_existing_hash_bytes(self):
        values = (b"", b"NOT A HASH\n", b"  deadbeef\t\n", b"\x00\xff\xfe", b"ABCDEF\n")
        for index, raw in enumerate(values):
            with self.subTest(hash_bytes=raw):
                job = self.make_job(name="job%d" % index, hash_bytes=raw, extras=MARKERS)
                before = snapshot(self.root)
                proc = self.run_script(job)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(snapshot(self.root), before)


class ApplyTests(Base):
    def test_apply_writes_exact_digest_for_each_supported_input(self):
        for input_name in SUPPORTED:
            with self.subTest(input=input_name):
                job = self.make_job(name="job_" + input_name.split(".")[1],
                                    inputs=(input_name,), extras=MARKERS)
                before = snapshot(self.root)
                proc = self.run_script(job, "--apply")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                after = snapshot(self.root)
                key = job.name + "/" + HASH_NAME
                self.assertEqual(set(after) - set(before), {key})
                self.assertEqual(set(before) - set(after), set())
                for rel, value in before.items():
                    self.assertEqual(after.get(rel), value, rel)
                payload = after[key][1]
                text = payload.decode("ascii")
                self.assertEqual(len(text), 64)
                self.assertRegex(text, r"^[0-9a-f]{64}$")
                self.assertEqual(text, hashlib.sha256(CLIP).hexdigest())

    def test_apply_keeps_existing_hash_byte_for_byte(self):
        values = (b"", b"NOT A HASH\n", b"  deadbeef\t\n", b"\x00\xff\xfe", b"0")
        for index, raw in enumerate(values):
            with self.subTest(hash_bytes=raw):
                job = self.make_job(name="job%d" % index, hash_bytes=raw, extras=MARKERS)
                before = snapshot(self.root)
                proc = self.run_script(job, "--apply")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(snapshot(self.root), before)

    def test_apply_preserves_markers_and_input(self):
        job = self.make_job(extras=MARKERS)
        before = snapshot(self.root)
        proc = self.run_script(job, "--apply")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        after = snapshot(self.root)
        for rel, value in before.items():
            self.assertEqual(after.get(rel), value, rel)


class RejectionTests(Base):
    def test_reject_non_failed_state(self):
        for index, raw in enumerate((b"done", b"running", b"queued", b"ok", b"")):
            with self.subTest(state=raw):
                job = self.make_job(name="job%d" % index, state=raw, extras=MARKERS)
                self.assert_rejected(job)

    def test_reject_missing_state(self):
        job = self.make_job(state=None, extras=MARKERS)
        self.assert_rejected(job)

    def test_reject_nonregular_state(self):
        dir_job = self.make_job(state=None, extras=MARKERS)
        (dir_job / STATE_NAME).mkdir()
        (dir_job / STATE_NAME / "inner").write_bytes(b"failed\n")
        self.assert_rejected(dir_job)

    def test_reject_fifo_state_and_input(self):
        state_job = self.make_job(name="fifo-state-job", state=None, extras=MARKERS)
        os.mkfifo(state_job / STATE_NAME)
        self.assert_rejected(state_job, timeout=15)
        input_job = self.make_job(name="fifo-input-job", inputs=(), extras=MARKERS)
        os.mkfifo(input_job / "input.mp4")
        self.assert_rejected(input_job, timeout=15)

    def test_reject_missing_input(self):
        job = self.make_job(inputs=(), extras=MARKERS)
        self.assert_rejected(job)

    def test_reject_nonregular_input(self):
        job = self.make_job(inputs=(), extras=MARKERS)
        (job / "input.mp4").mkdir()
        (job / "input.mp4" / "inner").write_bytes(b"x")
        self.assert_rejected(job)

    def test_reject_ambiguous_inputs(self):
        for index, names in enumerate((("input.mp4", "input.mov"),
                                       ("input.mov", "input.webm"),
                                       ("input.mp4", "input.mov", "input.webm"))):
            with self.subTest(inputs=names):
                job = self.make_job(name="job%d" % index, inputs=names, extras=MARKERS)
                self.assert_rejected(job)

    def test_reject_other_input_star(self):
        cases = (
            (("input.mp4",), {"input.txt": b"nope\n"}),
            ((), {"input.MP4": b"nope\n"}),
            (("input.mp4",), {"input.mp4.bak": b"nope\n"}),
            ((), {"input.avi": b"nope\n"}),
        )
        for index, (names, extra_files) in enumerate(cases):
            with self.subTest(inputs=names, extra=sorted(extra_files)):
                job = self.make_job(name="job%d" % index, inputs=names,
                                    extras=dict(MARKERS, **extra_files))
                self.assert_rejected(job)

    def test_reject_missing_job_dir(self):
        self.assert_rejected(self.root / "absent-job")

    def test_reject_job_dir_is_file(self):
        target = self.root / "file-job"
        target.write_bytes(b"not a directory\n")
        before = snapshot(self.root)
        for extra in ((), ("--apply",)):
            with self.subTest(extra=extra):
                proc = self.run_script(target, *extra)
                self.assertNotEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(snapshot(self.root), before)

    def test_reject_state_symlink(self):
        job = self.make_job(state=None, extras=MARKERS)
        target = self.root / "state-target"
        target.write_bytes(b"failed\n")
        (job / STATE_NAME).symlink_to(target)
        self.assert_rejected(job)

    def test_reject_input_symlink(self):
        target = self.root / "input-target"
        target.write_bytes(CLIP)
        job = self.make_job(inputs=(), extras=MARKERS)
        (job / "input.mp4").symlink_to(target)
        self.assert_rejected(job)
        dangling = self.make_job(name="dangling", inputs=(), extras=MARKERS)
        (dangling / "input.mp4").symlink_to(self.root / "no-such-file")
        self.assert_rejected(dangling)

    def test_reject_hash_symlink(self):
        job = self.make_job(extras=MARKERS)
        target = self.root / "hash-target"
        target.write_bytes(b"kept-target-bytes\n")
        (job / HASH_NAME).symlink_to(target)
        self.assert_rejected(job)

    def test_reject_job_dir_symlink(self):
        job = self.make_job(extras=MARKERS)
        link = self.root / "job-link"
        link.symlink_to(job, target_is_directory=True)
        self.assert_rejected(link)

    def test_reject_symlink_ancestor(self):
        real = self.root / "real"
        job = real / "jobs" / "one"
        job.mkdir(parents=True)
        (job / STATE_NAME).write_bytes(b"failed\n")
        (job / "input.mp4").write_bytes(CLIP)
        write_tree(job, MARKERS)
        alias = self.root / "alias"
        alias.symlink_to(real, target_is_directory=True)
        self.assert_rejected(alias / "jobs" / "one")

    def test_reject_raw_path_with_symlink_component_before_dotdot(self):
        real = self.root / "real"
        job = real / "jobs" / "one"
        job.mkdir(parents=True)
        (job / STATE_NAME).write_bytes(b"failed\n")
        (job / "input.mp4").write_bytes(CLIP)
        write_tree(job, MARKERS)
        alias = self.root / "alias"
        alias.symlink_to(real, target_is_directory=True)
        target = str(self.root) + "/alias/../real/jobs/one"
        self.assertEqual(os.path.normpath(target), str(job))
        self.assertTrue(job.is_dir())
        self.assert_rejected(target)

    def test_reject_nonregular_hash(self):
        dir_hash = self.make_job(extras=MARKERS)
        (dir_hash / HASH_NAME).mkdir()
        (dir_hash / HASH_NAME / "inner").write_bytes(b"x")
        self.assert_rejected(dir_hash)
        fifo_hash = self.make_job(name="fifo-job", extras=MARKERS)
        os.mkfifo(fifo_hash / HASH_NAME)
        self.assert_rejected(fifo_hash, timeout=15)


if __name__ == "__main__":
    unittest.main()
