"""Deterministic CPU fixtures for session boundaries, metrics and replay; no camera access."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch

from dev_evaluation import CALIBRATION_POINTS, EVALUATION_POINTS, TargetSession, summarize_records, save_session
from screen_geometry import ScreenGeometry, NORMALIZATION, normalized_gaze, angular_error, unit
from personal_eval import evaluate_personal, validate_pair
import gaze_runtime as gaze


def sample(i, stamp, uv=(.5, .5), valid=True, **kwargs):
    return dict(frame_id=i, capture_started=stamp-.001, captured_at=stamp,
                valid=valid, reason="" if valid else "blink", eye=np.full((36, 60), i, np.uint8),
                matrix=np.eye(3), origin=np.array([0., 100., 600.]),
                raw_uv=np.asarray(uv), calibrated_uv=np.asarray(uv), smoothed_uv=np.asarray(uv),
                processing_ms=2., **kwargs)


class GeometryTests(unittest.TestCase):
    def test_ray_plane_round_trip_and_unclipped_predictions(self):
        geometry = ScreenGeometry.estimated((1001, 601), (400., 240.))
        eye = np.array([[25., 60., 700.]] * 3)
        target = np.array([[.5, .5], [0., 1.], [1.5, -.3]])
        direction = unit(geometry.target_camera(target)-eye)
        actual, valid = geometry.project(eye, direction)
        self.assertTrue(valid.all())
        np.testing.assert_allclose(actual, target, atol=1e-12)
        invalid, valid = geometry.project(eye[:2], [[1, 0, 0], [0, 0, 1]])
        self.assertFalse(valid.any())
        self.assertTrue(np.isnan(invalid).all())

    def test_rotated_screen_and_original_sr_normalization(self):
        import cv2
        config = ScreenGeometry.estimated((1000, 600), (300., 200.)).config
        config["screen_rotation_camera"] = cv2.Rodrigues(np.array([.1, .2, -.1]))[0].tolist()
        geometry = ScreenGeometry(config)
        eye = np.array([[20., 80., 600.]])
        target = np.array([[.3, .7]])
        rotation = cv2.Rodrigues(np.array([.2, .3, -.1]))[0]
        matrix = np.diag([1., 1., .7]) @ rotation
        label = geometry.target_gaze(target, eye, matrix)
        camera = gaze.camera_gaze(label, matrix)
        uv, valid = geometry.project(eye, camera)
        self.assertTrue(valid.all())
        np.testing.assert_allclose(uv, target, atol=1e-12)
        self.assertGreater(float(angular_error(label, normalized_gaze(camera, rotation))[0]), .1)

    def test_geometry_rejects_invalid_rotation_and_missing_intrinsics(self):
        config = ScreenGeometry.estimated((1000, 600), (300., 200.)).config
        with self.assertRaises(ValueError):
            ScreenGeometry(config | {"quality": "calibrated"})
        with self.assertRaises(ValueError):
            ScreenGeometry(config | {"screen_rotation_camera": np.zeros((3, 3)).tolist()})

    def test_estimated_screen_horizontal_axis_matches_unmirrored_front_camera(self):
        geometry = ScreenGeometry.estimated((1000, 600), (300., 200.))
        self.assertGreater(geometry.target_camera([0., 0.])[0], 0)
        self.assertLess(geometry.target_camera([1., 0.])[0], 0)


class SessionTests(unittest.TestCase):
    def new(self, **kwargs):
        return TargetSession([[.5, .5]], 42, settle=.1, duration=.1, min_frames=2, timeout=1., **kwargs)

    def test_stale_duplicate_and_settle_frames_do_not_enter_labels(self):
        session = self.new()
        session.begin_target(10.)
        self.assertFalse(session.ingest(sample(1, 9.9)))
        self.assertFalse(session.ingest(sample(2, 10.0005)))
        self.assertTrue(session.ingest(sample(3, 10.05)))
        self.assertTrue(session.ingest(sample(4, 10.15)))
        self.assertFalse(session.ingest(sample(4, 10.15)))
        self.assertTrue(session.ingest(sample(5, 10.25)))
        session.advance(10.3)
        self.assertEqual(session.state, "done")
        self.assertEqual([r["frame_id"] for r in session.accepted_records()], [4, 5])

    def test_manual_retry_timeout_and_cancel(self):
        session = self.new()
        session.begin_target(10.)
        session.ingest(sample(1, 10.15))
        session.ingest(sample(2, 10.25))
        session.advance(10.3, ord("r"))
        self.assertEqual(session.state, "next")
        self.assertEqual(session.accepted_records(), [])
        session.begin_target(11.)
        session.advance(12.1)
        self.assertEqual(session.trials[-1]["status"], "failed")
        self.assertEqual(session.state, "retry")
        self.assertEqual(session.position, 0)
        session.advance(12.2, ord("r"))
        session.begin_target(13.)
        session.ingest(sample(3, 13.15))
        session.ingest(sample(4, 13.25))
        session.advance(13.3)
        self.assertEqual(session.state, "done")
        cancelled = self.new()
        cancelled.begin_target(10.)
        cancelled.advance(10.1, 27)
        self.assertTrue(cancelled.cancelled)

    def test_metrics_do_not_clip_or_count_held_display_as_tracking(self):
        session = self.new()
        session.begin_target(0.)
        session.ingest(sample(1, .15, (1.5, .5)))
        session.ingest(sample(2, .18, valid=False))
        session.ingest(sample(3, .25, (1.5, .5)))
        session.advance(.3)
        details, summary = summarize_records(session.records, session.trials, (1001, 601))
        self.assertAlmostEqual(summary["calibrated_uv"]["mean_error_px"], 1000.)
        self.assertAlmostEqual(summary["valid_tracking_percent"], 200/3)
        self.assertEqual(details[0]["n_frames"], 3)
        self.assertEqual(details[0]["n_valid"], 2)

    def test_macro_average_uses_equal_weight_for_each_target(self):
        records = []
        for fixation, count, error in ((0, 2, .1), (1, 8, .3)):
            for i in range(count):
                records.append(sample(i+fixation*10, i*.01+1, (.5+error, .5)) |
                               dict(fixation_id=fixation, target_uv=np.array([.5, .5])))
        trials = [dict(fixation_id=i, point_id=i, status="accepted", window_start=1., window_end=2.) for i in (0, 1)]
        _, summary = summarize_records(records, trials, (1001, 601))
        self.assertAlmostEqual(summary["raw_uv"]["mean_error_px"], 200.)

    def test_late_frame_cannot_turn_timeout_into_success(self):
        session = self.new()
        session.begin_target(10.)
        self.assertFalse(session.ingest(sample(1, 11.1)))
        session.advance(11.2)
        self.assertEqual(session.trials[0]["status"], "failed")

    def test_ready_target_advances_without_keys_even_if_ui_checks_late(self):
        session = self.new()
        session.begin_target(10.)
        session.ingest(sample(1, 10.15))
        session.ingest(sample(2, 10.25))
        session.advance(11.1)  # Collection was complete before the deadline.
        self.assertEqual(session.state, "done")
        self.assertEqual(session.trials[0]["status"], "accepted")

    def test_twenty_evaluation_circles_clockwise_and_disjoint_from_calibration(self):
        self.assertEqual(len(CALIBRATION_POINTS), 9)
        self.assertEqual(len(EVALUATION_POINTS), 20)
        self.assertEqual(len(set(map(tuple, EVALUATION_POINTS))), 20)
        self.assertFalse(set(map(tuple, CALIBRATION_POINTS)) & set(map(tuple, EVALUATION_POINTS)))
        for ring in (CALIBRATION_POINTS[1:], EVALUATION_POINTS[:12], EVALUATION_POINTS[12:]):
            relative = ring-.5
            angles = np.mod(np.arctan2(relative[:, 0], -relative[:, 1]), 2*np.pi)
            self.assertTrue(np.all(np.diff(angles) > 0))
        self.assertEqual(TargetSession(EVALUATION_POINTS, 42).order, list(range(20)))
        self.assertEqual(TargetSession(EVALUATION_POINTS, 46).order, list(range(20)))

    def test_all_twenty_targets_complete_without_keyboard(self):
        session = TargetSession(EVALUATION_POINTS, 42, settle=.1, duration=.1, min_frames=2, timeout=1.)
        for index in range(20):
            session.begin_target(index*2.)
            session.ingest(sample(index*2+1, index*2.+.15))
            session.ingest(sample(index*2+2, index*2.+.25))
            session.advance(index*2.+.3)
        self.assertEqual(session.state, "done")
        self.assertEqual([t["point_id"] for t in session.trials], list(range(20)))
        self.assertTrue(all(t["status"] == "accepted" for t in session.trials))

class FakeNet(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.regression_head = torch.nn.Linear(4, 3)
        with torch.no_grad():
            self.regression_head.weight.zero_()
            self.regression_head.bias.copy_(torch.tensor([.1, .0, -1.]))

    def forward_features(self, x):
        assert not self.training and not torch.is_grad_enabled()
        return x.mean(dim=(1, 2, 3))[:, None].expand(-1, 4)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.geometry = ScreenGeometry.estimated((1001, 601), (400., 240.))
        self.checkpoint = self.root / "fixture.pth"
        self.checkpoint.write_bytes(b"fixture, not experimental data")
        self.base = dict(participant="fixture", checkpoint_sha256=gaze.sha256_file(self.checkpoint),
                         preprocessing=gaze.PREPROCESSING, normalization=NORMALIZATION, role="calibration",
                         camera_index=0, camera_hfov=60., camera_size_px=[640, 480],
                         screen_size_px=[1001, 601], geometry=self.geometry.config,
                         capture_id="fixture-camera", smoother="kalman_ema", ema_alpha=.4)
        self.cal = self.root / "cal"
        self.ev = self.root / "eval"
        self.write(self.cal, 0, self.base)
        self.write(self.ev, 100, self.base | dict(role="evaluation", calibration_session=str(self.cal)))

    def write(self, path, start, config):
        session = TargetSession([[.2, .3], [.8, .7]], 42, settle=.1, duration=.1, min_frames=10, timeout=1.)
        for j in range(2):
            session.begin_target(j*2.)
            for i in range(10):
                session.ingest(sample(start+j*10+i+1, j*2.+.15+i*.02, session.target))
            session.advance(j*2.+.5)
        save_session(path, session, config)

    def test_personal_replay_all_seeds_and_ks_without_model_training(self):
        net = FakeNet().eval().requires_grad_(False)
        original = {k: v.clone() for k, v in net.state_dict().items()}
        with patch.object(gaze, "load_model", return_value=net), \
             patch.object(gaze, "open_webcam", side_effect=AssertionError("no webcam")):
            result = evaluate_personal(self.ev, self.checkpoint, method="feature_residual_ridge", device="cpu")
        self.assertEqual(len(result["rows"]), 15)
        self.assertEqual({r["K"] for r in result["rows"]}, {0, 5, 9})
        self.assertEqual({r["n_evaluation"] for r in result["rows"]}, {20})
        for row in result["rows"]:
            self.assertTrue(np.isfinite(row["angular_error_after_deg"]))
            self.assertEqual(row["K"], row["n_calibration"])
            if row["K"] == 0:
                self.assertEqual(row["calibration_time_ms"], 0.)
                self.assertEqual(row["angular_error_before_deg"], row["angular_error_after_deg"])
        config = json.loads((result["output"] / "experiment_config.json").read_text())
        for seed in (42, 43, 44, 45, 46):
            selections = {s["K"]: s["indices"] for s in config["selections"] if s["seed"] == seed}
            self.assertEqual(selections[5], selections[9][:5])
        for name, value in net.state_dict().items():
            self.assertTrue(torch.equal(value, original[name]))

    def test_replay_rejects_leakage_and_incompatible_profiles(self):
        cal, cc = gaze.read_session(self.cal)
        ev, ec = gaze.read_session(self.ev)
        with self.assertRaises(ValueError):
            validate_pair(self.cal, cal, cc, self.cal, cal, cc)
        ev["frame_id"] = cal["frame_id"].copy()
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate_pair(self.cal, cal, cc, self.ev, ev, ec)
        cc["schema_version"] = 2
        (self.cal / "config.json").write_text(json.dumps(cc))
        with self.assertRaisesRegex(ValueError, "old profile"):
            gaze.read_session(self.cal)

    def test_comparison_reuses_samples_and_exports_each_method_and_filter(self):
        net = FakeNet().eval().requires_grad_(False)
        with patch.object(gaze, "predict_vectors", wraps=gaze.predict_vectors) as infer:
            result = evaluate_personal(self.ev, self.checkpoint, method="bias_3d",
                                       net=net, compare_options=True)
        self.assertEqual([len(call.args[1]) for call in infer.call_args_list], [20] + [5, 9] * 5)
        self.assertEqual(len(result["rows"]), 15)
        self.assertEqual(len(result["comparison"]), 21)
        for name in ("calibration_comparison.csv", "filter_comparison.csv",
                     "comparison_by_seed.csv", "comparison_by_point.csv"):
            self.assertTrue((result["output"] / name).stat().st_size > 0)
        groups = {(r["method"], r["K"], r["filter"]): r for r in result["comparison"]}
        self.assertEqual(groups["bias_3d", 9, "kalman"]["n_success"], 5)
        self.assertEqual(groups["screen_ridge", 9, "kalman"]["n_success"], 0)
        self.assertIsNone(groups["screen_ridge", 9, "none"]["mean_error_px"])
        report = json.loads((result["output"] / "experiment_config.json").read_text())
        self.assertEqual(len({tuple(row["frame_ids"]) for row in report["selections"]
                              if row["seed"] == 42 and row["K"] == 9}), 1)

    def test_invalid_rays_are_not_dropped_to_improve_report(self):
        from personal_eval import screen_metrics
        uv = np.array([[.5, .5], [np.nan, np.nan]])
        mean, count, details = screen_metrics(uv, np.full((2, 2), .5), np.array([0, 1]), (1001, 601))
        self.assertIsNone(mean)
        self.assertEqual(count, 1)
        self.assertIsNone(details[1]["mean_error_px"])

    def test_tampered_gaze_label_is_rejected(self):
        path = self.cal / "samples.npz"
        with np.load(path) as archive:
            data = {k: archive[k].copy() for k in archive.files}
        data["gaze_labels_normalized"][0, 0] += .1
        np.savez(path, **data)
        with self.assertRaisesRegex(ValueError, "Saved gaze labels"):
            gaze.read_session(self.cal)

    def test_live_prediction_cache_avoids_reloading_model_and_repeating_evaluation(self):
        net = FakeNet().eval().requires_grad_(False)
        data, config = gaze.read_session(self.ev)
        pred, features = gaze.predict_vectors(net, data["eyes"], torch.device("cpu"), return_features=True)
        cache = dict(checkpoint_sha256=config["checkpoint_sha256"], frame_ids=data["frame_id"],
                     gaze=pred, features=features)
        with patch.object(gaze, "load_model", side_effect=AssertionError("Reloaded model")), \
             patch.object(gaze, "predict_vectors", wraps=gaze.predict_vectors) as infer:
            result = evaluate_personal(self.ev, self.checkpoint, net=net, prediction_cache=cache)
        self.assertEqual(len(result["rows"]), 15)
        self.assertEqual([len(call.args[1]) for call in infer.call_args_list], [5, 9]*5)
        cache["frame_ids"] = data["frame_id"][::-1]
        with self.assertRaisesRegex(ValueError, "Cached predictions"):
            evaluate_personal(self.ev, self.checkpoint, net=net, prediction_cache=cache)


class CheckpointTests(unittest.TestCase):
    def test_feature_refactor_preserves_forward_and_state_dict(self):
        from model import GazeModel
        model = GazeModel().eval()
        clone = GazeModel().eval()
        clone.load_state_dict(model.state_dict(), strict=True)
        with torch.no_grad():
            image = torch.zeros((1, 1, 36, 60))
            old = model.regression_head(model.backbone(image))
            torch.testing.assert_close(model(image), old, rtol=0, atol=0)
            torch.testing.assert_close(clone(image), old, rtol=0, atol=0)
            self.assertEqual(model.forward_features(image).shape, (1, 512))


if __name__ == "__main__":
    unittest.main()
