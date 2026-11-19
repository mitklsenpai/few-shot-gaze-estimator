import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

import advanced_calibration as advanced
from calibration import apply_calibration
from screen_geometry import ScreenGeometry, normalized_gaze

def fixture_rows(points, directions, group):
    rows = []
    for i, (target, angles) in enumerate(zip(points, directions)):
        for jitter in (-.0015, -.0005, .0005, .0015):
            slopes = (np.asarray(target) - .5) * .7 + np.asarray(angles) @ np.array(
                [[.011, .002], [-.002, .013], [.006, -.005]]) + jitter
            rows.append(dict(point=i, phase=group, group=f"{group}:{i}", target=list(target), pose=list(angles),
                             slopes=slopes.tolist(), raw=(slopes / .7 + .5).tolist(),
                             direction="offset" if any(angles) else "neutral"))
    return rows


def variants_fixture():
    eye = fixture_rows(advanced.EYE_POINTS, [(0, 0, 0)] * 16, "eye_calibration")
    angles = [(-12, 0, 0), (12, 0, 0), (0, -12, 0), (0, 12, 0)]
    sweep = fixture_rows(list(advanced.HEAD_TARGETS.values()), angles, "head_calibration")
    lighting = [row for phase in advanced.PHASES[2:] for row in
                fixture_rows(advanced.CORNERS, [(0, 0, 0)] * 4, phase)]
    return eye, sweep, lighting


class AdvancedCalibrationTests(unittest.TestCase):
    def test_project_using_normalization_inverse_only(self):
        geometry = ScreenGeometry.estimated((1920, 1080), (340., 190.))
        eye = np.array([[20., 80., 650.]])
        target = np.array([[.2, .7]])
        direction = geometry.target_camera(target) - eye
        rotation, _ = cv2.Rodrigues(np.array([.1, .2, -.15]))
        matrix = np.diag([1., 1., 600. / 650]) @ rotation
        vector = normalized_gaze(direction, matrix)
        from mpiigaze_normalization import camera_gaze
        projected, valid = geometry.project(eye, camera_gaze(vector, matrix))
        self.assertTrue(valid[0])
        np.testing.assert_allclose(projected, target)
        np.testing.assert_allclose(advanced.camera_features(vector, matrix), direction[:, :2] / -direction[:, 2:])

    def test_pose_is_relative_to_alignment(self):
        neutral, _ = cv2.Rodrigues(np.array([.11, -.08, .06]))
        yaw, _ = cv2.Rodrigues(np.deg2rad([0., -12., 0.]))
        position = np.array([4., 7., 630.])
        pose = advanced.head_pose(yaw @ neutral, position + [35., 0., 0.], neutral, position)
        np.testing.assert_allclose(pose, [-12., 0., 0., 35 / 630, 0., 0.], atol=1e-6)

    def test_head_fit_and_missing_pose_fallback(self):
        eye, sweep, lighting = variants_fixture()
        variants = advanced.fit_variants(eye, sweep, lighting, 9, 42, False, False)
        metrics = advanced.fit_metrics(eye + sweep + lighting, variants, (1920, 1080), False, False)
        offset = {r["method"]: r for r in metrics if r["phase"] == "head_calibration"}
        self.assertLess(offset["eye_head"]["mean"], offset["eye_only"]["mean"])
        self.assertLess(offset["eye_head"]["mean"], offset["existing"]["mean"])
        self.assertEqual({row["phase"] for row in metrics}, set(advanced.PHASES))
        protocol = advanced.AdvancedCalibration(False)
        protocol.variants = variants
        vector = np.array([[.17, -.08, -.98]])
        actual = protocol.correct(vector, np.full((1, 2), np.nan), np.eye(3), {})
        expected = apply_calibration(advanced.camera_features(vector, np.eye(3)), variants["existing"])
        np.testing.assert_allclose(actual, expected)
        self.assertIsNone(advanced.fit_variants(eye, [], lighting, 9, 42, False, False)["eye_head"])

    def test_profile_checks_signature_and_finite_coefficients(self):
        eye, sweep, lighting = variants_fixture()
        signature = dict(modelVersion="model-a", screenConfig=dict(geometry={"quality": "estimated"}),
                         coordinateSystem=advanced.COORDINATES, preprocessingConfig={"cameraSize": [640, 480]})
        profile = dict(type=advanced.METHOD, version=advanced.PROFILE_VERSION, accepted=True, **signature,
                       calibrationParameters=advanced.fit_variants(eye, sweep, lighting, 9, 42, False, False),
                       neutralRotation=np.eye(3).tolist(), neutralPosition=None)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps(profile), encoding="utf-8")
            self.assertEqual(advanced.load_profile(path, signature), profile)
            path.write_text(json.dumps(profile | {"version": 1}), encoding="utf-8")
            with self.assertRaises(ValueError):
                advanced.load_profile(path, signature)
            path.write_text(json.dumps(profile), encoding="utf-8")
            for different_signature in (signature | {"modelVersion": "model-b"},
                                        signature | {"screenConfig": {"geometry": {"quality": "calibrated"}}},
                                        signature | {"preprocessingConfig": {"cameraSize": [320, 240]}}):
                with self.assertRaises(ValueError):
                    advanced.load_profile(path, different_signature)
            profile["calibrationParameters"]["eye_head"]["scale"][0] = 0
            path.write_text(json.dumps(profile), encoding="utf-8")
            with self.assertRaises(ValueError):
                advanced.load_profile(path, signature)

    def test_phase_geometry(self):
        protocol = advanced.AdvancedCalibration(True)
        size = np.array([1900, 1000])
        eye = protocol.targets("eye_calibration", size, 42)
        np.testing.assert_allclose(eye.points[:, 0], np.tile([.03, .34, .66, .97], 4))
        np.testing.assert_allclose(eye.points[:, 1], np.repeat([.05, .35, .65, .95], 4))
        head = protocol.targets("head_calibration", size, 42)
        np.testing.assert_allclose(head.points[::2], [[.2, .5], [.8, .5], [.5, .2], [.5, .8]])
        np.testing.assert_allclose(head.points[1::2], np.full((4, 2), .5))
        self.assertEqual(protocol.directions[::2], ["yaw_left", "yaw_right", "pitch_up", "pitch_down"])
        for phase in ("white_calibration", "black_calibration"):
            np.testing.assert_allclose(protocol.targets(phase, size, 42).points, [[.1, .1], [.9, .1], [.9, .9], [.1, .9]])

    def test_head_samples_any_pose_with_valid_tracking(self):
        protocol = advanced.AdvancedCalibration(False)
        protocol.neutral_rotation = np.eye(3)
        frame = dict(valid=True, captured_at=100., reprojection_px=1.)
        for yaw in (0, 12, -12):
            rotation, _ = cv2.Rodrigues(np.deg2rad([0., yaw, 0.]))
            diagnostics = dict(head_rotation=rotation, head_position=np.array([0., 0., 620.]))
            self.assertTrue(protocol.observe(frame, diagnostics, "head_calibration"))
            self.assertAlmostEqual(protocol.pose[0], yaw)
        self.assertFalse(protocol.observe(frame | {"valid": False}, diagnostics, "head_calibration"))


if __name__ == "__main__":
    unittest.main()
