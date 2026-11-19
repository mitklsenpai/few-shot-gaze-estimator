import unittest

import cv2
import numpy as np
import torch

import gaze_runtime as gaze
from mpiigaze_normalization import camera_gaze, estimated_camera, left_eye_open, normalize_eye


class Landmark:
    def __init__(self, x, y):
        self.x, self.y = x, y


def landmarks(points):
    return [Landmark(x, y) for x, y in points]


class GeometryTests(unittest.TestCase):
    def test_estimated_camera_from_resolution(self):
        camera = estimated_camera((640, 480), hfov=60.)
        focal = 640 / (2 * np.tan(np.deg2rad(60.) / 2))
        np.testing.assert_allclose(camera, [[focal, 0, 319.5], [0, focal, 239.5], [0, 0, 1]])
        for bad in (10., 150., np.inf, np.nan):
            with self.assertRaises(ValueError):
                estimated_camera((640, 480), hfov=bad)

    def test_camera_gaze_inverts_scaling_and_rotation(self):
        R = cv2.Rodrigues(np.array([.1, -.2, .05]))[0]
        M = np.diag([1., 1., .7]) @ R
        truth = np.array([.2, .1, -1.])
        truth /= np.linalg.norm(truth)
        normalized = M @ truth
        normalized /= np.linalg.norm(normalized)
        np.testing.assert_allclose(camera_gaze(normalized, M), truth, atol=1e-12)

    def test_left_eye_open_rejects_blink_and_missing_eye(self):
        open_eye = np.zeros((478, 2))
        open_eye[[362, 263, 385, 380, 387, 373]] = [
            (100, 100), (120, 100), (108, 100), (108, 104), (112, 100), (112, 104)]
        self.assertTrue(left_eye_open(landmarks(open_eye), 640, 480))
        open_eye[380] = (108, 100)
        open_eye[373] = (112, 100)
        self.assertFalse(left_eye_open(landmarks(open_eye), 640, 480))
        self.assertFalse(left_eye_open(landmarks(np.zeros((478, 2))), 640, 480))

    def test_normalized_patch_is_36x60_uint8_and_cache_matches(self):
        face = np.array([[-45, -21, 21, 45, -26, 26],
                         [0, 0, 0, 0, 68, 68],
                         [2, -2, -2, 2, 0, 0]], np.float64)
        K = np.array([[800., 0, 320], [0, 800., 240], [0, 0, 1.]])
        dist = np.array([.02, -.01, 0, 0, 0.])
        points, _ = cv2.projectPoints(face.T, np.array([.02, .03, 0.]),
                                      np.array([0., 0., 600.]), K, dist)
        frame = np.full((480, 640, 3), 127, np.uint8)
        maps = cv2.initUndistortRectifyMap(K, dist, None, K, (640, 480), cv2.CV_16SC2)
        patch, M, eye = normalize_eye(frame, K, dist, face, points)
        cached, N, center = normalize_eye(frame, K, dist, face, points,
                                          maps, np.linalg.inv(K))
        self.assertEqual(patch.shape, (36, 60))
        self.assertEqual(cached.dtype, np.uint8)
        np.testing.assert_allclose(M, N)
        np.testing.assert_allclose(eye, center)
        np.testing.assert_array_equal(patch, cached)

    def test_model_input_is_left_eye_float32_batch(self):
        captured = []

        class Net:
            def eval(self):
                return self

            def __call__(self, x):
                captured.append(x.clone())
                return torch.tensor([[0., 0., -1.]] * len(x))

        eyes = np.full((2, 36, 60), 255, np.uint8)
        vectors = gaze.predict_vectors(Net(), eyes, torch.device("cpu"), batch_size=1)
        self.assertEqual(gaze.INPUT_EYE, "left")
        self.assertEqual(captured[0].shape, (1, 1, 36, 60))
        self.assertEqual(captured[0].dtype, torch.float32)
        self.assertEqual(float(captured[0].max()), 1.)
        np.testing.assert_allclose(vectors, [[0., 0., -1.]] * 2, atol=1e-6)

    def test_camera_resolution_change_rejected_before_detection(self):
        from mpiigaze_normalization import NormalizedEyeDetector
        detector = NormalizedEyeDetector.__new__(NormalizedEyeDetector)
        detector.camera_config = {"camera_size_px": [640, 480]}
        with self.assertRaisesRegex(ValueError, "resolution"):
            detector.crop_left_eye(np.zeros((240, 320, 3), np.uint8))


if __name__ == '__main__':
    unittest.main()
