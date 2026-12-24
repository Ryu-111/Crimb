"""Focal length of every frame from the frame-to-reference homographies.

A handheld phone filming a climb mostly turns in place, so each homography is
G = K_ref R K_j^-1 with K = [[f, 0, cx], [0, f, cy], [0, 0, 1]] (square pixels,
centred principal point). For the right focal lengths K_ref^-1 G K_j is a
rotation; we search the reference focal length that makes every frame closest
to one, each frame with its own focal length (zoom). Frames that barely turned
carry no information about f and are left out of the search.
"""

import numpy as np

F_MIN, F_MAX = 500., 6000.


def _K(f, cx, cy):
    return np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.]])


def _err(G, f_ref, f_j, cx, cy):
    M = np.linalg.inv(_K(f_ref, cx, cy)) @ G @ _K(f_j, cx, cy)
    s = np.linalg.svd(M, compute_uv=False)
    return np.log(s[0] / s[2])          # 0 for a scaled rotation


def _best_fj(G, f_ref, cx, cy):
    # the homography's own scale is a good start: zoom ratio ~ sqrt(det) of the affine part
    grid = np.exp(np.linspace(np.log(F_MIN), np.log(F_MAX), 60))
    errs = [_err(G, f_ref, g, cx, cy) for g in grid]
    k = int(np.argmin(errs))
    lo, hi = grid[max(0, k - 1)], grid[min(len(grid) - 1, k + 1)]
    for _ in range(30):                  # golden-section refine
        a, b = lo + .382 * (hi - lo), lo + .618 * (hi - lo)
        if _err(G, f_ref, a, cx, cy) < _err(G, f_ref, b, cx, cy):
            hi = b
        else:
            lo = a
    f = (lo + hi) / 2
    return f, _err(G, f_ref, f, cx, cy)


def _turn(G, cx, cy):
    """Rough rotation of a frame in pixels: how far the image centre moves."""
    p = G @ [cx, cy, 1.]
    return float(np.hypot(p[0] / p[2] - cx, p[1] / p[2] - cy))


def calibrate(homographies, size, f_default):
    """homographies: frame -> reference image pixels. size: (w, h) of the frames.
    Returns (f_ref, f_frames, info). Falls back to f_default when the motion does
    not constrain f (no turning) or no focal length explains the homographies."""
    w, h = size
    cx, cy = w / 2, h / 2
    Gs = [G / np.cbrt(np.linalg.det(G)) for G in homographies]
    turns = np.array([_turn(G, cx, cy) for G in Gs])
    use = [G for G, t in zip(Gs, turns) if t > .08 * max(w, h)]
    info = {"frames_used": len(use), "default": f_default}
    if len(use) < 5:
        info["reason"] = "too little camera rotation"
        return f_default, None, info
    grid = np.exp(np.linspace(np.log(F_MIN), np.log(F_MAX), 80))
    cost = [np.median([_best_fj(G, g, cx, cy)[1] for G in use]) for g in grid]
    k = int(np.argmin(cost))
    f_ref = float(grid[k])
    info["residual"] = float(cost[k])
    # a sharp minimum means f is observable; a flat curve means it is not
    info["contrast"] = float(np.median(cost) / max(cost[k], 1e-9))
    if cost[k] > .05 or info["contrast"] < 1.5:
        info["reason"] = "focal length not observable"
        return f_default, None, info
    f_frames = [_best_fj(G, f_ref, cx, cy)[0] for G in Gs]
    return f_ref, f_frames, info
