"""Adapt the Arch balance.py whole-body COM and force/moment solve to wall-bones."""
import numpy as np
from scipy.optimize import least_squares


def body_centroid(points, contacts):
    hip = points[[23, 24]].mean(axis=0)
    shoulder = points[[11, 12]].mean(axis=0)
    com = .497 * (hip + shoulder) / 2 + .081 * (.2 * shoulder + .8 * points[0])
    for side in (0, 1):
        for a, b, mass, fraction in [(11, 13, .028, .436), (13, 15, .016, .43),
                                    (23, 25, .1, .433), (25, 27, .0465, .433)]:
            com += mass * ((1 - fraction) * points[a + side] + fraction * points[b + side])
        for a, k, mass, fraction in [(15, side, .006, .506), (27, 2 + side, .0145, .5)]:
            end = points[a + side]
            tip = np.asarray(contacts[k]) if contacts[k] is not None else end
            com += mass * ((1 - fraction) * end + fraction * tip)
    return com


def solve_load(contacts, com, target):
    """Regularized example force distribution in body weights; moment in BW·wall units."""
    count = len(contacts)
    force = np.tile(np.eye(3), (1, count))
    torque = np.concatenate([np.cross(point - com, np.eye(3)).T for point in contacts], axis=1)
    model = np.vstack((force / .08, torque / .05, np.eye(3 * count) / .55))
    demand = np.r_[target / .08, np.zeros(3 + 3 * count)]
    vertical = force[1] == 1
    penalty = np.eye(3 * count)[vertical] / .12

    def residual(values):
        return np.r_[model @ values - demand, np.minimum(penalty @ values, 0)]

    def jacobian(values):
        return np.vstack((model, penalty * ((penalty @ values) < 0)[:, None]))

    values = least_squares(residual, np.zeros(3 * count), jac=jacobian).x
    if np.linalg.norm(force @ values - target) > .08 or np.linalg.norm(torque @ values) > .05:
        return None
    return values[vertical]


def interpolate_pose(data, known_distance):
    frames = data["frames"]
    if not frames:
        return np.empty((0, 33, 3))
    xyz = np.asarray([[point if point is not None and distance is not None else [np.nan] * 3
                       for point in frame] for frame, distance in zip(frames, known_distance)])
    # Fill only short gaps bracketed by nearby observations of the same landmark.
    max_gap = max(1, round(data["fps"] * .33))
    for joint in range(xyz.shape[1]):
        valid = np.flatnonzero(np.isfinite(xyz[:, joint, 0]))
        for a, b in zip(valid[:-1], valid[1:]):
            if 1 < b - a <= max_gap + 1 and np.linalg.norm(xyz[b, joint] - xyz[a, joint]) < .25:
                xyz[a:b + 1, joint] = np.linspace(xyz[a, joint], xyz[b, joint], b - a + 1)
    return xyz


def observed_velocity(centers, raw, index, half, dt):
    """Robust COM speed from bilateral observed samples via median pairwise slopes."""
    lo = max(0, index - half)
    hi = min(len(centers) - 1, index + half)
    sample = [j for j in range(lo, hi + 1) if centers[j] is not None and raw[j]]
    if not any(j < index for j in sample) or not any(j > index for j in sample):
        return None
    times = np.asarray(sample, dtype=float) * dt
    points = np.asarray([centers[j] for j in sample])
    slopes = [(points[b] - points[a]) / (times[b] - times[a])
              for a in range(len(sample)) for b in range(a + 1, len(sample))
              if times[b] != times[a]]
    if not slopes:
        return None
    return float(np.linalg.norm(np.median(np.asarray(slopes), axis=0)))


def add_support_loads(data):
    contacts = data["contacts"]
    if len(contacts) != len(data["frames"]):
        raise ValueError("Contact and bone frame counts differ")
    required = [0, *range(11, 17), *range(23, 29)]
    known_distance = data.get("hipDistanceM", [None] * len(contacts))
    centers, positions, raw = [], [], []
    for i, (frame, pose) in enumerate(zip(contacts, interpolate_pose(data, known_distance))):
        points = [contact["wall"] if contact else None for contact in frame]
        positions.append(points)
        for contact in frame:
            if contact is not None:
                contact["verticalLoadBodyWeight"] = None
                contact.pop("verticalLoadQuality", None)
        original = data["frames"][i]
        raw.append(bool(known_distance[i] is not None
                        and np.isfinite(pose[required]).all()
                        and all(original[j] is not None for j in required)))
        # When a wrist is hidden by a hold, use the observed contact as its
        # position for the forearm/hand mass terms only (2.2% of body mass).
        for side in (0, 1):
            if points[side] is not None and not np.isfinite(pose[15 + side]).all():
                pose[15 + side] = points[side]
        # The legs and trunk must be observed. Estimate the low-mass forearm
        # contribution when the wrist or elbow is hidden.
        if (not np.isfinite(pose[[0, 11, 12, *range(23, 29)]]).all()
                or not any(np.isfinite(pose[[13 + side, 15 + side]]).all() for side in (0, 1))):
            centers.append(None)
            continue
        for side in (0, 1):
            shoulder, elbow, wrist = 11 + side, 13 + side, 15 + side
            if not np.isfinite(pose[elbow]).all():
                pose[elbow] = (pose[shoulder] + pose[wrist]) / 2 if np.isfinite(pose[wrist]).all() else pose[shoulder]
            if not np.isfinite(pose[wrist]).all():
                pose[wrist] = pose[elbow]
        centers.append(body_centroid(pose, points))

    half = max(1, round(data["fps"] * 4 / 15))
    dt = 1 / data["fps"]
    for i in range(half, len(centers) - half):
        if known_distance[i] is None or centers[i] is None:
            continue
        center = centers[i]
        limbs = [k for k, point in enumerate(positions[i]) if point is not None]
        # Two detected contacts in the reference clip often omit a limb in
        # contact. Require at least three until contact recall is validated.
        continuity = [
            sum(frame[k] is not None and np.linalg.norm(np.subtract(frame[k], positions[i][k])) < .08
                for frame in positions[i - half:i + half + 1])
            for k in limbs
        ]
        if len(limbs) < 3 or min(continuity) < 2 * half - 1:
            continue
        speed = observed_velocity(centers, raw, i, half, dt)
        if speed is not None and speed > .5:
            continue
        if speed is None:
            start, end = centers[i - half], centers[i + half]
            if (start is None or end is None
                    or np.linalg.norm(end - start) / (2 * half / data["fps"]) > .5):
                continue
        # shortcut: the reconstruction lacks a measured gravity axis and SI scale.
        # Use image up and omit the acceleration correction; reevaluate with calibrated wall data.
        anchors = np.asarray([positions[i][k] for k in limbs])
        target = np.array([0., 1., 0.])
        values = solve_load(anchors, center, target)
        if values is None:
            continue
        # Withhold estimates sensitive to a small horizontal COM displacement.
        reference = not raw[i] or min(continuity) < 2 * half or speed is None
        delta = .045 if reference else .025
        offsets = [[delta, 0, 0], [-delta, 0, 0], [0, 0, delta], [0, 0, -delta]]
        alternatives = [solve_load(anchors, center + offset, target) for offset in offsets]
        if any(other is None or np.max(np.abs(values - other)) > .10 for other in alternatives):
            continue
        for limb, ratio in zip(limbs, values):
            contacts[i][limb]["verticalLoadBodyWeight"] = round(float(ratio), 4)
            if reference:
                contacts[i][limb]["verticalLoadQuality"] = "reference"
