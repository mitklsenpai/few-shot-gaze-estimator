"""Target-session state machine and auditable screen metrics, without camera/model ownership."""
import csv
import json
import os
from pathlib import Path

import numpy as np

# Center first, then the perimeter clockwise starting at the top.
CALIBRATION_POINTS = np.asarray([
    (.5, .5), (.5, .1), (.9, .1), (.9, .5), (.9, .9),
    (.5, .9), (.1, .9), (.1, .5), (.1, .1),
])
# Two clockwise rings cover both outer and inner screen regions, distinct from calibration.
EVALUATION_POINTS = np.concatenate([
    np.column_stack((.5 + radius*np.sin(angles), .5 - radius*np.cos(angles)))
    for radius, angles in ((.42, np.arange(12)*2*np.pi/12), (.23, np.arange(8)*2*np.pi/8))
])
SCHEMA_VERSION = 3


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        if rows:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    os.replace(tmp, path)


class TargetSession:
    """Separate fixation attempts; filtering never uses prediction distance to the target."""

    def __init__(self, points, seed, settle=.8, duration=1., min_frames=6, timeout=15.):
        self.points = np.asarray(points, float)
        if (self.points.ndim != 2 or self.points.shape[1] != 2 or not len(self.points)
                or not np.isfinite(self.points).all() or np.any((self.points < 0) | (self.points > 1))):
            raise ValueError("Invalid target coordinates")
        if (not np.isfinite([settle, duration, timeout]).all() or settle < 0 or duration <= 0
                or min_frames < 1 or timeout <= settle + duration or seed < 0):
            raise ValueError("Invalid collection timing, frame count or seed")
        self.order = list(range(len(points)))
        self.settle, self.duration, self.min_frames, self.timeout = settle, duration, min_frames, timeout
        self.position = 0
        self.state = "intro"
        self.records, self.trials = [], []
        self.current = None
        self.seen_frames = set()
        self.cancelled = False

    @property
    def target(self):
        return self.points[self.order[self.position]]

    def begin_target(self, displayed_at):
        """Call immediately AFTER presenting the target, before scheduling its first capture."""
        if self.state not in ("intro", "next"):
            raise ValueError("Target already active or session finished")
        self.current = dict(fixation_id=len(self.trials), point_id=self.order[self.position],
                            onset=float(displayed_at), window_start=float(displayed_at + self.settle),
                            window_end=None, ended_at=None, status="active",
                            reason="", valid_frames=0)
        self.trials.append(self.current)
        self.state = "target"

    def ingest(self, frame):
        if (self.state != "target" or frame["captured_at"] < self.current["onset"]
                or frame["captured_at"] > self.current["onset"] + self.timeout):
            return False
        if frame["frame_id"] in self.seen_frames:
            return False
        self.seen_frames.add(frame["frame_id"])
        # A late result from a capture started before this target must not be relabelled.
        if frame.get("capture_started", frame["captured_at"]) < self.current["onset"]:
            return False
        row = dict(frame, fixation_id=self.current["fixation_id"], point_id=self.current["point_id"],
                   target_uv=self.target.copy(), target_onset=self.current["onset"])
        self.records.append(row)
        if self.current["window_end"] is None and frame["captured_at"] >= self.current["window_start"]:
            self.current["valid_frames"] += int(frame["valid"])
            if (frame["captured_at"] >= self.current["window_start"] + self.duration
                    and self.current["valid_frames"] >= self.min_frames):
                self.current["window_end"] = float(frame["captured_at"])
        return True

    def advance(self, now, key=-1):
        if self.state not in ("target", "retry"):
            return
        if key in (27, ord("q")):
            if self.state == "target":
                self.current.update(status="cancelled", ended_at=float(now), reason="user_cancelled")
            self.cancelled, self.state = True, "done"
            return
        if self.state == "retry":
            if key in (ord("r"), ord(" ")):
                self.state = "next"
            return
        if key == ord("r"):
            self.current.update(status="rejected", ended_at=float(now), reason="user_retry")
            self.state = "next"
            return
        ready = self.current["window_end"] is not None
        if ready:
            self.current.update(status="accepted", ended_at=float(now))
        elif now - self.current["onset"] >= self.timeout:
            self.current.update(status="failed", ended_at=float(now), reason="insufficient_valid_frames")
            self.state = "retry"
            return
        else:
            return
        self.position += 1
        self.state = "done" if self.position == len(self.order) else "next"

    def accepted_records(self):
        trials = {t["fixation_id"]: t for t in self.trials if t["status"] == "accepted"}
        return [r for r in self.records if r["valid"] and r["fixation_id"] in trials
                and trials[r["fixation_id"]]["window_start"] <= r["captured_at"]
                <= trials[r["fixation_id"]]["window_end"]]


