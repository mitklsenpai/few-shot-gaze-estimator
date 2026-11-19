"""Few-shot bias-correction evaluation for the LOPO left-eye ResNet18.

Exactly three calibration levels are evaluated: K = 0, 5 and 9.

K=0 is the uncalibrated checkpoint.  For K>0 the backbone is frozen and only a
gaze-vector bias is estimated from K labelled images of the test subject:

    b_u = mean_i(g_i - ghat_i)
    ghat_cal = normalize(ghat + b_u)

Per subject the data is split deterministically into a calibration pool and a
fixed evaluation set.  The evaluation set is never used for calibration and is
identical for every K and every seed.  For one seed the 9 calibration images
are drawn once and the 5 calibration images are their first five, so K=5 is a
subset of K=9.

Every subject is written to checkpoints/FewShot/per_subject/pXX.json, so an
interrupted Colab run resumes without repeating finished subjects.

Example:
    python fewshot_eval.py --data-root "G:/My Drive/GazeEstimation/datasets" \
        --lopo-root "G:/My Drive/GazeEstimation/checkpoints/LOPO"
    python fewshot_eval.py --data-root /content/drive/MyDrive/GazeEstimation/datasets \
        --lopo-root /content/drive/MyDrive/GazeEstimation/checkpoints/LOPO
"""

from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from dataset import MPIIGazeDataset
from model import GazeModel
from train import angular_error_degrees as torch_angular_error_degrees, load_checkpoint

PROTOCOL_VERSION = 2
KS = (0, 5, 9)
SEEDS = (42, 43, 44, 45, 46)
SUBJECTS = tuple(f"p{i:02d}" for i in range(15))
FIGURE_NAMES = ("angular_error_vs_k.png", "angular_error_by_subject.png", "improvement_vs_k.png")
EYE = "left"
INPUT_HW = (36, 60)
DEFAULT_SPLIT_SEED = 1234
DEFAULT_CALIBRATION_FRACTION = 0.2

RESULT_COLUMNS = [
    "subject", "seed", "K", "method", "n_calibration", "n_evaluation",
    "angular_error_before_deg", "angular_error_after_deg",
    "improvement_percent", "calibration_time_ms",
]
SUMMARY_COLUMNS = [
    "K", "n_subjects", "n_seeds", "mean_angular_error_deg",
    "std_angular_error_deg", "median_angular_error_deg",
    "mean_improvement_percent", "improved_subjects",
    "mean_calibration_time_ms",
]


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write_text(text, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_json(value, path):
    atomic_write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), path)


def default_drive_root():
    candidates = [
        os.environ.get("GAZE_DRIVE_ROOT"),
        "/content/drive/MyDrive/GazeEstimation",
        "G:/My Drive/GazeEstimation",
        Path(__file__).resolve().parents[1],
    ]
    for candidate in candidates:
        if candidate and (Path(candidate) / "checkpoints" / "LOPO").is_dir():
            return Path(candidate)
    return Path("/content/drive/MyDrive/GazeEstimation")


def resolve_data_root(value):
    """Accept either Data/Normalized itself or a parent that contains it."""
    root = Path(value)
    if root.is_dir() and any(root.glob("p*/*.mat")):
        return root
    hits = sorted(
        p for p in root.rglob("Normalized")
        if p.is_dir() and any(p.glob("p*/*.mat"))
        and "__MACOSX" not in p.parts
    )
    if not hits:
        raise FileNotFoundError(f"No pXX/*.mat found under {root}")
    if len(hits) > 1:
        raise ValueError(f"Multiple Normalized folders found; specify one explicitly: {hits}")
    return hits[0]


def subject_files(data_root, subject):
    files = sorted(
        f for f in (Path(data_root) / subject).glob("*.mat")
        if not f.name.startswith("._")
    )
    if not files:
        raise FileNotFoundError(f"No .mat files for {subject} in {data_root}")
    return files


def split_subject_indices(n_samples, fraction, split_seed):
    """Return disjoint calibration-pool/evaluation positions over valid samples."""
    if not 0.0 < fraction < 1.0 or split_seed < 0:
        raise ValueError("Require calibration_fraction in (0, 1) and nonnegative split_seed")
    if n_samples < 10:
        raise ValueError(f"Need at least 10 samples, got {n_samples}")
    n_cal = max(9, int(round(n_samples * float(fraction))))
    n_cal = min(n_cal, n_samples - 1)
    order = np.random.default_rng(int(split_seed)).permutation(n_samples)
    calibration_pool = np.sort(order[:n_cal])
    evaluation = np.sort(order[n_cal:])
    if np.intersect1d(calibration_pool, evaluation).size:
        raise AssertionError("Calibration pool and evaluation set overlap")
    return calibration_pool, evaluation


