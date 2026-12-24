"""Piecewise-planar wall depth.

Climbing walls and the big volumes bolted on them are flat plywood panels, so the
wall is a union of planes with small holds sticking out. The monocular depth is
bumpy; where a plane explains it, replace it with the plane's depth along each
pixel's camera ray. Holds (and anything no plane explains) keep their depth.
"""
import cv2 as c
import numpy as np


def _points(depth, f, cx, cy, ys, xs):
    z = depth[ys, xs]
    return np.column_stack(((xs - cx) * z / f, (ys - cy) * z / f, z))


def _fit(P):
    m = P.mean(0)
    n = np.linalg.svd(P - m, full_matrices=False)[2][-1]
    if n[2] < 0:
        n = -n
    return n, float(n @ m)


def planar_depth(depth, facets, f, cx, cy, *, tol=.02, min_frac=.01, max_planes=12, seed=0):
    """Returns (planar depth, plane label per pixel or -1, [(normal, d)] with n·X = d)."""
    H, W = depth.shape
    rng = np.random.default_rng(seed)
    step = max(1, max(H, W) // 300)
    gy, gx = np.mgrid[0:H:step, 0:W:step]
    known = np.isfinite(depth[gy, gx]) & (depth[gy, gx] > 0) & (facets[gy, gx] >= 0)
    total = int(known.sum())
    planar = depth.astype(np.float32).copy()
    labels = np.full((H, W), -1, np.int32)
    planes = []
    resid = np.full((H, W), np.inf, np.float32)
    if total < 50:
        return planar, labels, planes
    yy, xx = np.mgrid[0:H, 0:W]
    for facet in np.unique(facets[gy, gx][known]):
        pool = known & (facets[gy, gx] == facet)
        mine = []
        while len(planes) < max_planes and pool.sum() >= min_frac * total:
            ys, xs = gy[pool], gx[pool]
            P = _points(depth, f, cx, cy, ys, xs)
            best = None
            for _ in range(200):
                n, d = _fit(P[rng.choice(len(P), 3, replace=False)])
                inl = np.abs(P @ n - d) <= tol * P[:, 2]
                if best is None or inl.sum() > best.sum():
                    best = inl
            n, d = _fit(P[best])
            inl = np.abs(P @ n - d) <= tol * P[:, 2]
            grid = np.zeros(gy.shape, np.uint8)
            grid[ys[inl] // step, xs[inl] // step] = 1
            count, comp = c.connectedComponents(grid, connectivity=8)
            if count < 2:
                break
            sizes = np.bincount(comp.ravel())[1:]
            keep = comp == 1 + int(np.argmax(sizes))
            if keep.sum() < min_frac * total:
                break
            n, d = _fit(_points(depth, f, cx, cy, gy[keep], gx[keep]))
            mine.append(len(planes))
            planes.append((n, d))
            pool &= ~keep
        # label full resolution: nearest of this facet's planes within tolerance
        sel = (facets == facet) & np.isfinite(depth) & (depth > 0)
        if not mine or not sel.any():
            continue
        z = depth[sel]
        ray = np.column_stack(((xx[sel] - cx) / f, (yy[sel] - cy) / f, np.ones(sel.sum())))
        best_r = np.full(len(z), np.inf)
        best_k = np.full(len(z), -1)
        best_z = z.copy()
        for k in mine:
            n, d = planes[k]
            dn = ray @ n
            ok = np.abs(dn) > 1e-3
            zp = np.where(ok, d / np.where(ok, dn, 1), np.nan)
            r = np.abs(z - zp) / z
            # a hold sticking out towards the camera keeps its own depth
            better = ok & (zp > 0) & (r <= tol) & (r < best_r)
            best_r[better], best_k[better], best_z[better] = r[better], k, zp[better]
        labels[sel] = best_k
        planar[sel] = best_z
        resid[sel] = best_r
    # Pixels no plane explains (holds, bulges) keep their shape but follow the
    # correction of the planes around them; near the tolerance the snap fades out,
    # so the surface has no step at a hold's edge.
    wallpx = (facets >= 0) & np.isfinite(depth) & (depth > 0)
    fit = wallpx & (labels >= 0)
    if fit.any():
        raw = np.where(wallpx, depth, 0).astype(np.float32)
        corr = np.where(fit, planar / np.where(fit, raw, 1) - 1, 0).astype(np.float32)
        sigma = max(H, W) / 60
        num = c.GaussianBlur(corr, (0, 0), sigma)
        den = c.GaussianBlur(fit.astype(np.float32), (0, 0), sigma)
        follow = raw * (1 + np.where(den > 1e-3, num / np.maximum(den, 1e-3), 0))
        w = np.clip((tol - resid) / (tol / 2), 0, 1)
        planar[wallpx] = (w * planar + (1 - w) * follow)[wallpx]
        # labels split where the residuals cross, not at the planes' intersection:
        # smooth a narrow band along every label change
        lab = labels.astype(np.float32)
        edge = (c.dilate(lab, np.ones((3, 3))) != c.erode(lab, np.ones((3, 3)))) & wallpx
        band = c.dilate(edge.astype(np.uint8), np.ones((9, 9))) > 0
        filled = np.where(wallpx, planar, 0).astype(np.float32)
        weight = c.GaussianBlur(wallpx.astype(np.float32), (0, 0), 3)
        smooth = c.GaussianBlur(filled, (0, 0), 3) / np.maximum(weight, 1e-6)
        planar[band & wallpx] = smooth[band & wallpx]
    return planar, labels, planes
