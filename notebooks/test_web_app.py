"""Local HTTP/session regression checks, with camera and checkpoint replaced by fixtures."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
import uuid

import cv2
import numpy as np

import web_app as web
import gaze_runtime as gaze


DISPLAY = dict(width=1000, height=600, dpr=1, screen_width=1000, screen_height=600,
               visible=True, fullscreen=True)


class DisplayTests(unittest.TestCase):
    def test_fullscreen_accepts_zoomed_viewport_and_windows_scaling(self):
        # One physical 1920x1080 monitor at 150% Windows scaling, multiple page zooms.
        for width, height, dpr in ((1280, 720, 1.5), (1024, 576, 1.875), (1600, 900, 1.2)):
            value = dict(DISPLAY, width=width, height=height, dpr=dpr, screen_width=1280, screen_height=720)
            with self.subTest(width=width, dpr=dpr):
                actual = web.display_spec(value)
                self.assertEqual((round(actual["width"]*actual["dpr"]),
                                  round(actual["height"]*actual["dpr"])), (1920, 1080))
                self.assertEqual(actual["screen_width"], 1280)

    def test_windowed_hidden_and_invalid_measurements_are_still_rejected(self):
        for override in (dict(fullscreen=False), dict(visible=False), dict(width=0),
                         dict(screen_width=-1), dict(height=float("nan")), dict(dpr=float("inf")),
                         dict(dpr=True)):
            with self.subTest(override=override), self.assertRaises(ValueError):
                web.display_spec(DISPLAY | override)


class RuntimeCorrectionTests(unittest.TestCase):
    def test_frame_processor_passes_corrected_gaze_to_the_existing_smoother(self):
        cap, detector, smoother = MagicMock(), MagicMock(), MagicMock()
        cap.read.return_value = True, np.zeros((480, 640, 3), np.uint8)
        detector.crop_left_eye.return_value = np.zeros((36, 60), np.uint8), None
        detector.matrix = np.eye(3)
        detector.eye_center = np.array([0., 90., 620.])
        detector.diagnostics = {"reprojection_px": 1.}
        smoother.step.side_effect = lambda x, y, **_: (x, y)
        geometry = web.ScreenGeometry.estimated((1000, 600), (345., 194.))
        processor = gaze.FrameProcessor(cap, detector, object(), None, geometry, smoother=smoother)
        processor.screen_correction = MagicMock(return_value=np.array([[.2, .8]]))
        with patch.object(gaze, "predict_vectors", return_value=(np.array([[0., 0., -1.]]), np.ones((1, 2)))):
            record = processor()
        self.assertFalse(np.allclose(record["raw_uv"], record["calibrated_uv"]))
        np.testing.assert_allclose(record["smoothed_uv"], [.2, .8])
        np.testing.assert_allclose(smoother.step.call_args.args, [.2 * 999, .8 * 599])
        processor.inference_gate = lambda diagnostics, timestamp: False
        with patch.object(gaze, "predict_vectors") as predict:
            record = processor()
        self.assertFalse(record["inference_allowed"])
        predict.assert_not_called()
        self.assertNotIn("preview_jpeg", record)
        preview = processor(preview_on_framing_loss=True)["preview_jpeg"]
        decoded = cv2.imdecode(np.frombuffer(preview, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(decoded.shape, (260, 347, 3))
        processor.inference_gate = lambda diagnostics, timestamp: True
        with patch.object(gaze, "predict_vectors", return_value=(np.array([[0., 0., -1.]]), np.ones((1, 2)))):
            self.assertNotIn("preview_jpeg", processor(preview_on_framing_loss=True))


class WebSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        checkpoint = root / "LOPO/p01/best.pth"
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_bytes(b"TEST FIXTURE")
        self.config = dict(checkpoint=str(checkpoint), face_model=str(checkpoint), landmark_model=str(checkpoint),
                           output_root=str(root / "output"), participant="fixture", k=9, method="screen_ridge")
        self.engine = web.WebSession()
        self.cap, self.detector = MagicMock(), MagicMock()
        self.detector.size = (640, 480)
        self.processor = MagicMock()
        self.processor.capture_id = "fixture-capture"
        self.clock = 100.
        self.frame_id = 0
        def capture():
            self.clock += .03
            self.frame_id += 1
            return dict(frame_id=self.frame_id, captured_at=self.clock, capture_started=self.clock-.001,
                        valid=True, reason="", eye=np.zeros((36, 60), np.uint8), matrix=np.eye(3),
                        origin=np.array([0., 100., 600.]), raw_uv=np.array([.5, .5]),
                        calibrated_uv=np.array([.5, .5]), smoothed_uv=np.array([.5, .5]),
                        gaze_raw=np.array([0., 0., -1.]), features=np.ones(4), processing_ms=2.)
        self.processor.side_effect = capture
        patches = [patch.object(web, "NormalizedEyeDetector", return_value=self.detector),
                   patch.object(gaze, "open_webcam", return_value=self.cap),
                   patch.object(gaze, "FrameProcessor", return_value=self.processor),
                   patch.object(gaze, "load_model", return_value=object()),
                   patch.object(gaze, "fit_personal", return_value=({"method": "screen_ridge"}, list(range(9)), 2.)),
                   patch.object(web.time, "monotonic", side_effect=lambda: self.clock)]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.engine.close_camera)
        self.run_id = str(uuid.uuid4())

    def payload(self, **extra):
        return dict(run_id=self.run_id, display=dict(DISPLAY), **extra)

    def start(self, k=9):
        return self.engine.command("start", self.payload(settings=self.config | {"k": k}))

    def collect(self, count):
        self.assertEqual(len(self.engine.session.points), count)
        self.engine.session.settle = .01
        self.engine.session.duration = .03
        self.engine.session.min_frames = 2
        for i in range(count):
            self.assertEqual(self.engine.session.position, i)
            token = self.engine.target_token
            before = self.processor.call_count
            self.engine.command("frame", self.payload(target_token=token))
            self.assertEqual(before, self.processor.call_count, "Captured before target painted/acknowledged")
            self.engine.command("target", self.payload(target_token=token))
            for _ in range(2):
                state = self.engine.command("frame", self.payload(target_token=token))
        return state

    def test_calibration_to_live_to_twenty_points_report_then_resume(self):
        import personal_eval
        self.assertEqual(self.start()["phase"], "target")
        live = self.collect(9)
        self.assertEqual(live["phase"], "live")
        self.assertEqual(self.engine.indices, list(range(9)))
        self.assertTrue(self.engine.cal_path.is_dir())
        self.engine.command("evaluate", self.payload())
        with patch.object(personal_eval, "evaluate_personal", return_value={"summary": [{"K": k} for k in (0, 5, 9)], "output": "fixture"}) as replay:
            result = self.collect(20)
        self.assertEqual(result["phase"], "report")
        self.assertEqual(result["summary"]["n_accepted_targets"], 20)
        self.assertIn("summary.json", result["files"])
        self.assertEqual(len(replay.call_args.kwargs["prediction_cache"]["frame_ids"]), 40)
        self.assertTrue(replay.call_args.kwargs["compare_options"])
        self.assertEqual(self.engine.command("resume", self.payload())["phase"], "live")
        self.assertEqual(self.engine.command("stop", self.payload())["phase"], "stopped")
        self.cap.release.assert_called_once()
        self.detector.close.assert_called_once()

    def test_zero_shot_never_collects_or_fits(self):
        self.assertEqual(self.start(0)["phase"], "live")
        gaze.fit_personal.assert_not_called()
        self.assertIsNone(self.engine.cal_path)
        self.engine.command("evaluate", self.payload())
        state = self.collect(20)
        self.assertEqual(state["summary"]["K"], 0)
        self.assertEqual(state["summary"]["calibration_time_ms"], 0.)
        self.assertNotIn("fewshot_summary", state["summary"])

    def exercise_advanced_session(self):
        original_capture = self.processor.side_effect
        position = np.array([0., 0., 620.])
        outline = np.array([[.50, .22], [.27, .50], [.50, .78], [.73, .50]])
        offset = np.zeros(2)
        lighting = "too_dark"
        eyes_visible = True

        def capture(*, preview=False, preview_on_framing_loss=False):
            frame = original_capture()
            self.clock += .15
            frame["captured_at"] = self.clock
            angles = np.zeros(3)
            target = np.array([.5, .5])
            if self.engine.phase == "target":
                session = self.engine.session
                target = session.target
                direction = self.engine.advanced.directions[session.position]
                movement = {"yaw_left": (0, -1), "yaw_right": (0, 1), "pitch_up": (1, -1), "pitch_down": (1, 1)}
                if direction in movement:
                    axis, sign = movement[direction]
                    angles[axis] = sign * 12
                if self.engine.role == "head_calibration" and session.position in (0, 1):
                    angles[0] = 0 if session.position == 0 else -12
                if self.engine.role == "eye_calibration" and session.position == 0:
                    angles[0] = 15
            rotation, _ = cv2.Rodrigues(np.deg2rad(angles[[1, 0, 2]]))
            slopes = (target - .5) * .7 + angles @ np.array([[.011, .002], [-.002, .013], [.006, -.005]])
            vector = np.r_[slopes, -1.]
            frame.update(gaze_raw=vector / np.linalg.norm(vector), raw_uv=slopes / .7 + .5, reprojection_px=1.,
                         valid=eyes_visible)
            self.detector.diagnostics = dict(head_rotation=rotation, head_position=position,
                                             outline=(outline + offset).tolist(), lighting=lighting)
            if self.processor.inference_gate is not None:
                frame["inference_allowed"] = self.processor.inference_gate(self.detector.diagnostics, self.clock)
            if preview or (preview_on_framing_loss and not frame["inference_allowed"]):
                frame["preview_jpeg"] = b"fixture JPEG"
            return frame

        self.processor.side_effect = capture
        config = self.config | dict(method=web.ADVANCED, debug_gaze=True)
        state = self.engine.command("start", self.payload(settings=config))
        self.assertEqual(state["phase"], "head_alignment")
        offset[0] = .4
        state = self.engine.command("advanced_continue", self.payload())
        self.assertEqual(state["phase"], "head_alignment")
        self.assertFalse(state["advanced"]["guide"]["ready"])
        self.assertEqual(state["advanced"]["guide"]["preview"], "Zml4dHVyZSBKUEVH")
        offset[0] = 0.
        for _ in range(4):
            state = self.engine.command("frame", self.payload())
        self.assertEqual(state["advanced"]["status"], "too_dark")
        self.assertFalse(state["advanced"]["guide"]["ready"])
        lighting = "good"
        eyes_visible = False
        state = self.engine.command("advanced_continue", self.payload())
        self.assertEqual(state["advanced"]["status"], "find_eyes")
        self.assertFalse(state["advanced"]["guide"]["ready"])
        eyes_visible = True
        state = self.continue_advanced_intro("head_alignment")
        for role, total in zip(web.PHASES, (16, 8, 4, 4)):
            self.assertEqual((state["phase"], state["role"], state["total"]), ("target", role, total))
            for index in range(total):
                token = state["target_token"]
                self.assertEqual(state["position"], index)
                before = self.processor.call_count
                self.engine.command("frame", self.payload(target_token=token))
                self.assertEqual(self.processor.call_count, before)
                if role == "eye_calibration" and index == 0:
                    self.clock += 4.5  # The camera was idle during the countdown and target animation.
                self.engine.command("target", self.payload(target_token=token))
                if role == "eye_calibration" and index == 0:
                    self.check_paused_target(token, offset)
                for _ in range(28):
                    state = self.engine.command("frame", self.payload(target_token=token))
                    if state["phase"] != "target" or state["target_state"] == "next" or state["role"] != role:
                        break
                self.assertNotEqual(state.get("target_state"), "retry")
        self.assertEqual(state["phase"], "advanced_fitting")
        self.assertNotIn("guide", state["advanced"])
        state = self.engine.command("frame", self.payload())
        self.assertEqual(state["phase"], "advanced_review")
        return state, config

    def continue_advanced_intro(self, phase):
        for _ in range(3):
            state = self.engine.command("frame", self.payload())
            self.assertEqual(state["phase"], phase, "Wait for confirmation even if framed")
        self.assertTrue(state["advanced"]["guide"]["ready"])
        return self.engine.command("advanced_continue", self.payload())

    def check_paused_target(self, token, offset):
        payload = self.payload(target_token=token)
        for _ in range(7):
            looking = self.engine.command("frame", payload)["advanced"]
            self.assertFalse(looking["paused"])
            self.assertNotIn("guide", looking)
        offset[0] = .12  # Outside the oval while the entire face is still inside the webcam image.
        first = self.engine.command("frame", payload)
        self.assertGreater(first["valid_frames"], 0)
        self.assertTrue(first["advanced"]["paused"])
        for _ in range(90):  # More than the target timeout in real time.
            state = self.engine.command("frame", payload)
            guide = state["advanced"]["guide"]
            self.assertEqual(guide["status"], "center")
            self.assertEqual(guide["preview"], "Zml4dHVyZSBKUEVH")
        self.assertEqual((state["target_state"], state["position"]), ("target", 0))
        self.assertEqual((state["valid_frames"], state["progress"]), (first["valid_frames"], first["progress"]))
        offset[0] = 0.
        resumed = self.engine.command("frame", payload)
        self.assertFalse(resumed["advanced"]["paused"])
        self.assertNotIn("guide", resumed["advanced"])
        self.assertEqual(resumed["position"], 0)
        self.assertEqual(resumed["valid_frames"], first["valid_frames"])

    def test_advanced_alignment_four_phases_and_profile_reuse(self):
        state, config = self.exercise_advanced_session()
        report = state["advanced"]["report"]
        self.assertTrue(report["accepted"], report)
        self.assertEqual(len(report["metrics"]), 16)
        samples = json.loads(self.engine.files["samples.json"].read_text(encoding="utf-8"))
        for phase, total in zip(web.PHASES, (16, 8, 4, 4)):
            counts = np.bincount([row["point"] for row in samples if row["phase"] == phase])
            self.assertEqual(len(counts), total)
            self.assertTrue(np.all(counts >= 6))
        head = [row for row in samples if row["phase"] == "head_calibration"]
        self.assertTrue(all(abs(row["pose"][0]) < .01 for row in head if row["point"] == 0))
        self.assertTrue(all(abs(row["pose"][0] + 12) < .01 for row in head if row["point"] == 1))
        eye = [row for row in samples if row["phase"] == "eye_calibration" and row["point"] == 0]
        self.assertTrue(all(abs(row["pose"][0] - 15) < .01 for row in eye))
        profile = json.loads(self.engine.files["profile.json"].read_text(encoding="utf-8"))
        self.assertEqual(profile["version"], web.PROFILE_VERSION)
        self.assertEqual(profile["metricsData"], "fitting_samples")
        self.assertTrue(all(row["headPosition"] is None and "preview" not in row for row in samples))
        state = self.engine.command("accept_advanced", self.payload())
        self.assertEqual(state["phase"], "live")
        self.assertTrue(callable(self.processor.screen_correction))
        self.engine.command("stop", self.payload())
        state = self.engine.command("start", self.payload(settings=config | {"reuse_advanced": True}))
        state = self.continue_advanced_intro("head_alignment")
        self.assertEqual(state["phase"], "live")
        self.assertIn("Đã tải", state["advanced"]["notice"])

    def test_advanced_fit_failure_uses_existing_screen_ridge(self):
        original_capture = self.processor.side_effect
        fit = web.fit_variants
        with patch.object(web, "fit_variants", side_effect=lambda *args: fit(*args) | {"eye_head": None}):
            state, _ = self.exercise_advanced_session()
        self.assertFalse(state["advanced"]["report"]["accepted"])
        self.engine.command("accept_advanced", self.payload())
        self.assertIsNone(self.processor.screen_correction)
        self.assertEqual(self.processor.calibration["method"], "screen_ridge")
        self.processor.side_effect = original_capture
        self.engine.command("evaluate", self.payload())
        result = self.collect(20)
        self.assertEqual((result["phase"], result["summary"]["method"]), ("report", "screen_ridge"))

    def test_advanced_disabled_in_settings(self):
        with patch.object(web, "ADVANCED_ENABLED", False), self.assertRaises(ValueError):
            web.settings(self.config | {"method": web.ADVANCED})

    def test_old_target_rejected_and_partial_session_saved(self):
        self.start()
        with self.assertRaisesRegex(ValueError, "cũ"):
            self.engine.command("target", self.payload(target_token="old"))
        self.assertEqual(self.engine.phase, "stopped")
        config = next(self.engine.folder.glob("sessions/*/config.json"))
        self.assertEqual(json.loads(config.read_text())["status"], "cancelled")
        self.cap.release.assert_called_once()

    def test_resize_or_hidden_tab_stops_camera_without_relabelling(self):
        self.start()
        self.engine.command("target", self.payload(target_token=self.engine.target_token))
        payload = self.payload(target_token=self.engine.target_token)
        payload["display"]["visible"] = False
        with self.assertRaises(ValueError):
            self.engine.command("frame", payload)
        self.assertEqual(self.engine.phase, "stopped")
        self.processor.assert_not_called()
        self.cap.release.assert_called_once()

    def test_zoomed_session_starts_but_zoom_changes_stop_before_next_capture(self):
        display = dict(DISPLAY, width=1024, height=576, dpr=1.875, screen_width=1280, screen_height=720)
        payload = self.payload(settings=self.config)
        payload["display"] = display
        state = self.engine.command("start", payload)
        np.testing.assert_array_equal(self.engine.geometry.size_px, [1920, 1080])
        payload = dict(run_id=self.run_id, display=display, target_token=state["target_token"])
        self.engine.command("target", payload)
        self.engine.command("frame", payload)
        calls_before = self.processor.call_count
        payload["display"] = dict(display, width=1280, height=720, dpr=1.5)
        with self.assertRaisesRegex(ValueError, "zoom"):
            self.engine.command("frame", payload)
        self.assertEqual(self.processor.call_count, calls_before)
        self.assertEqual(self.engine.phase, "stopped")
        self.cap.release.assert_called_once()

    def test_other_tab_cannot_replace_active_session(self):
        self.start(0)
        with self.assertRaises(ValueError):
            self.engine.command("start", self.payload(settings=self.config))
        with self.assertRaises(ValueError):
            self.engine.command("stop", {"run_id": str(uuid.uuid4())})
        self.assertEqual(self.engine.phase, "live")
        self.cap.release.assert_not_called()

    def test_wrong_settings_fail_before_camera_opens(self):
        for override in ({"k": 3}, {"camera": -1}, {"participant": "../p00"}, {"method": "bias_3d"},
                         {"ema_alpha": float("nan")}, {"output_root": str(Path(self.config["checkpoint"]).parent)}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                self.engine.command("start", self.payload(settings=self.config | override))
        gaze.open_webcam.assert_not_called()


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.engine = MagicMock()
        self.engine.files = {}
        self.engine.run_id = "test-run"
        self.engine.command.return_value = {"phase": "live"}
        self.server = web.LocalServer(("127.0.0.1", 0), self.engine)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        data = response.read()
        status = response.status
        conn.close()
        return status, data

    def test_serves_ui_without_camera_and_rejects_arbitrary_files(self):
        status, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"settings-form", data)
        self.engine.command.assert_not_called()
        self.assertEqual(self.request("GET", "/../../model.py")[0], 404)
        self.assertEqual(self.request("GET", "/api/file?name=../../model.py")[0], 404)
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.example"})[0], 403)

    def test_post_requires_local_origin_and_token(self):
        body = json.dumps({"run_id": "test-run"})
        self.assertEqual(self.request("POST", "/api/evaluate", body)[0], 403)
        headers = {"Origin": f"http://127.0.0.1:{self.server.server_port}", "X-Gaze-Token": self.server.token}
        self.assertEqual(self.request("POST", "/api/evaluate", body, headers)[0], 200)
        self.engine.command.assert_called_once_with("evaluate", {"run_id": "test-run"})
        self.assertEqual(self.request("POST", "/api/heartbeat", body, headers)[0], 200)

    def test_serves_advanced_protocol_version(self):
        with patch.object(web, "defaults", return_value={}):
            status, data = self.request("GET", "/api/defaults")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["advanced_protocol"], 3)

    def test_watchdog_closes_camera_after_client_disappears(self):
        self.server.last_request = time.monotonic()-20
        self.server.worker.submit(self.server.expire).result()
        self.engine.stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
