"""Pose -> per-frame wall registration -> 2D contact -> form advice.

This reuses the experiment's approach (track.py / extract_body.py /
movie.py / contacts.py / diagnose.py) but is parameterised for any video and
any wall built by wall_build.py. All numbers in the advice come from these
measurements on the actual video; nothing is hard-coded per wall.

Limitations (reported by analyze.py):
  - Elbow angles are measured on the panorama projection (2D), not the fused 3D
    body that diagnose.py uses.
  - "Loaded hand" is approximated by contact (hand on a coloured hold) while the
    hips are still, because the load stages need a route colour.
"""
import json
from pathlib import Path

import cv2 as c
import numpy as np
from support_load import add_support_loads
from wallmask import recover

TARGET_FPS = 15
STRIDE = 2
PANO_W, PANO_H = 1252, 850   # panorama resized for the optical-flow registration
FRAME_W, FRAME_H = 540, 960  # frame resized for registration / landmark space


def save_wall_bones(wall_dir, uv, visibility, fps, path, world=None, height_cm=None):
    from scipy.ndimage import distance_transform_edt

    camera = json.loads((wall_dir / "camera.json").read_text())
    with np.load(wall_dir / "depth.npz") as data:
        depth = data["depth"]
    with np.load(wall_dir / "facets.npz") as data:
        facets = recover(wall_dir, data["side"], depth)
    valid = (facets >= 0) & np.isfinite(depth) & (depth > 0)
    if not valid.any():
        return
    distance, nearest = distance_transform_edt(~valid, return_indices=True)
    height, width = depth.shape
    frames = []
    fitted_flags = []
    f, cx, cy = (camera[key] for key in ("f", "cx", "cy"))
    intrinsics = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]], float)
    for i, (points, confidence) in enumerate(zip(uv, visibility)):
        if world is not None and height_cm is not None:
            fitted = fit_body(points, confidence, world[i], height_cm, intrinsics)
            if fitted is not None:
                fitted[:, 1] *= -1
                frames.append([point.round(4).tolist() if score >= .5 else None
                               for point, score in zip(fitted, confidence)])
                fitted_flags.append(True)
                continue
        fitted_flags.append(False)
        frame = []
        for (x, y), strength in zip(points, confidence):
            if strength < .5 or not (0 <= x < width and 0 <= y < height):
                frame.append(None)
                continue
            u, v = int(x), int(y)
            if distance[v, u] > 80:
                frame.append(None)
                continue
            row, column = nearest[:, v, u]
            z = float(depth[row, column]) * .985
            f = camera["f"]
            frame.append([round((float(x) - camera["cx"]) * z / f, 4),
                          round((camera["cy"] - float(y)) * z / f, 4), round(z, 4)])
        frames.append(frame)
    data = {"fps": fps, "frames": frames}
    if world is not None and height_cm is not None:
        reason = None
        if not any(fitted_flags):
            reason = "身長フィットが成立したフレームがありません"
        elif not calibrate_wall_bones(data, wall_dir, fitted_flags):
            reason = "壁の較正に失敗しました"
        if reason:
            print(f"3D骨格を出力しません（{reason}）。{len(uv)}フレームを空にしました")
            data["frames"] = [[None] * 33 for _ in range(len(uv))]
            data["hipDistanceM"] = [None] * len(uv)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")))
    temp.replace(path)


def save_contacts(path, wall_dir, transforms, on, points):
    """Each contact stores normalized video xy and wall xyz, in limb order."""
    if not path.exists():
        return
    data = json.loads(path.read_text())
    if len(data["frames"]) != len(on):
        raise ValueError("Contact and bone frame counts differ")
    camera = json.loads((wall_dir / "camera.json").read_text())
    with np.load(wall_dir / "depth.npz") as values:
        depth = values["depth"]
    contacts = []
    for matrix, active, positions in zip(transforms, on, points):
        frame = [None] * 4
        if active.any() and abs(np.linalg.det(matrix)) > 1e-12:
            inverse = np.linalg.inv(matrix)
            for limb in np.flatnonzero(active):
                u, v = np.rint(positions[limb]).astype(int)
                x, y, w = inverse @ [u, v, 1]
                if abs(w) < 1e-9:
                    continue
                xy = [x / w / FRAME_W, y / w / FRAME_H]
                if not all(0 <= value <= 1 for value in xy):
                    continue
                z = float(depth[v, u])
                xyz = None
                if np.isfinite(z) and z > 0:
                    xyz = [(u - camera["cx"]) * z / camera["f"],
                           (camera["cy"] - v) * z / camera["f"], z]
                frame[limb] = {"video": xy, "wall": xyz}
        contacts.append(frame)
    data["contacts"] = contacts
    scale = data.get("depthScale")
    if scale:
        refine_frames(data, wall_dir, depth, camera, scale)
    add_support_loads(data)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")))
    temp.replace(path)


