"""Make the per-frame 3D skeleton consistent with the wall, the contacts and time.

Each frame is fitted on its own, so the raw output jitters in depth, sinks into
the wall and floats away from the holds it touches. refine() fixes that:

1. Drop frames whose torso length or hip position is implausible, then smooth
   every joint over time (median of 5, then mean of 3) inside contiguous runs.
2. Scale each frame along the camera rays (the image projection is unchanged)
   so the wrists/ankles that touch a hold sit at the hold's depth, and so no
   torso joint is behind the wall. The scale itself is smoothed over time.
3. Push any remaining joint that is behind the wall forward along its ray.
4. Put the finger/toe tip on the contact point and pull the wrist/ankle to
   within a hand/foot length of it, moving the elbow/knee half as far.

Coordinates are camera space with y up, in the wall depth's units.
"""

import warnings

import numpy as np

CORE = [11, 12, 23, 24]
BODY = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]
LIMBS = [(19, 15, 13), (20, 16, 14), (31, 27, 25), (32, 28, 26)]  # tip, anchor, middle
FRONT = .99  # joints stay at least 1% of the depth in front of the wall
ROOTS = (11, 12, 23, 24)              # shoulder/hip of each limb in LIMBS order
SOLVED = {13, 14, 15, 16, 19, 20, 25, 26, 27, 28, 31, 32}
MIN_BEND = np.radians(25)             # elbows/knees cannot fold flatter than this
REACH_TOL = .15                       # hold centre vs fingertip, approximate lengths
MAX_STEP = .15                        # hip speed limit for filling, torso lengths per frame
JOINT_GAP = 30                        # 2 s: one arm/leg hidden by the body, moved with its root
STILL = .03                           # hip speed (torso lengths/frame) treated as quasi-static
BALANCE_W = .5                        # weight of the balance residual against reach violation
GAP = 10                              # up to 0.67 s at 15 fps of dropped pose/joint is interpolated
# Range of motion of the upper arm / thigh in the torso frame (right, up, forward=towards the wall).
SHOULDER_BACK = np.sin(np.radians(60))   # arm at most 60 deg behind the frontal plane
SHOULDER_CROSS = np.sin(np.radians(30))  # arm crosses the midline behind the body by at most 30 deg
HIP_BACK = np.sin(np.radians(30))        # hip extension
HIP_IN = np.sin(np.radians(30))          # hip adduction
HIP_UP = np.cos(np.radians(40))          # hip flexion up to 140 deg from hanging down


def _wall_depth(points, depth, facets, f, cx, cy):
    """Wall depth under each point's projection (nan where there is no wall)."""
    H, W = depth.shape
    z = points[..., 2]
    with np.errstate(invalid="ignore", divide="ignore"):
        u = np.rint(points[..., 0] * f / z + cx)
        v = np.rint(-points[..., 1] * f / z + cy)
    ok = np.isfinite(u) & np.isfinite(v) & (z > 0) & (u >= 0) & (u < W) & (v >= 0) & (v < H)
    out = np.full(z.shape, np.nan)
    ui, vi = u[ok].astype(int), v[ok].astype(int)
    d = depth[vi, ui]
    out[ok] = np.where((facets[vi, ui] >= 0) & np.isfinite(d) & (d > 0), d, np.nan)
    return out


def _runs(valid):
    i, T = 0, len(valid)
    while i < T:
        if not valid[i]:
            i += 1
            continue
        j = i
        while j < T and valid[j]:
            j += 1
        yield i, j
        i = j


def _smooth(x, valid):
    """Per-joint temporal median(5) then mean(3), within runs of valid frames."""
    out = x.copy()
    for a, b in _runs(valid):
        seg = x[a:b]
        n = len(seg)
        med = np.array([np.nanmedian(seg[max(0, t - 2):t + 3], axis=0) for t in range(n)])
        out[a:b] = [np.nanmean(med[max(0, t - 1):t + 2], axis=0) for t in range(n)]
    return out


