"""Screen-space gaze smoothers adapted from EyeTrax (pixel coordinates).

The Kalman model is 2D constant velocity. Noise defaults are scaled with the
screen diagonal so the same feel carries across resolutions.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def motion_matrices(dt, acceleration_noise):
    transition = np.array([[1, 0, dt, 0], [0, 1, 0, dt],
                           [0, 0, 1, 0], [0, 0, 0, 1]], np.float32)
    covariance = acceleration_noise ** 2 * np.array(
        [[dt**4 / 4, 0, dt**3 / 2, 0], [0, dt**4 / 4, 0, dt**3 / 2],
         [dt**3 / 2, 0, dt**2, 0], [0, dt**3 / 2, 0, dt**2]], np.float32)
    return transition, covariance


def make_kalman(process_noise=600., measurement_noise=40., dt=1/30):
    """Velocity in px/s; process noise in px/s², measurement noise in px."""
    kf = cv2.KalmanFilter(4, 2)
    kf.transitionMatrix, kf.processNoiseCov = motion_matrices(dt, process_noise)
    kf.measurementMatrix = np.array(
        [[1, 0, 0, 0], [0, 1, 0, 0]], np.float32)
    kf.measurementNoiseCov = np.eye(2, dtype=np.float32) * measurement_noise ** 2
    kf.errorCovPost = np.eye(4, dtype=np.float32)
    return kf


class NoSmoother:
    def reset(self):
        pass

    def step(self, x, y, timestamp=None):
        if not all(math.isfinite(v) for v in (x, y)):
            raise ValueError("Nonfinite filter input")
        return float(x), float(y)


class KalmanSmoother:
    def __init__(self, screen_size, process_noise=600., measurement_noise=40.):
        scale = math.hypot(*screen_size) / math.hypot(1920, 1080)
        self.kf = make_kalman(process_noise * scale, measurement_noise * scale)
        self.acceleration_noise = process_noise * scale
        self.ready = False
        self.timestamp = None
        self.dt = 1/30

    def reset(self):
        self.kf.errorCovPost = np.eye(4, dtype=np.float32)
        self.ready = False
        self.timestamp = None

    def step(self, x, y, timestamp=None):
        if not all(math.isfinite(v) for v in (x, y)):
            raise ValueError("Nonfinite filter input")
        if timestamp is not None:
            if not math.isfinite(timestamp) or (self.timestamp is not None and timestamp <= self.timestamp):
                raise ValueError("Filter timestamps must increase")
            if self.timestamp is not None and timestamp - self.timestamp > .5:
                self.reset()
            self.dt = timestamp - self.timestamp if self.timestamp is not None else 1/30
            self.timestamp = timestamp
        else:
            self.dt = 1/30
        self.kf.transitionMatrix, self.kf.processNoiseCov = motion_matrices(self.dt, self.acceleration_noise)
        measurement = np.array([[float(x)], [float(y)]], np.float32)
        if not self.ready:
            state = np.zeros((4, 1), np.float32)
            state[:2] = measurement
            self.kf.statePre = state.copy()
            self.kf.statePost = state.copy()
            self.ready = True
        self.kf.predict()
        result = self.kf.correct(measurement)
        return float(result[0, 0]), float(result[1, 0])


class KalmanEMASmoother(KalmanSmoother):
    def __init__(self, screen_size, ema_alpha=0.4, process_noise=600., measurement_noise=40.):
        super().__init__(screen_size, process_noise, measurement_noise)
        if not math.isfinite(ema_alpha) or not 0. <= ema_alpha <= 1.:
            raise ValueError("ema_alpha must be in [0, 1]")
        self.alpha = float(ema_alpha)
        self.ema = None

    def reset(self):
        super().reset()
        self.ema = None

    def step(self, x, y, timestamp=None):
        kx, ky = super().step(x, y, timestamp)
        if self.alpha == 0.:
            return kx, ky
        if self.ema is None:
            self.ema = (kx, ky)
        else:
            a = self.alpha ** (self.dt * 30)
            self.ema = (a * self.ema[0] + (1. - a) * kx,
                        a * self.ema[1] + (1. - a) * ky)
        return self.ema


def make_smoother(name, screen_size, ema_alpha=0.4):
    if name == "kalman":
        return KalmanSmoother(screen_size)
    if name == "kalman_ema":
        return KalmanEMASmoother(screen_size, ema_alpha)
    return NoSmoother()
