"""Angular loss in radians; both arguments stay in their own eye coordinate frame."""
import torch
from torch.nn import functional as F


def angular_loss(prediction, target):
    if prediction.ndim < 1 or prediction.shape != target.shape or prediction.shape[-1] != 3:
        raise ValueError('Expected matching (..., 3) gaze vectors')
    for vectors in (prediction, target):
        if not torch.isfinite(vectors).all() or (torch.linalg.vector_norm(vectors, dim=-1) < 1e-8).any():
            raise ValueError('Angular loss requires finite, nonzero gaze vectors')
    prediction = F.normalize(prediction, dim=-1, eps=1e-8)
    target = F.normalize(target, dim=-1, eps=1e-8)
    sine = torch.linalg.vector_norm(torch.linalg.cross(prediction, target, dim=-1), dim=-1)
    cosine = (prediction * target).sum(dim=-1).clamp(-1, 1)
    return torch.atan2(sine, cosine).mean()
