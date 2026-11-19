"""MPIIGaze-style normalization using estimated camera intrinsics (not calibrated)."""
import cv2
import numpy as np


def estimated_camera(image_size, hfov=60.):
    width, height = image_size
    if width <= 0 or height <= 0 or not np.isfinite(hfov) or not 20 <= hfov <= 140:
        raise ValueError("Invalid image size or camera HFOV (20..140 degrees)")
    focal = width / (2 * np.tan(np.deg2rad(hfov) / 2))
    return np.array([[focal,0,(width-1)/2],[0,focal,(height-1)/2],[0,0,1.]],np.float64)


def left_eye_open(face, width, height):
    return eye_open(face, width, height, [362, 263, 385, 380, 387, 373])


def eye_open(face, width, height, indices):
    p = np.array([(face[i].x*width,face[i].y*height) for i in indices])
    eye_width = np.linalg.norm(p[0]-p[1])
    if eye_width < 8 or not np.isfinite(p).all():
        return False
    return (np.linalg.norm(p[2]-p[3])+np.linalg.norm(p[4]-p[5]))/(2*eye_width) >= .12


def normalize_eye(frame, camera, distortion, face_model, landmarks, maps=None, inverse_camera=None,
                  max_reprojection_px=8., diagnostics=None, include_right=False):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.undistort(gray, camera, distortion) if maps is None else cv2.remap(gray, maps[0], maps[1], cv2.INTER_LINEAR)
    points = cv2.undistortPoints(np.asarray(landmarks, np.float64).reshape(-1, 1, 2),
                                camera, distortion, P=camera)
    ok, rv, tv = cv2.solvePnP(np.asarray(face_model.T, np.float64), points,
                             camera, np.zeros(5), flags=cv2.SOLVEPNP_EPNP)
    if not ok:
        raise ValueError("Head pose estimation failed")
    ok, rv, tv = cv2.solvePnP(np.asarray(face_model.T, np.float64), points,
                             camera, np.zeros(5), rv, tv, True)
    if not ok:
        raise ValueError("Head pose refinement failed")
    projected, _ = cv2.projectPoints(np.asarray(face_model.T, np.float64), rv, tv, camera, np.zeros(5))
    reprojection = float(np.sqrt(np.mean(np.sum((projected - points) ** 2, axis=-1))))
    if not np.isfinite(reprojection) or reprojection > max_reprojection_px:
        raise ValueError("Head pose reprojection error too large")
    if diagnostics is not None:
        diagnostics["reprojection_px"] = reprojection
    rotation = cv2.Rodrigues(rv)[0]
    centers = rotation @ face_model + tv
    if diagnostics is not None and diagnostics.get("track_pose"):
        diagnostics.update(head_rotation=rotation, head_position=centers.mean(axis=1))
    inverse_camera = np.linalg.inv(camera) if inverse_camera is None else inverse_camera
    left = eye_patch(gray, centers[:, 2:4].mean(axis=1), rotation, inverse_camera, diagnostics)
    if include_right:
        right, _, _ = eye_patch(gray, centers[:, :2].mean(axis=1), rotation, inverse_camera)
        return (*left, right)
    return left


def eye_patch(gray, eye, rotation, inverse_camera, diagnostics=None):
    distance = np.linalg.norm(eye)
    if eye[2] <= 0 or distance < 1:
        raise ValueError("Invalid eye position")
    forward = eye / distance
    down = np.cross(forward, rotation[:, 0])
    if np.linalg.norm(down) < 1e-6:
        raise ValueError("Degenerate normalization axes")
    down /= np.linalg.norm(down)
    right = np.cross(down, forward)
    right /= np.linalg.norm(right)
    R = np.stack([right, down, forward])
    M = np.diag([1., 1., 600. / distance]) @ R
    virtual_camera = np.array([[960., 0., 30.], [0., 960., 18.], [0., 0., 1.]])
    warp = virtual_camera @ M @ inverse_camera
    if diagnostics is not None:
        diagnostics.update(rotation=R.copy(), warp=warp.copy())
    patch = cv2.warpPerspective(gray, warp, (60, 36))
    mask = cv2.warpPerspective(np.full(gray.shape, 255, np.uint8), warp, (60, 36))
    if np.mean(mask == 255) < .99:
        raise ValueError("Eye patch outside camera image")
    return cv2.equalizeHist(patch), M, eye


def camera_gaze(gaze, matrices):
    vectors = np.linalg.solve(matrices, np.asarray(gaze)[..., None])[..., 0]
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-8)


