#!/usr/bin/env python3
"""Generate a compact preview.mp4 next to a source video."""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

MAX_EDGE = 1280
MAX_DURATION_DELTA = 0.08


def find_binary(name):
    path = shutil.which(name)
    if path:
        return path
    fallback = os.path.join("/opt/homebrew/bin", name)
    if os.path.isfile(fallback) and os.access(fallback, os.X_OK):
        return fallback
    raise RuntimeError(f"{name} not found in PATH or /opt/homebrew/bin")


def probe(path, ffprobe):
    cmd = [ffprobe, "-v", "error"]
    cmd += ["-print_format", "json", "-show_format", "-show_streams", path]
    out = subprocess.check_output(cmd)
    return json.loads(out)


def video_stream(data):
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            return stream
    return None


def rotation_of(stream):
    for side in stream.get("side_data_list", []):
        if side.get("rotation") is not None:
            return float(side["rotation"])
    rotate = (stream.get("tags") or {}).get("rotate")
    return float(rotate) if rotate is not None else 0.0


def frame_rate(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        value = stream.get(key)
        if not isinstance(value, str) or "/" not in value:
            continue
        num, den = value.split("/", 1)
        try:
            fps = float(num) / float(den)
        except (ValueError, ZeroDivisionError):
            continue
        if math.isfinite(fps) and fps > 0:
            return fps
    return 30.0


def duration_of(data, stream):
    duration = stream.get("duration")
    if duration is None:
        duration = (data.get("format") or {}).get("duration")
    if duration is None:
        raise RuntimeError("duration unavailable")
    value = float(duration)
    if not math.isfinite(value) or value <= 0:
        raise RuntimeError(f"invalid duration: {duration}")
    return value


def even(value):
    value = int(value)
    return max(2, value if value % 2 == 0 else value - 1)


def target_dimensions(width, height, rotation):
    if int(round(rotation)) % 360 in (90, 270):
        width, height = height, width
    scale = min(1.0, MAX_EDGE / float(max(width, height)))
    return even(width * scale), even(height * scale)


def build_ffmpeg(ffmpeg, src, dst, width, height, fps):
    vf = f"scale={width}:{height}:flags=lanczos,format=yuv420p"
    return [
        ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", src,
        "-map", "0:v:0", "-map", "0:a?",
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
        "-threads", "4", "-pix_fmt", "yuv420p",
        "-g", str(max(1, int(round(fps)))),
        "-force_key_frames", "expr:gte(t,n_forced*1)",
        "-fps_mode", "passthrough",
        "-c:a", "aac", "-b:a", "80k",
        "-movflags", "+faststart",
        "-map_metadata", "-1", "-map_chapters", "-1",
        "-f", "mp4", dst,
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Create an adjacent preview.mp4")
    parser.add_argument("original", help="path to the source video")
    args = parser.parse_args(argv)

    src = os.path.abspath(args.original)
    directory = os.path.dirname(src)
    dst = os.path.join(directory, "preview.mp4")

    if not os.path.isfile(src):
        print(f"preview: not a file: {src}", file=sys.stderr)
        return 1
    if os.path.basename(src) == os.path.basename(dst):
        print(f"preview: refusing to overwrite original: {src}", file=sys.stderr)
        return 0
    if os.path.exists(dst):
        print(f"preview: exists, skipping: {dst}")
        return 0

    try:
        ffmpeg = find_binary("ffmpeg")
        ffprobe = find_binary("ffprobe")

        data = probe(src, ffprobe)
        stream = video_stream(data)
        if stream is None:
            raise RuntimeError("no video stream in source")
        width = int(stream["width"])
        height = int(stream["height"])
        src_duration = duration_of(data, stream)
        target_w, target_h = target_dimensions(width, height, rotation_of(stream))

        fd, tmp = tempfile.mkstemp(prefix=".preview-", suffix=".mp4", dir=directory)
        os.close(fd)
        try:
            subprocess.check_call(
                build_ffmpeg(ffmpeg, src, tmp, target_w, target_h, frame_rate(stream))
            )

            out_data = probe(tmp, ffprobe)
            out_stream = video_stream(out_data)
            if out_stream is None:
                raise RuntimeError("no video stream in preview")
            delta = abs(duration_of(out_data, out_stream) - src_duration)
            if delta > MAX_DURATION_DELTA:
                raise RuntimeError(f"duration delta {delta:.3f}s > {MAX_DURATION_DELTA}s")

            src_size = os.path.getsize(src)
            out_size = os.path.getsize(tmp)
            if out_size >= src_size:
                raise RuntimeError(f"preview not smaller ({out_size} >= {src_size})")

            try:
                os.link(tmp, dst)
            except FileExistsError:
                print(f"preview: exists, skipping: {dst}")
                return 0
            print(f"preview: created {dst}")
            return 0
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    except (subprocess.CalledProcessError, RuntimeError, KeyError, ValueError, OSError) as exc:
        print(f"preview: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
