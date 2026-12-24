#!/usr/bin/env python3
"""Run the experiment's wall_build.py with a panorama canvas that fits the frames.

wall_build.py was tuned for the runs/180849 coordinate system (a fixed
1878x1275 canvas). For a different camera path that crops most of the video
from the panorama (165310: coverage 52% instead of 94%) and the plane fit can
fail. Reusing wall_build's own stages with the bounding box of the aligned
frames restores its earlier adaptive behaviour without editing the private
experiment directory.

Usage: wallrun.py <video> <wall_dir>   (CRIMB_ARCH_EXP = experiment directory)
"""
import functools
import os
import sys
from pathlib import Path

import cv2 as c
import numpy as np

DEFAULT_EXP = Path("/Users/ryu/orca/workspaces/Crimb/noddy/test-fixtures/private/exp/3d")


def _bounds(size, hs):
    """Bounding box of the aligned 900x1600 / 1600x900 frames in canvas coords."""
    H0, W0 = size  # frames[ref].shape[:2]
    corners = np.float32([[[0, 0], [W0, 0], [W0, H0], [0, H0]]])
    pts = np.concatenate([c.perspectiveTransform(corners, h)[0] for h in hs])
    x0, y0 = np.floor(pts.min(0)).astype(int)
    x1, y1 = np.ceil(pts.max(0)).astype(int)
    # ignore a stray frame that would make the canvas enormous
    x0 = max(x0, -1000); y0 = max(y0, -1000)
    x1 = min(x1, W0 + 1000); y1 = min(y1, H0 + 1000)
    # wall_build.relief_maps tiles 900x506, so keep at least that size
    if x1 - x0 < 900:
        pad = 900 - (x1 - x0)
        x0 -= pad // 2; x1 += pad - pad // 2
    if y1 - y0 < 506:
        pad = 506 - (y1 - y0)
        y0 -= pad // 2; y1 += pad - pad // 2
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


def adaptive_stack(frames, masks, hs, size):
    """Same as wall_build.stack, but the canvas is the aligned-frame bounding box."""
    x0, y0, W, H = _bounds(size, hs)
    T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], float)
    out = np.zeros((H, W, 3), np.uint8); cover = np.zeros((H, W), np.uint8)
    for j in range(0, H, 96):
        n = min(96, H - j)
        S = np.array([[1, 0, 0], [0, 1, -j], [0, 0, 1]], float) @ T
        z = np.array([c.warpPerspective(f, S @ h, (W, n), flags=c.INTER_LINEAR) for f, h in zip(frames, hs)], np.float32)
        ok = np.array([c.warpPerspective(255 - m, S @ h, (W, n), flags=c.INTER_NEAREST) for m, h in zip(masks, hs)]) > 0
        z[~ok] = np.nan
        with np.errstate(all='ignore'):
            med = np.nanmedian(z, 0)
        cover[j:j + n] = np.minimum(ok.sum(0), 255)
        out[j:j + n] = np.nan_to_num(med).clip(0, 255).astype(np.uint8)
    hole = (cover == 0).astype(np.uint8) * 255
    inside = c.dilate(hole, np.ones((3, 3))) & 0
    out = c.inpaint(out, hole, 5, c.INPAINT_TELEA)
    return out, cover, (int(x0), int(y0)), inside


