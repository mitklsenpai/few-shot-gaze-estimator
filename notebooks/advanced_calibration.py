"""Head-aware collection, fitting, and versioned profiles for the web app."""
import json

import cv2
import numpy as np

from calibration import apply_calibration, calibration_indices, fit_calibration, gaze_slopes
from dev_evaluation import TargetSession
from mpiigaze_normalization import camera_gaze

METHOD = "advanced_eye_head_pose"
COORDINATES = "normalized_eye_to_camera_S_times_R; OpenCV camera axes; screen UV"
PROFILE_VERSION = 2
CENTER = (.5, .5)
EYE_POINTS = tuple((x, y) for y in (.05, .35, .65, .95) for x in (.03, .34, .66, .97))
CORNERS = ((.1, .1), (.9, .1), (.9, .9), (.1, .9))
FRAME_BOUNDS = (.20, .06, .80, .89)
NEUTRAL = "neutral"
HEAD_TARGETS = {
    "yaw_left": (.2, .5),
    "yaw_right": (.8, .5),
    "pitch_up": (.5, .2),
    "pitch_down": (.5, .8),
}
PHASES = ("eye_calibration", "head_calibration", "white_calibration", "black_calibration")


def head_pose(rotation, position, neutral_rotation, neutral_position):
    """Return yaw, pitch, roll in degrees and translation as a fraction of neutral depth."""
    pitch, yaw, roll = cv2.RQDecomp3x3(rotation @ neutral_rotation.T)[0]
    angles = np.array([yaw, pitch, roll])
    if position is None or neutral_position is None:
        return angles
    return np.r_[angles, (position - neutral_position) / neutral_position[2]]


def camera_features(vectors, matrices):
    return gaze_slopes(camera_gaze(vectors, matrices))


def ridge(features, targets, fixations):
    features, targets = np.asarray(features), np.asarray(targets)
    if not len(features) or not np.isfinite(features).all() or not np.isfinite(targets).all():
        raise ValueError("Dữ liệu hồi quy thiếu hoặc không hợp lệ.")
    _, groups, counts = np.unique(fixations, return_inverse=True, return_counts=True)
    weights = 1 / counts[groups]
    weights /= weights.mean()
    mean = np.average(features, axis=0, weights=weights)
    scale = np.maximum(np.sqrt(np.average((features - mean) ** 2, axis=0, weights=weights)), 1e-5)
    target_mean = np.average(targets, axis=0, weights=weights)
    x = (features - mean) / scale
    a = x.T * weights
    coef = np.linalg.solve(a @ x + np.eye(x.shape[1]) * weights.sum() * .04, a @ (targets - target_mean))
    return dict(mean=mean.tolist(), scale=scale.tolist(), intercept=target_mean.tolist(), coef=coef.tolist())


def predict(features, params):
    return (np.asarray(features) - params["mean"]) / params["scale"] @ params["coef"] + params["intercept"]


def rows_features(rows, projected, translation, with_pose):
    base = np.asarray([r["raw" if projected else "slopes"] for r in rows])
    if not with_pose:
        return base
    poses = np.asarray([r["pose"] for r in rows])
    return np.column_stack((base, poses[:, :6 if translation else 3]))


