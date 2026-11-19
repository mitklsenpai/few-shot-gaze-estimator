"""Protocol/integration tests; synthetic fixtures live only in temporary folders."""
import copy
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch
from scipy.io import savemat

import fewshot_eval as f


class SplitTests(unittest.TestCase):
    def test_split_is_fixed_and_disjoint(self):
        cal, evaluation = f.split_subject_indices(1000, 0.2, 1234)
        self.assertEqual(len(cal), 200)
        self.assertEqual(len(evaluation), 800)
        self.assertFalse(np.intersect1d(cal, evaluation).size)
        np.testing.assert_array_equal(
            np.sort(np.concatenate([cal, evaluation])), np.arange(1000)
        )
        cal2, evaluation2 = f.split_subject_indices(1000, 0.2, 1234)
        np.testing.assert_array_equal(cal, cal2)
        np.testing.assert_array_equal(evaluation, evaluation2)

    def test_small_split_keeps_nine_calibration_samples(self):
        cal, evaluation = f.split_subject_indices(12, 0.2, 0)
        self.assertEqual(len(cal), 9)
        self.assertEqual(len(evaluation), 3)


class CalibrationTests(unittest.TestCase):
    def test_k5_is_subset_of_k9_inside_pool(self):
        cal, evaluation = f.split_subject_indices(500, 0.2, 99)
        for seed in f.SEEDS:
            for subject in ("p00", "p07", "p14"):
                chosen = f.select_calibration(cal, seed, subject)
                self.assertEqual(len(chosen), 9)
                self.assertEqual(len(set(chosen)), 9)
                self.assertFalse(set(chosen[:5]) - set(chosen))
                self.assertFalse(set(chosen) & set(evaluation))

    def test_bias_formula_and_normalisation(self):
        rng = np.random.default_rng(0)
        target = f.normalize_vectors(
            rng.normal(size=(9, 3)) * 0.1 + np.array([0.0, 0.0, -1.0])
        )
        bias = np.array([0.05, -0.03, 0.02])
        pred = target - bias  # unnormalised on purpose: ghat_i - b_u = g_i
        estimated = f.bias_from_samples(pred, target)
        np.testing.assert_allclose(estimated, bias, atol=1e-12)
        calibrated = f.normalize_vectors(pred + estimated)
        np.testing.assert_allclose(calibrated, target, atol=1e-12)
        self.assertTrue(np.isfinite(f.angular_error_degrees(calibrated, target)).all())

    def test_undefined_gaze_is_rejected(self):
        for vector in ([0, 0, 0], [np.nan, 0, 1], [np.inf, 0, 1]):
            with self.subTest(vector=vector), self.assertRaises(ValueError):
                f.normalize_vectors([vector])

    def test_angular_metric_known_directions(self):
        pred = np.array([[0, 0, -2], [1, 0, 0], [0, 0, 1]], dtype=float)
        target = np.tile([0, 0, -1], (3, 1))
        np.testing.assert_allclose(f.angular_error_degrees(pred, target), [0, 90, 180])


class SummaryTests(unittest.TestCase):
    def test_user_average_before_overall_average(self):
        subjects = [f"p{i:02d}" for i in range(15)]
        base = np.linspace(3.0, 8.0, len(subjects))
        rows = []
        for i, subject in enumerate(subjects):
            for j, seed in enumerate(f.SEEDS):
                for k, factor in ((0, 1.0), (5, 0.9), (9, 0.8)):
                    after = float(base[i] * factor + (j - 2) * 0.1)
                    rows.append({
                        "subject": subject,
                        "seed": int(seed),
                        "K": k,
                        "angular_error_before_deg": float(base[i]),
                        "angular_error_after_deg": after,
                        "improvement_percent": (1.0 - factor) * 100.0,
                        "calibration_time_ms": 0.0 if k == 0 else 2.0,
                    })
        summary = f.summarize(rows, subjects, f.SEEDS)
        self.assertEqual([row["K"] for row in summary], [0, 5, 9])

        k0, k5, k9 = summary
        self.assertAlmostEqual(k0["mean_angular_error_deg"], base.mean(), places=10)
        self.assertAlmostEqual(k5["mean_angular_error_deg"], base.mean() * 0.9, places=10)
        self.assertAlmostEqual(k9["mean_angular_error_deg"], base.mean() * 0.8, places=10)
        self.assertAlmostEqual(k5["mean_improvement_percent"], 10.0, places=10)
        self.assertEqual(k0["improved_subjects"], 0)
        self.assertEqual(k5["improved_subjects"], 15)
        self.assertAlmostEqual(k5["std_angular_error_deg"], base.std(ddof=1) * 0.9)
        self.assertAlmostEqual(k9["median_angular_error_deg"], np.median(base) * 0.8)
        for row in summary:
            for column in f.SUMMARY_COLUMNS:
                if column not in ("K", "n_subjects", "n_seeds", "improved_subjects"):
                    self.assertTrue(np.isfinite(row[column]))


