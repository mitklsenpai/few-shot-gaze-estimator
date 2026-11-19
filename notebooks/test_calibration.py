"""CPU-only calibration and CLI contract tests; no webcam or research data."""
import unittest
from unittest.mock import patch

import numpy as np

import calibration as c
import gaze_runtime as gaze
from screen_geometry import unit


class MappingTests(unittest.TestCase):
    def test_gaze_slopes_requires_forward_vector(self):
        result = c.gaze_slopes([[.2, .1, -1], [.2, .1, 0], [np.nan, 0, -1], [0, 0, 1]])
        np.testing.assert_allclose(result[0], [.2, .1])
        self.assertTrue(np.isnan(result[1:]).all())

    def test_bias_formula_is_mean_of_unit_vector_residuals(self):
        pred = unit(np.array([[.1, .2, -1.], [.2, .1, -1.], [.3, 0, -1.], [0, .1, -1.], [-.1, .2, -1.]]))
        truth = unit(pred + [.03, -.02, .01])
        model = c.fit_calibration(pred, truth)
        np.testing.assert_allclose(model["bias_3d"], (truth-pred).mean(axis=0))
        np.testing.assert_allclose(c.apply_calibration(pred, model), unit(pred+(truth-pred).mean(axis=0)))

    def test_dual_ridge_matches_primal_and_zero_residual_is_identity(self):
        rng = np.random.default_rng(2)
        features = rng.normal(size=(9, 12))
        pred = unit(rng.normal(size=(9, 3)))
        truth = unit(pred + rng.normal(scale=.02, size=pred.shape))
        model = c.fit_calibration(pred, truth, "feature_residual_ridge", features, .3)
        z = c.feature_rows(features)
        z -= z.mean(axis=0)
        residual = truth-pred
        expected = np.linalg.solve(z.T @ z+.3*np.eye(12), z.T @ (residual-residual.mean(axis=0)))
        np.testing.assert_allclose(model["residual_weights"], expected, atol=1e-12)
        identity = c.fit_calibration(pred, pred, "feature_residual_ridge", features)
        np.testing.assert_allclose(c.apply_calibration(pred, identity, features), pred, atol=1e-12)

    def test_screen_capacity_same_for_five_and_nine_images(self):
        rng = np.random.default_rng(0)
        for k in (5, 9):
            source = rng.normal(size=(k, 2))
            target = source @ np.array([[.2, .1], [-.1, .3]]) + .5
            model = c.fit_calibration(source, target, "screen_ridge", strength=1e-8)
            self.assertEqual(model["coefficients"].shape, (3, 2))
            np.testing.assert_allclose(c.apply_calibration(source, model), target, atol=1e-7)
        with self.assertRaises(ValueError):
            c.fit_calibration(np.ones((5, 2)), np.ones((5, 2)), "screen_ridge")

    def test_nested_selection_is_reproducible_and_distinct(self):
        for seed in c.SEEDS:
            selection = c.calibration_indices(100, seed)
            self.assertEqual(len(set(selection)), 9)
            np.testing.assert_array_equal(selection, c.calibration_indices(100, seed))
            self.assertTrue(set(selection[:5]) < set(selection))

    def test_only_supported_k_and_finite_inputs(self):
        for k in (0, 1, 4, 6, 10):
            with self.assertRaises(ValueError):
                c.fit_calibration(np.ones((k, 3)), np.ones((k, 3)))
        for strength in (0, -1, np.nan):
            with self.assertRaises(ValueError):
                c.fit_calibration(np.ones((5, 3)), np.ones((5, 3)), strength=strength)
        np.testing.assert_array_equal(c.apply_calibration([[1., 2., 3.]]), [[1., 2., 3.]])


class WorkflowTests(unittest.TestCase):
    def test_baseline_fits_nothing(self):
        import torch
        with patch.object(gaze, "predict_vectors", side_effect=AssertionError("inference")):
            self.assertEqual(gaze.fit_personal(None, None, None, "bias_3d", 0, 42, 1., torch.device("cpu")),
                             (None, [], 0.))

    def test_drive_root_uses_requested_folder_or_google_drive_mount(self):
        from pathlib import Path
        with patch.object(gaze.Path, "is_dir", side_effect=lambda: False):
            self.assertEqual(gaze.drive_project_root(), Path("G:/GazeEstimation"))
        with patch.object(gaze.Path, "is_dir", autospec=True,
                          side_effect=lambda p: p == Path("G:/My Drive")):
            self.assertEqual(gaze.drive_project_root(), Path("G:/My Drive/GazeEstimation"))
        with patch.object(gaze.Path, "is_dir", autospec=True,
                          side_effect=lambda p: p in (Path("G:/My Drive"), Path("G:/GazeEstimation"))):
            self.assertEqual(gaze.drive_project_root(), Path("G:/GazeEstimation"))


if __name__ == "__main__":
    unittest.main()
