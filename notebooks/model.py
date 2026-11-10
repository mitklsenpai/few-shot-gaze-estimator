"""ResNet18 gaze regression, input (B,1,36,60) output (B,3)."""
import torch
from torch import nn
from torchvision.models import resnet18


class GazeModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone = resnet18(weights=None)
        self.backbone.conv1 = nn.Conv2d(1, 64, kernel_size=3, stride=1, padding=1, bias=False)
        nn.init.kaiming_normal_(self.backbone.conv1.weight, mode='fan_out', nonlinearity='relu')
        self.backbone.maxpool = nn.Identity()
        self.backbone.fc = nn.Identity()
        self.regression_head = nn.Linear(512, 3)

    def forward(self, images):
        if images.ndim != 4 or tuple(images.shape[1:]) != (1, 36, 60):
            raise ValueError('Expected images with shape (B, 1, 36, 60)')
        return self.regression_head(self.backbone(images))

    def forward_pair(self, left_image, right_image):
        if left_image.shape != right_image.shape:
            raise ValueError('Left/right eye batches must have matching shapes')
        prediction = self(torch.cat((left_image, right_image), dim=0))
        return prediction.chunk(2, dim=0)
