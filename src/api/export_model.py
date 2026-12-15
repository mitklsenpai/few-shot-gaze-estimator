"""Export only the trained binocular model. Verify both runtimes on the same inputs."""
from pathlib import Path
import sys

import numpy as np
import onnxruntime as ort
import torch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "notebooks"))
from model import BinocularGazeModel

if __name__ == "__main__":
    model = BinocularGazeModel().eval()
    weights = torch.load(root / "checkpoints/binocular/p06/best.pth", map_location="cpu", weights_only=True)
    model.load_state_dict(weights["model"])
    eyes = tuple(torch.rand(1, 1, 36, 60) for _ in range(2))
    output = Path(__file__).with_name("p06.onnx")
    torch.onnx.export(model, eyes, output, input_names=["left", "right"], opset_version=17)
    runtime = ort.InferenceSession(str(output))
    result = runtime.run(None, dict(zip(("left", "right"), [x.numpy() for x in eyes])))[0]
    np.testing.assert_allclose(result, model(*eyes).detach().numpy(), atol=1e-5)
    print(result)
