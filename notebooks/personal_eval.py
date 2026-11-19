"""Replay one held-out webcam session for K=0/5/9 and five seeds. Never trains a backbone."""
from pathlib import Path
from datetime import datetime, timezone
import time

import numpy as np

from calibration import METHODS, KS, SEEDS
from dev_evaluation import write_csv, write_json
from gaze_filter import make_smoother
from mpiigaze_normalization import camera_gaze
from screen_geometry import ScreenGeometry, angular_error, unit

FILTERS = ("none", "kalman", "kalman_ema")


def validate_pair(cal_path, cal, cal_config, eval_path, evaluation, eval_config):
    if Path(cal_path).resolve() == Path(eval_path).resolve():
        raise ValueError("Calibration and evaluation must be separate sessions")
    if (cal_config["status"] != "complete" or eval_config["status"] != "complete"
            or cal_config["role"] != "calibration" or eval_config["role"] != "evaluation"):
        raise ValueError("Need complete calibration and evaluation sessions")
    if len(cal["eyes"]) < 9 or not len(evaluation["eyes"]):
        raise ValueError("Insufficient calibration/evaluation images")
    for key in ("participant", "checkpoint_sha256", "preprocessing", "normalization", "geometry",
                "camera_index", "camera_size_px", "camera_hfov", "screen_size_px"):
        if cal_config[key] != eval_config[key]:
            raise ValueError(f"Sessions differ in {key}")
    if (cal_config["capture_id"] == eval_config["capture_id"]
            and set(cal["frame_id"].tolist()) & set(evaluation["frame_id"].tolist())):
        raise ValueError("Calibration and evaluation frame IDs overlap")


def screen_metrics(uv, target_uv, point_ids, screen_size):
    """Macro-average over targets; all methods use the same frame list, report invalid projections."""
    delta = (uv-target_uv)*(np.asarray(screen_size)-1)
    valid = np.isfinite(delta).all(axis=1)
    details = []
    for point in sorted(set(point_ids.tolist())):
        group = point_ids == point
        kept = group & valid
        if not np.any(kept):
            details.append(dict(point_id=int(point), n_frames=int(group.sum()), n_valid=0,
                                mean_error_px=None, median_error_px=None, p90_error_px=None,
                                bias_x_px=None, bias_y_px=None, precision_rms_px=None))
            continue
        d = delta[kept]
        errors = np.linalg.norm(d, axis=1)
        prediction = uv[kept]*(np.asarray(screen_size)-1)
        details.append(dict(point_id=int(point), n_frames=int(group.sum()), n_valid=int(kept.sum()),
                            mean_error_px=float(errors.mean()), median_error_px=float(np.median(errors)),
                            p90_error_px=float(np.percentile(errors, 90)), bias_x_px=float(d[:, 0].mean()),
                            bias_y_px=float(d[:, 1].mean()),
                            precision_rms_px=float(np.sqrt(np.mean(np.sum((prediction-prediction.mean(axis=0))**2, axis=1))))))
    complete = bool(valid.all())
    # Do not publish a deceptively low error when a method fails on difficult rays.
    mean = float(np.mean([r["mean_error_px"] for r in details])) if complete else None
    return mean, int(valid.sum()), details


def replay_filter(uv, evaluation, screen_size, mode, alpha):
    if mode == "none":
        return uv
    smoother = make_smoother(mode, screen_size, alpha)
    pixels = screen_size - 1
    result = np.full_like(uv, np.nan)
    previous_fixation = None
    for i, (point, stamp, fixation) in enumerate(zip(uv, evaluation["captured_at"], evaluation["fixation_id"])):
        if fixation != previous_fixation:
            smoother.reset()
            previous_fixation = fixation
        if np.isfinite(point).all():
            result[i] = np.asarray(smoother.step(*(point * pixels), timestamp=float(stamp))) / pixels
    return result