def summarize_records(records, trials, screen_size, size_mm=None):
    """Equal weight per target. Missing points/frames stay visible in coverage fields."""
    scale = np.asarray(screen_size, float) - 1
    details = []
    for trial in trials:
        if trial["status"] != "accepted":
            continue
        subset = [r for r in records if r["fixation_id"] == trial["fixation_id"]
                  and trial["window_start"] <= r["captured_at"] <= trial["window_end"]]
        for stage in ("raw_uv", "calibrated_uv", "smoothed_uv"):
            usable = [r for r in subset if r.get("valid") and r.get(stage) is not None
                      and np.isfinite(r[stage]).all()]
            if not usable:
                continue
            predicted = np.asarray([r[stage] for r in usable]) * scale
            targets = np.asarray([r["target_uv"] for r in usable]) * scale
            delta = predicted - targets
            error = np.linalg.norm(delta, axis=1)
            timestamps = np.asarray([r["captured_at"] for r in usable])
            continuous = (np.diff(timestamps) > 0) & (np.diff(timestamps) <= .2)
            steps = np.diff(predicted, axis=0)[continuous]
            center = predicted.mean(axis=0)
            row = dict(point_id=trial["point_id"], fixation_id=trial["fixation_id"], stage=stage,
                       n_frames=len(subset), n_valid=len(usable), mean_error_px=float(error.mean()),
                       median_error_px=float(np.median(error)), p90_error_px=float(np.percentile(error, 90)),
                       bias_x_px=float(delta[:, 0].mean()), bias_y_px=float(delta[:, 1].mean()),
                       accuracy_of_mean_px=float(np.linalg.norm(delta.mean(axis=0))),
                       precision_rms_px=float(np.sqrt(np.mean(np.sum((predicted-center)**2, axis=1)))),
                       rms_successive_px=float(np.sqrt(np.mean(np.sum(steps**2, axis=1)))) if len(steps) else None,
                       target_x_px=float(targets[0, 0]), target_y_px=float(targets[0, 1]),
                       prediction_x_px=float(center[0]), prediction_y_px=float(center[1]))
            row["mean_error_mm"] = (float(np.linalg.norm(delta / scale * size_mm, axis=1).mean())
                                    if size_mm is not None else None)
            details.append(row)
    metrics = {}
    for stage in ("raw_uv", "calibrated_uv", "smoothed_uv"):
        group = [r for r in details if r["stage"] == stage]
        metrics[stage] = {name: float(np.mean([r[name] for r in group if r[name] is not None]))
                          for name in ("mean_error_px", "median_error_px", "p90_error_px", "bias_x_px",
                                       "bias_y_px", "accuracy_of_mean_px", "precision_rms_px",
                                       "rms_successive_px", "mean_error_mm")
                          if any(r[name] is not None for r in group)}
        metrics[stage]["n_scored_targets"] = len(group)
        metrics[stage]["n_valid_predictions"] = sum(
            bool(r.get("valid")) and r.get(stage) is not None and bool(np.isfinite(r[stage]).all()) for r in records)
        metrics[stage]["valid_prediction_percent"] = (100.*metrics[stage]["n_valid_predictions"]/len(records)
                                                       if records else 0.)
    valid = sum(bool(r.get("valid")) for r in records)
    times = [r["processing_ms"] for r in records if r.get("processing_ms") is not None]
    capture_span, capture_intervals, max_loss = 0., 0, 0.
    for trial in trials:
        group = [r for r in records if r["fixation_id"] == trial["fixation_id"]]
        if len(group) > 1:
            capture_span += group[-1]["captured_at"]-group[0]["captured_at"]
            capture_intervals += len(group)-1
        loss_start = None
        for r in group:
            if not r["valid"] and loss_start is None:
                loss_start = r["captured_at"]
            elif r["valid"] and loss_start is not None:
                max_loss = max(max_loss, r["captured_at"]-loss_start)
                loss_start = None
        if loss_start is not None:
            max_loss = max(max_loss, (trial.get("ended_at") or group[-1]["captured_at"])-loss_start)
    metrics.update(n_processed_frames=len(records), n_valid_frames=valid,
                   valid_tracking_percent=100. * valid / len(records) if records else 0.,
                   n_accepted_targets=sum(t["status"] == "accepted" for t in trials),
                   n_failed_targets=len({t["point_id"] for t in trials if t["status"] == "failed"}
                                        - {t["point_id"] for t in trials if t["status"] == "accepted"}),
                   n_failed_attempts=sum(t["status"] == "failed" for t in trials),
                   n_rejected_attempts=sum(t["status"] == "rejected" for t in trials),
                   mean_processing_ms=float(np.mean(times)) if times else None,
                   p90_processing_ms=float(np.percentile(times, 90)) if times else None,
                   processed_fps=capture_intervals/capture_span if capture_span > 0 else None,
                   max_tracking_loss_seconds=max_loss,
                   aggregation="frame mean within each accepted fixation, then equal-weight mean over targets; invalid predictions excluded from error but counted in coverage",
                   tracking_denominator="processed webcam frames, not camera sensor frames or redraws")
    return details, metrics


