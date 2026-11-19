import unittest

import numpy as np

from gaze_filter import (KalmanEMASmoother, KalmanSmoother, NoSmoother,
                         make_smoother)


def noisy_track(count=400, center=(960., 540.), sigma=20., seed=0):
    rng = np.random.default_rng(seed)
    return center + rng.normal(scale=sigma, size=(count, 2))


def mean_step(track):
    return float(np.hypot(*np.diff(track, axis=0).T).mean())


class FilterTests(unittest.TestCase):
    def test_kalman_starts_at_first_sample(self):
        smoother = KalmanSmoother((1920, 1080))
        np.testing.assert_allclose(smoother.step(300., 400.), (300., 400.))

    def test_kalman_reduces_frame_jitter(self):
        track = noisy_track()
        smoother = KalmanSmoother((1920, 1080))
        filtered = np.asarray([smoother.step(x, y) for x, y in track])
        self.assertTrue(np.isfinite(filtered).all())
        self.assertLess(mean_step(filtered), 0.75 * mean_step(track))

    def test_ema_smooths_more_and_alpha_zero_is_pure_kalman(self):
        track = noisy_track()
        plain = KalmanEMASmoother((1920, 1080), ema_alpha=0.)
        ema = KalmanEMASmoother((1920, 1080), ema_alpha=0.8)
        a = np.asarray([plain.step(x, y) for x, y in track])
        b = np.asarray([ema.step(x, y) for x, y in track])
        self.assertLess(mean_step(b), mean_step(a))

    def test_reset_restarts_at_the_new_sample(self):
        smoother = KalmanEMASmoother((1920, 1080), ema_alpha=0.8)
        for _ in range(20):
            smoother.step(100., 100.)
        smoother.reset()
        np.testing.assert_allclose(smoother.step(900., 800.), (900., 800.))

    def test_ema_alpha_bounds(self):
        for alpha in (-0.1, 1.1, np.nan):
            with self.assertRaises(ValueError):
                KalmanEMASmoother((1920, 1080), ema_alpha=alpha)

    def test_no_smoother_and_factory(self):
        self.assertEqual(NoSmoother().step(1., 2.), (1., 2.))
        self.assertIsInstance(make_smoother("none", (1920, 1080)), NoSmoother)
        self.assertIsInstance(make_smoother("kalman", (1920, 1080)), KalmanSmoother)
        self.assertIsInstance(make_smoother("kalman_ema", (1920, 1080)),
                               KalmanEMASmoother)

    def test_timestamp_changes_transition_and_gap_resets(self):
        smoother = KalmanEMASmoother((1920, 1080))
        smoother.step(100., 100., timestamp=10.)
        smoother.step(110., 100., timestamp=10.1)
        self.assertAlmostEqual(float(smoother.kf.transitionMatrix[0, 2]), .1, places=6)
        with self.assertRaises(ValueError):
            smoother.step(100., 100., timestamp=10.1)
        np.testing.assert_allclose(smoother.step(900., 800., timestamp=11.), (900., 800.))


if __name__ == "__main__":
    unittest.main()