def refine_frames(data, wall_dir, depth, camera, scale):
    """Tie the skeleton to the wall, the contacts and time; then redo hip distance."""
    from bones3d import refine

    facets = recover(wall_dir, np.load(wall_dir / "facets.npz")["side"], depth)
    f, cx, cy = (camera[key] for key in ("f", "cx", "cy"))
    up = (0., 1., 0.)
    geometry = wall_dir / "geometry.json"
    if geometry.exists():  # gravity from the floor plane (camera coords, y down) -> y up
        down = json.loads(geometry.read_text())["models"][0]["down"]
        up = (-down[0], down[1], -down[2])
    frames, data["contacts"] = refine(data["frames"], data["contacts"], depth, facets, f, cx, cy, up)
    intrinsics = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]], float)
    distance = [None] * len(frames)
    for i, frame in enumerate(frames):
        if frame[23] is None or frame[24] is None:
            continue
        hip = (np.array(frame[23]) + np.array(frame[24])) / 2 * scale
        hip[1] *= -1
        distance[i] = hip_wall_distance(hip, depth * scale, facets, intrinsics)
    # The pose is already smoothed and filled; a jumpy distance only blanks the distance.
    reject_jumps(distance, [[None] * len(frame) for frame in frames])
    data["frames"], data["hipDistanceM"] = frames, distance


def local_scale(samples, i, scale):
    if not samples[i]:
        return None

    vals = [v for row in samples[max(0, i-2):i+3] for v in row]

    if len(vals) < 3:
        return None

    m = float(np.median(vals))

    if abs(m / scale - 1) > 0.2 or np.median(np.abs(np.array(vals) - m)) > 0.05 * m:
        return None

    return m


def reject_jumps(distance, frames):
    original = distance.copy()
    for i, value in enumerate(original):
        if value is None:
            continue
        values = [x for x in original[max(0,i-2):i+3] if x is not None and 0 <= x <= 1.0]
        if value > 1.0 or (len(values) >= 3 and abs(value - np.median(values)) > 0.15):
            distance[i] = None
            frames[i] = [None] * len(frames[i])
    reject_discontinuities(distance, frames)


def reject_discontinuities(distance, frames):
    original = list(distance)
    remove = set()
    for i in range(len(original) - 1):
        a, b = original[i], original[i + 1]
        if a is not None and b is not None and abs(b - a) > 0.20 + 1e-9:
            remove.update((i, i + 1))
    for i in remove:
        distance[i] = None
        frames[i] = [None] * len(frames[i])


def calibrate_wall_bones(data, wall_dir, fitted_flags=None):
    camera = json.loads((wall_dir / "camera.json").read_text())
    with np.load(wall_dir / "depth.npz") as values:
        depth = values["depth"]
    with np.load(wall_dir / "facets.npz") as values:
        facets = recover(wall_dir, values["side"], depth)
    f, cx, cy = (camera[key] for key in ("f", "cx", "cy"))
    intrinsics = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]], float)
    frames = data["frames"]
    xyz = np.array([[p if p is not None else [0, 0, 0] for p in frame] for frame in frames])
    uv = xyz[:, :, :2] * [f, -f] / np.maximum(xyz[:, :, 2:], 1e-6) + [cx, cy]
    visibility = (xyz[:, :, 2] > 0).astype(float)
    lm = np.concatenate((uv, visibility[:, :, None]), axis=2)
    pano = c.imread(str(wall_dir / "pano.jpg"))
    on, _, contact_points = contact(pano, uv, lm, wall_dir)
    h, w = depth.shape
    ratios = []
    samples = [[] for _ in frames]
    for i, frame in enumerate(xyz):
        if fitted_flags is not None and not fitted_flags[i]:
            continue
        for k, joint in enumerate([19, 20, 31, 32]):
            if not on[i, k] or frame[joint, 2] <= 0:
                continue
            x, y = np.rint(contact_points[i, k]).astype(int)
            if 0 <= x < w and 0 <= y < h and facets[y, x] >= 0 and depth[y, x] > 0:
                ratio = frame[joint, 2] / depth[y, x]
                # 旧出力の壁への投影点は身長による較正に使わない。
                if fitted_flags is not None or abs(ratio - .985) > .08:
                    ratios.append(ratio)
                    samples[i].append(ratio)
    distance = [None] * len(frames)
    if len(ratios) >= max(8, round(data["fps"])):
        scale = float(np.median(ratios))
        data["depthScale"] = scale
        spread = float(np.median(np.abs(np.asarray(ratios) - scale)))
        if .5 <= scale <= 2.5 and spread / scale <= .20:
            scaled_depth = depth * scale
            for i, frame in enumerate(xyz):
                if fitted_flags is not None and not fitted_flags[i]:
                    continue
                local = local_scale(samples, i, scale)
                if local is not None:
                    frame = frame * (scale/local)
                if not (frame[[23, 24], 2] > 0).all():
                    # No hip distance, but a valid fitted pose must still be in wall depth units.
                    if fitted_flags is not None:
                        frames[i] = [(point / scale).round(4).tolist() if point[2] > 0 else None for point in frame]
                    continue
                hip = frame[[23, 24]].mean(axis=0)
                x, y = np.rint(hip[:2] * [f, -f] / hip[2] + [cx, cy]).astype(int)
                if fitted_flags is None and (0 <= x < w and 0 <= y < h and abs(hip[2] / max(depth[y, x], .001) - .985) < .08):
                    continue
                hip[1] *= -1
                distance[i] = hip_wall_distance(hip, scaled_depth, facets, intrinsics)
                frames[i] = [(point / scale).round(4).tolist() if point[2] > 0 else None for point in frame]
    reject_jumps(distance, frames)

    if fitted_flags is not None:
        for i, flag in enumerate(fitted_flags):
            if not flag:
                frames[i] = [None] * len(frames[i])
    data["hipDistanceM"] = distance
    return any(value is not None for value in distance)


