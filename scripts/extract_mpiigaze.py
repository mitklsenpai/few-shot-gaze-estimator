"""Validate archive and safely extract Normalized + small metadata, not Original images."""
import argparse
import hashlib
import json
import shutil
import tarfile
from pathlib import Path, PurePosixPath


def selected(name):
    parts = PurePosixPath(name).parts
    return 'Normalized' in parts or (
        'Original' not in parts and not name.lower().endswith(('.jpg', '.png')))


def extract(archive, output):
    output = output.resolve()
    with tarfile.open(archive, 'r:gz') as tar:
        members = []
        for member in tar:
            if not selected(member.name):
                continue
            target = (output / member.name).resolve()
            if not target.is_relative_to(output) or member.issym() or member.islnk():
                raise ValueError(f'Unsafe archive member: {member.name}')
            if not (member.isfile() or member.isdir()):
                raise ValueError(f'Unsupported archive member: {member.name}')
            members.append(member)
        size = sum(m.size for m in members)
        output.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(output).free < size + 512 * 1024**2:
            raise OSError(f'Insufficient free space; extraction needs {size} bytes + reserve')
        tar.extractall(output, members=members, filter='data')
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    report = {'archive': str(archive), 'sha256': digest,
              'archive_bytes': archive.stat().st_size, 'extracted_bytes': size,
              'members': len(members), 'selection': 'Normalized and non-Original metadata'}
    Path('data/reports').mkdir(parents=True, exist_ok=True)
    Path('data/reports/archive.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, default=Path('data/raw/MPIIGaze.tar.gz'))
    parser.add_argument('--output', type=Path, default=Path('data/raw'))
    args = parser.parse_args()
    extract(args.archive, args.output)
