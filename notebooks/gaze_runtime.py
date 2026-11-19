"""Webcam inference, calibration and session validation."""
from pathlib import Path
import hashlib
import json
import sys
import time
import uuid

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from calibration import KS, apply_calibration, calibration_indices, fit_calibration, gaze_slopes
from dev_evaluation import SCHEMA_VERSION
from model import BinocularGazeModel, GazeModel
from mpiigaze_normalization import camera_gaze
from screen_geometry import NORMALIZATION, ScreenGeometry, unit

INPUT_EYE = "left"
INPUT_HW = (36, 60)
PREPROCESSING = "left-image-calibration-v3"
BINOCULAR_PREPROCESSING = "binocular-image-calibration-v1"


def drive_project_root():
    direct = Path("G:/GazeEstimation")
    mounted = Path("G:/My Drive/GazeEstimation")
    if direct.is_dir():
        return direct
    return mounted if mounted.parent.is_dir() else direct


def default_checkpoint():
    return Path(__file__).resolve().parent.parent / "checkpoints/binocular/p06/best.pth"


def default_face_model():
    for root in (drive_project_root(), Path("G:/My Drive/GazeEstimation")):
        for suffix in ("datasets/MPIIGaze/6 points-based face model.mat", "datasets/MPIIGaze/Data/6 points-based face model.mat"):
            path = root / suffix
            if path.is_file():
                return path
    return drive_project_root() / "datasets/MPIIGaze/6 points-based face model.mat"


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_model(checkpoint, device):
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)["model"]
    net = BinocularGazeModel() if "regression_head.0.weight" in state else GazeModel()
    net.load_state_dict(state, strict=True)
    net.to(device=device, memory_format=torch.channels_last)
    return net.eval().requires_grad_(False)


@torch.inference_mode()
def predict_vectors(net, eyes, device, batch_size=32, return_features=False, *, right_eyes=None):
    eyes = np.asarray(eyes)
    if eyes.dtype != np.uint8 or eyes.ndim != 3 or tuple(eyes.shape[1:]) != INPUT_HW or batch_size < 1:
        raise ValueError("Expected uint8 (N,36,60) left-eye images and positive batch size")
    binocular = isinstance(net, BinocularGazeModel)
    if binocular != (right_eyes is not None):
        raise ValueError("Saved eye images do not match the checkpoint inputs")
    inputs = [eyes]
    if binocular:
        right_eyes = np.asarray(right_eyes)
        if right_eyes.dtype != np.uint8 or right_eyes.shape != eyes.shape:
            raise ValueError("Expected matching uint8 (N,36,60) right-eye images")
        inputs.append(right_eyes)
    predictions, embeddings = [], []
    net.eval()
    for start in range(0, len(eyes), batch_size):
        images = [torch.from_numpy(eye[start:start+batch_size].copy()).unsqueeze(1)
                  .to(device=device, dtype=torch.float32, memory_format=torch.channels_last) / 255. for eye in inputs]
        if return_features:
            feature = net.forward_features(*images)
            prediction = net.regression_head(feature)
            embeddings.append(feature.cpu().numpy())
        else:
            prediction = net(*images)
        predictions.append(F.normalize(prediction, dim=1).cpu().numpy())
    vectors = unit(np.concatenate(predictions).astype(float)) if predictions else np.empty((0, 3))
    if return_features:
        return vectors, np.concatenate(embeddings).astype(float) if embeddings else np.empty((0, 1024 if binocular else 512))
    return vectors


def choose_device(value):
    if value == "auto":
        value = "cuda:0" if torch.cuda.is_available() else "cpu"
    device = torch.device(value)
    if device.type not in ("cpu", "cuda") or (device.type == "cuda" and not torch.cuda.is_available()):
        raise ValueError("Device unavailable; use cpu or an available CUDA GPU")
    return device


def open_webcam(index, image_size=None):
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"Không mở được webcam {index}. Đóng ứng dụng đang dùng camera hoặc chọn camera khác.")
    if image_size is not None:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(image_size[0]))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(image_size[1]))
    return cap


def session_config(args, wh, geometry, digest, camera_size=None, *, binocular=False):
    return dict(participant=args.participant, checkpoint=str(args.checkpoint.resolve()),
                checkpoint_sha256=digest, preprocessing=BINOCULAR_PREPROCESSING if binocular else PREPROCESSING,
                normalization=NORMALIZATION, input_eye="both" if binocular else INPUT_EYE,
                input_hw=list(INPUT_HW), screen_size_px=list(wh),
                camera_index=args.camera, camera_hfov=args.camera_hfov,
                camera_size_px=list(camera_size) if camera_size is not None else None,
                geometry=geometry.config, geometry_label_quality=geometry.quality,
                seed=args.seed, method=args.method, K=args.k, ridge_lambda=args.ridge_lambda,
                smoother=args.smoother, ema_alpha=args.ema_alpha, device=str(args.device),
                torch_version=str(torch.__version__), numpy_version=np.__version__,
                source_sha256={name: sha256_file(Path(__file__).with_name(name)) for name in (
                    "model.py", "calibration.py", "mpiigaze_normalization.py", "screen_geometry.py",
                    "gaze_filter.py", "dev_evaluation.py", "gaze_runtime.py")})


