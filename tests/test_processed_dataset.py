"""End-to-end paired MAT processing, lazy batches, and angular geometry."""
from contextlib import redirect_stdout
import io
import json
import math
from pathlib import Path
import pickle
import tempfile
import unittest

import h5py
import numpy as np
from scipy.io import savemat
from scipy.io.matlab import matfile_version
import torch
from torch.utils.data import RandomSampler, SequentialSampler

from datasets import MPIIGazeDataset, make_dataloaders
from scripts.prepare_mpiigaze import read_day
from scripts.check_processed_mpiigaze import check
from scripts.process_mpiigaze import extract_frames, process
from src.losses import angular_loss


class ProcessingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.raw = cls.root / 'raw'
        cls.configs = cls.root / 'configs'
        cls.configs.mkdir()
        subjects = [f'p{i:02d}' for i in range(15)]
        for i, subject in enumerate(subjects):
            folder = cls.raw / subject
            folder.mkdir(parents=True)
            left = {'image': np.full((3, 36, 60), i, dtype=np.uint8),
                    'gaze': np.array([[0., 0., -1.], [0.6, 0., -0.8], [0., 1., 0.]]),
                    'pose': np.full((3, 3), i / 100)}
            # Distinct eyes and rows expose accidental cross-eye/frame swaps.
            left['image'][1] = 120 + i
            right = {'image': 255 - left['image'], 'gaze': -left['gaze'],
                     'pose': left['pose'] + 0.5}
            savemat(folder / 'day01.mat', {'data': {'left': left, 'right': right}})
        for fold in range(5):
            start = fold * 3
            test = subjects[start:start + 3]
            val = [subjects[(start + 3 + i) % 15] for i in range(2)]
            split = {'train': [s for s in subjects if s not in test + val],
                     'validation': val, 'test': test}
            (cls.configs / f'fold_{fold + 1}.json').write_text(json.dumps(split))
        cls.output = cls.root / 'processed'
        with redirect_stdout(io.StringIO()):
            cls.report = process(cls.raw, cls.configs, cls.output)

    def test_mat_roundtrip_keeps_pair_ids_images_gaze_and_pose(self):
        self.assertEqual(self.report['paired_frames'], 45)
        for path in sorted(self.output.glob('fold_*/*.mat')):
            self.assertEqual(matfile_version(path), (2, 0))
            dataset = MPIIGazeDataset(path)
            self.addCleanup(dataset.close)
            for i in range(len(dataset)):
                sample = dataset[i]
                subject, day, index = sample['frame_id'].split('/')
                self.assertEqual(sample['subject_id'], subject)
                self.assertEqual(sample['frame_index'], int(index))
                raw = read_day(self.raw / subject / f'{day}.mat')
                for side in ('left', 'right'):
                    image = sample[f'{side}_image']
                    self.assertEqual(tuple(image.shape), (1, 36, 60))
                    self.assertEqual(image.dtype, torch.float32)
                    np.testing.assert_array_equal(image.numpy()[0],
                        raw[side]['image'][int(index)].astype(np.float32) / np.float32(255))
                    for name in ('gaze', 'pose'):
                        np.testing.assert_array_equal(sample[f'{side}_{name}'].numpy(),
                                                      raw[side][name][int(index)])
            dataset.close()

    def test_dataloaders_keep_partial_batches_and_split_samplers(self):
        loaders = make_dataloaders(self.output, fold=1, batch_size=8)
        for name, loader in loaders.items():
            self.addCleanup(loader.dataset.close)
            batches = list(loader)
            self.assertEqual(sum(len(b['frame_id']) for b in batches), len(loader.dataset))
            self.assertEqual(tuple(batches[0]['left_image'].shape[1:]), (1, 36, 60))
            self.assertEqual(tuple(batches[0]['left_gaze'].shape[1:]), (3,))
            self.assertEqual(tuple(batches[0]['right_pose'].shape[1:]), (3,))
            self.assertIsInstance(loader.sampler, RandomSampler if name == 'train' else SequentialSampler)
        self.assertEqual(len(list(loaders['test'])[-1]['frame_id']), 1)

    def test_worker_spawn_and_pickle_after_open(self):
        dataset = MPIIGazeDataset(self.output / 'fold_1' / 'test.mat')
        self.addCleanup(dataset.close)
        expected = dataset[0]['frame_id']
        restored = pickle.loads(pickle.dumps(dataset))
        self.addCleanup(restored.close)
        self.assertEqual(restored[0]['frame_id'], expected)
        loaders = make_dataloaders(self.output, fold=1, batch_size=4, num_workers=1)
        actual = [frame for batch in loaders['test'] for frame in batch['frame_id']]
        self.assertEqual(actual, [dataset[i]['frame_id'] for i in range(len(dataset))])

    def test_training_shuffle_is_reproducible(self):
        first = make_dataloaders(self.output, batch_size=7, seed=123)['train']
        second = make_dataloaders(self.output, batch_size=7, seed=123)['train']
        self.addCleanup(first.dataset.close)
        self.addCleanup(second.dataset.close)
        ids = lambda loader: [frame for batch in loader for frame in batch['frame_id']]
        self.assertEqual(ids(first), ids(second))

    def test_reject_bad_raw_and_leave_no_published_output(self):
        base = {'image': np.zeros((1, 36, 60), np.uint8),
                'gaze': np.array([[0., 0., -1.]]), 'pose': np.zeros((1, 3))}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'p00' / 'day01.mat'
            path.parent.mkdir()
            cases = [('image', np.zeros((1, 32, 60), np.uint8)),
                     ('image', np.full((1, 36, 60), np.nan)),
                     ('image', np.full((1, 36, 60), np.inf)),
                     ('gaze', np.array([[np.nan, 0., -1.]])),
                     ('pose', np.full((1, 3), np.inf)),
                     ('gaze', np.zeros((1, 3)))]
            for field, value in cases:
                with self.subTest(field=field, shape=value.shape):
                    savemat(path, {'data': {'left': {**base, field: value}, 'right': base}})
                    with self.assertRaises(ValueError):
                        extract_frames(path)
            savemat(path, {'data': {'left': base, 'right': {
                'image': np.zeros((2, 36, 60), np.uint8),
                'gaze': np.array([[0., 0., -1.], [0., 0., -1.]]), 'pose': np.zeros((2, 3))}}})
            with self.assertRaisesRegex(ValueError, 'mismatched eye counts'):
                extract_frames(path)
        bad_path = self.raw / 'p00' / 'day01.mat'
        original = bad_path.read_bytes()
        try:
            savemat(bad_path, {'data': {'left': {**base, 'pose': np.full((1, 3), np.nan)},
                                      'right': base}})
            output = self.root / 'failed'
            with self.assertRaises(ValueError):
                process(self.raw, self.configs, output)
            self.assertFalse(output.exists())
            self.assertFalse(list(self.root.glob('.mpiigaze-*')))
        finally:
            bad_path.write_bytes(original)

    def test_existing_output_is_preserved(self):
        with self.assertRaises(FileExistsError):
            process(self.raw, self.configs, self.output)
        self.assertTrue((self.output / 'report.json').exists())

    def test_full_audit_detects_pixel_corruption(self):
        with redirect_stdout(io.StringIO()):
            result = check(self.output, self.raw, self.configs)
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(result['mat_files'], 15)
        path = self.output / 'fold_1' / 'train.mat'
        with h5py.File(path, 'r+') as handle:
            original = handle['left_image'][0, 0, 0, 0]
            handle['left_image'][0, 0, 0, 0] = 0.75
        try:
            with self.assertRaisesRegex(ValueError, 'altered left_image'):
                check(self.output, self.raw, self.configs)
        finally:
            with h5py.File(path, 'r+') as handle:
                handle['left_image'][0, 0, 0, 0] = original


class AngularLossTests(unittest.TestCase):
    def test_scale_invariance_known_angles_and_finite_gradients(self):
        prediction = torch.tensor([[2., 0., 0.], [0., 3., 0.], [-4., 0., 0.]], requires_grad=True)
        target = torch.tensor([[7., 0., 0.]]).expand(3, -1)
        loss = angular_loss(prediction, target)
        self.assertAlmostEqual(loss.item(), math.pi / 2, places=6)
        loss.backward()
        self.assertTrue(torch.isfinite(prediction.grad).all())
        self.assertAlmostEqual(angular_loss(prediction.detach() * 5, target * 2).item(),
                               loss.item(), places=6)

    def test_reject_invalid_vectors(self):
        for value in (torch.zeros(1, 3), torch.full((1, 3), float('nan')),
                      torch.full((1, 3), float('inf'))):
            with self.assertRaises(ValueError):
                angular_loss(value, torch.tensor([[0., 0., -1.]]))


if __name__ == '__main__':
    unittest.main()