def fit_body(points, confidence, world, height_cm, intrinsics):
    joints = np.array([11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28])
    reliable = (confidence[joints] >= .65) & np.isfinite(world[joints]).all(axis=1)
    if not reliable[[0, 1, 6, 7]].all() or reliable.sum() < 8:
        return None
    legs = []
    for hip, knee, ankle in [(23, 25, 27), (24, 26, 28)]:
        if (confidence[[hip, knee, ankle]] >= .65).all():
            legs.append(np.linalg.norm(world[hip] - world[knee]) + np.linalg.norm(world[knee] - world[ankle]))
    torso = np.linalg.norm(world[[11, 12]].mean(axis=0) - world[[23, 24]].mean(axis=0))
    if not legs or not np.isfinite(torso + sum(legs)) or torso + min(legs) < .2:
        return None
    # 胴と脚の骨長を身長の約77%とみなす体格の近似。
    model = world.astype(float) * (.77 * height_cm / 100 / (torso + np.median(legs)))
    selected = joints[reliable]
    obj, img = model[selected], np.ascontiguousarray(points[selected], dtype=float)
    ok, rotation, translation = c.solvePnP(obj, img, intrinsics, None, flags=c.SOLVEPNP_SQPNP)
    if not ok:
        return None
    reprojection = c.projectPoints(obj, rotation, translation, intrinsics, None)[0][:, 0]
    if np.mean(np.linalg.norm(reprojection - img, axis=1)) > 12:
        return None
    fitted = model @ c.Rodrigues(rotation)[0].T + translation.ravel()
    return fitted if np.isfinite(fitted).all() and (fitted[:, 2] > 0).all() else None


def hip_wall_distance(hip, depth, facets, intrinsics):
    f, cx, cy = intrinsics[0, 0], intrinsics[0, 2], intrinsics[1, 2]
    u, v = np.rint(hip[:2] * f / hip[2] + [cx, cy]).astype(int)
    height, width = depth.shape
    if not (0 <= u < width and 0 <= v < height) or facets[v, u] < 0:
        return None
    x0, y0 = max(0, u - 24), max(0, v - 24)
    region = np.s_[y0:v + 25, x0:u + 25]
    patch = depth[region]
    mask = (facets[region] == facets[v, u]) & np.isfinite(patch) & (patch > 0)
    if mask.sum() < 100:
        return None
    y, x = np.nonzero(mask)
    z = patch[mask]
    points = np.column_stack(((x + x0 - cx) * z / f, (y + y0 - cy) * z / f, z))
    center = np.median(points, axis=0)
    _, _, axes = np.linalg.svd(points - center, full_matrices=False)
    normal = axes[-1]
    if np.median(np.abs((points - center) @ normal)) > .04:
        return None
    gap = float((hip - center) @ normal) * (1 if normal @ center < 0 else -1)
    return round(gap, 3) if 0 <= gap <= 2 else None