def read_session(folder):
    folder = Path(folder)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    if (config.get("schema_version") != SCHEMA_VERSION
            or config.get("preprocessing") not in (PREPROCESSING, BINOCULAR_PREPROCESSING)
            or config.get("normalization") != NORMALIZATION):
        raise ValueError("Incompatible old profile; collect a new v3 session")
    with np.load(folder / "samples.npz", allow_pickle=False) as archive:
        data = {k: archive[k].copy() for k in archive.files}
    n = len(data["eyes"])
    if config["preprocessing"] == BINOCULAR_PREPROCESSING:
        right = data.get("right_eyes")
        if right is None or right.shape != (n, *INPUT_HW) or right.dtype != np.uint8:
            raise ValueError("Invalid session array: right_eyes")
    for key, shape in (("eyes", (36, 60)), ("matrices", (3, 3)), ("origins", (3,)),
                       ("targets_uv", (2,)), ("frame_id", ()), ("fixation_id", ()),
                       ("point_id", ()), ("captured_at", ()), ("gaze_targets_camera", (3,)),
                       ("gaze_labels_normalized", (3,))):
        if data[key].shape != (n, *shape) or not np.isfinite(data[key]).all():
            raise ValueError(f"Invalid session array: {key}")
    if (data["eyes"].dtype != np.uint8 or len(set(data["frame_id"].tolist())) != n
            or any(not np.issubdtype(data[k].dtype, np.integer) for k in ("frame_id", "fixation_id", "point_id"))):
        raise ValueError("Wrong image type or duplicate frame IDs")
    if np.any(np.abs(np.linalg.det(data["matrices"])) < 1e-9):
        raise ValueError("Singular normalization matrix")
    if np.any((data["targets_uv"] < 0) | (data["targets_uv"] > 1)):
        raise ValueError("Target outside screen")
    if n and (np.any(np.diff(data["captured_at"]) <= 0) or np.any(np.diff(data["frame_id"]) <= 0)):
        raise ValueError("Session frames must retain capture order")
    accepted = {t["fixation_id"]: t for t in config["trials"] if t["status"] == "accepted"}
    for index in range(n):
        trial = accepted.get(int(data["fixation_id"][index]))
        if (trial is None or not trial["window_start"] <= data["captured_at"][index] <= trial["window_end"]
                or data["point_id"][index] != trial["point_id"]
                or not np.allclose(data["targets_uv"][index], config["points"][trial["point_id"]])):
            raise ValueError("Image does not match an accepted fixation and its target")
    geometry = ScreenGeometry(config["geometry"])
    if (not np.allclose(data["gaze_targets_camera"], geometry.target_camera(data["targets_uv"]))
            or not np.allclose(data["gaze_labels_normalized"], geometry.target_gaze(
                data["targets_uv"], data["origins"], data["matrices"]))):
        raise ValueError("Saved gaze labels do not match geometry")
    if config["status"] == "complete" and (len(accepted) != len(config["points"])
            or {t["point_id"] for t in accepted.values()} != set(range(len(config["points"])))):
        raise ValueError("Session is missing accepted targets")
    return data, config


def fit_personal(net, data, geometry, method, k, seed, strength, device):
    """Only selected images are inferred; time includes preprocessing, inference and fit."""
    indices, fits = fit_personal_methods(net, data, (method,), k, seed, strength, device)
    model, elapsed, error = fits[method]
    if error is not None:
        raise error
    return model, indices, elapsed


def fit_personal_methods(net, data, methods, k, seed, strength, device):
    """Fit each method on the same selected images and the same backbone outputs."""
    if k not in KS:
        raise ValueError("K must be 0,5,9")
    if k == 0:
        return [], {method: (None, 0., None) for method in methods}
    indices = calibration_indices(len(data["eyes"]), seed)[:k]
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    started = time.perf_counter()
    right = data.get("right_eyes")
    vectors, features = predict_vectors(net, data["eyes"][indices], device, return_features=True,
                                        right_eyes=right[indices] if right is not None else None)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    inference_ms = (time.perf_counter()-started)*1000
    fits = {}
    for method in methods:
        started = time.perf_counter()
        try:
            if method == "screen_ridge":
                source = gaze_slopes(camera_gaze(vectors, data["matrices"][indices]))
                target = data["targets_uv"][indices]
            else:
                source, target = vectors, data["gaze_labels_normalized"][indices]
            model = fit_calibration(source, target, method, features, strength)
        except (ValueError, np.linalg.LinAlgError) as error:
            fits[method] = (None, None, error)
        else:
            fits[method] = (model, inference_ms + (time.perf_counter()-started)*1000, None)
    return indices.tolist(), fits