def fit_variants(eye, sweep, lighting, k, seed, projected, translation):
    # Sample at most one frame per fixation for the Screen Ridge baseline.
    legacy_rows = {row["point"]: row for row in eye}
    anchors = [0, 2, 3, 8, 10, 11, 12, 14, 15]
    selected = [legacy_rows[anchors[i]] for i in calibration_indices(len(anchors), seed)[:k or 9]]
    legacy = fit_calibration(np.asarray([row["slopes"] for row in selected]),
                             np.asarray([row["target"] for row in selected]), "screen_ridge")
    variants = dict(existing={name: value.tolist() if isinstance(value, np.ndarray) else value
                             for name, value in legacy.items()})
    for name, rows, with_pose in (("eye_only", eye + lighting, False), ("eye_head", eye + sweep + lighting, True)):
        try:
            features = rows_features(rows, projected, translation, with_pose)
            if with_pose and not sweep:
                raise ValueError("Thiếu mẫu chuyển động đầu")
            # Reject isolated feature spikes within each fixation without consulting gaze error.
            fixations = np.asarray([r["group"] for r in rows])
            keep = np.ones(len(rows), dtype=bool)
            for group in np.unique(fixations):
                mask = fixations == group
                values = features[mask, :2]
                delta = np.abs(values - np.median(values, axis=0))
                keep[mask] = (delta <= 6 * np.maximum(np.median(delta, axis=0), .008)).all(axis=1)
            targets = np.asarray([r["target"] for r in rows])
            variants[name] = ridge(features[keep], targets[keep], fixations[keep])
        except (ValueError, np.linalg.LinAlgError):
            variants[name] = None
    return variants


def fit_metrics(rows, variants, size, projected, translation):
    size = np.asarray(size) - 1
    truth = np.asarray([r["target"] for r in rows])
    raw = np.asarray([r["raw"] if r["raw"] is not None else [np.nan, np.nan] for r in rows])
    slopes = np.asarray([r["slopes"] for r in rows])
    poses = np.asarray([r["pose"] for r in rows])
    base = raw if projected else slopes
    with_pose = np.column_stack((base, poses[:, :6 if translation else 3]))
    predictions = dict(raw=raw, existing=apply_calibration(slopes, variants["existing"]))
    for name, features in (("eye_only", base), ("eye_head", with_pose)):
        if variants[name] is not None:
            predictions[name] = predict(features, variants[name])
    phases = np.asarray([r["phase"] for r in rows])
    groups = np.asarray([r["group"] for r in rows])
    metrics = []
    for name, values in predictions.items():
        valid = np.isfinite(values).all(axis=1)
        for phase in PHASES:
            mask = phases == phase
            included = mask & valid
            if not included.any():
                continue
            error = np.linalg.norm((values[included] - truth[included]) * size, axis=1)
            scatter = []
            for group in np.unique(groups[included]):
                samples = values[included & (groups == group)] * size
                scatter.extend(np.sum((samples - samples.mean(axis=0)) ** 2, axis=1))
            metrics.append(dict(method=name, phase=phase, mean=float(error.mean()), median=float(np.median(error)),
                                p90=float(np.percentile(error, 90)), rms=float(np.sqrt(np.mean(scatter))),
                                samples=int(included.sum()), expected=int(mask.sum())))
    return metrics


def load_profile(path, signature):
    profile = json.loads(path.read_text(encoding="utf-8"))
    if (profile.get("type") != METHOD or profile.get("version") != PROFILE_VERSION or profile.get("accepted") is not True
            or any(profile.get(key) != value for key, value in signature.items())):
        raise ValueError("Profile hiệu chuẩn không tương thích hoặc chưa hoàn tất.")
    parameters = profile["calibrationParameters"]
    dimensions = 8 if signature["screenConfig"]["geometry"]["quality"] == "calibrated" else 5
    for part, columns in (("eye_only", 2), ("eye_head", dimensions)):
        if part == "eye_only" and parameters[part] is None:
            continue
        params = parameters[part]
        for key, shape in (("mean", (columns,)), ("scale", (columns,)), ("intercept", (2,)), ("coef", (columns, 2))):
            value = np.asarray(params[key], float)
            if value.shape != shape or not np.isfinite(value).all() or (key == "scale" and np.any(value <= 0)):
                raise ValueError("Tham số hiệu chuẩn không hợp lệ.")
    legacy = parameters["existing"]
    legacy_shapes = (("center", (2,)), ("scale", (2,)), ("coefficients", (3, 2)))
    if (legacy["method"] != "screen_ridge" or any(np.shape(legacy[key]) != shape or
            not np.isfinite(np.asarray(legacy[key], float)).all() for key, shape in legacy_shapes)
            or np.any(np.asarray(legacy["scale"]) <= 0)):
        raise ValueError("Profile dự phòng không hợp lệ.")
    neutral = np.asarray(profile["neutralRotation"], float)
    if (neutral.shape != (3, 3) or not np.allclose(neutral.T @ neutral, np.eye(3), atol=1e-5)
            or not np.isclose(np.linalg.det(neutral), 1)):
        raise ValueError("Tư thế trung tính của profile không hợp lệ.")
    if dimensions == 8:
        position = np.asarray(profile["neutralPosition"], float)
        if position.shape != (3,) or not np.isfinite(position).all() or position[2] <= 0:
            raise ValueError("Vị trí trung tính của profile không hợp lệ.")
    return profile


