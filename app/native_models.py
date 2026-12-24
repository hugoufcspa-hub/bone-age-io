"""Modelos de idade óssea e auto-recorte carregados direto dos pesos (.safetensors), sem `transformers`.

A arquitetura reproduz fielmente o código dos modelos abertos de Ian Pan
(`ianpan/bone-age` e `ianpan/bone-age-crop`, licença Apache-2.0,
https://huggingface.co/ianpan/bone-age), treinados no RSNA Pediatric Bone Age Challenge.
Isto permite empacotar o app como programa de desktop 100% offline, sem baixar código remoto.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from safetensors.torch import load_file
from timm import create_model


class GeM(nn.Module):
    def __init__(self, p: float = 3, eps: float = 1e-6):
        super().__init__()
        self.p = nn.Parameter(torch.ones(1) * p)
        self.eps = eps

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = F.adaptive_avg_pool2d(x.clamp(min=self.eps).pow(self.p), output_size=1).pow(1.0 / self.p)
        return torch.flatten(x, 1)


def _normalize(x: torch.Tensor) -> torch.Tensor:
    # [0, 255] -> [-1, 1]
    return (x / 255.0 - 0.5) * 2.0


def _make_backbone(name: str, in_chans: int) -> nn.Module:
    return create_model(
        model_name=name,
        pretrained=False,
        num_classes=0,
        global_pool="",
        features_only=False,
        in_chans=in_chans,
    )


class BoneAgeNet(nn.Module):
    """Um fold do ensemble: imagem (1 canal) + canal de sexo -> distribuição sobre 240 meses."""

    def __init__(self, backbone: str, feature_dim: int, dropout: float, num_classes: int, in_chans: int):
        super().__init__()
        self.backbone = _make_backbone(backbone, in_chans)
        self.pooling = GeM(p=3)
        self.dropout = nn.Dropout(p=dropout)
        self.linear = nn.Linear(feature_dim, num_classes)

    def forward(self, x: torch.Tensor, female: torch.Tensor, return_logits: bool = False) -> torch.Tensor:
        female_ch = torch.zeros_like(x)
        female_ch[female.bool()] = 255.0
        x = torch.cat([x, female_ch], dim=1)
        x = _normalize(x)
        logits = self.linear(self.pooling(self.backbone(x)))
        if return_logits:
            return logits
        months = torch.arange(logits.size(1), device=logits.device)
        return (logits.softmax(1) * months).sum(1)


class BoneAgeEnsemble(nn.Module):
    def __init__(self, model_dir: Path):
        super().__init__()
        cfg = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
        self.num_models = int(cfg["num_models"])
        for i in range(self.num_models):
            setattr(
                self,
                f"net{i}",
                BoneAgeNet(
                    cfg["backbone"],
                    int(cfg["feature_dim"]),
                    float(cfg["dropout"]),
                    int(cfg["num_classes"]),
                    int(cfg["in_chans"]),
                ),
            )
        state = load_file(str(model_dir / "model.safetensors"))
        missing, unexpected = self.load_state_dict(state, strict=True), None
        del missing, unexpected

    @staticmethod
    def preprocess(x: np.ndarray) -> np.ndarray:
        """Lado maior -> 512 px (interpolação linear) e preenchimento preto centralizado em 512x512."""
        h, w = x.shape[:2]
        scale = 512.0 / max(h, w)
        nh, nw = max(1, int(h * scale + 0.5)), max(1, int(w * scale + 0.5))
        if (nh, nw) != (h, w):
            x = cv2.resize(x, (nw, nh), interpolation=cv2.INTER_LINEAR)
        top = (512 - nh) // 2
        bottom = 512 - nh - top
        left = (512 - nw) // 2
        right = 512 - nw - left
        return cv2.copyMakeBorder(x, top, bottom, left, right, cv2.BORDER_CONSTANT, value=0)


class BoneAgeCrop(nn.Module):
    """Detector leve (xywh normalizado) da região de mão e punho."""

    def __init__(self, model_dir: Path):
        super().__init__()
        cfg = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
        self.backbone = _make_backbone(cfg["backbone"], int(cfg["in_chans"]))
        self.pooling = GeM(p=3)
        self.dropout = nn.Dropout(p=float(cfg["dropout"]))
        self.linear = nn.Linear(int(cfg["feature_dim"]), int(cfg["num_classes"]))
        self.load_state_dict(load_file(str(model_dir / "model.safetensors")), strict=True)

    @staticmethod
    def preprocess(x: np.ndarray) -> np.ndarray:
        return cv2.resize(x, (512, 512), interpolation=cv2.INTER_LINEAR)

    def forward(self, x: torch.Tensor, img_shape: Optional[torch.Tensor] = None) -> torch.Tensor:
        coords = self.linear(self.pooling(self.backbone(_normalize(x)))).sigmoid()
        if img_shape is None:
            return coords
        out = coords.clone()
        out[:, 0] = out[:, 0] * img_shape[:, 1]
        out[:, 1] = out[:, 1] * img_shape[:, 0]
        out[:, 2] = out[:, 2] * img_shape[:, 1]
        out[:, 3] = out[:, 3] * img_shape[:, 0]
        return out.int()


def match_histograms_gray(source: np.ndarray, template: np.ndarray) -> np.ndarray:
    """Casamento de histograma por CDF (equivalente ao `skimage.exposure.match_histograms` em tons de cinza)."""
    src_values, src_inverse, src_counts = np.unique(source.ravel(), return_inverse=True, return_counts=True)
    tmpl_values, tmpl_counts = np.unique(template.ravel(), return_counts=True)
    src_q = np.cumsum(src_counts) / source.size
    tmpl_q = np.cumsum(tmpl_counts) / template.size
    mapped = np.interp(src_q, tmpl_q, tmpl_values)
    return mapped[src_inverse].reshape(source.shape)