class NormalizedEyeDetector:
    def __init__(self, face_model, landmark_model, hfov=60., camera_config=None):
        import mediapipe as mp
        from scipy.io import loadmat
        if not np.isfinite(hfov) or not 20 <= hfov <= 140:
            raise ValueError("Camera HFOV must be in 20..140 degrees")
        self.hfov = hfov
        self.camera_config = camera_config or {}
        self.size = None
        self.distortion = np.asarray(self.camera_config.get("distortion", np.zeros(5)), float)
        self.maps = None
        self.reason = "Waiting for face"
        self.face = loadmat(face_model)['model'].astype(np.float64)
        options = mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(landmark_model)), num_faces=1,
            running_mode=mp.tasks.vision.RunningMode.VIDEO)
        self.timestamp_ms = 0
        self.detector = mp.tasks.vision.FaceLandmarker.create_from_options(options)
        self.mp = mp
        self.matrix = None
        self.eye_center = None
        self.diagnostics = {}
        self.track_pose = False
        self.check_lighting = False

    def crop_left_eye(self, frame):
        return self._crop_eyes(frame, include_right=False)

    def crop_both_eyes(self, frame):
        return self._crop_eyes(frame, include_right=True)

    def _crop_eyes(self, frame, include_right):
        size = (frame.shape[1], frame.shape[0])
        if "camera_size_px" in self.camera_config and tuple(self.camera_config["camera_size_px"]) != size:
            raise ValueError("Actual webcam resolution differs from the saved camera profile")
        if self.size is None:
            self.size = size
            if "camera_matrix" in self.camera_config:
                self.camera = np.asarray(self.camera_config["camera_matrix"], float)
            else:
                self.camera = estimated_camera(size,self.hfov)
            self.inverse_camera = np.linalg.inv(self.camera)
            self.maps = cv2.initUndistortRectifyMap(
                self.camera, self.distortion, None, self.camera, size, cv2.CV_16SC2)
        elif size != self.size:
            raise ValueError("Camera resolution changed; start a new calibration")
        import time
        self.timestamp_ms = max(self.timestamp_ms + 1, time.monotonic_ns() // 1_000_000)
        result = self.detector.detect_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB,
                                   data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), self.timestamp_ms)
        self.matrix = None
        self.eye_center = None
        self.diagnostics = {}
        if not result.face_landmarks:
            self.reason = "Face not detected"
            return None, None
        face = result.face_landmarks[0]
        if self.track_pose:
            self.diagnostics.update(track_pose=True, outline=[(face[i].x, face[i].y)
                                    for i in (10, 234, 152, 454, 10, 33, 133, 362, 263)])
            if self.check_lighting:
                width, height = self.size
                left, right = sorted((face[234].x, face[454].x))
                top, bottom = sorted((face[10].y, face[152].y))
                if np.isfinite([left, right, top, bottom]).all():
                    # Use the central face region before eye normalization equalizes brightness.
                    x1, x2 = np.clip(np.rint(width * np.linspace(left, right, 5)[1::2]), 0, width).astype(int)
                    y1, y2 = np.clip(np.rint(height * np.linspace(top, bottom, 5)[1::2]), 0, height).astype(int)
                    patch = frame[y1:y2:2, x1:x2:2]
                else:
                    patch = frame[:0]
                if patch.size:
                    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
                    median = np.median(gray)
                    self.diagnostics["lighting"] = (
                        "too_dark" if median < 45 or np.mean(gray < 20) > .25 else
                        "too_bright" if median > 230 or np.mean(gray > 245) > .25 else "good")
        if not left_eye_open(face,*self.size):
            self.reason = "Left eye closed or too small"
            return None, None
        if (include_right or self.track_pose) and not eye_open(face, *self.size, [33, 133, 160, 144, 158, 153]):
            self.reason = "Right eye closed or too small"
            return None, None
        # Model order: subject right outer/inner, left inner/outer, mouth image-left/right.
        points = np.array([(face[i].x * frame.shape[1], face[i].y * frame.shape[0])
                           for i in [33, 133, 362, 263, 61, 291]])
        try:
            patch, self.matrix, self.eye_center, *right = normalize_eye(
                frame, self.camera, self.distortion, self.face, points, self.maps, self.inverse_camera,
                diagnostics=self.diagnostics, include_right=include_right)
        except (ValueError, cv2.error) as error:
            self.matrix = None
            self.reason = str(error)
            return None, None
        self.reason = "OK"
        return patch, right[0] if right else None

    def close(self):
        self.detector.close()