def refine(frames, contacts, depth, facets, f, cx, cy, up=(0., 1., 0.)):
    """Returns (frames, contacts). Contacts no pose can reach are set to None."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-nan joints in a window
        return _refine(frames, contacts, depth, facets, f, cx, cy, np.asarray(up, float))


def _refine(frames, contacts, depth, facets, f, cx, cy, up):
    contacts = [list(row) if row else [None] * 4 for row in contacts] if contacts else [[None] * 4 for _ in frames]
    T = len(frames)
    P = np.full((T, 33, 3), np.nan)
    for i, frame in enumerate(frames):
        for j, p in enumerate(frame[:33]):
            if p is not None:
                P[i, j] = p
    core = np.isfinite(P[:, CORE, 2]).all(axis=1)
    if core.sum() < 3:
        return frames, contacts
    torso = np.linalg.norm(P[:, [11, 12]].mean(1) - P[:, [23, 24]].mean(1), axis=1)
    L = float(np.nanmedian(torso[core]))

    # 1. implausible frames out, then temporal smoothing
    valid = core & (np.abs(torso / L - 1) < .3)
    hip = P[:, [23, 24]].mean(1)
    for i in np.flatnonzero(valid):
        near = [k for k in range(max(0, i - 3), min(T, i + 4)) if k != i and valid[k]]
        if len(near) >= 2 and np.linalg.norm(hip[i] - np.median(hip[near], axis=0)) > .6 * L:
            valid[i] = False
    P[~valid] = np.nan
    P = _smooth(P, valid)

    # 2. per-frame scale along camera rays
    wall = _wall_depth(P, depth, facets, f, cx, cy)
    target = np.full(T, np.nan)
    cap = np.full(T, np.inf)
    for i in np.flatnonzero(valid):
        ratios = []
        for k, (_, anchor, _) in enumerate(LIMBS):
            c = contacts[i][k] if contacts and i < len(contacts) and contacts[i] else None
            if c and c.get("wall") and np.isfinite(P[i, anchor, 2]):
                ratios.append(c["wall"][2] / P[i, anchor, 2])
        if ratios:
            target[i] = np.median(ratios)
        limit = FRONT * wall[i, CORE] / P[i, CORE, 2]
        limit = limit[np.isfinite(limit)]
        if len(limit):
            cap[i] = limit.min()
    idx = np.flatnonzero(valid)
    known = idx[np.isfinite(target[idx])]
    if len(known):
        scale = np.interp(np.arange(T), known, np.log(target[known]))
    else:
        scale = np.zeros(T)
    for a, b in _runs(valid):  # smooth the scale too
        seg = scale[a:b].copy()
        scale[a:b] = [seg[max(0, t - 3):t + 4].mean() for t in range(len(seg))]
    scale = np.minimum(np.exp(scale), cap)
    P *= scale[:, None, None]

    # 3. nothing behind the wall
    wall = _wall_depth(P, depth, facets, f, cx, cy)
    behind = np.isfinite(wall) & (P[..., 2] > FRONT * wall)
    P[behind] *= (FRONT * wall[behind] / P[behind][:, 2])[:, None]

    # 4. kinematic chain: one set of bone lengths, reachable holds, joint limits
    lengths = _lengths(P, valid, L)
    feasible, detached = _reach(P, valid, contacts, lengths, depth, facets, f, cx, cy, L, up)
    valid &= feasible
    P[~valid] = np.nan
    valid = _fill_gaps(P, valid, L)
    _fill_joints(P, valid)
    for i in np.flatnonzero(valid):
        axes = _torso_axes(P[i])
        for k, (tip, anchor, middle) in enumerate(LIMBS):
            c = contacts[i][k] if contacts and i < len(contacts) and contacts[i] else None
            root = P[i, ROOTS[k]]
            if c and (detached[i, k] or (c.get("wall") and np.isfinite(root).all()
                                         and np.linalg.norm(root - c["wall"]) > sum(lengths[k]) + REACH_TOL * L)):
                c = contacts[i][k] = None  # also covers interpolated frames
            target = np.asarray(c["wall"], float) if c and c.get("wall") else None
            before = P[i].copy()
            if not _solve_limb(P[i], k, target, lengths, depth, facets, f, cx, cy, axes) and target is not None:
                # reaching this hold needs a shoulder/hip outside its range: wrong contact
                P[i] = before
                contacts[i][k] = None
                _solve_limb(P[i], k, None, lengths, depth, facets, f, cx, cy, axes)

    out = []
    for i, frame in enumerate(frames):
        if not valid[i]:
            out.append([None] * len(frame))
            continue
        out.append([P[i, j].round(4).tolist() if j < 33 and np.isfinite(P[i, j]).all() else None
                    for j in range(len(frame))])
    return out, contacts


def _seg(P, valid, a, b):
    d = np.linalg.norm(P[valid][:, a] - P[valid][:, b], axis=1)
    d = d[np.isfinite(d)]
    return float(np.median(d)) if len(d) >= 3 else np.nan


def _lengths(P, valid, L):
    """Per limb (upper, lower, hand/foot), left and right averaged."""
    out = []
    for k, (tip, anchor, middle) in enumerate(LIMBS):
        root, twin = ROOTS[k], k ^ 1
        t2, a2, m2 = LIMBS[twin]
        r2 = ROOTS[twin]
        upper = np.nanmean([_seg(P, valid, root, middle), _seg(P, valid, r2, m2)])
        lower = np.nanmean([_seg(P, valid, middle, anchor), _seg(P, valid, m2, a2)])
        end = np.nanmean([_seg(P, valid, anchor, tip), _seg(P, valid, a2, t2)])
        default = (.55, .5, .2) if k < 2 else (.8, .8, .2)
        vals = [v if np.isfinite(v) else d * L for v, d in zip((upper, lower, end), default)]
        out.append(tuple(vals))
    return out


def _violation(P, i, s, contacts, lengths, depth, facets, f, cx, cy):
    """How far the scaled frame is from reaching its holds and staying off the wall."""
    v = 0.
    for k in range(4):
        c = contacts[i][k] if contacts and i < len(contacts) and contacts[i] else None
        root = P[i, ROOTS[k]] * s
        if c and c.get("wall") and np.isfinite(root).all():
            v += max(0., np.linalg.norm(root - c["wall"]) - sum(lengths[k]))
    core = P[i, list(ROOTS)] * s
    wall = _wall_depth(core, depth, facets, f, cx, cy)
    over = core[:, 2] - FRONT * wall
    v += float(np.nansum(np.clip(over, 0, None))) * 10
    return v


def _reach(P, valid, contacts, lengths, depth, facets, f, cx, cy, L, up):
    """Rescale frames (along the rays) so every contact limb can reach its hold and,
    while the climber is still, the holds can carry the body (force and moment balance).
    Frames that cannot be made feasible are a body peeling off its holds: drop them."""
    T = len(P)
    grid = np.exp(np.linspace(np.log(.75), np.log(1.33), 41))
    log_s = np.zeros(T)
    hip = P[:, [23, 24]].mean(axis=1)
    speed = np.full(T, np.inf)
    speed[1:-1] = np.linalg.norm(hip[2:] - hip[:-2], axis=1) / 2
    still = valid & (speed < STILL * L)
    for i in np.flatnonzero(valid):
        cost = np.array([_violation(P, i, s, contacts, lengths, depth, facets, f, cx, cy) + .02 * L * abs(np.log(s))
                         for s in grid])
        k = int(np.argmin(cost))
        if still[i]:
            # around the reach optimum, prefer the depth where the holds hold the body
            near = range(max(0, k - 6), min(len(grid), k + 7), 2)
            k = min(near, key=lambda m: cost[m] + BALANCE_W * L * _unbalance(P, i, grid[m], contacts, depth, f, cx, cy, up, L))
        log_s[i] = np.log(grid[k])
    for a, b in _runs(valid):
        seg = log_s[a:b].copy()
        log_s[a:b] = [seg[max(0, t - 3):t + 4].mean() for t in range(len(seg))]
    feasible = np.ones(T, bool)
    detached = np.zeros((T, 4), bool)
    for i in np.flatnonzero(valid):
        P[i] *= float(np.exp(log_s[i]))
        out = [k for k in range(4) if contacts and i < len(contacts) and contacts[i] and contacts[i][k]
               and contacts[i][k].get("wall") and np.isfinite(P[i, ROOTS[k]]).all()
               and np.linalg.norm(P[i, ROOTS[k]] - contacts[i][k]["wall"]) > sum(lengths[k]) + REACH_TOL * L]
        if len(out) >= 2:
            feasible[i] = False      # the body would have to peel off more than one hold
        else:
            detached[i, out] = True  # one unreachable hold: that contact is the error
    return feasible, detached


def _fill_gaps(P, valid, L):
    """Interpolate short runs of dropped frames between two kept ones, unless the
    body would have to move faster than a climber can (a drop or a re-detection)."""
    idx = np.flatnonzero(valid)
    hip = P[:, [23, 24]].mean(axis=1)
    for a, b in zip(idx, idx[1:]):
        if 1 < b - a <= GAP + 1 and np.linalg.norm(hip[b] - hip[a]) <= MAX_STEP * L * (b - a):
            for t in range(a + 1, b):
                w = (t - a) / (b - a)
                P[t] = P[a] * (1 - w) + P[b] * w
            valid[a + 1:b] = np.isfinite(P[a + 1:b, list(ROOTS), 2]).all(axis=1)
    return valid


def _in_front(p, depth, facets, f, cx, cy):
    w = _wall_depth(p[None], depth, facets, f, cx, cy)[0]
    return not np.isfinite(w) or p[2] <= FRONT * w + 1e-9


def _on_ray(ray, center, radius, prefer, prefer_max=np.inf):
    """Point on the camera ray through `ray` at `radius` from `center`, nearest `prefer`."""
    r = ray / np.linalg.norm(ray)
    m = r @ center
    disc = m * m - (center @ center - radius * radius)
    if disc < 0:
        return None
    ts = [m - np.sqrt(disc), m + np.sqrt(disc)]
    ts = [t for t in ts if t > 0]
    return min((t * r for t in ts), key=lambda p: (p[2] > prefer_max, np.linalg.norm(p - prefer))) if ts else None


def _solve_limb(Q, k, target, lengths, depth, facets, f, cx, cy, axes=None):
    """Two-bone IK with fixed lengths. The middle joint stays as close as it can
    to its observed position; nothing goes behind the wall. Returns False if the
    shoulder/hip had to leave its range of motion."""
    tip, anchor, middle = LIMBS[k]
    root = Q[ROOTS[k]]
    l1, l2, l3 = lengths[k]
    if not np.isfinite(root).all():
        return True
    if not np.isfinite(Q[anchor]).all():
        if target is None:
            return True
        # hand/foot not detected but on a hold: start from a hand/foot length
        # short of the hold towards the shoulder/hip
        Q[anchor] = target + (root - target) * min(1, l3 / max(np.linalg.norm(root - target), 1e-9))
    seen_mid = Q[middle].copy() if np.isfinite(Q[middle]).all() else (root + Q[anchor]) / 2
    seen_tip = Q[tip].copy() if np.isfinite(Q[tip]).all() else None
    # end joint: on its ray, a hand/foot length from the hold if touching
    end = Q[anchor].copy()
    if target is not None:
        on = _on_ray(end, target, l3, end, FRONT * target[2])
        end = on if on is not None else target + (end - target) * min(1, l3 / max(np.linalg.norm(end - target), 1e-9))
    # stay within reach of the root and above the minimum bend
    d_vec = end - root
    d = np.linalg.norm(d_vec)
    d_min = np.sqrt(l1 * l1 + l2 * l2 - 2 * l1 * l2 * np.cos(MIN_BEND))
    d_new = np.clip(d, d_min, (l1 + l2) * .999)
    if d < 1e-9:
        return True
    u = d_vec / d
    end = root + u * d_new
    if not _in_front(end, depth, facets, f, cx, cy):
        w = _wall_depth(end[None], depth, facets, f, cx, cy)[0]
        end = end * (FRONT * w / end[2])
        d_vec = end - root
        d_new = float(np.clip(np.linalg.norm(d_vec), d_min, (l1 + l2) * .999))
        u = d_vec / max(np.linalg.norm(d_vec), 1e-9)
        end = root + u * d_new
    best = _middle(root, end, seen_mid, l1, l2, k, axes, depth, facets, f, cx, cy)
    if best[0] and target is None:
        # Monocular depth confuses in front / behind: try the other point on the
        # wrist/ankle's camera ray at the same distance from the shoulder/hip.
        other = _on_ray(end, root, np.linalg.norm(end - root), 2 * (end @ root) / (end @ end) * end - end)
        if other is not None and _in_front(other, depth, facets, f, cx, cy):
            alt = _middle(root, other, seen_mid, l1, l2, k, axes, depth, facets, f, cx, cy)
            if not alt[0]:
                best, end = alt, other
    mid = best[1]
    Q[middle], Q[anchor] = mid, end
    if target is not None:
        Q[tip] = target
    elif seen_tip is not None:
        direction = seen_tip - Q[anchor]
        n = np.linalg.norm(direction)
        if n > 1e-9:
            Q[tip] = Q[anchor] + direction / n * l3
    return not best[0]


def _middle(root, end, seen_mid, l1, l2, k, axes, depth, facets, f, cx, cy):
    """Elbow/knee on the circle allowed by the bone lengths: closest to the
    observation, in front of the wall and within the root's range of motion.
    Returns (out_of_range, position)."""
    d_vec = end - root
    d = max(np.linalg.norm(d_vec), 1e-9)
    u = d_vec / d
    a = (d * d + l1 * l1 - l2 * l2) / (2 * d)
    h = np.sqrt(max(l1 * l1 - a * a, 0))
    center = root + a * u
    ref = seen_mid - center
    ref -= (ref @ u) * u
    if np.linalg.norm(ref) < 1e-9:
        ref = np.cross(u, [0, 0, 1.])
    e1 = ref / np.linalg.norm(ref)
    e2 = np.cross(u, e1)
    best = None
    for ang in np.linspace(0, 2 * np.pi, 36, endpoint=False):
        cand = center + h * (np.cos(ang) * e1 + np.sin(ang) * e2)
        if not _in_front(cand, depth, facets, f, cx, cy):
            continue
        key = (not in_range(axes, k, cand - root), np.linalg.norm(cand - seen_mid))
        if best is None or key < best[0]:
            best = (key, cand)
    return (best[0][0], best[1]) if best else (True, center + h * e1)


def _torso_axes(Q):
    """(right, up, forward) of the torso; forward points the way the chest faces."""
    if not np.isfinite(Q[list(ROOTS)]).all():
        return None
    right = (Q[12] - Q[11] + Q[24] - Q[23]) / 2
    up = (Q[11] + Q[12] - Q[23] - Q[24]) / 2
    right /= max(np.linalg.norm(right), 1e-9)
    up -= (up @ right) * right
    up /= max(np.linalg.norm(up), 1e-9)
    return right, up, np.cross(right, up)


def in_range(axes, k, bone):
    """Upper arm (k = 0, 1) or thigh (k = 2, 3) direction within its range of motion."""
    if axes is None:
        return True
    right, up, forward = axes
    d = bone / max(np.linalg.norm(bone), 1e-9)
    inward = d @ (right if k % 2 == 0 else -right)   # towards the other side of the body
    back = -(d @ forward)
    if k < 2:
        return back <= SHOULDER_BACK and not (inward > SHOULDER_CROSS and back > 0)
    return back <= HIP_BACK and inward <= HIP_IN and d @ up <= HIP_UP


def _fill_joints(P, valid):
    """A joint missing for up to JOINT_GAP frames in an otherwise valid run is
    interpolated relative to its limb root, so it moves with the body."""
    parent = {13: 11, 15: 11, 19: 11, 14: 12, 16: 12, 20: 12,
              25: 23, 27: 23, 31: 23, 26: 24, 28: 24, 32: 24}
    for j, r in parent.items():
        rel = P[:, j] - P[:, r]
        ok = np.isfinite(rel).all(axis=1) & valid
        idx = np.flatnonzero(ok)
        for a, b in zip(idx, idx[1:]):
            if 1 < b - a <= JOINT_GAP + 1 and valid[a:b + 1].all():
                for t in range(a + 1, b):
                    w = (t - a) / (b - a)
                    P[t, j] = P[t, r] + rel[a] * (1 - w) + rel[b] * w


def _unbalance(P, i, s, contacts, depth, f, cx, cy, up, L):
    """Balance residual (body weights) of frame i scaled by s; 0 when it cannot be judged."""
    from balance import residual, wall_normal
    from support_load import body_centroid

    Q = P[i] * s
    if not np.isfinite(Q[[11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]]).all():
        return 0.
    if not np.isfinite(Q[0]).all():  # head not seen: a head length above the shoulders
        Q = Q.copy()
        Q[0] = Q[[11, 12]].mean(0) + .3 * (Q[[11, 12]].mean(0) - Q[[23, 24]].mean(0))
    points, normals, feet, tips = [], [], [], [None] * 4
    for k in range(4):
        c = contacts[i][k] if contacts and i < len(contacts) and contacts[i] else None
        if not (c and c.get("wall")):
            continue
        n = wall_normal(c["wall"], depth, f, cx, cy)
        if n is None:
            return 0.
        points.append(c["wall"]); normals.append(n); feet.append(k >= 2); tips[k] = c["wall"]
    if not points:
        return 0.
    com = body_centroid(Q, tips)
    return residual(points, normals, feet, com, up, L)
