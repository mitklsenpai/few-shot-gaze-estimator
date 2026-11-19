"""Camera/screen geometry in millimeters; original MPIIGaze uses gaze M=S@R."""
import json
from pathlib import Path

import numpy as np

NORMALIZATION = "mpiigaze-original-SR-left-36x60"


def unit(vectors):
    vectors = np.asarray(vectors, dtype=np.float64)
    if vectors.shape[-1:] != (3,) or not np.isfinite(vectors).all():
        raise ValueError("Expected finite 3D vectors")
    lengths = np.linalg.norm(vectors, axis=-1, keepdims=True)
    if np.any(lengths < 1e-12):
        raise ValueError("Zero-length gaze has no direction")
    return vectors / lengths


def normalized_gaze(vectors, matrices):
    return unit((np.asarray(matrices) @ unit(vectors)[..., None])[..., 0])


def angular_error(prediction, target):
    return np.degrees(np.arccos(np.clip(np.sum(unit(prediction) * unit(target), axis=-1), -1, 1)))


class ScreenGeometry:
    """Screen x right/y down; rotation columns express those axes in camera coordinates."""

    def __init__(self, config):
        self.config = dict(config)
        self.size_px = np.asarray(config["screen_size_px"], dtype=float)
        self.size_mm = np.asarray(config["screen_size_mm"], dtype=float)
        self.origin = np.asarray(config["screen_origin_camera_mm"], dtype=float)
        self.rotation = np.asarray(config["screen_rotation_camera"], dtype=float)
        self.quality = config["quality"]
        for value, shape in ((self.size_px, (2,)), (self.size_mm, (2,)),
                             (self.origin, (3,)), (self.rotation, (3, 3))):
            if value.shape != shape or not np.isfinite(value).all():
                raise ValueError("Malformed screen geometry")
        if np.any(self.size_px <= 1) or np.any(self.size_px != np.floor(self.size_px)) or np.any(self.size_mm <= 0):
            raise ValueError("Screen dimensions must be positive (pixel dimensions > 1)")
        if self.quality not in ("estimated", "calibrated"):
            raise ValueError("Geometry quality must be estimated or calibrated")
        if (not np.allclose(self.rotation.T @ self.rotation, np.eye(3), atol=1e-6)
                or not np.isclose(np.linalg.det(self.rotation), 1, atol=1e-6)):
            raise ValueError("Screen rotation must be a proper orthonormal rotation")
        if "camera_matrix" in config:
            camera = np.asarray(config["camera_matrix"], float)
            size = np.asarray(config.get("camera_size_px"), float)
            distortion = np.asarray(config.get("distortion", [0.] * 5), float)
            if (camera.shape != (3, 3) or not np.isfinite(camera).all()
                    or camera[0, 0] <= 0 or camera[1, 1] <= 0
                    or not np.allclose(camera[2], [0, 0, 1])
                    or size.shape != (2,) or not np.isfinite(size).all() or np.any(size < 1)
                    or np.any(size != np.floor(size))
                    or distortion.ndim != 1 or len(distortion) not in (4, 5, 8, 12, 14)
                    or not np.isfinite(distortion).all()):
                raise ValueError("Invalid camera matrix, resolution or distortion")
        elif self.quality == "calibrated":
            raise ValueError("Calibrated geometry requires measured camera intrinsics and resolution")

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def estimated(cls, size_px, size_mm):
        # shortcut: unmirrored front camera at screen top center; use measured extrinsics for angular claims.
        return cls(dict(screen_size_px=list(size_px), screen_size_mm=list(size_mm),
                        screen_origin_camera_mm=[size_mm[0] / 2, 0., 0.],
                        screen_rotation_camera=np.diag([-1., 1., -1.]).tolist(), quality="estimated"))

    def target_camera(self, uv):
        uv = np.asarray(uv, float)
        if uv.shape[-1:] != (2,) or not np.isfinite(uv).all():
            raise ValueError("Expected finite screen coordinates")
        local = np.concatenate([uv * self.size_mm, np.zeros((*uv.shape[:-1], 1))], axis=-1)
        return local @ self.rotation.T + self.origin

    def target_gaze(self, uv, eye, matrices):
        return normalized_gaze(self.target_camera(uv) - eye, matrices)

    def project(self, eye, direction):
        """Return UV and validity; off-screen intersections stay unclipped."""
        direction = unit(direction)
        eye = np.asarray(eye, float)
        if eye.shape != direction.shape or not np.isfinite(eye).all():
            raise ValueError("Eye origins must match finite gaze directions")
        normal = self.rotation[:, 2]
        denominator = direction @ normal
        parallel = np.abs(denominator) <= 1e-9
        distance = np.divide((self.origin - eye) @ normal, denominator,
                             out=np.zeros_like(denominator), where=~parallel)
        valid = ~parallel & (distance > 0)
        point = eye + distance[..., None] * direction
        local = (point - self.origin) @ self.rotation
        uv = local[..., :2] / self.size_mm
        return np.where(valid[..., None], uv, np.nan), valid
