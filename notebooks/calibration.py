"""Few-shot correction with exactly K labelled images and a frozen backbone."""
import numpy as np

from screen_geometry import unit

KS = (0, 5, 9)
SEEDS = (42, 43, 44, 45, 46)
METHODS = ("bias_3d", "feature_residual_ridge", "screen_ridge")


def calibration_indices(n, seed):
    """K counts images; K=5 is always a prefix of K=9 for the same seed."""
    if n < 9 or not isinstance(seed, (int, np.integer)) or seed < 0:
        raise ValueError("Need at least nine valid images and a nonnegative integer seed")
    return np.random.default_rng(seed).choice(n, 9, replace=False)


def gaze_slopes(vectors):
    vectors = np.asarray(vectors, dtype=np.float64)
    result = np.full(vectors.shape[:-1] + (2,), np.nan)
    valid = np.isfinite(vectors).all(axis=-1) & (vectors[..., 2] < -1e-4)
    result[valid] = vectors[valid, :2] / -vectors[valid, 2:3]
    return result


def feature_rows(values):
    values = np.asarray(values, float)
    if values.ndim != 2 or not values.shape[1] or not np.isfinite(values).all():
        raise ValueError("Expected finite feature rows")
    return values / np.maximum(np.linalg.norm(values, axis=1, keepdims=True), 1e-12)


def fit_calibration(prediction, target, method="bias_3d", embeddings=None, strength=1.):
    """Lambda is fixed before evaluation; no target-level pooling or evaluation labels."""
    prediction, target = np.asarray(prediction, float), np.asarray(target, float)
    if prediction.ndim != 2 or method not in METHODS or len(prediction) not in (5, 9):
        raise ValueError("Calibration requires a supported method and exactly 5 or 9 images")
    if not np.isfinite(strength) or strength <= 0:
        raise ValueError("Regularization strength must be positive")
    if prediction.shape != target.shape or not np.isfinite(target).all() or not np.isfinite(prediction).all():
        raise ValueError("Finite prediction and label arrays must have matching shapes")
    model = dict(method=method, K=len(prediction), strength=float(strength))
    if method == "screen_ridge":
        if prediction.shape[1:] != (2,):
            raise ValueError("Screen ridge needs (N,2) coordinates")
        center, scale = prediction.mean(axis=0), np.maximum(prediction.std(axis=0), 1e-6)
        design = np.column_stack([np.ones(len(prediction)), (prediction-center)/scale])
        if np.linalg.matrix_rank(design) < 3:
            raise ValueError("Calibration gaze has insufficient 2D spread; recollect")
        penalty = np.diag([0., strength, strength])
        coefficients = np.linalg.solve(design.T @ design + penalty, design.T @ target)
        model.update(center=center, scale=scale, coefficients=coefficients)
        return model
    prediction, target = unit(prediction), unit(target)
    residual = target - prediction
    bias = residual.mean(axis=0)
    model["bias_3d"] = bias
    if method == "feature_residual_ridge":
        features = feature_rows(embeddings)
        if len(features) != len(prediction):
            raise ValueError("Feature count differs from calibration image count")
        center = features.mean(axis=0)
        design = features - center
        dual = np.linalg.solve(design @ design.T + strength * np.eye(len(design)), residual - bias)
        model.update(feature_center=center, residual_weights=design.T @ dual)
    return model


def apply_calibration(prediction, model=None, embeddings=None):
    prediction = np.asarray(prediction, float)
    if model is None:
        return prediction.copy()
    if model["method"] == "screen_ridge":
        if prediction.ndim != 2 or prediction.shape[1] != 2:
            raise ValueError("Screen ridge needs (N,2) coordinates")
        result = np.full_like(prediction, np.nan)
        valid = np.isfinite(prediction).all(axis=1)
        design = np.column_stack([np.ones(valid.sum()), (prediction[valid]-model["center"])/model["scale"]])
        result[valid] = design @ model["coefficients"]
        return result
    result = unit(prediction) + model["bias_3d"]
    if model["method"] == "feature_residual_ridge":
        features = feature_rows(embeddings)
        if len(features) != len(result):
            raise ValueError("Feature and prediction counts differ")
        result = result + (features - model["feature_center"]) @ model["residual_weights"]
    return unit(result)
