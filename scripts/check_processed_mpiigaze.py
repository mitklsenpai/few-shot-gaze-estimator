"""Compare every processed frame against raw data and smoke-test all 15 loaders."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import h5py
import numpy as np
from scipy.io.matlab import matfile_version
import torch

from datasets import make_dataloaders
from scripts.prepare_mpiigaze import read_day
from scripts.process_mpiigaze import encode_ids, load_folds
from src.losses import angular_loss


def check(root, raw_root, split_dir):
    validation_path = root / 'validation.json'
    validation_path.unlink(missing_ok=True)
    folds = load_folds(split_dir)
    report = json.loads((root / 'report.json').read_text(encoding='utf-8'))
    sources = sorted(raw_root.glob('p??/*.mat'))
    hashes = {Path(entry['path']).parts[-2:]: entry['sha256'] for entry in report['sources']}
    if {p.parts[-2:] for p in sources} != set(hashes):
        raise ValueError('Raw source inventory changed since processing')
    for path in sources:
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != hashes[path.parts[-2:]]:
                raise ValueError(f'{path}: raw source changed since processing')
    results = {}
    test_subjects = []
    for fold, splits in folds.items():
        results[fold] = {}
        for name, subjects in splits.items():
            path = root / fold / f'{name}.mat'
            if matfile_version(path) != (2, 0):
                raise ValueError(f'{path}: missing MATLAB v7.3 header')
            offset = 0
            counts = Counter()
            with h5py.File(path, 'r') as handle:
                if json.loads(handle.attrs['subjects']) != subjects:
                    raise ValueError(f'{path}: subject metadata does not match config')
                for source in sources:
                    subject = source.parent.name
                    if subject not in subjects:
                        continue
                    eyes = read_day(source)
                    n = len(eyes['left']['image'])
                    section = slice(offset, offset + n)
                    for side, eye in eyes.items():
                        for field in ('image', 'gaze', 'pose'):
                            expected = eye[field]
                            if field == 'image':
                                expected = (expected.astype(np.float32) / np.float32(255))[:, None]
                            actual = handle[f'{side}_{field}'][..., section].transpose()
                            if actual.dtype != np.float32 or not np.isfinite(actual).all():
                                raise ValueError(f'{path}/{side}_{field}: invalid dtype or NaN/Inf')
                            if not np.array_equal(actual, expected):
                                raise ValueError(f'{path}: altered {side}_{field} in {source}')
                    expected_ids = {'subject_id': encode_ids([subject] * n, 3),
                                    'frame_id': encode_ids([f'{subject}/{source.stem}/{i}'
                                                            for i in range(n)], 32),
                                    'frame_index': np.arange(n, dtype=np.uint32)[None]}
                    for key, expected in expected_ids.items():
                        if not np.array_equal(handle[key][..., section], expected):
                            raise ValueError(f'{path}: mismatched {key} for {source}')
                    offset += n
                    counts[subject] += n
                if (offset != handle.attrs['paired_frames']
                        or any(ds.shape[-1] != offset for ds in handle.values())):
                    raise ValueError(f'{path}: inconsistent paired frame counts')
            if offset != report['folds'][fold][name]['paired_frames']:
                raise ValueError(f'{path}: report frame count mismatch')
            results[fold][name] = {'paired_frames': offset, 'frames_by_subject': dict(counts),
                                   'raw_comparison': 'all images, gaze, pose and IDs exactly match'}
            print(f'{fold}/{name}: {offset} frames verified against raw', flush=True)
        if sum(part['paired_frames'] for part in results[fold].values()) != report['paired_frames']:
            raise ValueError(f'{fold}: missing or repeated frames')
        test_subjects.extend(splits['test'])
        loaders = make_dataloaders(root, fold=int(fold.split('_')[-1]), batch_size=8)
        for name, loader in loaders.items():
            try:
                batch = next(iter(loader))
                for side in ('left', 'right'):
                    if tuple(batch[f'{side}_image'].shape[1:]) != (1, 36, 60):
                        raise ValueError('Incorrect batch image dimensions')
                    loss = angular_loss(batch[f'{side}_gaze'] * 2, batch[f'{side}_gaze'])
                    if not torch.isfinite(loss) or loss.item() > 1e-6:
                        raise ValueError('Angular loss normalization check failed')
                results[fold][name]['batch_shape'] = list(batch['left_image'].shape)
            finally:
                loader.dataset.close()
    if Counter(test_subjects) != Counter(f'p{i:02d}' for i in range(15)):
        raise ValueError('Subjects must appear in test exactly once')
    result = {'status': 'passed', 'paired_frames': report['paired_frames'],
              'mat_files': 15, 'checks': results}
    validation_path.write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('data/processed/mpiigaze'))
    parser.add_argument('--raw-root', type=Path, default=Path('data/raw/MPIIGaze/Data/Normalized'))
    parser.add_argument('--split-dir', type=Path, default=Path('configs/splits/five_fold'))
    args = parser.parse_args()
    result = check(args.root, args.raw_root, args.split_dir)
    print(f"PASS: {result['mat_files']} MAT files and all 15 DataLoaders verified")
