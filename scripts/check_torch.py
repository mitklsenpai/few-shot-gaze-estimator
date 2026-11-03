"""Check Python, NumPy interop and a small CNN forward/backward on CPU and CUDA."""
import json
import platform

import numpy as np
import torch


def check(device):
    model = torch.nn.Sequential(
        torch.nn.Conv2d(1, 8, 3), torch.nn.ReLU(),
        torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(8, 2),
    ).to(device)
    inputs = torch.from_numpy(np.zeros((2, 1, 36, 60), dtype=np.float32)).to(device)
    loss = (model(inputs) - 1).square().mean()
    loss.backward()
    assert torch.isfinite(loss).item()
    assert all(p.grad is not None and torch.isfinite(p.grad).all().item()
               for p in model.parameters())
    if device == 'cuda':
        torch.cuda.synchronize()
    return {'device': device, 'forward_backward': 'passed'}


if __name__ == '__main__':
    assert platform.python_version_tuple()[:2] == ('3', '12')
    results = [check('cpu')]
    cuda = torch.cuda.is_available()
    if cuda:
        results.append(check('cuda'))
    print(json.dumps({
        'python': platform.python_version(), 'torch': torch.__version__,
        'cuda_runtime': torch.version.cuda, 'cuda_available': cuda,
        'gpu': torch.cuda.get_device_name(0) if cuda else None,
        'compute_capability': torch.cuda.get_device_capability(0) if cuda else None,
        'compiled_architectures': torch.cuda.get_arch_list() if cuda else [],
        'checks': results,
    }, indent=2))
