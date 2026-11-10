
"""Training, validation and checkpoint management."""

from pathlib import Path
import os

import torch
import torch.nn.functional as F


def angular_error_degrees(pred, target):
    pred = F.normalize(pred, dim=1)
    target = F.normalize(target, dim=1)

    cosine = (pred * target).sum(dim=1).clamp(-1.0, 1.0)

    return torch.rad2deg(torch.acos(cosine))


def run_epoch(model, loader, criterion, device, optimizer=None):
    training = optimizer is not None
    model.train(training)

    total_loss = torch.zeros((), device=device)
    total_angle = torch.zeros((), device=device)
    total_count = 0

    with torch.set_grad_enabled(training):
        for x, y in loader:
            x = x.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)

            if training:
                optimizer.zero_grad(set_to_none=True)

            prediction = F.normalize(model(x), dim=1)
            loss = criterion(prediction, y)

            if training:
                loss.backward()
                optimizer.step()

            n = x.shape[0]
            total_count += n

            total_loss += loss.detach() * n

            with torch.no_grad():
                total_angle += angular_error_degrees(
                    prediction.detach(), y
                ).sum()

    if total_count == 0:
        raise ValueError("Empty DataLoader")

    return {
        "loss": (total_loss / total_count).item(),
        "angle_deg": (total_angle / total_count).item(),
    }


def _atomic_save(data, path):
    """Lưu an toàn qua file tạm."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    tmp = path.with_suffix(path.suffix + ".tmp")

    torch.save(data, tmp)
    os.replace(tmp, path)


def save_checkpoint(path, model, optimizer, epoch, history):
    """
    Lưu:
        last.pth              : model + optimizer + history
        best.pth              : model tốt nhất đã lưu
        epochs/epoch_XXX.pth  : model từng epoch

    Epoch là chỉ số bắt đầu từ 0.
    """

    path = Path(path)
    checkpoint_dir = path.parent
    epoch_number = epoch + 1

    current_metrics = history[-1]

    if current_metrics["epoch"] != epoch_number:
        raise ValueError("Epoch và history không khớp.")

    # 1. Checkpoint riêng cho từng epoch
    epoch_data = {
        "epoch": epoch,
        "model": model.state_dict(),
        "train_loss": current_metrics["train_loss"],
        "val_loss": current_metrics["val_loss"],
        "val_angle_deg": current_metrics["val_angle_deg"],
    }

    epoch_path = (
        checkpoint_dir
        / "epochs"
        / f"epoch_{epoch_number:03d}.pth"
    )

    _atomic_save(epoch_data, epoch_path)

    # 2. Checkpoint mới nhất để tiếp tục training
    last_data = {
        "epoch": epoch,
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "history": history,
    }

    _atomic_save(last_data, path)

    # 3. Checkpoint tốt nhất trong các epoch đã lưu
    best_path = checkpoint_dir / "best.pth"

    should_save_best = True

    if best_path.exists():
        old_best = torch.load(
            best_path,
            map_location="cpu",
            weights_only=True
        )

        old_angle = old_best["val_angle_deg"]
        new_angle = current_metrics["val_angle_deg"]

        should_save_best = new_angle < old_angle

        del old_best

    if should_save_best:
        _atomic_save(epoch_data, best_path)

    print(
        f"Saved: epoch_{epoch_number:03d}.pth"
        + (" | best.pth" if should_save_best else ""),
        flush=True
    )


def load_checkpoint(path, model, optimizer=None, device="cpu"):
    """Khôi phục model, optimizer và lịch sử training."""

    ckpt = torch.load(
        path,
        map_location=device,
        weights_only=True
    )

    model.load_state_dict(
        ckpt["model"],
        strict=True
    )

    if optimizer is not None:
        if "optimizer" not in ckpt:
            raise ValueError(
                "Checkpoint không có optimizer. "
                "Hãy sử dụng last.pth để tiếp tục training."
            )

        optimizer.load_state_dict(ckpt["optimizer"])

    start_epoch = int(ckpt["epoch"]) + 1
    history = ckpt.get("history", [])

    return start_epoch, history
