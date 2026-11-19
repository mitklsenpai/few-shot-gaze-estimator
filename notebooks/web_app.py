"""Local web UI. Standard-library HTTP server; existing PyTorch/OpenCV runtime on CPU."""
from __future__ import annotations

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
import uuid
import webbrowser

import numpy as np
import torch

from advanced_calibration import (AdvancedCalibration, COORDINATES, FRAME_BOUNDS, METHOD as ADVANCED,
                                  PHASES, PROFILE_VERSION, fit_metrics, fit_variants, load_profile)
from calibration import METHODS, KS
from dev_evaluation import CALIBRATION_POINTS, EVALUATION_POINTS, TargetSession, save_session, write_json
from gaze_filter import make_smoother
import gaze_runtime as gaze
from mpiigaze_normalization import NormalizedEyeDetector
from screen_geometry import ScreenGeometry

STATIC_ROOT = Path(__file__).with_name("web")
ADVANCED_ENABLED = os.environ.get("GAZE_ADVANCED_CALIBRATION", "1") != "0"
ADVANCED_PROTOCOL = 3


def defaults():
    return dict(participant="myself", k=9, method="screen_ridge", smoother="kalman_ema", ema_alpha=.4,
                checkpoint=str(gaze.default_checkpoint()), face_model=str(gaze.default_face_model()),
                landmark_model=str(Path(__file__).parent / "assets/face_landmarker.task"),
                output_root=str(gaze.drive_project_root() / "checkpoints/PersonalWebcam"),
                camera=0, geometry="")


def display_spec(value):
    if not isinstance(value, dict) or value.get("fullscreen") is not True or value.get("visible") is not True:
        raise ValueError("Giữ tab ở chế độ toàn màn hình khi thu dữ liệu. Bấm bắt đầu để vào lại.")
    numbers = [value.get(k) for k in ("width", "height", "dpr", "screen_width", "screen_height")]
    if any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in numbers) or not np.isfinite(numbers).all():
        raise ValueError("Kích thước trình duyệt không hợp lệ.")
    w, h, dpr, sw, sh = numbers
    # Page zoom changes innerWidth/DPR, but screen.width stays in OS-scaled units.
    if not (320 <= w <= 10000 and 240 <= h <= 10000 and .5 <= dpr <= 5
            and 320 <= sw <= 10000 and 240 <= sh <= 10000):
        raise ValueError("Kích thước hoặc tỷ lệ hiển thị của trình duyệt không hợp lệ.")
    return dict(width=w, height=h, dpr=dpr, screen_width=sw, screen_height=sh)


def settings(payload):
    config = defaults() | payload
    methods = (*METHODS, ADVANCED) if ADVANCED_ENABLED else METHODS
    if config["k"] not in KS or isinstance(config["k"], bool) or config["method"] not in methods:
        raise ValueError("Chọn K=0/5/9 và phương pháp hợp lệ.")
    if config["smoother"] not in ("none", "kalman", "kalman_ema"):
        raise ValueError("Bộ lọc không hợp lệ.")
    alpha = float(config["ema_alpha"])
    if not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("EMA phải nằm trong khoảng 0–1.")
    participant = str(config["participant"]).strip()
    if not participant or participant in (".", "..") or any(c in participant for c in '/\\:<>"|?*'):
        raise ValueError("Tên người dùng không được chứa ký tự đường dẫn.")
    camera = config["camera"]
    if type(camera) is not int or not 0 <= camera <= 9:
        raise ValueError("Camera phải là số từ 0 đến 9.")
    paths = {}
    for name in ("checkpoint", "face_model", "landmark_model"):
        path = Path(str(config[name])).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"Không tìm thấy {name}: {path}. Kiểm tra Google Drive và đường dẫn.")
        paths[name] = path
    output = Path(str(config["output_root"])).expanduser()
    if not str(config["output_root"]).strip() or (output.anchor and not Path(output.anchor).is_dir()):
        raise ValueError("Thư mục lưu không hợp lệ hoặc ổ đĩa chưa kết nối.")
    output = output.resolve()
    if output.is_relative_to(paths["checkpoint"].parent.parent):
        raise ValueError("Chọn thư mục kết quả bên ngoài các fold LOPO.")
    return SimpleNamespace(**paths, output_root=output, participant=participant,
                           k=int(config["k"]), method=config["method"], smoother=config["smoother"],
                           ema_alpha=alpha, camera=camera, camera_hfov=60., seed=42,
                           ridge_lambda=1., device=torch.device("cpu"),
                           geometry=Path(str(config["geometry"])) if config.get("geometry") else None,
                           reuse_advanced=config.get("reuse_advanced") is True, debug_gaze=config.get("debug_gaze") is True)


