"""3D gaze objectives; compare predictions and targets within the same eye frame."""
import torch
from torch.nn import functional as F


def angular_errors(prediction, target):
    """Return unreduced angular distances in radians, stable at 0 and pi."""
    if prediction.ndim < 1 or prediction.shape != target.shape or prediction.shape[-1] != 3:
        raise ValueError('Expected matching (..., 3) gaze vectors')
    for vectors in (prediction, target):
        if not torch.isfinite(vectors).all() or (torch.linalg.vector_norm(vectors, dim=-1) < 1e-8).any():
            raise ValueError('Angular loss requires finite, nonzero gaze vectors')
    prediction = F.normalize(prediction, dim=-1, eps=1e-8)
    target = F.normalize(target, dim=-1, eps=1e-8)
    sine = torch.linalg.vector_norm(torch.linalg.cross(prediction, target, dim=-1), dim=-1)
    cosine = (prediction * target).sum(dim=-1).clamp(-1, 1)
    return torch.atan2(sine, cosine)


def angular_loss(prediction, target):
    """Mean angular distance in radians (retained for existing callers)."""
    return angular_errors(prediction, target).mean()


def angular_error(prediction, target):
    """Mean angular error in degrees for evaluation and checkpoint selection."""
    return torch.rad2deg(angular_errors(prediction, target)).mean()


def cosine_loss(prediction, target):
    """Mean 1-cosine; allow zero predictions so the head can learn from them."""
    if prediction.ndim < 1 or prediction.shape != target.shape or prediction.shape[-1] != 3:
        raise ValueError('Expected matching (..., 3) gaze vectors')
    if not torch.isfinite(prediction).all() or not torch.isfinite(target).all():
        raise ValueError('Cosine loss requires finite gaze vectors')
    if (torch.linalg.vector_norm(target, dim=-1) < 1e-8).any():
        raise ValueError('Cosine loss requires nonzero target gaze vectors')
    return (1 - F.cosine_similarity(prediction, target, dim=-1, eps=1e-8)).mean()


def paired_cosine_loss(left_prediction, right_prediction, left_target, right_target):
    return (cosine_loss(left_prediction, left_target)
            + cosine_loss(right_prediction, right_target)) / 2