def save_session(folder, session, config):
    """New unique folder per run; one image index maps back to one captured frame."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    accepted = session.accepted_records()
    complete = len({t["point_id"] for t in session.trials if t["status"] == "accepted"}) == len(session.points)
    config = dict(config, schema_version=SCHEMA_VERSION, points=session.points.tolist(),
                   point_order=session.order, trials=session.trials,
                   target_protocol="clockwise_circles_timed_v1",
                   status="cancelled" if session.cancelled else (
                       "complete" if complete else "incomplete"),
                   timing=dict(settle=session.settle, duration=session.duration, timeout=session.timeout,
                               min_frames=session.min_frames, confirm=False))
    fields = {"eyes": ("eye", (36, 60), np.uint8), "matrices": ("matrix", (3, 3), float),
              "origins": ("origin", (3,), float), "targets_uv": ("target_uv", (2,), float)}
    if config.get("input_eye") == "both":
        fields["right_eyes"] = ("right_eye", (36, 60), np.uint8)
    arrays = {name: np.asarray([r[key] for r in accepted], dtype=dtype).reshape(-1, *shape)
              for name, (key, shape, dtype) in fields.items()}
    for name in ("frame_id", "fixation_id", "point_id", "captured_at"):
        arrays[name] = np.asarray([r[name] for r in accepted], dtype=float if name == "captured_at" else np.int64)
    from screen_geometry import ScreenGeometry
    geometry = ScreenGeometry(config["geometry"])
    arrays["gaze_targets_camera"] = geometry.target_camera(arrays["targets_uv"])
    arrays["gaze_labels_normalized"] = geometry.target_gaze(arrays["targets_uv"], arrays["origins"], arrays["matrices"])
    np.savez_compressed(folder / "samples.npz", **arrays)
    serial = []
    for r in session.records:
        row = {key: r.get(key) for key in ("capture_id", "frame_id", "fixation_id", "point_id", "capture_started",
                                          "captured_at", "target_onset", "valid", "reason", "processing_ms", "reprojection_px")}
        for stage in ("target_uv", "raw_uv", "calibrated_uv", "smoothed_uv"):
            value = r.get(stage)
            for i, axis in enumerate(("x", "y")):
                row[f"{stage}_{axis}"] = float(value[i]) if value is not None and np.isfinite(value[i]) else None
        for stage in ("gaze_raw", "gaze_calibrated"):
            value = r.get(stage)
            for i, axis in enumerate(("x", "y", "z")):
                row[f"{stage}_{axis}"] = float(value[i]) if value is not None and np.isfinite(value[i]) else None
        serial.append(row)
    write_csv(folder / "predictions.csv", serial)
    details, summary = summarize_records(session.records, session.trials, config["screen_size_px"],
                                         config["geometry"]["screen_size_mm"])
    summary.update(status=config["status"], n_expected_targets=len(session.points),
                   method=config.get("method"), K=config.get("K"),
                   calibration_time_ms=config.get("calibration_time_ms"),
                   geometry_label_quality=geometry.quality, saved_path=str(folder.resolve()))
    write_csv(folder / "point_metrics.csv", details)
    write_json(folder / "config.json", config)
    write_json(folder / "summary.json", summary)
    if details:
        make_figures(folder / "figures", details, session.records, config["screen_size_px"])
    return summary


def make_figures(folder, details, records, screen_size):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    folder.mkdir(parents=True, exist_ok=True)
    rows = [r for r in details if r["stage"] == "calibrated_uv"]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(9, 5))
    for r in rows:
        ax.plot([r["target_x_px"], r["prediction_x_px"]], [r["target_y_px"], r["prediction_y_px"]], "k-", alpha=.4)
    ax.scatter([r["target_x_px"] for r in rows], [r["target_y_px"] for r in rows], label="Target")
    ax.scatter([r["prediction_x_px"] for r in rows], [r["prediction_y_px"] for r in rows], label="Mean prediction")
    ax.invert_yaxis()
    ax.set(xlabel="Screen x (px)", ylabel="Screen y (px)", title="Held-out targets and unclipped predictions")
    ax.legend()
    fig.tight_layout()
    fig.savefig(folder / "target_vs_prediction.png", dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 5))
    points = ax.scatter([r["target_x_px"] for r in rows], [r["target_y_px"] for r in rows],
                        c=[r["mean_error_px"] for r in rows], cmap="magma", s=180)
    for r in rows:
        ax.annotate(f"{r['mean_error_px']:.0f}", (r["target_x_px"], r["target_y_px"]), xytext=(0, 12),
                    textcoords="offset points", ha="center")
    ax.set(xlim=(0, screen_size[0]-1), ylim=(screen_size[1]-1, 0), title="Mean error by screen region",
           xlabel="Screen x (px)", ylabel="Screen y (px)")
    fig.colorbar(points, ax=ax, label="Error (px)")
    fig.tight_layout()
    fig.savefig(folder / "error_by_region.png", dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 4))
    start = records[0]["captured_at"] if records else 0
    for stage in ("raw_uv", "calibrated_uv", "smoothed_uv"):
        subset = [r for r in records if r.get("valid") and r.get(stage) is not None and np.isfinite(r[stage]).all()]
        errors = [np.linalg.norm((np.asarray(r[stage])-r["target_uv"])*(np.asarray(screen_size)-1)) for r in subset]
        ax.plot([r["captured_at"]-start for r in subset], errors, ".", markersize=2, label=stage)
    ax.set(xlabel="Capture time (s)", ylabel="Error (px)", title="Frame error, including target transitions")
    ax.legend()
    fig.tight_layout()
    fig.savefig(folder / "error_over_time.png", dpi=200)
    plt.close(fig)
