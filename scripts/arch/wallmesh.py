"""Build a triangulated wall mesh from the outputs of the experiment's wall_build.py.

Inputs (one directory written by wall_build.py):
  camera.json   f, cx, cy in panorama pixels
  depth.npz     depth (metres, DA3METRIC-LARGE estimate)
  facets.npz    side: per-pixel facet id on the wall (-1 = not wall)

Depth is the uncalibrated metric estimate from DA3METRIC-LARGE.
"""
import json
from pathlib import Path

import numpy as np

from wallmask import recover


def _grid_points(y0, y1, x0, x1, max_side=220):
    span = max(y1 - y0, x1 - x0)
    step = max(4, int(np.ceil(span / max_side)))
    return np.arange(x0, x1 + 1, step), np.arange(y0, y1 + 1, step)


def build(wall_dir, max_side=220):
    wall_dir = Path(wall_dir)
    cam = json.loads((wall_dir / "camera.json").read_text())
    f, cx, cy = float(cam["f"]), float(cam["cx"]), float(cam["cy"])
    side = np.load(wall_dir / "facets.npz")["side"]
    depth = np.load(wall_dir / "depth.npz")["depth"].astype(np.float64)
    side = recover(wall_dir, side, depth)
    H, W = side.shape
    wall = side >= 0
    ys, xs = np.nonzero(wall)
    if len(xs) < 100:
        raise SystemExit("壁の画素が見つかりません（wall_build の facets が空）")
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    vx, vy = _grid_points(y0, y1, x0, x1, max_side)

    index = np.full((len(vy), len(vx)), -1, np.int64)
    verts, uvs = [], []
    for j, v in enumerate(vy):
        for i, u in enumerate(vx):
            if wall[v, u] and np.isfinite(depth[v, u]) and depth[v, u] > 1e-3:
                z = depth[v, u]
                verts.append([float((u - cx) * z / f), float(-(v - cy) * z / f), float(z)])
                uvs.append([round((u - x0) / max(1, x1 - x0), 4), round((v - y0) / max(1, y1 - y0), 4)])
                index[j, i] = len(verts) - 1

    tris = []
    for j in range(len(vy) - 1):
        for i in range(len(vx) - 1):
            a, b, d, e = index[j, i], index[j, i + 1], index[j + 1, i], index[j + 1, i + 1]
            if a < 0 or b < 0 or d < 0 or e < 0:
                continue
            zs = [verts[a][2], verts[b][2], verts[d][2], verts[e][2]]
            if max(zs) / max(min(zs), 1e-6) > 1.6:
                continue
            tris.append([int(a), int(b), int(d)])
            tris.append([int(b), int(e), int(d)])
    if not tris:
        raise SystemExit("壁の三角形を作れませんでした")
    verts = np.round(np.array(verts), 4).astype(float).tolist()
    return {
        "vertices": verts,
        "triangles": tris,
        "uv": uvs,
        "box": [x0, y0, x1, y1],
        "camera": {"f": f, "cx": cx, "cy": cy},
        "note": "推定（DA3METRIC-LARGE + wall_build の面）。実測校正前。座標はカメラ原点・メートル、x 右 / y 上 / z 前方。",
    }


def texture(wall_dir, box, out, max_side=2048):
    """Panorama crop for the mesh: holds keep their colour, the wall is grey."""
    import cv2 as c

    from pose import hold_mask

    wall_dir = Path(wall_dir)
    pano = c.imread(str(wall_dir / "pano.jpg"))
    if pano is None:
        return False
    holds = hold_mask(pano, wall_dir)
    holds = c.morphologyEx(holds.astype(np.uint8), c.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    gray = c.cvtColor(c.cvtColor(pano, c.COLOR_BGR2GRAY), c.COLOR_GRAY2BGR).astype(np.float32)
    img = (gray * .55 + np.array([90, 80, 70], np.float32) * .45).astype(np.uint8)  # slate grey
    img[holds] = pano[holds]
    x0, y0, x1, y1 = box
    img = img[y0:y1 + 1, x0:x1 + 1]
    scale = min(1, max_side / max(img.shape[:2]))
    if scale < 1:
        img = c.resize(img, None, fx=scale, fy=scale, interpolation=c.INTER_AREA)
    return c.imwrite(str(out), img, [c.IMWRITE_JPEG_QUALITY, 85])
