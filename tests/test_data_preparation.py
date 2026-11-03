"""Small fixtures verify archive boundaries and MAT schema before real-data audit."""
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import savemat
from scripts.extract_mpiigaze import extract, selected
from scripts.prepare_mpiigaze import read_day


class PreparationTests(unittest.TestCase):
    def test_single_frame(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'day01.mat'
            eye = {'image': np.zeros((1, 36, 60), dtype=np.uint8),
                   'gaze': np.array([[0., 0., -1.]]), 'pose': np.zeros((1, 3))}
            savemat(path, {'data': {'left': eye, 'right': eye}})
            self.assertEqual(read_day(path)['right']['gaze'].shape, (1, 3))

    def test_mat_schema_and_corrupt_label(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'day01.mat'
            eye = {'image': np.zeros((2, 36, 60), dtype=np.uint8),
                   'gaze': np.array([[0., 0., -1.], [0., 0., -1.]]),
                   'pose': np.zeros((2, 3))}
            savemat(path, {'data': {'left': eye, 'right': eye}})
            self.assertEqual(read_day(path)['left']['image'].shape, (2, 36, 60))
            eye['gaze'][0] = np.nan
            savemat(path, {'data': {'left': eye, 'right': eye}})
            with self.assertRaises(ValueError):
                read_day(path)

    def test_reject_archive_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / 'bad.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                member = tarfile.TarInfo('../Normalized/escape.txt')
                member.size = 1
                tar.addfile(member, io.BytesIO(b'x'))
            with self.assertRaises(ValueError):
                extract(archive, root / 'out')

    def test_select_only_needed_data(self):
        self.assertTrue(selected('MPIIGaze/Data/Normalized/p00/day01.mat'))
        self.assertFalse(selected('MPIIGaze/Data/Original/p00/frame.jpg'))
        self.assertFalse(selected('MPIIGaze/Data/Original/p00/annotation.txt'))


if __name__ == '__main__':
    unittest.main()
