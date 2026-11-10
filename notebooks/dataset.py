"""Load original MPIIGaze/Data/Normalized/pXX/*.mat files.

This implementation uses the eye specified by `eye`. It loads the dataset into RAM
(around 0.5GB just for uint8 eye images at full size), so if memory is constrained
use fewer subjects or adapt to lazy loading.
"""
from pathlib import Path
import numpy as np
import torch
from scipy.io import loadmat
from torch.utils.data import Dataset, DataLoader


def gaze_angles_to_vector(angles):
    # MPIIGaze angles: theta=pitch, phi=yaw, in radians. Camera-facing gaze = (0,0,-1).
    theta, phi = angles[:, 0], angles[:, 1]
    return np.stack((-np.cos(theta)*np.sin(phi), -np.sin(theta),
                     -np.cos(theta)*np.cos(phi)), axis=1).astype(np.float32)


def _n_by_h_by_w(image, n):
    x = np.asarray(image)
    x = np.squeeze(x)
    if x.ndim == 2 and x.shape in ((36,60),(60,36)) and n == 1:
        x = x[None]
    if x.ndim != 3:
        raise ValueError(f'Expected 3-D eye image array, got {x.shape}')
    if x.shape == (n,36,60):
        return x
    if x.shape == (n,60,36):
        return x.transpose(0,2,1)
    if x.shape == (36,60,n):
        return x.transpose(2,0,1)
    if x.shape == (60,36,n):
        return x.transpose(2,1,0)
    raise ValueError(f'Unrecognized eye image shape {x.shape}, samples={n}')


def _label_array(gaze):
    y = np.asarray(gaze, dtype=np.float32).squeeze()
    if y.ndim == 1:
        y = y[None]
    if y.ndim != 2:
        raise ValueError(f'Unexpected gaze label shape: {y.shape}')
    if y.shape[1] not in (2,3) and y.shape[0] in (2,3):
        y = y.T
    if y.shape[1] == 2:
        y = gaze_angles_to_vector(y)
    elif y.shape[1] != 3:
        raise ValueError(f'Expected 2-angle or 3-vector gaze, got {y.shape}')
    y /= np.maximum(np.linalg.norm(y,axis=1,keepdims=True),1e-8)
    return y


class MPIIGazeDataset(Dataset):
    def __init__(self, mat_files, eye='left'):
        if eye not in ('left','right'):
            raise ValueError("eye must be 'left' or 'right'")
        mat_files = list(mat_files)
        if not mat_files:
            raise FileNotFoundError('No .mat files were provided')
        images, labels = [], []
        for file in mat_files:
            mat = loadmat(str(file), simplify_cells=True)
            if 'data' not in mat or eye not in mat['data']:
                raise KeyError(f'Unexpected MAT structure in {file}; inspect loadmat(...)["data"]')
            record = mat['data'][eye]
            y = _label_array(record['gaze'])
            x = _n_by_h_by_w(record['image'],len(y))
            if len(x) != len(y):
                raise ValueError(f'Image/label count mismatch in {file}: {len(x)} != {len(y)}')
            images.append(x.astype(np.uint8,copy=False))
            labels.append(y)
        self.images = np.concatenate(images,axis=0)
        self.labels = np.concatenate(labels,axis=0)

    def __len__(self):
        return len(self.labels)

    def __getitem__(self,index):
        # Convert to 0-1 grayscale, return a single 3D gaze target
        x = torch.from_numpy(self.images[index].copy()).float().unsqueeze(0) / 255.0
        y = torch.from_numpy(self.labels[index].copy())
        return x, y


def make_loaders(data_root, val_subject='p00', batch_size=32, num_workers=0):
    root = Path(data_root)
    files = sorted(f for f in root.glob('p*/*.mat') if not f.name.startswith('._') and '__MACOSX' not in f.parts)
    if not files:
        raise FileNotFoundError(f'No subject/day MAT files found in {root}')
    train_files = [f for f in files if f.parent.name != val_subject]
    val_files = [f for f in files if f.parent.name == val_subject]
    if not train_files or not val_files:
        raise ValueError(f'Need both train and validation files; val_subject={val_subject}')
    train_ds = MPIIGazeDataset(train_files,eye='left')
    val_ds = MPIIGazeDataset(val_files,eye='left')
    kwargs = dict(batch_size=batch_size, num_workers=num_workers,
                  pin_memory=torch.cuda.is_available())
    return (DataLoader(train_ds,shuffle=True,**kwargs),
            DataLoader(val_ds,shuffle=False,**kwargs))


def make_lopo_loaders(
    data_root,
    test_subject,
    val_subject,
    batch_size=32,
    num_workers=0
):
    root = Path(data_root)

    files = sorted(
        f for f in root.glob("p*/*.mat")
        if not f.name.startswith("._")
        and "__MACOSX" not in f.parts
    )

    subjects = sorted(set(f.parent.name for f in files))

    if test_subject == val_subject:
        raise ValueError("Test và Validation phải khác nhau.")

    if test_subject not in subjects or val_subject not in subjects:
        raise ValueError("Không tìm thấy subject được chọn.")

    train_files = [
        f for f in files
        if f.parent.name not in (test_subject, val_subject)
    ]
    val_files = [
        f for f in files
        if f.parent.name == val_subject
    ]
    test_files = [
        f for f in files
        if f.parent.name == test_subject
    ]

    train_ds = MPIIGazeDataset(train_files, eye="left")
    val_ds = MPIIGazeDataset(val_files, eye="left")
    test_ds = MPIIGazeDataset(test_files, eye="left")

    kwargs = {
        "batch_size": batch_size,
        "num_workers": num_workers,
        "pin_memory": torch.cuda.is_available()
    }

    train_loader = DataLoader(
        train_ds, shuffle=True, **kwargs
    )
    val_loader = DataLoader(
        val_ds, shuffle=False, **kwargs
    )
    test_loader = DataLoader(
        test_ds, shuffle=False, **kwargs
    )

    return train_loader, val_loader, test_loader
