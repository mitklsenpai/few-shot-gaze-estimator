"""Audit real Normalized MAT files and index frames without duplicating images."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.io import loadmat


def read_day(path):
    data = loadmat(path, struct_as_record=False, squeeze_me=True)['data']
    eyes = {}
    for side in ('left', 'right'):
        eye = getattr(data, side)
        images = np.asarray(eye.image)
        gaze = np.asarray(eye.gaze, dtype=np.float32)
        pose = np.asarray(eye.pose, dtype=np.float32)
        if gaze.ndim == 1:
            gaze = gaze[None, :]
            pose = pose[None, :]
            images = images[None, :, :]
        n = len(gaze)
        if images.shape != (n, 36, 60) or gaze.shape != (n, 3) or pose.shape != (n, 3):
            raise ValueError(f'{path} {side}: unexpected shapes {images.shape}, {gaze.shape}, {pose.shape}')
        if images.dtype != np.uint8 or not np.isfinite(gaze).all() or not np.isfinite(pose).all():
            raise ValueError(f'{path} {side}: invalid image dtype or nonfinite labels')
        norms = np.linalg.norm(gaze, axis=1)
        if not np.allclose(norms, 1, atol=0.01):
            raise ValueError(f'{path} {side}: gaze vectors are not unit length')
        eyes[side] = {'image': images, 'gaze': gaze, 'pose': pose}
    if len(eyes['left']['gaze']) != len(eyes['right']['gaze']):
        raise ValueError(f'{path}: mismatched eye counts')
    return eyes


def main(root):
    files = sorted(root.rglob('Normalized/p??/*.mat'))
    if not files:
        # Also support passing the Normalized directory directly.
        files = sorted(root.glob('p??/*.mat'))
    if not files:
        raise FileNotFoundError(f'No Normalized/p??/*.mat below {root}')
    manifest = Path('data/manifests/mpiigaze_frames.csv')
    manifest.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    days = Counter()
    hashes = []
    temp = manifest.with_suffix('.csv.tmp')
    try:
        with temp.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream)
            writer.writerow(['subject', 'day', 'frame_index', 'frame_id', 'mat_path'])
            for path in files:
                eyes = read_day(path)
                n = len(eyes['left']['gaze'])
                subject, day = path.parent.name, path.stem
                counts[subject] += n
                days[subject] += 1
                relative = path.resolve().relative_to(Path.cwd().resolve()).as_posix()
                for index in range(n):
                    writer.writerow([subject, day, index, f'{subject}/{day}/{index}', relative])
                with path.open('rb') as handle:
                    hashes.append({'path': relative, 'sha256': hashlib.file_digest(handle, 'sha256').hexdigest()})
                print(f'{subject}/{day}: {n} paired records', flush=True)
        if sorted(counts) != [f'p{i:02d}' for i in range(15)]:
            raise ValueError(f'Expected p00–p14, found {sorted(counts)}')
        temp.replace(manifest)
    except Exception:
        if temp.exists():
            temp.unlink()
        raise
    subjects = sorted(counts)
    split_dir = Path('configs/splits')
    split_dir.mkdir(parents=True, exist_ok=True)
    smoke = {'train': subjects[:10], 'validation': subjects[10:12], 'test': subjects[12:]}
    folds = []
    for i, test in enumerate(subjects):
        validation = [subjects[(i+1) % 15], subjects[(i+2) % 15]]
        train = [s for s in subjects if s not in validation + [test]]
        assert not (set(train) & set(validation)) and test not in train + validation
        folds.append({'fold': i, 'train': train, 'validation': validation, 'test': [test]})
    for name, obj in [('smoke', smoke), ('lopo', folds)]:
        (split_dir / f'{name}.json').write_text(json.dumps(obj, indent=2), encoding='utf-8')
    report = {'status': 'audited', 'mat_files': len(files), 'frames': sum(counts.values()),
              'eye_images': 2 * sum(counts.values()), 'frames_by_subject': dict(counts),
              'days_by_subject': dict(days), 'image_shape': [36, 60], 'image_dtype': 'uint8',
              'gaze': 'per-eye normalized unit 3D direction',
              'pose': 'per-eye estimated Rodrigues rotation vector; not Euler angles',
              'pairing': 'same MAT file and row index; no cross-eye gaze averaging',
              'frame_id_note': 'row index within MAT day, not original camera filename',
              'files': hashes}
    Path('data/reports').mkdir(parents=True, exist_ok=True)
    Path('data/reports/mpiigaze_audit.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'files'}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('data/raw'))
    main(parser.parse_args().root)