def comparison_files(output, rows, per_point):
    groups = {}
    for row in rows:
        groups.setdefault((row["method"], row["K"], row["filter"], row["ema_alpha"]), []).append(row)
    summary = []
    for (method, k, mode, alpha), group in groups.items():
        item = dict(method=method, K=k, filter=mode, ema_alpha=alpha, n_seeds=len(group),
                    n_success=sum(row["status"] == "complete" for row in group))
        for name in ("mean_error_px", "precision_rms_px", "valid_projection_percent", "angular_error_deg"):
            values = [row[name] for row in group]
            item[name] = float(np.mean(values)) if all(value is not None for value in values) else None
            item[name + "_seed_sd"] = float(np.std(values, ddof=1)) if item[name] is not None else None
        summary.append(item)
    summary.sort(key=lambda row: (row["K"], row["method"], FILTERS.index(row["filter"])))
    write_csv(output / "calibration_comparison.csv", [row for row in summary if row["filter"] == "none"])
    write_csv(output / "filter_comparison.csv", summary)
    write_csv(output / "comparison_by_seed.csv", rows)
    write_csv(output / "comparison_by_point.csv", per_point)
    return summary


def evaluate_personal(evaluation_session, checkpoint, method="bias_3d", strength=1., device="cpu",
                      calibration_session=None, seeds=SEEDS, net=None, prediction_cache=None, *, compare_options=False):
    from gaze_runtime import (read_session, sha256_file, load_model, choose_device,
                              predict_vectors, fit_personal_methods, predictions_to_screen)
    if (method not in METHODS or len(seeds) != 5 or len(set(seeds)) != 5
            or any(not isinstance(s, (int, np.integer)) or s < 0 for s in seeds)
            or not np.isfinite(strength) or strength <= 0):
        raise ValueError("Use a supported method and exactly five distinct seeds")
    seeds = tuple(int(s) for s in seeds)
    eval_path = Path(evaluation_session)
    evaluation, config = read_session(eval_path)
    cal_path = calibration_session or config.get("calibration_session")
    if not cal_path:
        raise ValueError("Evaluation has no calibration session; collect a pool first")
    cal_path = Path(cal_path)
    calibration, cal_config = read_session(cal_path)
    validate_pair(cal_path, calibration, cal_config, eval_path, evaluation, config)
    if sha256_file(checkpoint) != config["checkpoint_sha256"]:
        raise ValueError("Checkpoint differs from recorded session")
    device = choose_device(str(device))
    if net is None:
        net = load_model(checkpoint, device)
    geometry = ScreenGeometry(config["geometry"])
    if prediction_cache is None:
        pred, features = predict_vectors(net, evaluation["eyes"], device, return_features=True,
                                         right_eyes=evaluation.get("right_eyes"))
    else:
        pred = np.asarray(prediction_cache["gaze"], float)
        features = np.asarray(prediction_cache["features"], float)
        n = len(evaluation["eyes"])
        if (prediction_cache["checkpoint_sha256"] != config["checkpoint_sha256"]
                or not np.array_equal(prediction_cache["frame_ids"], evaluation["frame_id"])
                or pred.shape != (n, 3) or not np.isfinite(pred).all()
                or features.ndim != 2 or features.shape[0] != n or not features.shape[1]
                or not np.isfinite(features).all()):
            raise ValueError("Cached predictions must match the exact checkpoint and evaluation frames")
        pred = unit(pred)
    matrices, origins = evaluation["matrices"], evaluation["origins"]
    target = evaluation["gaze_labels_normalized"]
    target_camera = camera_gaze(target, matrices)
    raw, _, _, _, _ = predictions_to_screen(pred, features, matrices, origins, geometry, None)
    before_px, _, _ = screen_metrics(raw, evaluation["targets_uv"], evaluation["point_id"], geometry.size_px)
    before_angle = float(angular_error(pred, target).mean())
    camera_before = float(angular_error(camera_gaze(pred, matrices), target_camera).mean())
    rows, selections, point_rows = [], [], []
    comparisons, comparison_points = [], []
    selected_filter, alpha = config["smoother"], config["ema_alpha"]
    filter_modes = FILTERS if compare_options else (selected_filter,)
    calibrated_methods = METHODS if compare_options else (method,)
    target_uv, point_ids = evaluation["targets_uv"], evaluation["point_id"]
    for seed in seeds:
        for k in KS:
            active_methods = calibrated_methods if k else ("zero_shot",)
            indices, fits = fit_personal_methods(net, calibration, active_methods, k, seed, strength, device)
            for active_method, (personal, elapsed, error) in fits.items():
                corrected, vector = np.full_like(target_uv, np.nan), None
                if error is None:
                    try:
                        _, corrected, _, _, vector = predictions_to_screen(pred, features, matrices, origins, geometry, personal)
                    except (ValueError, np.linalg.LinAlgError) as projection_error:
                        error = projection_error
                if error is not None and not compare_options:
                    raise error
                after_px, valid_count, details = screen_metrics(corrected, target_uv, point_ids, geometry.size_px)
                after_angle = float(angular_error(vector, target).mean()) if vector is not None else None
                camera_after = float(angular_error(camera_gaze(vector, matrices), target_camera).mean()) if vector is not None else None
                status = "method_failed" if error is not None else ("complete" if valid_count == len(pred) else "invalid_projections")
                selections.append(dict(seed=int(seed), K=k, method=active_method, indices=indices,
                                       frame_ids=calibration["frame_id"][indices].tolist(),
                                       n_target_positions=len(set(calibration["point_id"][indices].tolist())),
                                       parameters={name: value.tolist() if isinstance(value, np.ndarray) else value
                                                   for name, value in (personal or {}).items()}))
                for mode in filter_modes:
                    if mode == "none":
                        smooth_px, smooth_count, smooth_points = after_px, valid_count, details
                    else:
                        smoothed = replay_filter(corrected, evaluation, geometry.size_px, mode, alpha)
                        smooth_px, smooth_count, smooth_points = screen_metrics(smoothed, target_uv, point_ids, geometry.size_px)
                    if compare_options:
                        tags = dict(subject=config["participant"], method=active_method, K=k, seed=seed,
                                    filter=mode, ema_alpha=alpha if mode == "kalman_ema" else None)
                        comparisons.append(dict(**tags, n_evaluation=len(pred), mean_error_px=smooth_px,
                                                precision_rms_px=float(np.mean([p["precision_rms_px"] for p in smooth_points]))
                                                if smooth_count == len(pred) else None,
                                                valid_projection_percent=100. * smooth_count / len(pred),
                                                angular_error_deg=after_angle if mode == "none" else None,
                                                calibration_time_ms=elapsed, geometry_label_quality=geometry.quality,
                                                status=status, error=str(error) if error is not None else None))
                        comparison_points.extend(dict(**tags, **point) for point in smooth_points)
                    if mode != selected_filter or (k and active_method != method):
                        continue
                    improvement = ((before_angle-after_angle)/before_angle*100 if before_angle > 0 else 0.) if after_angle is not None else None
                    pixel_improvement = ((before_px-after_px)/before_px*100 if before_px > 0 else 0.) if before_px is not None and after_px is not None else None
                    rows.append(dict(subject=config["participant"], seed=int(seed), K=k, method=active_method,
                                     n_calibration=k, n_evaluation=len(pred), angular_error_before_deg=before_angle,
                                     angular_error_after_deg=after_angle, improvement_percent=improvement,
                                     calibration_time_ms=elapsed, camera_angular_error_before_deg=camera_before,
                                     camera_angular_error_after_deg=camera_after, mean_error_before_px=before_px,
                                     mean_error_after_px=after_px, mean_error_smoothed_px=smooth_px,
                                     pixel_improvement_percent=pixel_improvement, n_valid_projection=valid_count,
                                     geometry_label_quality=geometry.quality,
                                     angular_coordinate_system="mpiigaze_original_normalized_SR", status=status))
                    point_rows.extend(dict(seed=int(seed), K=k, **r) for r in details)
    output = eval_path / "replays" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output.mkdir(parents=True, exist_ok=False)
    write_csv(output / "fewshot_results.csv", rows)
    comparison = comparison_files(output, comparisons, comparison_points) if compare_options else []
    summary = []
    for k in KS:
        subset = [r for r in rows if r["K"] == k]
        row = dict(subject=config["participant"], K=k, n_subjects=1, n_seeds=5)
        for metric in ("angular_error_after_deg", "improvement_percent", "mean_error_after_px",
                       "pixel_improvement_percent", "calibration_time_ms"):
            values = [r[metric] for r in subset]
            row["mean_"+metric] = float(np.mean(values)) if all(v is not None for v in values) else None
            row["seed_std_"+metric] = float(np.std(values, ddof=1)) if all(v is not None for v in values) else None
        summary.append(row)
    write_csv(output / "fewshot_summary.csv", summary)
    write_csv(output / "point_metrics.csv", point_rows)
    write_json(output / "experiment_config.json", dict(
        method=method, ks=list(KS), seeds=list(seeds), selections=selections,
        compared_methods=list(calibrated_methods), filters=list(filter_modes), ema_alpha=alpha,
        calibration_session=str(cal_path.resolve()), evaluation_session=str(eval_path.resolve()),
        calibration_samples_sha256=sha256_file(cal_path / "samples.npz"),
        evaluation_samples_sha256=sha256_file(eval_path / "samples.npz"),
        checkpoint_sha256=config["checkpoint_sha256"], geometry=geometry.config,
        source_sha256={name: sha256_file(Path(__file__).with_name(name)) for name in (
            "model.py", "calibration.py", "screen_geometry.py", "mpiigaze_normalization.py",
            "gaze_filter.py", "personal_eval.py", "gaze_runtime.py")},
        evaluation_frame_ids=evaluation["frame_id"].tolist(),
        angular_coordinate_system="MPIIGaze original normalized SR; separate camera-angle columns",
        aggregation="Single participant: means and SD over five seeds; no between-subject SD inferred",
        unavailable_values="null/empty: screen_ridge has no calibrated 3D gaze; pixel means require all projections valid",
        smoothing="Replay accepted fixation windows; reset per fixation; this is distinct from full live trace",
        evaluation_prediction_source="live_frame_cache" if prediction_cache is not None else "offline_inference",
        calibration_time_scope="Selected K images: preprocessing, transfer, inference and fit; excludes sampling, I/O and evaluation",
        runtime=dict(device=str(device), ridge_lambda=strength, numpy_version=np.__version__), timestamp=time.time()))
    plot_comparison(output / "figures", rows)
    print(f"Saved personal replay (15 rows): {output}")
    return dict(rows=rows, summary=summary, comparison=comparison, output=output)


def plot_comparison(folder, rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    folder.mkdir(parents=True, exist_ok=True)
    for field, ylabel, name in (("mean_error_after_px", "Mean error (px)", "pixel_error_vs_k.png"),
                                ("angular_error_after_deg", "Normalized angular error (degrees)", "angular_error_vs_k.png"),
                                ("improvement_percent", "Angular improvement (%)", "improvement_vs_k.png")):
        xs = (5, 9) if field == "improvement_percent" else KS
        values = [[r[field] for r in rows if r["K"] == k] for k in xs]
        if any(v is None for group in values for v in group):
            continue
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.errorbar(xs, [np.mean(v) for v in values], yerr=[np.std(v, ddof=1) for v in values], fmt="o-", capsize=5)
        ax.set(xticks=xs, xlabel="Labelled calibration images K", ylabel=ylabel,
               title=f"{rows[0]['subject']} | SD across seeds | labels: {rows[0]['geometry_label_quality']}")
        ax.grid(alpha=.25)
        fig.tight_layout()
        fig.savefig(folder / name, dpi=200)
        plt.close(fig)