def save_track(video, lm, fps, path):
    capture = c.VideoCapture(str(video))
    try:
        ok, frame = capture.read()
    finally:
        capture.release()
    if not ok:
        raise ValueError("動画の寸法を取得できません")
    height, width = frame.shape[:2]
    frames = [
        {"t": i / fps, "lm": [
            {"x": round(float(x) / FRAME_W, 5), "y": round(float(y) / FRAME_H, 5),
             "v": round(float(visibility), 3)}
            for x, y, visibility in points[:, :3]
        ] if (points[:, 2] >= .5).any() else None}
        for i, points in enumerate(lm)
    ]
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"fps": fps, "width": width, "height": height, "frames": frames},
                               allow_nan=False, separators=(",", ":")))
    temp.replace(path)


def _ort_session(yolo_path):
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = 4
    return ort.InferenceSession(str(yolo_path), o, providers=["CPUExecutionProvider"])


def _mediapipe(task_path):
    import mediapipe as mp

    opts = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(task_path)),
        min_pose_detection_confidence=0.25,
    )
    return mp, mp.tasks.vision.PoseLandmarker.create_from_options(opts)


def _frames(video):
    v = c.VideoCapture(str(video))
    if not v.isOpened():
        raise SystemExit(f"動画を開けません: {video}")
    try:
        while True:
            ok, f = v.read()
            if not ok:
                break
            yield f
            for _ in range(STRIDE - 1):
                v.grab()
    finally:
        v.release()


def configure_sampling(video):
    global STRIDE
    capture = c.VideoCapture(str(video))
    try:
        fps = capture.get(c.CAP_PROP_FPS)
        if not np.isfinite(fps) or not 0 < fps <= 240:
            raise ValueError("動画のフレームレートを取得できません")
        STRIDE = max(1, round(fps / TARGET_FPS))
        return fps / STRIDE
    finally:
        capture.release()


def track(video, yolo_path, log=print):
    sess = _ort_session(yolo_path)
    name = sess.get_inputs()[0].name
    rows = []
    for f in _frames(video):
        x = c.resize(f, (384, 672))[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        y = sess.run(None, {name: x})[0][0].T
        rows.append(y[y[:, 4].argmax()])
        if len(rows) % 400 == 0:
            log(f"== pose track {len(rows)}")
    if len(rows) < 10:
        raise SystemExit("フレームが少なすぎます")
    return np.asarray(rows, np.float32)


def landmarks(video, tracks, task_path, log=print):
    mp, model = _mediapipe(task_path)
    out = np.full((len(tracks), 33, 6), np.nan, np.float32)
    for i, (f, row) in enumerate(zip(_frames(video), tracks)):
        H, W = f.shape[:2]
        x, y, w, h = row[:4] * [W / 384, H / 672, W / 384, H / 672]
        size = round(max(w, h) * 1.45)
        A = np.float32([[size / 512, 0, x - size / 2], [0, size / 512, y - size / 2]])
        crop = c.warpAffine(f, A, (512, 512), flags=c.WARP_INVERSE_MAP | c.INTER_LINEAR)
        res = model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=c.cvtColor(crop, c.COLOR_BGR2RGB)))
        if res.pose_landmarks:
            for j, p in enumerate(res.pose_landmarks[0]):
                world = res.pose_world_landmarks[0][j] if res.pose_world_landmarks else None
                out[i, j] = [
                    (p.x * size + A[0, 2]) * FRAME_W / W,
                    (p.y * size + A[1, 2]) * FRAME_H / H,
                    p.visibility,
                    world.x if world else np.nan,
                    world.y if world else np.nan,
                    world.z if world else np.nan,
                ]
        if i % 200 == 0:
            log(f"== pose landmarks {i}")
    # interpolate missing landmark positions over time (same idea as fuse.py)
    for j in range(33):
        keep = np.isfinite(out[:, j, 0])
        if keep.sum() < 2:
            out[:, j, :3] = 0
            continue
        for k in range(2):
            out[~keep, j, k] = np.interp(np.flatnonzero(~keep), np.flatnonzero(keep), out[keep, j, k])
        out[~keep, j, 2] = 0
    return out