def _dense_origins(origins, stride):
    """Keep given tile origins, inserting steps so no gap exceeds `stride`."""
    origins = sorted(set(origins))
    dense = [origins[0]]
    for origin in origins[1:]:
        base = dense[-1]
        gap = origin - base
        steps = (gap + stride - 1) // stride
        dense.extend(base + gap * i // steps for i in range(1, steps + 1))
    return dense


def adaptive_relief_maps(pano, out):
    """Same as wall_build.relief_maps, tiling at the pano's actual centre."""
    import tempfile
    import torch
    from compare import run, InputProcessor

    out = Path(out)
    h, w = pano.shape[:2]
    xs = _dense_origins({0, max(0, (w - 900) // 2), max(0, w - 900)}, 780)
    ys = _dense_origins({0, max(0, (h - 506) // 2), max(0, h - 506)}, 430)
    tiles, xy = [], []
    for y in ys:
        for x in xs:
            xy.append((x, y)); tiles.append(pano[y:y + 506, x:x + 900, ::-1].copy())
    inv = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        for start in range(0, len(tiles), 9):
            batch = tiles[start:start + 9]
            path = root / str(start)
            path.mkdir()
            run('DA3METRIC-LARGE', InputProcessor()(batch, process_res=854)[0],
                np.arange(len(batch)), path)
            inv.extend(1 / np.load(path / 'DA3METRIC-LARGE.npz')['depth'])
            torch.mps.empty_cache()
    z = np.zeros((h, w)); weight = z.copy()
    for (x, y), b in zip(xy, inv):
        a = c.resize(b, (900, 506))
        t = np.maximum(.002, np.outer(np.hanning(506), np.hanning(900)))
        z[y:y + 506, x:x + 900] += t * (a / c.GaussianBlur(a, (0, 0), 35) - 1)
        weight[y:y + 506, x:x + 900] += t
    (out / 'wide').mkdir(exist_ok=True)
    np.save(out / 'wide/DA3METRIC-LARGE.npy', z / np.where(weight > 0, weight, 1))


class _StageFilter:
    """Rename wall_build's own `== done` so the job's last stage is analyze's final done."""

    def __init__(self, inner):
        self.inner = inner
        self.buf = ""

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip() == "== done":
                line = "== wall done"
            self.inner.write(line + "\n")
        return len(s)

    def flush(self):
        self.inner.flush()


WALL_NOT_FOUND = "壁の面を見つけられませんでした"
RETRY_SIGMAS = (6, 12, 20)


def _log(message):
    print(f"[wall-retry] {message}", flush=True)


def _is_fragmented_normals_exit(exc):
    """wall_build.planes reports fragmented normals with this SystemExit."""
    if not isinstance(exc, SystemExit):
        return False
    return WALL_NOT_FOUND in str(exc)


def planes_with_retry(planes):
    """Wrap wall_build.planes so fragmented normals are retried on blurred depth.

    Only the wall-not-found SystemExit coming from fragmented normals triggers a
    retry, and the only change is smoothing Z with cv2.GaussianBlur at sigma 6,
    12 then 20 -- the grid, thresholds and all other arguments are unchanged.
    No geometry is fabricated: an exhausted retry chain re-raises the failure.
    """
    @functools.wraps(planes)
    def wrapped(Z, cover, f, cx, cy, s, texture):
        def call(depth, label):
            _log(label)
            return planes(depth, cover, f, cx, cy, s, texture)

        try:
            return call(Z, "planes: original depth")
        except SystemExit as exc:
            if not _is_fragmented_normals_exit(exc):
                raise
            last = exc
            for sigma in RETRY_SIGMAS:
                blurred = c.GaussianBlur(Z, (0, 0), sigma)
                try:
                    result = call(blurred, f"planes: retry sigma={sigma}")
                except SystemExit as retry_exc:
                    last = retry_exc
                    if not _is_fragmented_normals_exit(retry_exc):
                        _log(f"planes: retry sigma={sigma} failed with a different exit; propagating")
                        raise
                    _log(f"planes: retry sigma={sigma} failed (fragmented normals)")
                    continue
                _log(f"planes: retry sigma={sigma} succeeded")
                return result
            _log("planes: all blur retries failed; no geometry fabricated, propagating failure")
            raise last
    return wrapped


def camera_focal(video, exp, out):
    """Per-frame focal lengths (px at 900x1600) from DA3, or None. Run in its own
    process so the depth model's memory is released before wall_build starts."""
    import json
    import subprocess

    path = Path(out) / "focal.json"
    Path(out).mkdir(parents=True, exist_ok=True)
    script = Path(__file__).with_name("da3cal.py")
    rc = subprocess.run([sys.executable, str(script), str(video), str(path)], cwd=str(exp)).returncode
    if rc != 0 or not path.exists():
        _log("camera: DA3 focal length unavailable; using the default")
        return None
    data = json.loads(path.read_text())
    return np.asarray(data["ids"], float), np.asarray(data["f"], float)


def with_focal(register, focal, wall_build, video):
    """Set wall_build's focal length to the DA3 estimate at the reference frame
    (the panorama is drawn in that frame's camera, so its zoom is what counts)."""
    @functools.wraps(register)
    def wrapped(frames, masks, ref):
        n = int(c.VideoCapture(str(video)).get(c.CAP_PROP_FRAME_COUNT))
        frame_id = np.linspace(0, n - 1, len(frames)).astype(int)[ref]
        ids, f = focal
        wall_build.F_PORTRAIT = float(np.interp(frame_id, ids, f))
        _log(f"camera: reference frame {frame_id}, focal {wall_build.F_PORTRAIT:.0f} px (DA3)")
        return register(frames, masks, ref)
    return wrapped


def main():
    from camera import register as register_camera
    exp = Path(os.environ.get("CRIMB_ARCH_EXP", DEFAULT_EXP))
    focal = camera_focal(Path(sys.argv[1]).resolve(), exp, Path(sys.argv[2]).resolve()) if len(sys.argv) > 2 else None
    sys.path.insert(0, str(exp))
    os.chdir(str(exp))
    import wall_build
    wall_build.register = with_focal(register_camera, focal, wall_build, sys.argv[1]) if focal else register_camera
    wall_build.stack = adaptive_stack
    wall_build.relief_maps = adaptive_relief_maps
    wall_build.planes = planes_with_retry(wall_build.planes)
    sys.argv = [str(exp / "wall_build.py"), *sys.argv[1:]]
    old = sys.stdout
    sys.stdout = _StageFilter(old)
    try:
        wall_build.main()
    finally:
        sys.stdout.flush()
        sys.stdout = old
    flatten(Path(sys.argv[2]).resolve())


def flatten(wall_dir):
    """Walls and volumes are flat panels: replace the depth with plane depth where a
    plane explains it (holds keep theirs). The network's depth stays in depth_raw.npz."""
    import json

    from planar import planar_depth
    from wallmask import recover

    if not (wall_dir / "facets.npz").exists():
        return
    depth = np.load(wall_dir / "depth.npz")["depth"]
    cam = json.loads((wall_dir / "camera.json").read_text())
    facets = recover(wall_dir, np.load(wall_dir / "facets.npz")["side"], depth)
    planar, labels, planes = planar_depth(depth, facets, cam["f"], cam["cx"], cam["cy"])
    np.savez_compressed(wall_dir / "depth_raw", depth=depth)
    np.savez_compressed(wall_dir / "depth", depth=planar.astype(np.float32))
    (wall_dir / "planes.json").write_text(json.dumps(
        [{"normal": [round(float(v), 5) for v in n], "d": round(float(d), 5)} for n, d in planes]))
    wall = facets >= 0
    _log(f"planes: {len(planes)} flat panels cover {float((labels[wall] >= 0).mean()):.0%} of the wall")


if __name__ == "__main__":
    main()
