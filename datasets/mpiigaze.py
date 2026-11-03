"""Read processed MATLAB v7.3 frames lazily, with one handle per worker."""
import json
import os
from pathlib import Path

import h5py
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset


FLOAT_FIELDS = ('left_image', 'right_image', 'left_gaze', 'right_gaze',
                'left_pose', 'right_pose')


class MPIIGazeDataset(Dataset):
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        self._handle = None
        self._pid = None
        with h5py.File(self.path, 'r') as handle:
            if handle.attrs.get('schema') != 'mpiigaze-paired-v1':
                raise ValueError(f'{path}: unsupported processed schema')
            self.subjects = json.loads(handle.attrs['subjects'])
            self.length = int(handle.attrs['paired_frames'])
            for name in (*FLOAT_FIELDS, 'subject_id', 'frame_id', 'frame_index'):
                if handle[name].shape[-1] != self.length:
                    raise ValueError(f'{path}: mismatched {name} frame count')
            for side in ('left', 'right'):
                if handle[f'{side}_image'].shape[:-1] != (60, 36, 1):
                    raise ValueError(f'{path}: expected 1x36x60 images')
                for field in ('gaze', 'pose'):
                    if handle[f'{side}_{field}'].shape[:-1] != (3,):
                        raise ValueError(f'{path}: expected 3D gaze/Rodrigues pose')
            if any(handle[name].dtype != np.float32 for name in FLOAT_FIELDS):
                raise ValueError(f'{path}: expected float32 images/gaze/pose')

    def __len__(self):
        return self.length

    def _file(self):
        if self._pid != os.getpid() or self._handle is None:
            self.close()
            self._handle = h5py.File(self.path, 'r')
            self._pid = os.getpid()
        return self._handle

    def __getitem__(self, index):
        if index < 0:
            index += self.length
        if index < 0 or index >= self.length:
            raise IndexError(index)
        handle = self._file()
        sample = {}
        for name in FLOAT_FIELDS:
            values = np.asarray(handle[name][..., index]).T.copy()
            sample[name] = torch.from_numpy(values)
        for name in ('subject_id', 'frame_id'):
            sample[name] = ''.join(chr(int(c)) for c in handle[name][:, index]).rstrip()
        sample['frame_index'] = int(handle['frame_index'][0, index])
        return sample

    def close(self):
        if self._handle is not None:
            self._handle.close()
            self._handle = None
            self._pid = None

    def __getstate__(self):
        # h5py handles cannot be pickled for Windows spawned workers.
        state = self.__dict__.copy()
        state['_handle'] = None
        state['_pid'] = None
        return state

    def __del__(self):
        self.close()


def make_dataloaders(root='data/processed/mpiigaze', fold=1, batch_size=64,
                     num_workers=0, seed=1000, pin_memory=False):
    if fold not in range(1, 6):
        raise ValueError('fold must be 1-5')
    folder = Path(root) / f'fold_{fold}'
    datasets = {name: MPIIGazeDataset(folder / f'{name}.mat')
                for name in ('train', 'validation', 'test')}
    subjects = [s for dataset in datasets.values() for s in dataset.subjects]
    if (len(subjects) != len(set(subjects))
            or [len(datasets[n].subjects) for n in datasets] != [10, 2, 3]):
        raise ValueError('Expected disjoint train/validation/test subjects (10/2/3)')
    return {name: DataLoader(dataset, batch_size=batch_size, shuffle=(name == 'train'),
                             drop_last=False, num_workers=num_workers, pin_memory=pin_memory,
                             generator=torch.Generator().manual_seed(seed))
            for name, dataset in datasets.items()}
