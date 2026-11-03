"""Verify subject separation and preservation of paired-frame records."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.split_mpiigaze import split_manifest


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = self.root / 'frames.csv'
        self.split_path = self.root / 'split.json'
        self.output = self.root / 'out'
        self.subjects = [f'p{i:02d}' for i in range(15)]
        self.split = {'train': self.subjects[:10], 'validation': self.subjects[10:12],
                      'test': self.subjects[12:]}
        with self.manifest.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream)
            writer.writerow(['subject', 'day', 'frame_index', 'frame_id', 'mat_path'])
            for subject in self.subjects:
                for index in range(2):
                    writer.writerow([subject, 'day01', index, f'{subject}/day01/{index}',
                                     f'Normalized/{subject}/day01.mat'])

    def run_split(self):
        self.split_path.write_text(json.dumps(self.split), encoding='utf-8')
        return split_manifest(self.manifest, self.split_path, self.output)

    def test_subject_split_preserves_every_frame(self):
        report = self.run_split()
        with self.manifest.open(newline='', encoding='utf-8') as stream:
            original = list(csv.DictReader(stream))
        combined = []
        for name, subjects in self.split.items():
            with (self.output / f'{name}.csv').open(newline='', encoding='utf-8') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({row['subject'] for row in rows}, set(subjects))
            self.assertEqual(report[name]['paired_frames'], 2 * len(subjects))
            combined.extend(rows)
        self.assertCountEqual(combined, original)

    def test_reject_overlapping_subjects(self):
        self.split['test'][0] = 'p00'
        with self.assertRaisesRegex(ValueError, 'overlapping'):
            self.run_split()
        self.assertFalse(self.output.exists())

    def test_reject_missing_manifest_subject(self):
        self.split['test'][0] = 'p99'
        with self.assertRaisesRegex(ValueError, 'do not match'):
            self.run_split()
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