def select_calibration(calibration_pool, seed, subject):
    """Draw 9 positions once; K=5 uses the first five (nested subset)."""
    if subject not in SUBJECTS or len(set(calibration_pool)) < 9:
        raise ValueError(f"{subject}: require a known subject and at least 9 distinct pool indices")
    rng = np.random.default_rng([int(seed), int(subject[1:])])
    return rng.choice(np.asarray(calibration_pool), size=9, replace=False)


def angular_error_degrees(pred, target):
    pred = normalize_vectors(pred)
    target = normalize_vectors(target)
    if pred.shape != target.shape:
        raise ValueError("Prediction/target shapes differ")
    return torch_angular_error_degrees(torch.from_numpy(pred), torch.from_numpy(target)).numpy()


def normalize_vectors(vectors):
    vectors = np.asarray(vectors, dtype=np.float64)
    if vectors.ndim != 2 or vectors.shape[1] != 3 or not np.isfinite(vectors).all():
        raise ValueError("Expected finite (N, 3) gaze vectors")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if np.any(norms <= 1e-12):
        raise ValueError("Zero-length gaze vector has no angular direction")
    return vectors / norms


def bias_from_samples(pred, target):
    return np.asarray(target, dtype=np.float64).mean(axis=0) - np.asarray(pred, dtype=np.float64).mean(axis=0)


@torch.no_grad()
def predict_images(model, images, device, batch_size=128):
    images = np.asarray(images, dtype=np.uint8)
    if images.ndim != 3 or tuple(images.shape[1:]) != INPUT_HW:
        raise ValueError(f"Expected (N,36,60) left-eye images, got {images.shape}")
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    output = np.empty((len(images), 3), dtype=np.float64)
    for start in range(0, len(images), batch_size):
        batch = torch.from_numpy(images[start:start + batch_size].copy()).float()
        batch = batch.unsqueeze(1).div_(255.0).to(device)
        output[start:start + len(batch)] = (
            F.normalize(model(batch), dim=1).double().cpu().numpy()
        )
    return normalize_vectors(output)


@torch.no_grad()
def timed_bias_calibration(model, images, targets, device):
    """Few-shot forward pass + bias estimate; the only timed calibration part."""
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    started = time.perf_counter()
    batch = torch.from_numpy(np.asarray(images, dtype=np.uint8).copy()).float()
    batch = batch.unsqueeze(1).div_(255.0).to(device)
    pred = normalize_vectors(F.normalize(model(batch), dim=1).double().cpu().numpy())
    bias = bias_from_samples(pred, targets)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    return bias, (time.perf_counter() - started) * 1000.0


def file_sha256(path):
    with Path(path).open("rb") as handle:
        digest = hashlib.sha256()
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _signature(subject, files, checkpoint, seeds, split_seed, fraction, batch_size, device):
    fold_path = checkpoint.parent / "fold_config.json"
    if fold_path.is_file():
        fold = json.loads(fold_path.read_text(encoding="utf-8"))
        if (fold.get("test_subject") != subject or subject in fold.get("train_subjects", [])
                or fold.get("val_subject") == subject or fold.get("eye", EYE) != EYE):
            raise ValueError(f"Incompatible LOPO fold configuration: {fold_path}")
    return {
        "protocol_version": PROTOCOL_VERSION,
        "subject": subject,
        "eye": EYE,
        "ks": list(KS),
        "seeds": [int(s) for s in seeds],
        "split_seed": int(split_seed),
        "calibration_fraction": float(fraction),
        "batch_size": int(batch_size),
        "device": str(device),
        "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu",
        "torch_version": str(torch.__version__),
        "numpy_version": np.__version__,
        "source_sha256": {name: file_sha256(Path(__file__).with_name(name))
                          for name in ("fewshot_eval.py", "model.py", "dataset.py", "train.py")},
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": file_sha256(checkpoint),
        "fold_config_sha256": file_sha256(fold_path) if fold_path.is_file() else None,
        "data_root": str(files[0].parent),
        "data_files": [{"name": f.name, "size": f.stat().st_size, "sha256": file_sha256(f)}
                       for f in files],
    }