class AdvancedCalibration:
    def __init__(self, calibrated):
        self.projected = self.translation = calibrated
        self.begin_alignment()

    def begin_alignment(self):
        self.neutral_rotation = self.neutral_position = None
        self.previous = None
        self.stable_since = None
        self.stable_count = 0
        self.pose = None
        self.status = "find_face"
        self.samples = {}
        self.variants = None
        self.reuse_message = ""
        self.reset_framing()
        self.begin_collection()

    def reset_framing(self):
        self.frame_status = "find_face"
        self.framed_since = self.last_framed = None
        self.framed_count = 0
        self.framed = self.can_continue = False

    def observe_framing(self, diagnostics, now, *, role):
        outline = np.asarray(diagnostics.get("outline", [])[:4], float)
        status = "find_face"
        if outline.shape == (4, 2) and np.isfinite(outline).all():
            if role != "eye_calibration" and np.ptp(outline[:, 1]) < .22:
                status = "nearer"
            elif role != "eye_calibration" and np.ptp(outline[:, 1]) > .80:
                status = "farther"
            elif np.any(outline < [.04, .025]) or np.any(outline > [.96, .975]):
                status = "center"
            elif role in ("head_alignment", "eye_calibration"):
                low, high = np.asarray(FRAME_BOUNDS).reshape(2, 2)
                ellipse = (outline - (low + high) / 2) / ((high - low) / 2)
                status = "framed" if np.all(np.sum(ellipse ** 2, axis=1) <= 1) else "center"
            else:
                status = "framed"
        if role == "eye_calibration":
            self.frame_status = status
            return status == "framed"
        if status != "framed":
            self.framed_since = self.last_framed = None
            self.framed_count = 0
        else:
            if self.last_framed is None or now - self.last_framed > .65:
                self.framed_since, self.framed_count = now, 0
            self.framed_count += 1
            self.last_framed = now
        self.framed = self.framed_count >= 3 and now - self.framed_since >= .30
        self.frame_status = "hold" if status == "framed" and not self.framed else status
        return self.framed

    def begin_collection(self):
        self.paused_at = None
        self.resumed_at = None
        self.paused_duration = 0.

    def collection_time(self, now):
        return (now if self.paused_at is None else min(now, self.paused_at)) - self.paused_duration

    def update_collection_pause(self, framed, now):
        if not framed:
            if self.paused_at is None:
                self.paused_at = now
            self.reset_stability()
        elif self.paused_at is not None:
            self.paused_duration += now - self.paused_at
            self.paused_at = None
            self.resumed_at = now

    def targets(self, role, size, seed):
        if role == "eye_calibration":
            points, directions = EYE_POINTS, [NEUTRAL] * len(EYE_POINTS)
        elif role == "head_calibration":
            points = [point for edge in HEAD_TARGETS.values() for point in (edge, CENTER)]
            directions = [direction for turn in HEAD_TARGETS for direction in (turn, NEUTRAL)]
        else:
            points, directions = CORNERS, [NEUTRAL] * len(CORNERS)
        self.directions = directions
        self.reset_stability()
        return TargetSession(np.rint(np.asarray(points) * size) / size, seed, settle=.35, duration=1.)

    def reset_stability(self):
        self.previous = self.stable_since = None
        self.stable_count = 0

    def observe(self, frame, diagnostics, role):
        rotation, position = diagnostics.get("head_rotation"), diagnostics.get("head_position")
        reprojection = frame.get("reprojection_px")
        self.pose = None
        if not frame["valid"] or rotation is None or position is None or reprojection is None:
            self.status = "find_eyes" if len(diagnostics.get("outline", [])) else "find_face"
            self.reset_stability()
            return False
        if role == "head_alignment" and diagnostics.get("lighting") != "good":
            self.status = diagnostics.get("lighting", "too_dark")
            self.reset_stability()
            return False
        now = frame["captured_at"]
        neutral_rotation = np.eye(3) if role == "head_alignment" else self.neutral_rotation
        neutral_position = self.neutral_position if self.translation else None
        if self.translation and neutral_position is None:
            neutral_position = position
        pose = self.pose = head_pose(rotation, position, neutral_rotation, neutral_position)
        if role != "head_alignment":
            self.status = "collecting"
            return True
        self.status = ("nearer" if position[2] > 1000 else "farther" if position[2] < 320
                       else "face_forward" if np.max(np.abs(pose[:3])) > 16 else "hold")
        if self.status != "hold":
            self.reset_stability()
            return False
        if self.previous is not None:
            previous_pose, previous_position, previous_time = self.previous
            elapsed = now - previous_time
            if (elapsed > .65 or np.max(np.abs(pose[:3] - previous_pose[:3])) > max(2.5, 14 * elapsed)
                    or np.linalg.norm(position - previous_position) / position[2] > max(.025, .12 * elapsed)):
                self.reset_stability()
        self.previous = pose, position, now
        self.stable_count += 1
        if self.stable_since is None:
            self.stable_since = now
        ready = self.stable_count >= 3 and now - self.stable_since >= .30
        if ready:
            self.status = "collecting"
            self.neutral_rotation = rotation.copy()
            self.neutral_position = position.copy() if self.translation else None
        return ready

    def sample(self, frame, diagnostics, role, direction):
        if frame.get("gaze_raw") is None:
            return None
        # Normalization already incorporates head orientation. Undo it once, then use pose as separate features.
        vector = camera_gaze(frame["gaze_raw"], frame["matrix"])
        slopes = gaze_slopes(vector[None])[0]
        raw = frame["raw_uv"]
        if not np.isfinite(slopes).all() or (self.projected and (raw is None or not np.isfinite(raw).all())):
            return None
        return dict(gazeVector=vector.tolist(), headPosition=diagnostics["head_position"].tolist() if self.translation else None,
                    headRotation=self.pose[:3].tolist(), pose=self.pose.tolist() if self.translation else self.pose[:3].tolist(),
                    raw=raw.tolist() if raw is not None and np.isfinite(raw).all() else None,
                    slopes=slopes.tolist(), timestamp=frame["captured_at"],
                    confidence=float(np.clip(1 - frame["reprojection_px"] / 10, 0, 1)),
                    phase=role, direction=direction)

    def correct(self, vectors, raw, matrix, diagnostics):
        slopes = camera_features(vectors, matrix)
        legacy = apply_calibration(slopes, self.variants["existing"])
        rotation, position = diagnostics.get("head_rotation"), diagnostics.get("head_position")
        if rotation is None or (self.translation and position is None):
            return legacy
        pose = head_pose(rotation, position, self.neutral_rotation, self.neutral_position)
        # Revert to the old mapping if extrapolating beyond the captured head poses.
        if np.max(np.abs(pose[:3])) > 24 or (self.translation and np.max(np.abs(pose[3:])) > .18):
            return legacy
        features = np.r_[(raw if self.projected else slopes)[0], pose[:6 if self.translation else 3]]
        return predict(features[None], self.variants["eye_head"]) if np.isfinite(features).all() else legacy
