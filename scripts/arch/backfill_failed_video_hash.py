#!/usr/bin/env python3
import argparse
import hashlib
import os
import stat
import sys

STATE_FILE = "state"
HASH_FILE = "video.sha256"
INPUT_FILES = ("input.mp4", "input.mov", "input.webm")
CHUNK_SIZE = 1 << 20
TEMP_PREFIX = ".video.sha256."


def die(message):
    print("error: " + message, file=sys.stderr)
    raise SystemExit(1)


def signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def checked_path(raw):
    absolute = raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw)
    stack = []
    for part in absolute.split(os.sep):
        if part in ("", "."):
            continue
        if part == "..":
            if stack:
                stack.pop()
            continue
        stack.append(part)
        current = os.path.join(os.sep, *stack)
        if os.path.islink(current):
            die("symlink not allowed: " + current)
    return os.path.join(os.sep, *stack)


def stat_in(dirfd, name):
    return os.stat(name, dir_fd=dirfd, follow_symlinks=False)


def open_in(dirfd, name, what):
    try:
        expected = stat_in(dirfd, name)
    except OSError:
        die("cannot stat " + what + ": " + name)
    if stat.S_ISLNK(expected.st_mode):
        die(what + " must not be a symlink: " + name)
    if not stat.S_ISREG(expected.st_mode):
        die(what + " is not a regular file: " + name)
    try:
        fd = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=dirfd)
    except OSError:
        die("cannot open " + what + ": " + name)
    try:
        opened = os.fstat(fd)
    except OSError:
        os.close(fd)
        die("cannot inspect " + what + ": " + name)
    if not stat.S_ISREG(opened.st_mode) or signature(opened) != signature(expected):
        os.close(fd)
        die(what + " changed while opening: " + name)
    return fd, opened


def read_in(dirfd, name, what):
    fd, info = open_in(dirfd, name, what)
    parts = []
    try:
        while True:
            chunk = os.read(fd, CHUNK_SIZE)
            if not chunk:
                break
            parts.append(chunk)
    except OSError:
        os.close(fd)
        die("cannot read " + what + ": " + name)
    os.close(fd)
    return b"".join(parts), info


def input_names(dirfd):
    try:
        names = os.listdir(dirfd)
    except OSError:
        die("cannot list job directory")
    found = sorted(name for name in names if name.startswith("input."))
    for name in found:
        if name not in INPUT_FILES:
            die("unsupported input file: " + name)
    return found


def locate_input(dirfd):
    found = input_names(dirfd)
    if len(found) != 1:
        die("expected exactly one of " + ", ".join(INPUT_FILES))
    return found[0]


def ensure_fresh_in(dirfd, name, info, what):
    try:
        current = stat_in(dirfd, name)
    except OSError:
        die(what + " disappeared: " + name)
    if (
        stat.S_ISLNK(current.st_mode)
        or not stat.S_ISREG(current.st_mode)
        or signature(current) != signature(info)
    ):
        die(what + " changed during processing: " + name)


def revalidate(raw, job, dirfd, input_name, input_info, state_bytes, state_info):
    if checked_path(raw) != job:
        die("job directory path changed: " + job)
    try:
        path_info = os.stat(job, follow_symlinks=False)
    except OSError:
        die("job directory disappeared: " + job)
    pinned = os.fstat(dirfd)
    if (
        not stat.S_ISDIR(path_info.st_mode)
        or (path_info.st_dev, path_info.st_ino) != (pinned.st_dev, pinned.st_ino)
    ):
        die("job directory changed: " + job)
    if input_names(dirfd) != [input_name]:
        die("input files changed in job directory")
    ensure_fresh_in(dirfd, input_name, input_info, "input file")
    state_now, state_now_info = read_in(dirfd, STATE_FILE, "state file")
    if state_now != state_bytes or signature(state_now_info) != signature(state_info):
        die("state file changed during processing")


def create_temp(dirfd):
    for _ in range(16):
        name = TEMP_PREFIX + format(os.getpid(), "x") + "." + os.urandom(6).hex()
        try:
            fd = os.open(
                name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644, dir_fd=dirfd
            )
        except FileExistsError:
            continue
        except OSError as exc:
            die("cannot create temporary file: " + str(exc))
        return name, fd
    die("cannot create unique temporary file")