def run_subject(
    subject,
    data_root,
    lopo_root,
    out_dir,
    device,
    seeds,
    split_seed,
    fraction,
    batch_size,
    force=False,
):
    checkpoint = Path(lopo_root) / subject / "best.pth"
    if not checkpoint.is_file():
        raise FileNotFoundError(f"Missing checkpoint: {checkpoint}")
    files = subject_files(data_root, subject)

    result_path = Path(out_dir) / "per_subject" / f"{subject}.json"
    signature = _signature(subject, files, checkpoint, seeds, split_seed, fraction, batch_size, device)
    if result_path.is_file() and not force:
        try:
            old = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old = None
        if old and old.get("signature") == signature:
            try:
                validate_experiment([old], old["rows"], summarize(old["rows"], [subject], seeds),
                                    [subject], seeds, verbose=False)
            except (AssertionError, KeyError, TypeError, ValueError):
                print(f"[{subject}] Invalid saved result; recomputing", flush=True)
            else:
                print(f"[{subject}] SKIP: saved result reused ({result_path})", flush=True)
                return old

    dataset = MPIIGazeDataset(files, eye=EYE)
    labels = np.asarray(dataset.labels, dtype=np.float64)
    valid = np.isfinite(labels).all(axis=1) & (np.linalg.norm(labels, axis=1) > 1e-8)
    valid_positions = np.flatnonzero(valid)
    if len(valid_positions) < 10:
        raise ValueError(f"{subject}: only {len(valid_positions)} valid labelled samples")
    labels = normalize_vectors(labels[valid])

    calibration_pool, evaluation = split_subject_indices(
        len(valid_positions), fraction, split_seed
    )

    model = GazeModel().to(device)
    start_epoch, _ = load_checkpoint(checkpoint, model, device=device)
    model.eval().requires_grad_(False)
    # Only evaluation images are cached; each calibration is timed with its own K images.
    predictions = predict_images(model, dataset.images[valid_positions[evaluation]], device, batch_size)

    before = float(angular_error_degrees(predictions, labels[evaluation]).mean())
    if not np.isfinite(before):
        raise ValueError(f"{subject}: non-finite zero-shot angular error")

    print(
        f"[{subject}] samples={len(dataset)} valid={len(valid_positions)} "
        f"pool={len(calibration_pool)} eval={len(evaluation)} "
        f"zero-shot={before:.3f} deg",
        flush=True,
    )

    rows, selections = [], []
    for seed in seeds:
        chosen = select_calibration(calibration_pool, seed, subject)
        cal5, cal9 = chosen[:5], chosen[:9]
        if not set(cal5).issubset(set(cal9)):
            raise AssertionError(f"{subject} seed {seed}: K=5 is not a subset of K=9")
        if np.intersect1d(chosen, evaluation).size:
            raise AssertionError(f"{subject} seed {seed}: calibration/evaluation overlap")

        selections.append({
            "seed": int(seed),
            "calibration_positions_5": [int(i) for i in cal5],
            "calibration_positions_9": [int(i) for i in cal9],
            "calibration_indices_5": [int(valid_positions[i]) for i in cal5],
            "calibration_indices_9": [int(valid_positions[i]) for i in cal9],
        })

        seed_line = [f"seed {seed}"]
        for k in KS:
            improvement = 0.0
            elapsed_ms = 0.0
            if k == 0:
                after = before
            else:
                position = cal5 if k == 5 else cal9
                images_k = dataset.images[valid_positions[position]]
                bias, elapsed_ms = timed_bias_calibration(
                    model, images_k, labels[position], device
                )
                if not np.isfinite(bias).all():
                    raise ValueError(f"{subject} seed {seed} K={k}: non-finite bias")
                after = float(angular_error_degrees(
                    normalize_vectors(predictions + bias),
                    labels[evaluation],
                ).mean())
                improvement = (before - after) / before * 100.0 if before > 0 else 0.0
                selections[-1][f"bias_{k}"] = bias.tolist()
            if not np.isfinite(after):
                raise ValueError(f"{subject} seed {seed} K={k}: non-finite angular error")

            rows.append({
                "subject": subject,
                "seed": int(seed),
                "K": int(k),
                "method": "zero_shot" if k == 0 else "bias_correction",
                "n_calibration": int(k),
                "n_evaluation": int(len(evaluation)),
                "angular_error_before_deg": before,
                "angular_error_after_deg": after,
                "improvement_percent": improvement,
                "calibration_time_ms": elapsed_ms,
            })
            seed_line.append(f"K={k}: {after:.3f} deg ({improvement:+.2f}%)")
        print(f"[{subject}] " + " | ".join(seed_line), flush=True)

    document = {
        "subject": subject,
        "created_at": utc_now(),
        "signature": signature,
        "checkpoint": str(checkpoint),
        "checkpoint_epoch": int(start_epoch - 1),
        "n_samples": int(len(dataset)),
        "n_valid": int(len(valid_positions)),
        "n_excluded_invalid_labels": int(len(dataset) - len(valid_positions)),
        "valid_indices": valid_positions.tolist(),
        "evaluation_indices": valid_positions[evaluation].tolist(),
        "n_calibration_pool": int(len(calibration_pool)),
        "n_evaluation": int(len(evaluation)),
        "calibration_fraction": float(fraction),
        "split_seed": int(split_seed),
        "eye": EYE,
        "ks": list(KS),
        "seeds": [int(s) for s in seeds],
        "selections": selections,
        "rows": rows,
    }
    validate_experiment([document], rows, summarize(rows, [subject], seeds),
                        [subject], seeds, verbose=False)
    atomic_write_json(document, result_path)
    print(f"[{subject}] saved {result_path}", flush=True)

    del dataset, model, predictions, labels, rows
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    # reread so callers always get the same document shape as resumed runs
    return json.loads(result_path.read_text(encoding="utf-8"))


