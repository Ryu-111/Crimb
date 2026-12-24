import cv2 as c
import numpy as np

try:
    _sift_create = c.SIFT_create
except AttributeError:
    _sift_create = c.xfeatures2d.SIFT_create

_RATIO = 0.72
_MIN_MATCHES = 8
_MIN_INLIERS = 24
_RANSAC = 3.0
_MIN_ZOOM = 0.33
_MAX_ZOOM = 3.0
_MIN_EDGE = 0.2
_MAX_EDGE = 5.0
_SPREAD_FRAC = 0.25
_MIN_CELLS = 4
_MAX_HOPS = 3
_NEIGHBORS = 4

_cache = {"frames": None, "masks": None, "features": None, "pairs": {}}


def _gray(image):
    return image if image.ndim == 2 else c.cvtColor(image, c.COLOR_BGR2GRAY)


def _corners(shape):
    h, w = shape[:2]
    return np.float32([[0, 0], [w, 0], [w, h], [0, h]])


def _index(des):
    flann = c.FlannBasedMatcher(dict(algorithm=1, trees=5), dict(checks=48))
    if des is not None and len(des) >= 2:
        flann.add([des.astype(np.float32)])
        flann.train()
        return flann
    return None


def _features(image, mask=None):
    gray = _gray(image)
    valid = None
    if mask is not None:
        m = mask if mask.ndim == 2 else mask.max(axis=2)
        valid = np.where(m > 127, 0, 255).astype(np.uint8)
        if valid.shape != gray.shape[:2]:
            valid = c.resize(valid, (gray.shape[1], gray.shape[0]), interpolation=c.INTER_NEAREST)
    kp, des = _sift_create(nfeatures=5000).detectAndCompute(gray, valid)
    pts = np.float32([k.pt for k in kp]) if kp else np.zeros((0, 2), np.float32)
    if des is not None:
        des = des.astype(np.float32)
    return {"pts": pts, "des": des, "shape": gray.shape,
            "corners": _corners(gray.shape), "index": _index(des)}


def _query(index, des):
    if index is None or des is None or len(des) < 2:
        return [], []
    pairs = index.knnMatch(des, k=2)
    q, t = [], []
    for pair in pairs:
        if len(pair) == 2 and pair[0].distance < _RATIO * pair[1].distance:
            q.append(pair[0].queryIdx)
            t.append(pair[0].trainIdx)
    return q, t


def _poly_area(pts):
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _spread(pts, shape):
    if len(pts) < _MIN_INLIERS:
        return False
    h, w = shape[:2]
    xs, ys = pts[:, 0], pts[:, 1]
    if xs.max() - xs.min() < _SPREAD_FRAC * w or ys.max() - ys.min() < _SPREAD_FRAC * h:
        return False
    gx = np.clip((xs * 3 / max(w, 1)).astype(int), 0, 2)
    gy = np.clip((ys * 3 / max(h, 1)).astype(int), 0, 2)
    return len(set(zip(gx.tolist(), gy.tolist()))) >= _MIN_CELLS


def _warp_ok(H, corners, ref_shape):
    if H is None or not np.isfinite(H).all():
        return False
    hom = np.hstack([corners, np.ones((4, 1), np.float32)])
    p = (H @ hom.T).T
    if not np.isfinite(p).all() or (p[:, 2] <= 1e-6).any():
        return False
    xy = p[:, :2] / p[:, 2:3]
    area = abs(_poly_area(xy))
    base = abs(_poly_area(corners))
    if base < 1e-6 or area < 1e-6:
        return False
    zoom = (area / base) ** 0.5
    if not (_MIN_ZOOM <= zoom <= _MAX_ZOOM):
        return False
    edges = np.linalg.norm(np.roll(xy, -1, axis=0) - xy, axis=1)
    base_edges = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    if (edges < 1e-6).any() or (base_edges < 1e-6).any():
        return False
    ratio = edges / base_edges
    if ratio.min() < _MIN_EDGE or ratio.max() > _MAX_EDGE:
        return False
    a = np.roll(xy, -1, axis=0) - xy
    b = np.roll(xy, -2, axis=0) - np.roll(xy, -1, axis=0)
    det = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    if not (det > 0).all():
        return False
    rh, rw = ref_shape[:2]
    center = xy.mean(0)
    return abs(center[0] - rw / 2) <= 3 * rw and abs(center[1] - rh / 2) <= 3 * rh


def _normalize(H):
    if H is None or not np.isfinite(H).all():
        return None
    scale = H[2, 2]
    if abs(scale) < 1e-9:
        return None
    out = H / scale
    return out if np.isfinite(out).all() else None


def _solve(src, dst, feat, ref_shape):
    if len(src) < _MIN_MATCHES:
        return None
    H, inliers = c.findHomography(src, dst, c.RANSAC, _RANSAC)
    if H is None or inliers is None or int(inliers.sum()) < _MIN_INLIERS or inliers.sum() < 0.25 * len(src):
        return None
    H = _normalize(H)
    if H is None or not _spread(src[inliers.ravel() > 0], feat["shape"]):
        return None
    return H if _warp_ok(H, feat["corners"], ref_shape) else None


def _prepare(frames, masks):
    cache = _cache
    if (cache["features"] is not None and cache["frames"] is frames
            and cache["masks"] is masks and len(cache["features"]) == len(frames)):
        return
    feats = []
    for i, frame in enumerate(frames):
        mask = masks[i] if masks is not None and i < len(masks) else None
        feats.append(_features(frame, mask))
    cache["frames"] = frames
    cache["masks"] = masks
    cache["features"] = feats
    cache["pairs"] = {}


def _pair_homography(i, j):
    pairs = _cache["pairs"]
    key = (i, j)
    if key not in pairs:
        fi, fj = _cache["features"][i], _cache["features"][j]
        q, t = _query(fj["index"], fi["des"])
        pairs[key] = (_solve(fi["pts"][q], fj["pts"][t], fi, fj["shape"])
                      if len(q) >= _MIN_MATCHES else None)
    return pairs[key]


def _chain(Hj, Hij, corners, ref_shape):
    H = _normalize(Hj @ Hij)
    return H if H is not None and _warp_ok(H, corners, ref_shape) else None


def register(frames, masks, ref):
    n = len(frames)
    _prepare(frames, masks)
    ref_feat = _cache["features"][ref]
    if ref_feat["des"] is None or len(ref_feat["des"]) < 2:
        return [None] * n

    ref_shape = ref_feat["shape"]
    homographies = [None] * n
    homographies[ref] = np.eye(3, dtype=np.float32)
    for i, feat in enumerate(_cache["features"]):
        if i == ref:
            continue
        q, t = _query(ref_feat["index"], feat["des"])
        if len(q) >= _MIN_MATCHES:
            homographies[i] = _solve(feat["pts"][q], ref_feat["pts"][t], feat, ref_shape)

    failed = [i for i in range(n) if homographies[i] is None]
    for hop in range(_MAX_HOPS):
        if not failed:
            break
        registered = [j for j in range(n) if homographies[j] is not None]
        still = []
        for i in failed:
            chained = None
            for j in sorted(registered, key=lambda k: abs(i - k))[:_NEIGHBORS * (hop + 1)]:
                Hij = _pair_homography(i, j)
                if Hij is not None:
                    chained = _chain(homographies[j], Hij,
                                     _cache["features"][i]["corners"], ref_shape)
                    if chained is not None:
                        break
            if chained is None:
                still.append(i)
            else:
                homographies[i] = chained
        failed = still
    return homographies