def register(video, tracks, wall_dir, log=print):
    """Per-frame homography 540x960 frame -> panorama, following movie.py."""
    pano = c.imread(str(Path(wall_dir) / "pano.jpg"))
    height, width = pano.shape[:2]
    scale = min(1., (PANO_W * PANO_H / (width * height)) ** .5)
    work_w, work_h = round(width * scale), round(height * scale)
    ref = c.cvtColor(c.resize(pano, (work_w, work_h)), c.COLOR_BGR2GRAY)
    to_work = np.diag([work_w / width, work_h / height, 1.0])
    to_full = np.linalg.inv(to_work)
    padded_w, padded_h = max(work_w, FRAME_W), max(work_h, FRAME_H)
    with np.load(Path(wall_dir) / "transforms.npz") as transforms:
        ids, hs = transforms["ids"], transforms["hs"]
        x0, y0 = transforms["origin"]
    if len(ids) < 2:
        raise SystemExit("transforms.npz のコマが足りません")
    points = c.goodFeaturesToTrack(ref, 1300, 0.005, 15)
    if points is None:
        raise ValueError("壁の特徴点を確認できません")
    points = points.reshape(-1, 2)
    target = c.copyMakeBorder(ref, 0, padded_h - work_h, 0, padded_w - work_w, c.BORDER_CONSTANT)

    try:
        sift = c.SIFT_create(nfeatures=3500)
    except AttributeError:
        try:
            sift = c.xfeatures2d.SIFT_create(nfeatures=3500)
        except AttributeError:
            sift = None
    kp_ref, des_ref = sift.detectAndCompute(ref, None) if sift is not None else ((), None)
    matcher = c.BFMatcher(c.NORM_L2) if sift is not None else None
    frame_corners = np.float32([[0, 0], [FRAME_W, 0], [FRAME_W, FRAME_H], [0, FRAME_H]])

    def valid_warp(H):
        if H is None or H.shape != (3, 3) or not np.isfinite(H).all():
            return False
        if np.linalg.det(H[:2, :2]) <= 0:
            return False
        quad = c.perspectiveTransform(frame_corners.reshape(-1, 1, 2), H).reshape(-1, 2)
        if not np.isfinite(quad).all():
            return False
        if (quad[:, 0] < -work_w).any() or (quad[:, 0] > 2 * work_w).any():
            return False
        if (quad[:, 1] < -work_h).any() or (quad[:, 1] > 2 * work_h).any():
            return False
        edges = np.roll(quad, -1, axis=0) - quad
        if (np.linalg.norm(edges, axis=1) < 1).any():
            return False
        cross = edges[:, 0] * np.roll(edges[:, 1], -1) - edges[:, 1] * np.roll(edges[:, 0], -1)
        area = .5 * abs(float(quad[:, 0] @ np.roll(quad[:, 1], -1) - quad[:, 1] @ np.roll(quad[:, 0], -1)))
        if area < .04 * FRAME_W * FRAME_H:
            return False
        return bool((cross > 1e-3).all() or (cross < -1e-3).all())

    def recover_sift(gray):
        if sift is None or des_ref is None or len(kp_ref) < 4:
            return None
        kp, des = sift.detectAndCompute(gray, None)
        if des is None or len(kp) < 4:
            return None
        pairs = matcher.knnMatch(des, des_ref, k=2)
        good = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < .75 * pair[1].distance]
        if len(good) < 8:
            return None
        src = np.float32([kp[m.queryIdx].pt for m in good])
        dst = np.float32([kp_ref[m.trainIdx].pt for m in good])
        cand, inl = c.findHomography(src, dst, c.RANSAC, 5.0)
        if cand is None or inl is None or inl.sum() < 16:
            return None
        inliers = src[inl.ravel().astype(bool)]
        span = inliers.max(axis=0) - inliers.min(axis=0)
        if span[0] < .25 * FRAME_W or span[1] < .25 * FRAME_H:
            return None
        return cand if valid_warp(cand) else None

    out = np.tile(np.eye(3), (len(tracks), 1, 1))
    for i, (f, row) in enumerate(zip(_frames(video), tracks)):
        g = c.resize(f, (FRAME_W, FRAME_H))
        gray = c.cvtColor(g, c.COLOR_BGR2GRAY)
        wall_w, wall_h = (900, 1600) if f.shape[0] >= f.shape[1] else (1600, 900)
        idx = np.clip(np.searchsorted(ids, i * STRIDE), 1, len(ids) - 1)
        t = np.clip((i * STRIDE - ids[idx - 1]) / max(ids[idx] - ids[idx - 1], 1), 0, 1)
        H = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ ((1 - t) * hs[idx - 1] + t * hs[idx])
        H = to_work @ H @ np.diag([wall_w / FRAME_W, wall_h / FRAME_H, 1.0])
        src = c.perspectiveTransform(points.reshape(-1, 1, 2), np.linalg.inv(H)).reshape(-1, 2)
        keep = (src[:, 0] > 10) & (src[:, 0] < FRAME_W - 10) & (src[:, 1] > 10) & (src[:, 1] < FRAME_H - 10)
        fitted = None
        if keep.sum() >= 15:
            gg = c.copyMakeBorder(gray, 0, padded_h - FRAME_H,
                                  0, padded_w - FRAME_W, c.BORDER_CONSTANT)
            p0 = points[keep].reshape(-1, 1, 2)
            p1 = src[keep].reshape(-1, 1, 2).copy()
            match, st, err = c.calcOpticalFlowPyrLK(
                target, gg, p0, p1, flags=c.OPTFLOW_USE_INITIAL_FLOW, maxLevel=3)
            good = (st.ravel() > 0) & (err.ravel() < 20)
            if good.sum() > 15:
                cand, inl = c.findHomography(
                    match.reshape(-1, 2)[good], points[keep][good], c.RANSAC, 2.5)
                if cand is not None and inl is not None and inl.sum() > 15:
                    inliers = match.reshape(-1, 2)[good][inl.ravel().astype(bool)]
                    span = inliers.max(axis=0) - inliers.min(axis=0)
                    if span[0] > .20 * FRAME_W and span[1] > .20 * FRAME_H and valid_warp(cand):
                        fitted = cand
        if fitted is None:
            fitted = recover_sift(gray)
        if fitted is not None:
            H = fitted
        out[i] = to_full @ H
        if i % 400 == 0:
            log(f"== pose register {i}")
    return out