def remove_temp(dirfd, name, failing):
    try:
        os.unlink(name, dir_fd=dirfd)
    except FileNotFoundError:
        return
    except OSError as exc:
        if failing:
            print(
                "error: cannot remove temporary file " + name + ": " + str(exc),
                file=sys.stderr,
            )
        else:
            die("cannot remove temporary file " + name + ": " + str(exc))


def publish(dirfd, hexdigest, check):
    payload = hexdigest.encode("ascii")
    name, fd = create_temp(dirfd)
    failing = True
    try:
        try:
            offset = 0
            while offset < len(payload):
                written = os.write(fd, payload[offset:])
                if not written:
                    die("cannot write temporary file")
                offset += written
            os.fsync(fd)
        except OSError as exc:
            die("cannot write temporary file: " + str(exc))
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
        check()
        try:
            os.link(name, HASH_FILE, src_dir_fd=dirfd, dst_dir_fd=dirfd)
        except FileExistsError:
            try:
                existing = stat_in(dirfd, HASH_FILE)
            except OSError:
                die("cannot inspect " + HASH_FILE)
            if stat.S_ISLNK(existing.st_mode) or not stat.S_ISREG(existing.st_mode):
                die(HASH_FILE + " is not a regular file")
            failing = False
            return False
        except OSError as exc:
            die("cannot publish " + HASH_FILE + ": " + str(exc))
        failing = False
        return True
    finally:
        remove_temp(dirfd, name, failing)


def run(args, raw, job, dirfd):
    state_bytes, state_info = read_in(dirfd, STATE_FILE, "state file")
    if state_bytes.strip() != b"failed":
        die("job state is not failed")

    input_name = locate_input(dirfd)
    input_fd, input_info = open_in(dirfd, input_name, "input file")

    try:
        existing = stat_in(dirfd, HASH_FILE)
    except FileNotFoundError:
        existing = None
    except OSError:
        die("cannot stat " + HASH_FILE)
    if existing is not None:
        if stat.S_ISLNK(existing.st_mode) or not stat.S_ISREG(existing.st_mode):
            die(HASH_FILE + " is not a regular file")
        os.close(input_fd)
        print(HASH_FILE + " already exists; leaving it unchanged")
        return 0

    digest = hashlib.sha256()
    try:
        while True:
            chunk = os.read(input_fd, CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    except OSError as exc:
        os.close(input_fd)
        die("cannot read input file: " + str(exc))
    os.close(input_fd)
    hexdigest = digest.hexdigest()

    ensure_fresh_in(dirfd, input_name, input_info, "input file")
    state_now, state_now_info = read_in(dirfd, STATE_FILE, "state file")
    if state_now != state_bytes or signature(state_now_info) != signature(state_info):
        die("state file changed during processing")

    if not args.apply:
        print(
            "plan: would create "
            + HASH_FILE
            + " in "
            + job
            + " from "
            + input_name
            + " sha256="
            + hexdigest
        )
        return 0

    created = publish(
        dirfd,
        hexdigest,
        lambda: revalidate(
            raw, job, dirfd, input_name, input_info, state_bytes, state_info
        ),
    )
    if created:
        print("created " + HASH_FILE + " in " + job + " sha256=" + hexdigest)
    else:
        print(HASH_FILE + " already exists; leaving it unchanged")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="backfill_failed_video_hash.py")
    parser.add_argument("job_dir")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if not args.job_dir:
        die("job directory argument is required")

    raw = args.job_dir
    job = checked_path(raw)
    try:
        job_info = os.stat(job, follow_symlinks=False)
    except OSError:
        die("job directory not found: " + job)
    if not stat.S_ISDIR(job_info.st_mode):
        die("job directory not found: " + job)

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)
    try:
        dirfd = os.open(job, flags)
    except OSError as exc:
        die("cannot open job directory: " + str(exc))
    try:
        pinned = os.fstat(dirfd)
        if (pinned.st_dev, pinned.st_ino) != (job_info.st_dev, job_info.st_ino):
            die("job directory changed while opening: " + job)
        return run(args, raw, job, dirfd)
    finally:
        try:
            os.close(dirfd)
        except OSError:
            pass


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("error: interrupted", file=sys.stderr)
        sys.exit(130)
    except Exception as exc:
        print("error: " + str(exc), file=sys.stderr)
        sys.exit(1)
