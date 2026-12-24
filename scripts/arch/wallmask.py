"""Shared wall-mask repair: extend wall facets down to the mat seam.

recover(wall_dir, side, depth=None) returns a new facet-id array. The wall is
only extended (never past a verified seam line) in columns where the wall is
already present; when anything is uncertain the input is returned unchanged.
"""
from pathlib import Path

import cv2 as c
import numpy as np

MAX_GAP = .35      # of image height
MAX_SLOPE_DEG = 6  # "near horizontal"
DEPTH_TOL = .15    # relative depth difference allowed vs. the wall edge
DEPTH_SHARE = .7   # share of gap pixels that must be plausible (holds protrude)
MIN_SUPPORT = .3   # share of the wall's columns that must support the extension
DEPTH_OUTLIER = .45  # relative depth difference never filled over


def _seam_lines(pano, W, H):
    gray = c.cvtColor(pano, c.COLOR_BGR2GRAY)
    edges = c.Canny(c.GaussianBlur(gray, (5, 5), 0), 15, 45)
    lines = c.HoughLinesP(edges, 1, np.pi / 360, 45, minLineLength=.21 * W, maxLineGap=.055 * W)
    out = []
    if lines is None:
        return out
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        if x1 == x2:
            continue
        slope = (y2 - y1) / (x2 - x1)
        if abs(np.degrees(np.arctan(slope))) <= MAX_SLOPE_DEG:
            out.append((min(x1, x2), max(x1, x2), float(slope), float(y1 - slope * x1)))
    return out


def _mat_below(pano, xs, ys):
    """True if the strip just below the line is low saturation and low texture."""
    H, W = pano.shape[:2]
    pad = max(6, int(.08 * H))   # must hold across 8% of the height
    ys0 = np.rint(ys).astype(int) + 3
    if len(xs) == 0 or (ys0 + pad >= H).any() or (ys0 < 0).any():
        return False
    rows = ys0[:, None] + np.arange(pad)[None]
    sat = c.cvtColor(pano, c.COLOR_BGR2HSV)[:, :, 1][rows, xs[:, None]]
    gray = c.GaussianBlur(c.cvtColor(pano, c.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)
    grad = np.abs(c.Sobel(gray, c.CV_32F, 0, 1))[rows, xs[:, None]]
    # sustained: every row of the strip must be low saturation and low texture
    return bool((np.median(sat, axis=1) < 60).all() and (grad.mean(axis=1) < 25).all())


def _mat_cols(pano, xs, ys, blk=24):
    """Per-column mask of local blocks where _mat_below holds."""
    ok = np.zeros(len(xs), bool)
    for i in range(0, len(xs), blk):
        ok[i:i + blk] = _mat_below(pano, xs[i:i + blk], ys[i:i + blk])
    return ok


def recover(wall_dir, side, depth=None):
    wall_dir = Path(wall_dir)
    try:
        pano = c.imread(str(wall_dir / "pano.jpg"))
        if depth is None:
            with np.load(wall_dir / "depth.npz") as data:
                depth = data["depth"]
    except (OSError, ValueError, KeyError):
        return side
    H, W = side.shape
    if pano is None or pano.shape[:2] != (H, W) or depth.shape != (H, W):
        return side
    wall = side >= 0
    cols = np.flatnonzero(wall.sum(0) >= 3)
    if len(cols) < 20:
        return side
    bottom = H - 1 - np.argmax(wall[::-1], axis=0)   # last wall row per column
    main = np.median(bottom[cols])
    seams = []
    for x0, x1, m, b in _seam_lines(pano, W, H):
        lo, hi = max(x0, int(cols.min())), min(x1, int(cols.max()))
        xs = np.arange(lo, hi + 1)
        if len(xs) < .3 * (cols.max() - cols.min() + 1):
            continue
        ys = m * xs + b
        ya = m * cols + b                          # extrapolated over all wall columns
        if not (main < ya.mean() <= main + MAX_GAP * H) or not _mat_below(pano, xs, ys):
            continue
        good = _mat_cols(pano, cols, ya)           # local verification per block
        if good.sum() >= MIN_SUPPORT * len(cols):
            seams.append((ya.mean(), cols[good], ya[good]))
    # A plain wall band also looks like a mat, so try the lowest seam first and
    # keep the first one the wall's depth continues down to.
    for _, xs, ys in sorted(seams, key=lambda t: -t[0]):
        fills = _fills(side, depth, bottom, xs, ys, H)
        if len(fills) >= MIN_SUPPORT * len(cols):
            out = side.copy()
            for x, yb, ye in fills:
                out[yb + 1:ye + 1, x] = side[yb, x]
            return out
    return side


def _fills(side, depth, bottom, xs, ys, H):
    fills = []
    for x, y in zip(xs, ys):
        yb = int(bottom[x])
        ye = int(np.ceil(y)) - 1                # last row strictly above the seam
        gap = ye - yb
        if gap <= 0 or gap > MAX_GAP * H:
            continue
        ref = depth[max(0, yb - 4):yb + 1, x]
        ref = ref[np.isfinite(ref) & (ref > 0)]
        seg = depth[yb + 1:ye + 1, x]
        if len(ref) == 0 or side[yb + 1:ye + 1, x].max() >= 0:
            continue
        rel = np.abs(seg / np.median(ref) - 1)
        if (np.isfinite(rel) & (rel > DEPTH_OUTLIER)).any():   # large outlier: don't fill
            continue
        ok = np.isfinite(seg) & (seg > 0) & (rel <= DEPTH_TOL)
        # continuous local depth: holds may break it, so only a share must agree
        if ok.mean() >= DEPTH_SHARE:
            fills.append((x, yb, ye))
    return fills