def clean_json(value):
    if isinstance(value, np.ndarray):
        return clean_json(value.tolist())
    if isinstance(value, np.generic):
        return clean_json(value.item())
    if isinstance(value, dict):
        return {k: clean_json(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [clean_json(v) for v in value]
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


class WebSession:
    """Called on one executor thread: camera, MediaPipe and model never race."""

    def __init__(self):
        self.cap = self.detector = self.processor = self.net = None
        self.session = None
        self.phase = "idle"
        self.role = None
        self.run_id = None
        self.target_token = None
        self.cal_path = self.cal_data = None
        self.indices, self.calibration_ms = [], 0.
        self.summary, self.files = None, {}
        self.advanced = self.advanced_report = None

    def close_camera(self):
        if self.cap is not None:
            self.cap.release()
        if self.detector is not None:
            self.detector.close()
        self.cap = self.detector = self.processor = self.net = None

    def state(self, frame=None, *, preview=None):
        result = dict(phase=self.phase, run_id=self.run_id, role=self.role,
                      summary=self.summary, files=list(self.files), target_token=self.target_token)
        advanced_target = self.advanced is not None and self.phase == "target" and self.role != "evaluation"
        if self.session is not None:
            result.update(points=self.session.points.tolist(), position=self.session.position,
                          total=len(self.session.points), target_state=self.session.state,
                          completed=[t["point_id"] for t in self.session.trials if t["status"] == "accepted"])
            if self.session.current:
                trial = self.session.current
                now = time.monotonic()
                if advanced_target:
                    now = self.advanced.collection_time(now)
                result.update(valid_frames=trial["valid_frames"],
                              progress=float(np.clip((now-trial["window_start"])/self.session.duration, 0, 1)))
        if frame is not None:
            result.update(gaze=clean_json(frame["smoothed_uv"]), valid=bool(frame["valid"]),
                          reason=frame.get("reason", ""), processing_ms=frame.get("processing_ms"))
        if self.advanced is not None:
            result["advanced"] = dict(translation=self.advanced.translation, status=self.advanced.status,
                                      notice=self.advanced.reuse_message, pose=clean_json(self.advanced.pose),
                                      report=self.advanced_report if self.phase == "advanced_review" else None)
            aligning = self.phase == "head_alignment"
            reframing = advanced_target and self.role == "eye_calibration" and self.advanced.paused_at is not None
            if aligning or reframing:
                guide = result["advanced"]["guide"] = dict(bounds=FRAME_BOUNDS, status=self.advanced.frame_status,
                                                           ready=aligning and self.advanced.can_continue)
                if preview:
                    guide["preview"] = b64encode(preview).decode("ascii")
            if advanced_target:
                result["advanced"]["direction"] = self.advanced.directions[self.session.position]
                result["advanced"]["paused"] = self.advanced.paused_at is not None
                if self.session.current:
                    result["progress"] = min(result["progress"], result["valid_frames"] / self.session.min_frames)
            if frame is not None and self.args.debug_gaze:
                target = self.session.target if self.phase == "target" and self.session.state == "target" else None
                result["advanced"]["debug"] = clean_json(dict(raw=frame.get("raw_uv"),
                    corrected=frame.get("calibrated_uv"), target=target))
        return result

    def new_targets(self, role):
        self.role = role
        size = self.geometry.size_px-1
        if self.advanced is not None and role != "evaluation":
            self.session = self.advanced.targets(role, size, self.args.seed)
            self.processor.inference_gate = partial(self.advanced.observe_framing, role=role)
        else:
            points = CALIBRATION_POINTS if role == "calibration" else EVALUATION_POINTS
            self.session = TargetSession(np.rint(points*size)/size, self.args.seed)
        self.target_token = uuid.uuid4().hex
        self.phase = "target"

    def start(self, payload):
        if self.phase not in ("idle", "stopped", "error"):
            raise ValueError("Một phiên đang chạy. Dừng phiên đó trước khi bắt đầu lại.")
        run_id = str(uuid.UUID(payload["run_id"]))
        display = display_spec(payload.get("display"))
        args = settings(payload.get("settings", {}))
        size = (round(display["width"]*display["dpr"]), round(display["height"]*display["dpr"]))
        geometry = ScreenGeometry.load(args.geometry) if args.geometry else ScreenGeometry.estimated(size, (345., 194.))
        if tuple(geometry.size_px) != size:
            raise ValueError("Độ phân giải file hình học không khớp toàn màn hình trình duyệt.")
        if args.k > 0 and args.method not in ("screen_ridge", ADVANCED) and args.geometry is None:
            raise ValueError("Phương pháp 3D cần đường dẫn JSON hình học. Chọn Screen Ridge nếu chưa có.")
        self.args, self.display, self.geometry = args, display, geometry
        self.digest = gaze.sha256_file(args.checkpoint)
        self.run_id = run_id
        self.summary, self.files, self.cal_path, self.cal_data = None, {}, None, None
        self.indices, self.calibration_ms = [], 0.
        self.advanced = self.advanced_report = None
        torch.set_num_threads(min(4, torch.get_num_threads()))
        try:
            self.net = gaze.load_model(args.checkpoint, args.device)
            self.binocular = isinstance(self.net, gaze.BinocularGazeModel)
            profile = gaze.BINOCULAR_PREPROCESSING if self.binocular else gaze.PREPROCESSING
            self.folder = args.output_root / args.participant / profile
            self.folder.mkdir(parents=True, exist_ok=True)
            self.detector = NormalizedEyeDetector(args.face_model, args.landmark_model, args.camera_hfov, geometry.config)
            self.cap = gaze.open_webcam(args.camera, geometry.config.get("camera_size_px"))
            self.processor = gaze.FrameProcessor(self.cap, self.detector, None, args.device, geometry,
                                                smoother=make_smoother(args.smoother, size, args.ema_alpha),
                                                binocular=self.binocular)
            if args.method == ADVANCED:
                self.advanced = AdvancedCalibration(geometry.quality == "calibrated")
                self.advanced_folder = self.folder / ADVANCED
                self.pose_assets = dict(face=gaze.sha256_file(args.face_model), landmark=gaze.sha256_file(args.landmark_model))
                self.detector.track_pose = True
                self.begin_alignment(reuse=args.reuse_advanced)
            elif args.k == 0:
                self.processor.net = self.net
                self.phase, self.role, self.session = "live", None, None
            else:
                self.new_targets("calibration")
            return self.state()
        except Exception:
            self.close_camera()
            self.phase = "error"
            raise

    def check_run(self, payload):
        if not self.run_id or payload.get("run_id") != self.run_id:
            raise ValueError("Phiên không khớp. Dùng tab đã bắt đầu phiên này.")

    def check_display(self, payload):
        current = display_spec(payload.get("display"))
        if current != self.display:
            raise ValueError("Kích thước hoặc zoom trình duyệt đã đổi. Dừng và hiệu chuẩn lại.")

    def acknowledge(self, payload):
        self.check_display(payload)
        if (self.phase != "target" or self.session.state not in ("intro", "next")
                or payload.get("target_token") != self.target_token):
            raise ValueError("Điểm nhìn chưa sẵn sàng hoặc yêu cầu đã cũ.")
        # Browser waits for paint before ACK. Captures only start after server receives it.
        if self.advanced is not None and self.role != "evaluation":
            self.advanced.reset_stability()
            self.advanced.begin_collection()
        self.session.begin_target(time.monotonic())
        return self.state()

    def frame(self, payload):
        self.check_display(payload)
        if self.phase == "head_alignment":
            return self.state(preview=self.observe_alignment())
        if self.phase == "advanced_fitting":
            self.fit_advanced()
            return self.state()
        if self.phase not in ("live", "target"):
            return self.state()
        if self.phase == "target" and self.session.state != "target":
            return self.state()
        if self.phase == "target" and payload.get("target_token") != self.target_token:
            raise ValueError("Frame request belongs to an old target.")
        advanced_target = self.phase == "target" and self.advanced is not None and self.role != "evaluation"
        eye_target = advanced_target and self.role == "eye_calibration"
        frame = self.processor(preview_on_framing_loss=True) if eye_target else self.processor()
        if self.phase == "target":
            if advanced_target:
                self.collect_advanced(frame)
                if self.phase == "target" and self.session.state == "target":
                    return self.state(frame, preview=frame.get("preview_jpeg"))
                return self.state()
            self.session.ingest(frame)
            self.session.advance(time.monotonic())
            if self.session.state == "next":
                self.target_token = uuid.uuid4().hex
            elif self.session.state == "done":
                self.complete()
        return self.state(frame if self.phase == "live" else None)

    def begin_alignment(self, reuse=False):
        self.advanced.begin_alignment()
        self.reuse_advanced = reuse
        self.advanced_report = None
        self.files = {}
        self.processor.net = self.processor.calibration = self.processor.screen_correction = None
        self.processor.inference_gate = None
        self.detector.check_lighting = True
        self.phase, self.role, self.session = "head_alignment", "head_alignment", None
        self.target_token = None

    def observe_alignment(self):
        frame = self.processor(preview=True)
        diagnostics = self.detector.diagnostics
        protocol = self.advanced
        framed = protocol.observe_framing(diagnostics, frame["captured_at"], role=self.role)
        if protocol.frame_status in ("framed", "hold"):
            ready = protocol.observe(frame, diagnostics, self.role)
        else:
            protocol.reset_stability()
            ready = False
        protocol.can_continue = bool(framed and ready)
        return frame.get("preview_jpeg")

    def continue_advanced(self):
        preview = self.observe_alignment()
        if not self.advanced.can_continue:
            return self.state(preview=preview)
        self.detector.check_lighting = False
        if not self.reuse_advanced or not self.load_advanced():
            self.processor.net = self.net
            self.new_targets(PHASES[0])
        return self.state()

    def profile_signature(self):
        return clean_json(dict(modelVersion=self.digest, coordinateSystem=COORDINATES,
            screenConfig=dict(geometry=self.geometry.config, display=self.display),
            preprocessingConfig=dict(profile=self.folder.name, assets=self.pose_assets, camera=self.args.camera,
                                     cameraSize=self.detector.size, hfov=self.args.camera_hfov)))

    def load_advanced(self):
        signature = self.profile_signature()
        for path in sorted(self.advanced_folder.glob("*/profile.json"), reverse=True):
            try:
                profile = load_profile(path, signature)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            # Use the saved neutral reference so the runtime uses the same features as the fit.
            self.advanced.neutral_rotation = np.asarray(profile["neutralRotation"])
            self.advanced.neutral_position = (np.asarray(profile["neutralPosition"]) if self.advanced.translation else None)
            self.advanced.variants = profile["calibrationParameters"]
            self.advanced.reuse_message = "Đã tải profile phù hợp với camera, màn hình và model."
            self.activate_advanced(True)
            return True
        self.advanced.reuse_message = "Chưa có profile tương thích với quy trình này. Cần hiệu chuẩn lại."
        return False

    def collect_advanced(self, frame):
        protocol, session = self.advanced, self.session
        direction = protocol.directions[session.position]
        diagnostics = self.detector.diagnostics
        captured = frame["captured_at"]
        framed = (frame["inference_allowed"] if "inference_allowed" in frame
                  else protocol.observe_framing(diagnostics, captured, role=self.role))
        protocol.update_collection_pause(framed, captured)
        if not framed:
            return
        if (self.role == "eye_calibration" and protocol.resumed_at is not None
                and captured - protocol.resumed_at < session.settle):
            return
        sample = None
        if protocol.observe(frame, diagnostics, self.role):
            sample = protocol.sample(frame, diagnostics, self.role, direction)
        session.ingest(dict(frame_id=frame["frame_id"], captured_at=protocol.collection_time(captured),
                            capture_started=protocol.collection_time(frame.get("capture_started", captured)),
                            valid=sample is not None, sample=sample))
        session.advance(protocol.collection_time(time.monotonic()))
        if session.state == "next":
            self.target_token = uuid.uuid4().hex
        if session.state != "done":
            return
        rows = [dict(r["sample"], point=r["point_id"], group=f'{self.role}:{r["fixation_id"]}',
                     target=r["target_uv"].tolist(), targetPx=(r["target_uv"] * (self.geometry.size_px - 1)).tolist())
                for r in session.accepted_records()]
        protocol.samples[self.role] = rows
        if self.role != PHASES[-1]:
            self.new_targets(PHASES[PHASES.index(self.role) + 1])
        else:
            self.processor.net = self.processor.inference_gate = None
            self.phase, self.role, self.session = "advanced_fitting", "advanced_fitting", None
            self.target_token = None

    def fit_advanced(self):
        protocol = self.advanced
        started = time.monotonic()
        eye, head, white, black = (protocol.samples[phase] for phase in PHASES)
        try:
            protocol.variants = fit_variants(eye, head, white + black, self.args.k, self.args.seed,
                                             protocol.projected, protocol.translation)
        except (ValueError, np.linalg.LinAlgError):
            self.advanced_report = dict(accepted=False, can_continue=False, metrics=[],
                                        message="Không đủ dữ liệu trải đều để fit cả phương án dự phòng. Hãy hiệu chuẩn lại.")
            self.phase = "advanced_review"
            return
        finally:
            self.calibration_ms = (time.monotonic() - started) * 1000
        self.review_advanced(eye + head + white + black)

    def review_advanced(self, rows):
        protocol = self.advanced
        metrics = fit_metrics(rows, protocol.variants, self.geometry.size_px,
                              protocol.projected, protocol.translation)
        accepted = protocol.variants["eye_head"] is not None
        created = datetime.now(timezone.utc)
        path = self.advanced_folder / (created.strftime("%Y%m%dT%H%M%S%fZ") + "_" + uuid.uuid4().hex)
        profile = dict(type=ADVANCED, version=PROFILE_VERSION, accepted=accepted, **self.profile_signature(), createdAt=created.isoformat(),
                       calibrationParameters=protocol.variants, calibrationMetrics=metrics,
                       metricsData="fitting_samples",
                       neutralRotation=protocol.neutral_rotation.tolist(), neutralPosition=clean_json(protocol.neutral_position))
        write_json(path / "samples.json", rows)
        write_json(path / "profile.json", profile)
        self.files = {name: path / name for name in ("profile.json", "samples.json")}
        self.advanced_report = dict(accepted=accepted, can_continue=True, metrics=metrics,
            message=("Đã tính và lưu hiệu chỉnh cá nhân từ mẫu của bốn pha." if accepted else
                     "Không tính được hiệu chỉnh mắt và đầu. Có thể thử lại hoặc tiếp tục với Screen Ridge."))
        self.phase, self.session = "advanced_review", None

    def activate_advanced(self, accepted):
        self.processor.net = self.net
        self.processor.calibration = None if accepted else self.advanced.variants["existing"]
        self.processor.screen_correction = self.advanced.correct if accepted else None
        self.processor.inference_gate = None
        if not accepted:
            self.advanced.reuse_message = "Đang dùng Screen Ridge dự phòng."
        self.processor.smoother.reset()
        self.phase, self.role, self.session = "live", None, None

    def metadata(self):
        config = gaze.session_config(self.args, self.geometry.size_px.astype(int).tolist(), self.geometry,
                                     self.digest, self.detector.size, binocular=self.binocular)
        config.update(role=self.role, capture_id=self.processor.capture_id,
                      browser=self.display, frontend="vanilla-web-v1", pixel_units="physical pixels (CSS px * devicePixelRatio)",
                      calibration_session=str(self.cal_path.resolve()) if self.cal_path else None,
                      calibration_indices=self.indices, calibration_time_ms=self.calibration_ms)
        if self.advanced is not None and self.processor.screen_correction is None:
            config.update(method="screen_ridge", K=self.args.k or 9)
        return config

    def save(self):
        path = self.folder / "sessions" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_" + self.role)
        summary = save_session(path, self.session, self.metadata())
        write_json(self.folder / (self.role+".json"), dict(session=str(path.relative_to(self.folder))))
        return path, summary

    def complete(self):
        path, summary = self.save()
        if self.role == "calibration":
            self.cal_path = path
            self.cal_data, _ = gaze.read_session(path)
            calibration, self.indices, self.calibration_ms = gaze.fit_personal(
                self.net, self.cal_data, self.geometry, self.args.method, self.args.k, self.args.seed,
                self.args.ridge_lambda, self.args.device)
            self.processor.net, self.processor.calibration = self.net, calibration
            self.processor.smoother.reset()
            self.phase, self.role, self.session = "live", None, None
        else:
            if self.cal_path is not None:
                from personal_eval import evaluate_personal
                accepted = self.session.accepted_records()
                cache = dict(checkpoint_sha256=self.digest, frame_ids=[r["frame_id"] for r in accepted],
                             gaze=np.asarray([r["gaze_raw"] for r in accepted]), features=np.asarray([r["features"] for r in accepted]))
                try:
                    result = evaluate_personal(path, self.args.checkpoint, self.args.method, self.args.ridge_lambda,
                                               self.args.device, net=self.net, prediction_cache=cache,
                                               compare_options=True)
                except (OSError, ValueError, RuntimeError) as error:
                    summary["fewshot_error"] = str(error)
                else:
                    summary.update(fewshot_summary=result["summary"], fewshot_output=str(result["output"]),
                                   method_filter_comparison=result.get("comparison", []))
                write_json(path / "summary.json", summary)
            self.summary, self.phase = summary, "report"
            self.files = {p.relative_to(path).as_posix(): p for p in path.rglob("*") if p.is_file()
                          and p.suffix in (".json", ".csv", ".png")}

    def stop(self):
        try:
            if self.phase == "target" and self.session is not None and (self.advanced is None or self.role == "evaluation"):
                self.session.cancelled = True
                if self.session.current and self.session.current["status"] == "active":
                    self.session.current.update(status="cancelled", reason="browser_stopped", ended_at=time.monotonic())
                self.save()
        finally:
            self.close_camera()
            self.phase, self.session, self.role = "stopped", None, None
        return self.state()

    def command(self, name, payload):
        if name == "start":
            try:
                return self.start(payload)
            except Exception:
                if self.phase in ("idle", "stopped", "error"):
                    self.close_camera()
                raise
        self.check_run(payload)
        if name == "stop":
            return self.stop()
        try:
            if name == "target":
                return self.acknowledge(payload)
            if name == "frame":
                return self.frame(payload)
            if name == "advanced_continue" and self.phase == "head_alignment":
                self.check_display(payload)
                return self.continue_advanced()
            if name == "recalibrate" and self.phase == "advanced_review":
                self.check_display(payload)
                self.begin_alignment()
                return self.state()
            if name == "accept_advanced" and self.phase == "advanced_review" and self.advanced_report["can_continue"]:
                self.check_display(payload)
                self.activate_advanced(self.advanced_report["accepted"])
                return self.state()
            if name == "evaluate" and self.phase == "live":
                self.check_display(payload)
                self.new_targets("evaluation")
                self.processor.smoother.reset()
                return self.state()
            if name == "retry" and self.phase == "target" and self.session.state == "retry":
                self.check_display(payload)
                self.session.advance(time.monotonic(), ord("r"))
                self.target_token = uuid.uuid4().hex
                return self.state()
            if name == "resume" and self.phase == "report":
                self.check_display(payload)
                self.phase, self.role, self.session = "live", None, None
                self.processor.smoother.reset()
                return self.state()
            raise ValueError("Thao tác không phù hợp với trạng thái hiện tại.")
        except Exception:
            self.stop()
            raise


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, engine=None):
        super().__init__(address, Handler)
        self.engine = engine or WebSession()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.token = secrets.token_urlsafe(24)
        self.last_request = time.monotonic()
        self.closing = threading.Event()
        self.watchdog = threading.Thread(target=self.watch, daemon=True)
        self.watchdog.start()

    def watch(self):
        while not self.closing.wait(2):
            if time.monotonic()-self.last_request > 15:
                self.worker.submit(self.expire)

    def expire(self):
        if time.monotonic()-self.last_request > 15 and self.engine.cap is not None:
            self.engine.stop()

    def dispatch(self, name, payload):
        try:
            return self.engine.command(name, payload)
        finally:
            # Update on the camera worker before a queued expiry check can run.
            self.last_request = time.monotonic()

    def server_close(self):
        self.closing.set()
        try:
            self.worker.submit(self.engine.stop).result()
        finally:
            self.worker.shutdown(wait=True)
            super().server_close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def allowed_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

    def reply(self, status, value, mime="application/json; charset=utf-8"):
        body = json.dumps(clean_json(value), ensure_ascii=False, allow_nan=False).encode() if not isinstance(value, bytes) else value
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if not self.allowed_host():
            return self.reply(403, {"error": "Localhost only"})
        path = urlsplit(self.path)
        if path.path == "/api/defaults":
            return self.reply(200, dict(settings=defaults(), token=self.server.token,
                                        advanced_enabled=ADVANCED_ENABLED, advanced_protocol=ADVANCED_PROTOCOL))
        if path.path == "/api/file":
            name = parse_qs(path.query).get("name", [""])[0]
            file = self.server.engine.files.get(name)
            if file is None:
                return self.reply(404, {"error": "Không tìm thấy báo cáo"})
            return self.reply(200, file.read_bytes(), mimetypes.guess_type(str(file))[0] or "application/octet-stream")
        files = {"/": "index.html", "/app.js": "app.js", "/advanced_ui.js": "advanced_ui.js",
                 "/gaze_overlay.js": "gaze_overlay.js", "/style.css": "style.css"}
        if path.path not in files:
            return self.reply(404, {"error": "Not found"})
        file = STATIC_ROOT / files[path.path]
        self.reply(200, file.read_bytes(), {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}[file.suffix])

    def do_POST(self):
        origins = (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}")
        if (not self.allowed_host() or self.headers.get("Origin") not in origins
                or self.headers.get("X-Gaze-Token") != self.server.token):
            return self.reply(403, {"error": "Mở ứng dụng từ địa chỉ localhost đang chạy."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 32768:
                raise ValueError("Request too large or empty")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request")
            name = urlsplit(self.path).path.removeprefix("/api/")
            if name == "heartbeat":
                if payload.get("run_id") != self.server.engine.run_id or not payload.get("run_id"):
                    raise ValueError("Phiên không khớp")
                self.server.last_request = time.monotonic()
                return self.reply(200, {"ok": True})
            if name not in ("start", "target", "frame", "evaluate", "retry", "resume", "stop",
                            "advanced_continue", "recalibrate", "accept_advanced"):
                return self.reply(404, {"error": "Not found"})
            self.server.last_request = time.monotonic()
            result = self.server.worker.submit(self.server.dispatch, name, payload).result()
            self.reply(200, result)
        except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
            self.reply(400, {"error": str(error)})
        except Exception as error:
            self.server.worker.submit(self.server.engine.stop).result()
            self.reply(500, {"error": f"Không thể tiếp tục: {error}"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = LocalServer(("127.0.0.1", args.port))
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Eye Tracking: {url} — Ctrl+C để dừng server", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