def to_pano(lm, H):
    """Landmarks in 540x960 -> panorama pixels (1878x1275)."""
    x = lm[:, :, 0]
    y = lm[:, :, 1]
    ones = np.ones_like(x)
    hom = np.stack([x, y, ones], -1) @ np.transpose(H, (0, 2, 1))
    return hom[:, :, :2] / np.maximum(hom[:, :, 2:], 1e-6)


def hold_mask(pano, wall_dir):
    """Pixels of protruding or saturated coloured holds on the wall."""
    from scipy.ndimage import maximum_filter

    h, s, v = c.split(c.cvtColor(pano, c.COLOR_BGR2HSV))
    color = ((h > 36) | (h < 9) | (v < 80) | ((h > 20) & (s > 140))).astype(np.uint8)
    color = c.morphologyEx(color, c.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    relief_file = Path(wall_dir) / "wide/DA3METRIC-LARGE.npy"
    if relief_file.exists():
        relief = np.clip(np.load(relief_file), 0, 0.065)
        m = relief * c.GaussianBlur(color.astype(np.float32), (0, 0), 3)
        candidate = (color > 0) & (maximum_filter(m, 9) > 0.003)
    else:
        candidate = color > 0
    facets_file = Path(wall_dir) / "facets.npz"
    if facets_file.exists():
        with np.load(facets_file) as facets:
            wall = recover(wall_dir, facets["side"]) >= 0
        # Small brightly coloured holds can be smoothed out of the relief map.
        # A local saturation peak distinguishes them from the plywood.
        saturation = s.astype(np.float32)
        saturated = (s > 140) & (v > 90)
        saturated &= saturation - c.GaussianBlur(saturation, (0, 0), 12) > 35
        saturated = c.morphologyEx(saturated.astype(np.uint8), c.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
        if relief_file.exists():
            candidate = ((candidate | saturated) & wall) | (candidate & saturated & (maximum_filter(relief, 9) > .012))
        else:
            candidate &= wall
    return candidate


def contact(pano, uv, lm, wall_dir, log=print):
    """Per-limb contact, following contacts.py: a stable, protruding coloured hold.

    Contact position uses the finger/foot tips (lm 19,20,31,32); the wrist/ankle
    (15,16,27,28) must be near the tip to reject mislabeled limbs.
    """
    from scipy.ndimage import label, median_filter

    H, W = pano.shape[:2]
    tips_i = [19, 20, 31, 32]
    anch_i = [15, 16, 27, 28]
    candidate = hold_mask(pano, wall_dir)
    dist, labels = c.distanceTransformWithLabels(
        (~candidate).astype(np.uint8), c.DIST_L2, 5, labelType=c.DIST_LABEL_PIXEL)
    coords = np.argwhere(candidate)[:, ::-1] if candidate.any() else np.zeros((0, 2), int)
    holds = label(candidate)[0]
    tips = median_filter(uv[:, tips_i].copy(), (5, 1, 1))
    T = uv.shape[0]
    on = np.zeros((T, 4), bool)
    pos = tips.copy()
    for j, k in enumerate(anch_i):
        p = tips[:, j]
        motion = np.full(T, np.inf)
        if T > 6:
            motion[3:-3] = np.linalg.norm(p[6:] - p[:-6], axis=1)
        stable = (motion < 15) & (lm[:, tips_i[j], 2] >= .5) & (lm[:, k, 2] >= .5) \
            & (np.linalg.norm(p - uv[:, k], axis=1) < 72)
        groups, num = label(stable)
        for a in range(1, num + 1):
            idx = np.flatnonzero(groups == a)
            if len(idx) < 5:
                continue
            breaks = np.flatnonzero(np.linalg.norm(np.diff(p[idx], axis=0), axis=1) > 10) + 1
            for part in np.split(idx, breaks):
                if len(part) < 5:
                    continue
                if len(coords) == 0:
                    continue
                # Every retained frame must be on one hold, and the frames contiguous.
                q = np.rint(p[part]).astype(int)
                hold = np.zeros(len(part), int)
                for n, (x, y) in enumerate(q):
                    if 0 <= x < W and 0 <= y < H and dist[y, x] <= 20:
                        nx, ny = coords[labels[y, x] - 1]
                        hold[n] = holds[ny, nx]
                # A few frames snapping to a neighbouring fragment is label noise.
                runs = np.split(np.arange(len(part)), np.flatnonzero(np.diff(hold) != 0) + 1)
                for prev, mid, nxt in zip(runs, runs[1:], runs[2:]):
                    if len(mid) < 5 and hold[prev[-1]] == hold[nxt[0]] != 0:
                        hold[mid] = hold[prev[-1]]
                cuts = np.flatnonzero(np.diff(hold) != 0) + 1
                for run in np.split(np.arange(len(part)), cuts):
                    if len(run) < 5 or hold[run[0]] == 0:
                        continue
                    uu, vv = np.rint(np.median(p[part[run]], axis=0)).astype(int)
                    if not (0 <= uu < W and 0 <= vv < H) or dist[vv, uu] > 20:
                        continue
                    near = coords[labels[vv, uu] - 1]
                    if holds[near[1], near[0]] != hold[run[0]]:
                        continue
                    close = np.linalg.norm(p[part[run]] - near, axis=1) < 26
                    for s0, s1 in _spans(close, 5):
                        on[part[run[s0:s1]], j] = True
                        pos[part[run[s0:s1]], j] = near
    ids = np.zeros((T, 4), np.int32)
    if on.any():
        from scipy.cluster.hierarchy import fclusterdata

        rows, limbs = np.nonzero(on)
        xy = np.rint(pos[rows, limbs]).astype(int)
        comp = holds[xy[:, 1], xy[:, 0]]
        next_id = 1
        # Cluster only within a connected component, and only unique points.
        for hold_id in np.unique(comp):
            sel = comp == hold_id
            uniq, inv = np.unique(pos[rows[sel], limbs[sel]], axis=0, return_inverse=True)
            if len(uniq) > 1:
                grp = fclusterdata(uniq, 52, criterion="distance", method="complete")
            else:
                grp = np.ones(1, int)
            ids[rows[sel], limbs[sel]] = grp[inv.ravel()] + next_id - 1
            next_id += int(grp.max())
    return on, ids, pos


def _angle(a, o, b):
    u, v = a - o, b - o
    cos = (u * v).sum(1) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1), 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def _spans(mask, minlen=8):
    out, i, T = [], 0, len(mask)
    while i < T:
        if mask[i]:
            j = i
            while j < T and mask[j]:
                j += 1
            if j - i >= minlen:
                out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _events(contact, k, gap=5):
    ev, t, T = [], 1, len(contact)
    while t < T:
        if contact[t - 1, k] and not contact[t, k]:
            j = t
            while j < T and not contact[j, k]:
                j += 1
            if j - t >= gap:
                ev.append((t, j))
            t = j
        t += 1
    return ev


def _sec(f, fps):
    return round(f / fps, 2)


def diagnose(uv, lm, on, ids, fps):
    T = uv.shape[0]
    hip = (uv[:, 23] + uv[:, 24]) / 2
    shoulder = (uv[:, 11] + uv[:, 12]) / 2
    torso = np.nanmedian(np.linalg.norm(hip - shoulder, axis=1))
    on_wall = on.sum(1) >= 2
    speed = np.r_[0, np.linalg.norm(np.diff(hip, axis=0), axis=1)] * fps
    smooth = np.convolve(speed / max(torso, 1), np.ones(7) / 7, "same")
    still = on_wall & (smooth < 0.35)

    elbow = np.c_[_angle(uv[:, 11], uv[:, 13], uv[:, 15]), _angle(uv[:, 12], uv[:, 14], uv[:, 16])]
    knees = np.c_[_angle(uv[:, 23], uv[:, 25], uv[:, 27]), _angle(uv[:, 24], uv[:, 26], uv[:, 28])]

    STRAIGHT, BENT = 150, 140
    arm = []
    bent_spans = []
    for k in (0, 1):
        visible = (lm[:, [11 + k, 13 + k, 15 + k], 2] >= 0.5).all(axis=1)
        m = still & on[:, k] & visible
        arm.append({
            "frames": int(m.sum()),
            "straight": round(float((elbow[m, k] >= STRAIGHT).mean()), 3) if m.any() else None,
            "bent": round(float((elbow[m, k] < BENT).mean()), 3) if m.any() else None,
            "elbow_median": round(float(np.median(elbow[m, k])), 1) if m.any() else None,
        })
        bent_spans.append(_spans(m & (elbow[:, k] < BENT), max(2, round(fps))))

    gap = max(2, round(fps / 3))
    tip_i = (19, 20, 31, 32)

    # A gap where the tip stayed put and came back to the same hold is a dropped
    # detection, not a move.
    def lifted(k, a, b):
        tip = uv[a:b, tip_i[k]]
        return np.nanmax(np.linalg.norm(tip - uv[a - 1, tip_i[k]], axis=1), initial=0) > .25 * torso

    def moves(k):
        return [(a, b) for a, b in _events(on, k, gap)
                if not (b < T and ids[a - 1, k] == ids[b, k] != 0) or lifted(k, a, b)]

    hand_moves = sorted(a for k in (0, 1) for a, _ in moves(k))
    foot_ev = [(k, a, b) for k in (2, 3) for a, b in moves(k)]
    fm = np.array([a for _, a, _ in foot_ev])
    feet_first = [bool(((fm < t) & (fm >= t - 2 * fps)).any()) for t in hand_moves]
    replacements = [(k, a) for k, a, b in foot_ev
                    if b < T and b - a <= 1.5 * fps and ids[a - 1, k] == ids[b, k] != 0]

    return {
        "fps": fps, "frames": T,
        "torso_px": round(float(torso), 1),
        "arm": {"left": arm[0], "right": arm[1], "bent_spans": bent_spans},
        "feet": {
            "on_wall_frames": int(on_wall.sum()),
            "hand_moves": len(hand_moves),
            "foot_moves": len(foot_ev),
            "replacements": len(replacements),
            "feet_first_ratio": round(float(np.mean(feet_first)), 3) if feet_first else None,
            "replace_secs": sorted(_sec(a, fps) for _, a in replacements),
            "hand_without_foot_secs": [_sec(t, fps) for t, before in zip(hand_moves, feet_first) if not before],
        },
        "elbow_median": [a["elbow_median"] for a in arm],
        "knee_median": [round(float(np.median(knees[:, k])), 1) for k in (0, 1)],
    }


def build_advice(d):
    out = []
    arm, feet = d["arm"], d["feet"]
    left, right = arm["left"], arm["right"]
    worst_straight = min(x["straight"] for x in (left, right) if x["straight"] is not None) if any(
        x["straight"] is not None for x in (left, right)) else None
    worst_bent = max(x["bent"] for x in (left, right) if x["bent"] is not None) if any(
        x["bent"] is not None for x in (left, right)) else None
    spans = [s for side in arm["bent_spans"] for s in side]
    if spans and worst_straight is not None and worst_straight < 0.30 and (worst_bent or 0) > 0.55:
        start = _sec(min(spans)[0], d["fps"])
        out.append({
            "title": "止まるときに腕が曲がっている",
            "observation": (
                f"腰が止まり、手がホールドに触れていると推定したコマのうち、肘が150°以上伸びていたのは"
                f"左{_pct(left['straight'])}・右{_pct(right['straight'])}。肘の中央値は"
                f"左{_deg(left['elbow_median'])}・右{_deg(right['elbow_median'])}（画面への投影角）。"
                "次は同じ場面で、肘を少し伸ばせるか試しましょう。"),
            "startSec": start,
        })
    total_foot = feet["foot_moves"]
    if total_foot >= 8 and feet["replacements"] / total_foot >= 0.4 and feet["replace_secs"]:
        start = feet["replace_secs"][0]
        out.append({
            "title": "足の置き直しが多い",
            "observation": (
                f"足が離れてから1.5秒以内に同じホールドへ戻した回数が{feet['replacements']}回"
                f"（足を動かした回数{total_foot}回、0.33秒未満の途切れは数えない）。"
                f"足を動かしたうち置き直しの割合は{_pct(feet['replacements'] / total_foot)}。接触は推定です。"),
            "startSec": start,
        })
    ratio = feet["feet_first_ratio"]
    if feet["hand_moves"] >= 10 and ratio is not None and ratio < 0.5 and feet["hand_without_foot_secs"]:
        out.append({
            "title": "手を出す前に足を上げていない",
            "observation": (
                f"手を離したと推定した{feet['hand_moves']}回のうち、その前2秒以内に足を動かして"
                f"いたのは{round(ratio * feet['hand_moves'])}回"
                f"（{_pct(ratio)}）。次は手を出す前に足を置き直せるか試しましょう。"),
            "startSec": feet["hand_without_foot_secs"][0],
        })
    return out


def _pct(x):
    return "計測なし" if x is None else f"{round(x * 100)}%"


def _deg(x):
    return "計測なし" if x is None else f"{x:.0f}°"
