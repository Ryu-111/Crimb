"""Quasi-static balance of a climber on the wall.

Units: forces in body weights, lengths in the skeleton's units (y up).
Feet can only push on the wall (inside a friction cone); hands can push or pull
(they grip), up to HAND_MAX body weights each. The residual says how far the
best contact forces are from holding the body still: 0 = balanced.
"""
import numpy as np
from scipy.optimize import least_squares

MU = .8          # friction coefficient, rubber on plywood/resin
HAND_MAX = 1.0   # body weights one hand can hold


def wall_normal(point, depth, f, cx, cy, radius=12):
    """Unit normal of the wall (y up, pointing away from the wall, towards the camera)
    from the depth around the point's projection; None if it cannot be fitted."""
    H, W = depth.shape
    x, y, z = point
    if z <= 0:
        return None
    u, v = int(round(x * f / z + cx)), int(round(-y * f / z + cy))
    if not (0 <= u < W and 0 <= v < H):
        return None
    ys, xs = np.mgrid[max(0, v - radius):min(H, v + radius + 1), max(0, u - radius):min(W, u + radius + 1)]
    d = depth[ys, xs]
    ok = np.isfinite(d) & (d > 0)
    if ok.sum() < 20:
        return None
    P = np.column_stack(((xs[ok] - cx) * d[ok] / f, -(ys[ok] - cy) * d[ok] / f, d[ok]))
    _, _, axes = np.linalg.svd(P - P.mean(0), full_matrices=False)
    n = axes[-1]
    return n if n[2] < 0 else -n


def foothold_normal(wall, up):
    """A foot stands on the top of a hold, not on the wall face: tilt the normal up.
    On a roof (wall facing down) the hold's surface is the wall itself."""
    n = up + .5 * wall
    n /= np.linalg.norm(n)
    return n if n @ wall > 0 else wall


def residual(points, normals, feet, com, up, scale):
    """Smallest unbalance (|force| + |moment| / scale, body weights) the contacts can reach."""
    k = len(points)
    if k == 0:
        return 1.0
    P = np.asarray(points, float) - com
    N = np.array([foothold_normal(n, up) if foot else n for n, foot in zip(normals, feet)], float)

    def res(x):
        F = x.reshape(k, 3)
        out = [F.sum(0) - up, np.cross(P, F).sum(0) / scale]
        for i in range(k):
            fn = F[i] @ N[i]
            ft = np.linalg.norm(F[i] - fn * N[i])
            if feet[i]:
                out.append([min(fn, 0) * 20, max(ft - MU * fn, 0) * 20])
            else:
                out.append([max(np.linalg.norm(F[i]) - HAND_MAX, 0) * 20, 0])
        return np.concatenate(out)

    start = np.concatenate([up / k + n * .2 for n in N])
    sol = least_squares(res, start, method="trf", max_nfev=400)
    F = sol.x.reshape(k, 3)
    return float(np.linalg.norm(F.sum(0) - up) + np.linalg.norm(np.cross(P, F).sum(0)) / scale)
