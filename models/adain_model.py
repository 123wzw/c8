import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import transforms
from PIL import Image
import numpy as np
from pathlib import Path


class AdaIN(nn.Module):
    def __init__(self):
        super().__init__()

    def forward(self, content_feat, style_feat):
        content_mean, content_std = self.calc_mean_std(content_feat)
        style_mean, style_std = self.calc_mean_std(style_feat)

        normalized_feat = (content_feat - content_mean) / (content_std + 1e-8)
        return style_std * normalized_feat + style_mean

    def calc_mean_std(self, feat, eps=1e-8):
        size = feat.size()
        assert len(size) == 4
        N, C = size[:2]
        feat_var = feat.view(N, C, -1).var(dim=2) + eps
        feat_std = feat_var.sqrt().view(N, C, 1, 1)
        feat_mean = feat.view(N, C, -1).mean(dim=2).view(N, C, 1, 1)
        return feat_mean, feat_std


class Encoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1 = nn.Conv2d(3, 32, kernel_size=3, stride=1, padding=1)
        self.conv2 = nn.Conv2d(32, 64, kernel_size=3, stride=2, padding=1)
        self.conv3 = nn.Conv2d(64, 128, kernel_size=3, stride=2, padding=1)
        self.conv4 = nn.Conv2d(128, 256, kernel_size=3, stride=2, padding=1)

    def forward(self, x):
        x = F.relu(self.conv1(x))
        x = F.relu(self.conv2(x))
        x = F.relu(self.conv3(x))
        x = F.relu(self.conv4(x))
        return x


class Decoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1 = nn.ConvTranspose2d(256, 128, kernel_size=3, stride=2, padding=1, output_padding=1)
        self.conv2 = nn.ConvTranspose2d(128, 64, kernel_size=3, stride=2, padding=1, output_padding=1)
        self.conv3 = nn.ConvTranspose2d(64, 32, kernel_size=3, stride=2, padding=1, output_padding=1)
        self.conv4 = nn.Conv2d(32, 3, kernel_size=3, stride=1, padding=1)

    def forward(self, x):
        x = F.relu(self.conv1(x))
        x = F.relu(self.conv2(x))
        x = F.relu(self.conv3(x))
        x = torch.sigmoid(self.conv4(x))
        return x


class DefectEnhancementModel:
    def __init__(self, device=None):
        self.device = device if device else torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.encoder = Encoder().to(self.device)
        self.decoder = Decoder().to(self.device)
        self.adain = AdaIN().to(self.device)
        self._load_pretrained_weights()

        self.transform = transforms.Compose([
            transforms.Resize((512, 512)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])

        self.to_pil = transforms.ToPILImage()

    def _load_pretrained_weights(self):
        pass

    def _apply_mask(self, content_img, generated_img, mask_img):
        content_array = np.array(content_img)
        generated_array = np.array(generated_img)
        mask_array = np.array(mask_img.convert("L"))

        mask_binary = (mask_array > 128).astype(np.float32)[:, :, np.newaxis]
        result_array = content_array * (1 - mask_binary) + generated_array * mask_binary
        return Image.fromarray(result_array.astype(np.uint8))

    def _tensor_to_image(self, tensor):
        tensor = tensor.cpu()
        mean = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
        std = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
        tensor = tensor * std + mean
        tensor = torch.clamp(tensor, 0, 1)
        return self.to_pil(tensor)

    def generate_defect_sample(
        self,
        content_path: str,
        style_mask_path: str,
        output_path: str,
        alpha: float = 1.0
    ) -> str:
        content_img = Image.open(content_path).convert("RGB")
        style_mask_img = Image.open(style_mask_path).convert("RGB")

        content_tensor = self.transform(content_img).unsqueeze(0).to(self.device)
        style_tensor = self.transform(style_mask_img).unsqueeze(0).to(self.device)

        with torch.no_grad():
            content_feat = self.encoder(content_tensor)
            style_feat = self.encoder(style_tensor)
            blended_feat = self.adain(content_feat, style_feat)
            blended_feat = alpha * blended_feat + (1 - alpha) * content_feat
            output_tensor = self.decoder(blended_feat)

        generated_img = self._tensor_to_image(output_tensor.squeeze(0))
        result_img = self._apply_mask(content_img, generated_img, style_mask_img)

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        result_img.save(output_path)

        return str(output_path)