def load_documents(out_dir, subjects=None):
    docs = []
    folder = Path(out_dir) / "per_subject"
    for path in sorted(folder.glob("p*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if subjects is None or doc.get("subject") in set(subjects):
            docs.append(doc)
    return docs


def summarize(rows, subjects, seeds):
    by_subject_k = {}
    for row in rows:
        by_subject_k.setdefault((row["subject"], int(row["K"])), []).append(row)

    summary = []
    for k in KS:
        per_user_error, per_user_improvement, per_user_time = [], [], []
        for subject in subjects:
            subset = by_subject_k.get((subject, k), [])
            if len(subset) != len(seeds) or {r["seed"] for r in subset} != set(seeds):
                raise ValueError(f"{subject} K={k}: incomplete or duplicate seeds")
            per_user_error.append(np.mean([r["angular_error_after_deg"] for r in subset]))
            per_user_improvement.append(np.mean([r["improvement_percent"] for r in subset]))
            per_user_time.append(np.mean([r["calibration_time_ms"] for r in subset]))

        if not per_user_error:
            raise ValueError(f"No complete results for K={k}")

        errors = np.asarray(per_user_error, dtype=np.float64)
        improvements = np.asarray(per_user_improvement, dtype=np.float64)
        summary.append({
            "K": int(k),
            "n_subjects": int(len(errors)),
            "n_seeds": int(len(seeds)),
            "mean_angular_error_deg": float(errors.mean()),
            "std_angular_error_deg": float(errors.std(ddof=1)) if len(errors) > 1 else 0.0,
            "median_angular_error_deg": float(np.median(errors)),
            "mean_improvement_percent": float(improvements.mean()),
            "improved_subjects": int(np.count_nonzero(improvements > 0)),
            "mean_calibration_time_ms": float(np.mean(per_user_time)),
        })
    return summary


def write_csv(rows, path, columns):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def per_user_table(rows, subjects):
    """Mean after-calibration error per subject and K (seeds averaged first)."""
    table = {}
    for subject in subjects:
        for k in KS:
            values = [
                r["angular_error_after_deg"] for r in rows
                if r["subject"] == subject and int(r["K"]) == k
            ]
            if values:
                table[(subject, k)] = float(np.mean(values))
    return table


def make_plots(docs, rows, summary, figures_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figures_dir = Path(figures_dir)
    figures_dir.mkdir(parents=True, exist_ok=True)
    subjects = [d["subject"] for d in docs]
    table = per_user_table(rows, subjects)
    k_values = [row["K"] for row in summary]
    mean_errors = [row["mean_angular_error_deg"] for row in summary]
    std_errors = [row["std_angular_error_deg"] for row in summary]
    caption = f"{len(subjects)} subjects; seeds averaged per subject; error bars: between-subject SD"

    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    ax.errorbar(k_values, mean_errors, yerr=std_errors, fmt="o-", capsize=5,
                linewidth=2, markersize=7, color="#1f4e79", ecolor="#1f4e79")
    for k, value in zip(k_values, mean_errors):
        ax.annotate(f"{value:.2f}°", (k, value), textcoords="offset points",
                    xytext=(0, 10), ha="center", fontsize=10)
    ax.set_xticks(k_values)
    ax.set_xlabel("Calibration samples K")
    ax.set_ylabel("Mean angular error (degrees)")
    ax.set_title("Angular error vs number of calibration samples")
    ax.grid(alpha=0.3)
    fig.text(0.5, 0.01, caption, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(figures_dir / "angular_error_vs_k.png", dpi=300)
    plt.close(fig)

    x = np.arange(len(subjects))
    width = 0.26
    fig, ax = plt.subplots(figsize=(11, 5.2))
    colors = {0: "#9e9e9e", 5: "#2e75b6", 9: "#1f4e79"}
    for offset, k in zip((-width, 0.0, width), KS):
        values = [table[(subject, k)] for subject in subjects]
        ax.bar(x + offset, values, width, label=f"K={k}", color=colors[k])
    ax.set_xticks(x)
    ax.set_xticklabels(subjects, rotation=45, ha="right")
    ax.set_xlabel("Test subject")
    ax.set_ylabel("Mean angular error (degrees)")
    ax.set_title("Angular error by subject for K = 0, 5, 9 (seed means)")
    ax.grid(axis="y", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(figures_dir / "angular_error_by_subject.png", dpi=300)
    plt.close(fig)

    improvements, improvement_std = [], []
    for k in (5, 9):
        values = [
            np.mean([r["improvement_percent"] for r in rows
                     if r["subject"] == subject and int(r["K"]) == k])
            for subject in subjects
            if any(r["subject"] == subject and int(r["K"]) == k for r in rows)
        ]
        improvements.append(float(np.mean(values)))
        improvement_std.append(float(np.std(values, ddof=1)) if len(values) > 1 else 0.0)

    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    bars = ax.bar(["5", "9"], improvements, yerr=improvement_std,
                  capsize=5, color=["#2e75b6", "#1f4e79"])
    for bar, value in zip(bars, improvements):
        ax.annotate(f"{value:.1f}%", (bar.get_x() + bar.get_width() / 2, value),
                    textcoords="offset points", xytext=(0, 8), ha="center", fontsize=10)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Calibration samples K")
    ax.set_ylabel("Mean improvement vs K=0 (%)")
    ax.set_title("Improvement brought by bias correction")
    ax.grid(axis="y", alpha=0.3)
    fig.text(0.5, 0.01, caption, ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(figures_dir / "improvement_vs_k.png", dpi=300)
    plt.close(fig)


def validate_experiment(docs, rows, summary, subjects=SUBJECTS, seeds=SEEDS, verbose=True):
    """Runtime checks required by the experiment protocol."""
    errors = []
    ks = sorted({r["K"] for r in rows})
    if ks != list(KS):
        errors.append(f"Expected K={list(KS)}, got {ks}")

    expected_keys = {(subject, seed, k) for subject in subjects for seed in seeds for k in KS}
    actual_keys = [(r["subject"], r["seed"], r["K"]) for r in rows]
    if set(actual_keys) != expected_keys or len(actual_keys) != len(expected_keys):
        errors.append("Missing, unexpected or duplicate (subject, seed, K) rows")
    if {d["subject"] for d in docs} != set(subjects) or len(docs) != len(subjects):
        errors.append(f"Expected subjects {list(subjects)}, got {[d['subject'] for d in docs]}")

    for doc in docs:
        subject = doc["subject"]
        user_rows = [r for r in rows if r["subject"] == subject]
        expected = len(seeds) * len(KS)
        if len(user_rows) != expected:
            errors.append(f"{subject}: {len(user_rows)} rows, expected {expected}")
        if len({int(r["seed"]) for r in user_rows}) != len(seeds):
            errors.append(f"{subject}: not all seeds present")
        if len({r["n_evaluation"] for r in user_rows}) != 1:
            errors.append(f"{subject}: evaluation size differs between runs")
        if {int(r["seed"]) for r in user_rows} != {int(s) for s in seeds}:
            errors.append(f"{subject}: unexpected seed set")
        if any(int(r["n_evaluation"]) != int(doc["n_evaluation"]) for r in user_rows):
            errors.append(f"{subject}: n_evaluation does not match saved split")
        if len({r["angular_error_before_deg"] for r in user_rows}) != 1:
            errors.append(f"{subject}: zero-shot baseline differs across K/seeds")
        if sorted(doc["rows"], key=lambda r: (r["seed"], r["K"])) != sorted(
                user_rows, key=lambda r: (r["seed"], r["K"])):
            errors.append(f"{subject}: exported rows differ from saved subject rows")

        calibration_pool, evaluation = split_subject_indices(
            doc["n_valid"], doc["calibration_fraction"], doc["split_seed"]
        )
        valid = np.asarray(doc["valid_indices"], dtype=np.int64)
        if (len(valid) != doc["n_valid"] or len(set(valid)) != len(valid)
                or np.any(valid < 0) or np.any(valid >= doc["n_samples"])
                or np.any(np.diff(valid) <= 0)):
            errors.append(f"{subject}: invalid original image indices")
            continue
        if (doc["evaluation_indices"] != valid[evaluation].tolist()
                or doc["n_evaluation"] != len(evaluation)
                or doc["n_calibration_pool"] != len(calibration_pool)):
            errors.append(f"{subject}: saved evaluation indices do not match fixed split")
        if ([doc["ks"], doc["seeds"]] != [list(KS), list(seeds)]
                or len(doc["selections"]) != len(seeds)
                or {s["seed"] for s in doc["selections"]} != set(seeds)):
            errors.append(f"{subject}: missing or unexpected selection seeds/K")
        for selection in doc["selections"]:
            cal5 = set(selection["calibration_positions_5"])
            cal9 = set(selection["calibration_positions_9"])
            if len(cal5) != 5 or len(cal9) != 9:
                errors.append(f"{subject} seed {selection['seed']}: wrong sample count")
            if not cal5.issubset(cal9):
                errors.append(f"{subject} seed {selection['seed']}: K=5 not subset of K=9")
            if cal9 & set(evaluation.tolist()):
                errors.append(f"{subject} seed {selection['seed']}: calibration/evaluation overlap")
            if not cal9.issubset(set(calibration_pool.tolist())):
                errors.append(f"{subject} seed {selection['seed']}: calibration outside pool")
            chosen = select_calibration(calibration_pool, selection["seed"], subject)
            for k in (5, 9):
                if (selection[f"calibration_positions_{k}"] != chosen[:k].tolist()
                        or selection[f"calibration_indices_{k}"] != valid[chosen[:k]].tolist()):
                    errors.append(f"{subject} seed {selection['seed']}: indices differ from saved seed")
                bias = np.asarray(selection[f"bias_{k}"])
                if bias.shape != (3,) or not np.isfinite(bias).all():
                    errors.append(f"{subject} seed {selection['seed']}: invalid bias")

        for row in user_rows:
            values = [row[c] for c in RESULT_COLUMNS if c not in
                      ("subject", "seed", "K", "method")]
            if not np.isfinite(np.asarray(values, dtype=np.float64)).all():
                errors.append(f"{subject} seed {row['seed']} K={row['K']}: non-finite value")
            if int(row["n_calibration"]) != int(row["K"]):
                errors.append(f"{subject} seed {row['seed']} K={row['K']}: n_calibration mismatch")
            if row["method"] != ("zero_shot" if row["K"] == 0 else "bias_correction"):
                errors.append(f"{subject}: incorrect method")
            before, after = row["angular_error_before_deg"], row["angular_error_after_deg"]
            improvement = (before - after) / before * 100.0 if before > 0 else 0.0
            if (not 0 <= before <= 180 or not 0 <= after <= 180
                    or row["calibration_time_ms"] < 0 or row["n_evaluation"] < 1
                    or not np.isclose(row["improvement_percent"], improvement)):
                errors.append(f"{subject}: inconsistent error, improvement or timing")
            if int(row["K"]) == 0:
                if int(row["n_calibration"]) != 0:
                    errors.append(f"{subject}: K=0 calibrated samples")
                if row["calibration_time_ms"] != 0.0:
                    errors.append(f"{subject}: K=0 calibration time not zero")
                if row["angular_error_before_deg"] != row["angular_error_after_deg"]:
                    errors.append(f"{subject}: K=0 before != after")
                if row["improvement_percent"] != 0.0:
                    errors.append(f"{subject}: K=0 improvement not zero")

    for item in summary:
        values = [item[c] for c in SUMMARY_COLUMNS if c not in ("K", "n_subjects", "n_seeds", "improved_subjects")]
        if not np.isfinite(np.asarray(values, dtype=np.float64)).all():
            errors.append(f"K={item['K']}: non-finite summary value")
    if [r["K"] for r in summary] != list(KS):
        errors.append("Summary must contain exactly K=0,5,9")
    if not errors:
        recomputed = summarize(rows, subjects, seeds)
        for actual, expected in zip(summary, recomputed):
            if any(not np.isclose(actual[c], expected[c], rtol=1e-10, atol=1e-10)
                   for c in SUMMARY_COLUMNS):
                errors.append(f"K={actual['K']}: summary does not match subject-first aggregation")

    if errors:
        raise AssertionError("Protocol check failed:\n- " + "\n- ".join(errors))
    if verbose:
        print(f"Protocol check passed: {len(docs)} subjects x {len(seeds)} seeds x K={list(KS)}", flush=True)


def run_experiment(
    data_root,
    lopo_root,
    output_dir,
    subjects=SUBJECTS,
    seeds=SEEDS,
    split_seed=DEFAULT_SPLIT_SEED,
    calibration_fraction=DEFAULT_CALIBRATION_FRACTION,
    batch_size=128,
    device=None,
    force=False,
):
    subjects = tuple(subjects)
    seeds = tuple(seeds)
    if not subjects or len(set(subjects)) != len(subjects) or not set(subjects) <= set(SUBJECTS):
        raise ValueError("subjects must be distinct IDs from p00 to p14")
    if (len(seeds) != 5 or len(set(seeds)) != 5
            or any(not isinstance(s, (int, np.integer)) or s < 0 for s in seeds)):
        raise ValueError("Exactly five distinct nonnegative integer seeds are required")
    seeds = tuple(int(s) for s in seeds)
    if not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    split_subject_indices(10, calibration_fraction, split_seed)
    data_root = resolve_data_root(data_root).resolve()
    lopo_root = Path(lopo_root).resolve()
    output_dir = Path(output_dir).resolve()
    if output_dir.is_relative_to(lopo_root) or output_dir.is_relative_to(data_root):
        raise ValueError("FewShot output must be outside the original data and LOPO folders")
    if device is None:
        device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    device = torch.device(device)
    if device.type not in ("cpu", "cuda") or (device.type == "cuda" and not torch.cuda.is_available()):
        raise ValueError(f"Unavailable device: {device}; select cpu or an available CUDA GPU")
    torch.manual_seed(split_seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    if device.type == "cuda":
        torch.cuda.manual_seed_all(split_seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Device: {device} | data: {data_root}", flush=True)
    print(f"LOPO: {lopo_root}", flush=True)
    print(f"Output: {output_dir}", flush=True)
    print(f"K={list(KS)} | seeds={list(seeds)} | split_seed={split_seed} | "
          f"calibration_fraction={calibration_fraction}", flush=True)

    config = {
        "protocol_version": PROTOCOL_VERSION,
        "status": "running",
        "experiment": "Few-shot calibration evaluation (K=0, 5, 9)",
        "objective": "Measure angular error change as labelled calibration samples increase, across 15 LOPO users.",
        "method": "Bias correction on normalised gaze vectors; ResNet-18 weights are frozen and never updated.",
        "formula": {
            "bias": "b_u = (1/K) * sum_i (g_i - ghat_i)",
            "calibrated_prediction": "normalize(ghat + b_u)",
        },
        "angular_error": "degrees: arccos(clip(dot(normalize(pred), normalize(target)), -1, 1))",
        "improvement_percent": "(angular_error_before - angular_error_after) / angular_error_before * 100",
        "ks": list(KS),
        "seeds": list(seeds),
        "split_seed": int(split_seed),
        "calibration_pool_fraction": float(calibration_fraction),
        "seed_protocol": "The same seeds are used for K=5 and K=9; within a seed K=5 is a subset of K=9.",
        "k_counting": "K counts labelled images, not screen targets.",
        "evaluation_set": "Fixed per subject; disjoint from the calibration pool and shared by all K and seeds.",
        "index_convention": "Zero-based row in concatenated sorted .mat files listed in each subject signature; left eye only.",
        "invalid_labels": "Exclude non-finite or zero-length labels before splitting; save valid_indices and excluded count.",
        "aggregation": "Mean over five seeds per subject, then equal-weight mean/median/SD across subjects; SD uses ddof=1.",
        "zero_shot_rows": "One baseline evaluated per subject, repeated for all five seeds with zero time and improvement.",
        "calibration_time_scope": "K-image preprocessing, host/device transfer, forward inference, and bias mean; synchronized CUDA. Excludes checkpoint/data loading, evaluation and sample selection.",
        "eye": EYE,
        "input_shape": [1, *INPUT_HW],
        "device": str(device),
        "cuda_device": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
        "torch_version": str(torch.__version__),
        "numpy_version": np.__version__,
        "cudnn_deterministic": True,
        "batch_size": int(batch_size),
        "data_root": str(data_root),
        "lopo_root": str(lopo_root),
        "output_dir": str(output_dir),
        "subjects_requested": list(subjects),
        "subjects_completed": [],
        "subject_errors": {},
        "full_protocol_complete": False,
        "checkpoints": {s: str(lopo_root / s / "best.pth") for s in subjects},
        "per_subject_files": str(output_dir / "per_subject"),
        "resume_rule": "Validate per-subject JSON and match settings, runtime and SHA-256 of checkpoint, fold configuration, data files and source code.",
        "timestamp_utc": utc_now(),
    }
    atomic_write_json(config, output_dir / "experiment_config.json")

    docs, rows, summary = [], [], []
    for name in FIGURE_NAMES:
        (output_dir / "figures" / name).unlink(missing_ok=True)
    # Rebuild aggregates only from documents validated during this run, never stale glob results.
    write_csv(rows, output_dir / "fewshot_results.csv", RESULT_COLUMNS)
    write_csv(summary, output_dir / "fewshot_summary.csv", SUMMARY_COLUMNS)
    for index, subject in enumerate(subjects, 1):
        print(f"--- Subject {index}/{len(subjects)}: {subject} ---", flush=True)
        try:
            doc = run_subject(
                subject, data_root, lopo_root, output_dir, device, seeds,
                split_seed, calibration_fraction, batch_size, force=force,
            )
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            print(f"[{subject}] FAILED: {type(error).__name__}: {error}", flush=True)
            config["subject_errors"][subject] = f"{type(error).__name__}: {error}"
            gc.collect()
            if device.type == "cuda":
                torch.cuda.empty_cache()
        else:
            docs.append(doc)
            config["subjects_completed"].append(subject)
            rows = sorted((r for d in docs for r in d["rows"]),
                          key=lambda r: (r["subject"], r["seed"], r["K"]))
            summary = summarize(rows, config["subjects_completed"], seeds)
            write_csv(rows, output_dir / "fewshot_results.csv", RESULT_COLUMNS)
            write_csv(summary, output_dir / "fewshot_summary.csv", SUMMARY_COLUMNS)
        config["timestamp_utc"] = utc_now()
        atomic_write_json(config, output_dir / "experiment_config.json")

    if docs:
        validate_experiment(docs, rows, summary, config["subjects_completed"], seeds, verbose=False)
        make_plots(docs, rows, summary, output_dir / "figures")
        if not all((output_dir / "figures" / name).stat().st_size > 0 for name in FIGURE_NAMES):
            raise RuntimeError("Figure export failed")
    config["status"] = "incomplete" if config["subject_errors"] else "complete"
    config["full_protocol_complete"] = not config["subject_errors"] and set(subjects) == set(SUBJECTS)
    atomic_write_json(config, output_dir / "experiment_config.json")
    if config["subject_errors"]:
        raise RuntimeError(
            f"Incomplete experiment: {len(docs)}/{len(subjects)} subjects. "
            f"Progress saved in {output_dir}. Fix subject_errors in experiment_config.json and rerun."
        )
    validate_experiment(docs, rows, summary, subjects, seeds)

    print("\nSummary", flush=True)
    for item in summary:
        print(
            f"K={item['K']}: {item['mean_angular_error_deg']:.3f} ± "
            f"{item['std_angular_error_deg']:.3f} deg | "
            f"median={item['median_angular_error_deg']:.3f} | "
            f"improvement={item['mean_improvement_percent']:.2f}% | "
            f"improved={item['improved_subjects']}/{item['n_subjects']} | "
            f"calibration={item['mean_calibration_time_ms']:.2f} ms",
            flush=True,
        )
    print(f"\nSaved: {output_dir / 'fewshot_results.csv'}", flush=True)
    print(f"Saved: {output_dir / 'fewshot_summary.csv'}", flush=True)
    print(f"Saved: {output_dir / 'figures'}", flush=True)
    return {"docs": docs, "rows": rows, "summary": summary, "config": config}


def main():
    drive_root = default_drive_root()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-root", type=Path,
                        default=drive_root / "datasets",
                        help="Data/Normalized folder or a parent that contains it")
    parser.add_argument("--lopo-root", type=Path,
                        default=drive_root / "checkpoints" / "LOPO")
    parser.add_argument("--output-dir", type=Path,
                        default=drive_root / "checkpoints" / "FewShot")
    parser.add_argument("--subjects", nargs="+", default=list(SUBJECTS))
    parser.add_argument("--seeds", nargs=5, type=int, default=list(SEEDS))
    parser.add_argument("--split-seed", type=int, default=DEFAULT_SPLIT_SEED)
    parser.add_argument("--calibration-fraction", type=float,
                        default=DEFAULT_CALIBRATION_FRACTION)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--device", default="cpu", choices=("auto", "cpu", "cuda", "cuda:0"))
    parser.add_argument("--personal-session", type=Path, help="Replay a v3 held-out webcam session instead of LOPO")
    parser.add_argument("--calibration-session", type=Path, help="Optional relocated calibration-session directory")
    parser.add_argument("--checkpoint", type=Path, help="Checkpoint for personal replay")
    parser.add_argument("--personal-method", choices=("bias_3d", "feature_residual_ridge", "screen_ridge"), default="bias_3d")
    parser.add_argument("--ridge-lambda", type=float, default=1.)
    parser.add_argument("--force", action="store_true",
                        help="Recompute subjects even when a matching saved result exists")
    args = parser.parse_args()

    if args.personal_session is not None:
        if args.checkpoint is None:
            parser.error("--personal-session requires --checkpoint")
        from personal_eval import evaluate_personal
        evaluate_personal(args.personal_session, args.checkpoint, method=args.personal_method,
                          strength=args.ridge_lambda, device=args.device,
                          calibration_session=args.calibration_session, seeds=args.seeds)
        return

    if not 0.0 < args.calibration_fraction < 1.0:
        parser.error("--calibration-fraction must be in (0, 1)")
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("--seeds contains duplicates")
    if not set(args.subjects).issubset(set(SUBJECTS)):
        parser.error(f"--subjects must be a subset of {list(SUBJECTS)}")
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")

    device = None if args.device == "auto" else torch.device(args.device)
    run_experiment(
        data_root=args.data_root,
        lopo_root=args.lopo_root,
        output_dir=args.output_dir,
        subjects=args.subjects,
        seeds=args.seeds,
        split_seed=args.split_seed,
        calibration_fraction=args.calibration_fraction,
        batch_size=args.batch_size,
        device=device,
        force=args.force,
    )


if __name__ == "__main__":
    main()