def predictions_to_screen(vectors, embeddings, matrices, origins, geometry, calibration):
    camera = camera_gaze(vectors, matrices)
    raw, raw_valid = geometry.project(origins, camera)
    if calibration is None:
        return raw, raw.copy(), raw_valid, raw_valid.copy(), np.asarray(vectors, float).copy()
    if calibration["method"] == "screen_ridge":
        corrected = apply_calibration(gaze_slopes(camera), calibration)
        valid = np.isfinite(corrected).all(axis=1)
        calibrated_vectors = None
    else:
        calibrated_vectors = apply_calibration(vectors, calibration, embeddings)
        corrected, valid = geometry.project(origins, camera_gaze(calibrated_vectors, matrices))
    return raw, corrected, raw_valid, valid, calibrated_vectors


class FrameProcessor:
    """Single worker owns capture/detection/inference; failed frames retain their identity."""

    def __init__(self, cap, detector, net, device, geometry, calibration=None, smoother=None, *, binocular=False):
        self.cap, self.detector, self.net, self.device = cap, detector, net, device
        self.geometry, self.calibration, self.smoother = geometry, calibration, smoother
        self.sequence = 0
        self.capture_id = uuid.uuid4().hex
        self.binocular = binocular
        self.screen_correction = None
        self.inference_gate = None

    def __call__(self, *, preview=False, preview_on_framing_loss=False):
        started = time.monotonic()
        ok, frame = self.cap.read()
        captured = time.monotonic()
        if not ok:
            raise RuntimeError("Không đọc được ảnh webcam. Hãy kiểm tra kết nối camera.")
        self.sequence += 1
        record = dict(frame_id=self.sequence, capture_id=self.capture_id, capture_started=started, captured_at=captured,
                      valid=False, reason="", eye=None, matrix=None, origin=None,
                      raw_uv=None, calibrated_uv=None, smoothed_uv=None)
        crop = self.detector.crop_both_eyes if self.binocular else self.detector.crop_left_eye
        eye, right_eye = crop(frame)
        allowed = True
        if self.inference_gate is not None:
            allowed = self.inference_gate(self.detector.diagnostics, captured)
            record["inference_allowed"] = allowed
        if preview or (preview_on_framing_loss and not allowed):
            height, width = frame.shape[:2]
            scale = min(1., 400 / width, 260 / height)
            thumbnail = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))),
                                   interpolation=cv2.INTER_AREA) if scale < 1 else frame
            ok, jpeg = cv2.imencode(".jpg", thumbnail, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                record["preview_jpeg"] = jpeg.tobytes()
        if eye is None:
            record["reason"] = self.detector.reason
        else:
            record.update(valid=True, eye=eye.copy(), matrix=self.detector.matrix.copy(),
                          origin=self.detector.eye_center.copy(), reprojection_px=self.detector.diagnostics.get("reprojection_px"))
            if self.binocular:
                record["right_eye"] = right_eye.copy()
            if self.net is not None and allowed:
                vectors, features = predict_vectors(self.net, eye[None], self.device, return_features=True,
                                                    right_eyes=right_eye[None] if self.binocular else None)
                raw, corrected, _, valid, corrected_gaze = predictions_to_screen(
                    vectors, features, record["matrix"][None], record["origin"][None], self.geometry, self.calibration)
                if self.screen_correction is not None:
                    corrected = self.screen_correction(vectors, raw, record["matrix"], self.detector.diagnostics)
                    valid = np.isfinite(corrected).all(axis=1)
                record.update(raw_uv=raw[0], calibrated_uv=corrected[0], gaze_raw=vectors[0],
                              gaze_calibrated=corrected_gaze[0] if corrected_gaze is not None else None,
                              features=features[0])
                if valid[0] and self.smoother is not None:
                    scale = self.geometry.size_px - 1
                    record["smoothed_uv"] = np.asarray(self.smoother.step(*(corrected[0]*scale), timestamp=captured)) / scale
                elif not valid[0]:
                    record["reason"] = "invalid_screen_projection"
        record["processing_ms"] = (time.monotonic()-started)*1000
        return record
