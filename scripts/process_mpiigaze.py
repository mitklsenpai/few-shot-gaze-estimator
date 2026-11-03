"""Stream raw MPIIGaze into five subject-disjoint MATLAB v7.3 folds."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile

import h5py
import numpy as np

from scripts.prepare_mpiigaze import read_day


IMAGE_SHAPE = (1, 36, 60)
VECTOR_FIELDS = ('left_gaze', 'right_gaze', 'left_pose', 'right_pose')


def load_folds(split_dir):
    subjects = {f'p{i:02d}' for i in range(15)}
    folds = {}
    for i in range(1, 6):
        split = json.loads((split_dir / f'fold_{i}.json').read_text(encoding='utf-8'))
        if set(split) != {'train', 'validation', 'test'}:
            raise ValueError(f'fold_{i}: invalid split names')
        flattened = [s for name in ('train', 'validation', 'test') for s in split[name]]
        if ([len(split[n]) for n in ('train', 'validation', 'test')] != [10, 2, 3]
                or len(set(flattened)) != 15 or set(flattened) != subjects):
            raise ValueError(f'fold_{i}: expected disjoint 10/2/3 subjects p00-p14')
        if split['test'] != [f'p{j:02d}' for j in range((i - 1) * 3, i * 3)]:
            raise ValueError(f'fold_{i}: incorrect test subjects')
        folds[f'fold_{i}'] = split
    return folds


def create_mat(handle, subjects):
    handle.attrs['schema'] = 'mpiigaze-paired-v1'
    handle.attrs['subjects'] = json.dumps(subjects)
    handle.attrs['image_shape'] = IMAGE_SHAPE
    handle.attrs['gaze'] = 'raw 3D direction per eye; normalize only in angular loss'
    handle.attrs['pose'] = 'raw Rodrigues rotation vector per eye'
    handle.attrs['frame_id'] = 'subject/day/zero-based MAT row index'
    shapes = {'left_image': (60, 36, 1), 'right_image': (60, 36, 1),
              **{name: (3,) for name in VECTOR_FIELDS},
              'subject_id': (3,), 'frame_id': (32,), 'frame_index': (1,)}
    for name, prefix in shapes.items():
        text = name in ('subject_id', 'frame_id')
        dtype = 'uint16' if text else ('uint32' if name == 'frame_index' else 'float32')
        chunk = 16 if name.endswith('_image') else 256
        ds = handle.create_dataset(name, shape=(*prefix, 0), maxshape=(*prefix, None),
                                   chunks=(*prefix, chunk), dtype=dtype,
                                   compression='gzip', compression_opts=1, shuffle=True)
        matlab_class = 'char' if text else ('uint32' if name == 'frame_index' else 'single')
        ds.attrs['MATLAB_class'] = np.bytes_(matlab_class)
        if text:
            ds.attrs['MATLAB_int_decode'] = np.int64(2)


def encode_ids(values, width):
    if any(len(value) > width for value in values):
        raise ValueError(f'ID exceeds {width} characters')
    return np.array([[ord(c) for c in value.ljust(width)] for value in values],
                    dtype=np.uint16).T


def extract_frames(path):
    eyes = read_day(path)
    subject, day = path.parent.name, path.stem
    n = len(eyes['left']['image'])
    if n == 0:
        raise ValueError(f'{path}: empty paired frames')
    arrays = {}
    for side, eye in eyes.items():
        images = eye['image']
        if not np.isfinite(images).all():
            raise ValueError(f'{path} {side}: NaN/Inf images')
        arrays[f'{side}_image'] = (images.astype(np.float32) / np.float32(255))[:, None]
        for field in ('gaze', 'pose'):
            arrays[f'{side}_{field}'] = eye[field]
    arrays['subject_id'] = encode_ids([subject] * n, 3).T
    arrays['frame_id'] = encode_ids([f'{subject}/{day}/{i}' for i in range(n)], 32).T
    arrays['frame_index'] = np.arange(n, dtype=np.uint32)[:, None]
    return arrays


def append_frames(handle, arrays):
    start = handle['left_image'].shape[-1]
    n = len(arrays['left_image'])
    for name, values in arrays.items():
        ds = handle[name]
        ds.resize(start + n, axis=ds.ndim - 1)
        # MATLAB uses the reverse axis order of h5py's on-disk view.
        ds[..., start:start + n] = values.transpose()


def write_mat_header(path):
    stamp = datetime.now(timezone.utc).strftime('%a %b %d %H:%M:%S %Y')
    text = f'MATLAB 7.3 MAT-file, Platform: Python, Created on: {stamp} HDF5 schema 1.00 .'
    header = text.encode('ascii').ljust(116, b' ') + b'\x00' * 8 + b'\x00\x02IM'
    with path.open('r+b') as stream:
        stream.write(header)


def process(raw_root, split_dir, output):
    if output.exists():
        raise FileExistsError(f'{output} already exists; choose a new --output directory')
    folds = load_folds(split_dir)
    paths = sorted(raw_root.glob('p??/*.mat'))
    if {p.parent.name for p in paths} != {f'p{i:02d}' for i in range(15)}:
        raise ValueError('Raw root must contain subjects p00-p14 with MAT day files')
    counts = Counter()
    sources = []
    output.parent.mkdir(parents=True, exist_ok=True)
    # Publish only after every source and split has passed validation.
    with tempfile.TemporaryDirectory(prefix='.mpiigaze-', dir=output.parent) as temp:
        staging = Path(temp) / 'result'
        staging.mkdir()
        with ExitStack() as stack:
            handles = {}
            for fold, split in folds.items():
                folder = staging / fold
                folder.mkdir()
                (folder / 'subjects.json').write_text(json.dumps(split, indent=2), encoding='utf-8')
                for name, subjects in split.items():
                    handle = stack.enter_context(h5py.File(folder / f'{name}.mat', 'w',
                                                          userblock_size=512))
                    create_mat(handle, subjects)
                    handles[fold, name] = handle
            for i, path in enumerate(paths):
                arrays = extract_frames(path)
                n = len(arrays['left_image'])
                subject = path.parent.name
                counts[subject] += n
                with path.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                sources.append({'path': path.as_posix(), 'paired_frames': n, 'sha256': digest})
                for fold, split in folds.items():
                    name = next(name for name, subjects in split.items() if subject in subjects)
                    append_frames(handles[fold, name], arrays)
                if i % 20 == 0 or i == len(paths) - 1:
                    print(f'{i + 1}/{len(paths)} MAT files, {sum(counts.values())} paired frames', flush=True)
            summaries = {}
            for (fold, name), handle in handles.items():
                subjects = folds[fold][name]
                n = sum(counts[s] for s in subjects)
                if any(ds.shape[-1] != n for ds in handle.values()):
                    raise ValueError(f'{fold}/{name}: mismatched frame counts')
                handle.attrs['paired_frames'] = n
                summaries.setdefault(fold, {})[name] = {'subjects': subjects, 'paired_frames': n,
                                                       'eye_images': n * 2}
        for path in staging.glob('fold_*/*.mat'):
            write_mat_header(path)
        report = {'status': 'processed', 'format': 'MATLAB v7.3 (HDF5)',
                  'image_shape': IMAGE_SHAPE, 'image_dtype': 'float32', 'image_range': [0, 1],
                  'paired_frames': sum(counts.values()), 'eye_images': 2 * sum(counts.values()),
                  'frames_by_subject': dict(counts), 'folds': summaries, 'sources': sources}
        (staging / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        staging.rename(output)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-root', type=Path, default=Path('data/raw/MPIIGaze/Data/Normalized'))
    parser.add_argument('--split-dir', type=Path, default=Path('configs/splits/five_fold'))
    parser.add_argument('--output', type=Path, default=Path('data/processed/mpiigaze'))
    args = parser.parse_args()
    result = process(args.raw_root, args.split_dir, args.output)
    print(json.dumps({k: v for k, v in result.items() if k != 'sources'}, indent=2))
