"""Split paired-frame manifests by subject into train/validation/test (10/2/3)."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def split_manifest(manifest, split_path, output_dir):
    split = json.loads(split_path.read_text(encoding='utf-8'))
    expected = {'train': 10, 'validation': 2, 'test': 3}
    if set(split) != set(expected):
        raise ValueError('Expected train, validation and test subject lists')
    owners = {}
    for name, size in expected.items():
        if len(split[name]) != size:
            raise ValueError(f'{name}: expected {size} subjects')
        for subject in split[name]:
            if subject in owners:
                raise ValueError(f'Duplicate or overlapping subject: {subject}')
            owners[subject] = name
    with manifest.open(newline='', encoding='utf-8') as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        rows = list(reader)
    if {row['subject'] for row in rows} != set(owners):
        raise ValueError('Manifest subjects do not match the split')
    output_dir.mkdir(parents=True, exist_ok=True)
    report = {}
    for name, subjects in split.items():
        selected = [row for row in rows if owners[row['subject']] == name]
        path = output_dir / f'{name}.csv'
        with path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(selected)
        report[name] = {'subjects': subjects, 'paired_frames': len(selected),
                        'eye_images': 2 * len(selected),
                        'frames_by_subject': dict(Counter(row['subject'] for row in selected))}
    (output_dir / 'summary.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


def split_five_folds(manifest, split_dir, output_dir):
    subjects = [f'p{i:02d}' for i in range(15)]
    # Check the source before creating any fold artifacts.
    with manifest.open(newline='', encoding='utf-8') as stream:
        actual = {row['subject'] for row in csv.DictReader(stream)}
    if actual != set(subjects):
        raise ValueError('Five folds require all subjects p00-p14')
    split_dir.mkdir(parents=True, exist_ok=True)
    reports = {}
    for fold in range(5):
        start = fold * 3
        test = subjects[start:start + 3]
        validation = [subjects[(start + 3 + i) % 15] for i in range(2)]
        split = {'train': [s for s in subjects if s not in test + validation],
                 'validation': validation, 'test': test}
        name = f'fold_{fold + 1}'
        split_path = split_dir / f'{name}.json'
        split_path.write_text(json.dumps(split, indent=2), encoding='utf-8')
        reports[name] = split_manifest(manifest, split_path, output_dir / name)
    (output_dir / 'summary.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
    return reports


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path('data/manifests/mpiigaze_frames.csv'))
    parser.add_argument('--split', type=Path, default=Path('configs/splits/smoke.json'))
    parser.add_argument('--five-folds', action='store_true', help='Generate five subject folds')
    parser.add_argument('--split-dir', type=Path, default=Path('configs/splits/five_fold'))
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    if args.five_folds:
        report = split_five_folds(args.manifest, args.split_dir,
                                 args.output_dir or Path('data/manifests/five_fold'))
    else:
        report = split_manifest(args.manifest, args.split,
                                args.output_dir or Path('data/manifests/splits'))
    print(json.dumps(report, indent=2))