class RecordingModel(torch.nn.Module):
    """Cheap checkpoint-compatible stand-in; integration checks use the real MAT loader."""

    def __init__(self):
        super().__init__()
        self.direction = torch.nn.Parameter(torch.tensor([0.15, -0.08, -1.0]))
        self.calls = []

    def forward(self, images):
        assert not self.training and not torch.is_grad_enabled()
        assert all(not p.requires_grad for p in self.parameters())
        assert tuple(images.shape[1:]) == (1, 36, 60)
        self.calls.append(len(images))
        return self.direction.expand(len(images), 3)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.data, self.lopo, self.out = root / "data", root / "LOPO", root / "FewShot"
        self.kwargs = dict(data_root=self.data, lopo_root=self.lopo, output_dir=self.out,
                           subjects=("p00",), device="cpu", batch_size=8)
        (self.data / "p00").mkdir(parents=True)
        (self.lopo / "p00").mkdir(parents=True)
        self.mat = self.data / "p00" / "day01.mat"
        images = np.arange(40, dtype=np.uint8)[:, None, None] * np.ones((40, 36, 60), np.uint8)
        labels = np.tile([0.0, 0.0, -1.0], (40, 1))
        labels[2] = [np.nan, 0.0, -1.0]
        labels[7] = 0.0
        savemat(self.mat, {"data": {"left": {"image": images, "gaze": labels}}})
        self.checkpoint = self.lopo / "p00" / "best.pth"
        self.state = RecordingModel().state_dict()
        torch.save({"model": self.state, "epoch": 3}, self.checkpoint)
        (self.lopo / "p00" / "fold_config.json").write_text(json.dumps({
            "test_subject": "p00", "val_subject": "p01", "train_subjects": ["p02"], "eye": "left",
        }))
        self.models = []

    def model_factory(self):
        model = RecordingModel()
        self.models.append(model)
        return model

    def run_fixture(self, **kwargs):
        with patch.object(f, "GazeModel", side_effect=self.model_factory):
            return f.run_experiment(**(self.kwargs | kwargs))

    def test_real_loading_freeze_outputs_resume_and_validation(self):
        original_hashes = [f.file_sha256(p) for p in (self.mat, self.checkpoint)]
        result = self.run_fixture()
        doc = result["docs"][0]
        self.assertEqual(len(result["rows"]), 15)
        self.assertEqual(doc["n_excluded_invalid_labels"], 2)
        self.assertEqual(doc["n_valid"], 38)
        self.assertEqual(self.models[0].calls, [8, 8, 8, 5] + [5, 9] * 5)
        for name, value in self.models[0].state_dict().items():
            torch.testing.assert_close(value, self.state[name], rtol=0, atol=0)
        self.assertEqual(original_hashes, [f.file_sha256(p) for p in (self.mat, self.checkpoint)])
        for selection in doc["selections"]:
            self.assertFalse(set(selection["calibration_indices_9"]) & set(doc["evaluation_indices"]))
            self.assertFalse(set(selection["calibration_indices_9"]) & {2, 7})
        for name in ("angular_error_vs_k", "angular_error_by_subject", "improvement_vs_k"):
            self.assertEqual((self.out / "figures" / f"{name}.png").read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        with (self.out / "fewshot_results.csv").open() as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(reader.fieldnames, f.RESULT_COLUMNS)
            self.assertEqual(len(list(reader)), 15)

        # A valid resume must not create a model or redo any inference.
        with patch.object(f, "GazeModel", side_effect=AssertionError("Resume inferred again")):
            resumed = f.run_experiment(**self.kwargs)
        self.assertEqual(result["rows"], resumed["rows"])

        with self.assertRaises(AssertionError):
            f.validate_experiment(result["docs"], result["rows"], result["summary"])
        for corruption in ("duplicate", "overlap", "index", "baseline", "nan", "seed"):
            bad = copy.deepcopy(result)
            d = bad["docs"][0]
            if corruption == "duplicate":
                bad["rows"][1] = bad["rows"][0]
            elif corruption == "overlap":
                d["selections"][0]["calibration_indices_9"][0] = d["evaluation_indices"][0]
            elif corruption == "index":
                d["evaluation_indices"][0] = 2
            elif corruption == "baseline":
                bad["rows"][0]["calibration_time_ms"] = 1.0
            elif corruption == "nan":
                bad["rows"][0]["angular_error_after_deg"] = np.nan
            else:
                d["selections"].pop()
            with self.subTest(corruption=corruption), self.assertRaises(AssertionError):
                f.validate_experiment(bad["docs"], bad["rows"], bad["summary"], ["p00"], f.SEEDS)

        # Same-sized checkpoint replacement invalidates resume via its content hash.
        old_size = self.checkpoint.stat().st_size
        self.state["direction"][0] += 0.1
        torch.save({"model": self.state, "epoch": 3}, self.checkpoint)
        self.assertEqual(old_size, self.checkpoint.stat().st_size)
        recomputed = self.run_fixture()
        self.assertNotEqual(doc["signature"], recomputed["docs"][0]["signature"])
        self.assertEqual(len(self.models), 2)

    def test_missing_inputs_do_not_reuse_stale_results(self):
        self.run_fixture()
        self.checkpoint.unlink()
        with self.assertRaisesRegex(RuntimeError, "Incomplete experiment: 0/1"):
            self.run_fixture()
        config = json.loads((self.out / "experiment_config.json").read_text())
        self.assertEqual(config["subjects_completed"], [])
        self.assertEqual(config["status"], "incomplete")
        self.assertFalse(config["full_protocol_complete"])
        self.assertFalse(any((self.out / "figures" / name).exists() for name in f.FIGURE_NAMES))
        with (self.out / "fewshot_results.csv").open() as handle:
            self.assertEqual(list(csv.DictReader(handle)), [])

    def test_missing_subject_retains_completed_progress(self):
        with self.assertRaisesRegex(RuntimeError, "Incomplete experiment: 1/2"):
            self.run_fixture(subjects=("p00", "p01"))
        config = json.loads((self.out / "experiment_config.json").read_text())
        self.assertEqual(config["subjects_completed"], ["p00"])
        self.assertIn("p01", config["subject_errors"])
        self.assertTrue((self.out / "per_subject" / "p00.json").is_file())

    def test_full_fifteen_subject_protocol(self):
        for subject in f.SUBJECTS[1:]:
            (self.data / subject).mkdir()
            (self.lopo / subject).mkdir()
            shutil.copyfile(self.mat, self.data / subject / self.mat.name)
            shutil.copyfile(self.checkpoint, self.lopo / subject / "best.pth")
        result = self.run_fixture(subjects=f.SUBJECTS)
        f.validate_experiment(result["docs"], result["rows"], result["summary"])
        self.assertTrue(result["config"]["full_protocol_complete"])
        self.assertEqual(len(result["rows"]), 225)
        self.assertEqual(len({(r['subject'], r['seed'], r['K']) for r in result['rows']}), 225)
        self.assertEqual({r['n_subjects'] for r in result['summary']}, {15})
        self.assertTrue(np.isfinite([[r[c] for c in f.SUMMARY_COLUMNS] for r in result['summary']]).all())

    def test_input_validation_and_original_folder_protection(self):
        for kwargs in ({"seeds": (42,)}, {"seeds": (1, 1, 2, 3, 4)},
                       {"subjects": ("p00", "p00")}, {"batch_size": 0},
                       {"calibration_fraction": 1.0}, {"output_dir": self.lopo / "p00"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.run_fixture(**kwargs)

    def test_checkpoint_fold_subject_is_checked(self):
        (self.lopo / "p00" / "fold_config.json").write_text('{"test_subject": "p01"}')
        with self.assertRaisesRegex(RuntimeError, "Incomplete experiment: 0/1"):
            self.run_fixture()
        config = json.loads((self.out / "experiment_config.json").read_text())
        self.assertIn("Incompatible LOPO", config["subject_errors"]["p00"])


if __name__ == "__main__":
    unittest.main()
