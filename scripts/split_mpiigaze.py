"""Split paired-frame manifests by subject using the existing 10/2/3 split."""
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path('data/manifests/mpiigaze_frames.csv'))
    parser.add_argument('--split', type=Path, default=Path('configs/splits/smoke.json'))
    parser.add_argument('--output-dir', type=Path, default=Path('data/manifests/splits'))
    args = parser.parse_args()
    print(json.dumps(split_manifest(args.manifest, args.split, args.output_dir), indent=2))
