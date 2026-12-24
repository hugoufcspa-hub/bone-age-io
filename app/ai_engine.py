"""Motor de IA Greulich & Pyle: auto-crop, histogram matching, ensemble 3-folds ConvNeXtV2 e Grad-CAM."""

from __future__ import annotations

import base64
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from app.config import BONE_AGE_DIR, BONE_AGE_REPO, CROP_MODEL_DIR, CROP_MODEL_REPO
from app.native_models import BoneAgeCrop, BoneAgeEnsemble, match_histograms_gray


@dataclass
class InferenceResult:
    bone_age_months: float
    fold_predictions_months: list[float]
    ensemble_std_months: float
    posterior_std_months: float
    p10_months: float
    p50_months: float
    p90_months: float
    confidence_level: str  # "alta", "moderada", "baixa"
    crop_box_px: list[int]  # [x, y, w, h] na imagem original
    crop_box_norm: list[float]  # [x, y, w, h] normalizado [0..1]
    used_manual_crop: bool
    used_histogram_matching: bool
    inference_ms: int
    device: str
    original_b64: str
    cropped_b64: str
    heatmap_rgba_b64: Optional[str]
    probability_curve: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


def _encode_png_b64(img: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("Falha ao codificar imagem PNG.")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _select_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    # Em Apple Silicon, MPS acelera bastante ConvNeXtV2; fallback automático para CPU se necessário
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class BoneAgeEngine:
    """Singleton thread-safe que gerencia carregamento e inferência local dos modelos."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.loaded = False
        self.loading = False
        self.load_error: Optional[str] = None
        self.device: str = "cpu"
        self.crop_model = None
        self.age_model = None
        self.ref_img: Optional[np.ndarray] = None

    def status(self) -> dict:
        return {
            "loaded": self.loaded,
            "loading": self.loading,
            "error": self.load_error,
            "device": self.device,
            "model_repo": BONE_AGE_REPO,
            "crop_repo": CROP_MODEL_REPO,
            "offline_only": True,
        }

    def ensure_loaded(self) -> None:
        if self.loaded:
            return
        with self._lock:
            if self.loaded:
                return
            self.loading = True
            self.load_error = None
            try:
                device = _select_device()

                for needed in (
                    BONE_AGE_DIR / "model.safetensors",
                    BONE_AGE_DIR / "ref_img.png",
                    CROP_MODEL_DIR / "model.safetensors",
                ):
                    if not needed.exists():
                        raise FileNotFoundError(
                            f"Arquivo do modelo não encontrado: {needed}. "
                            "Rode `python scripts/download_models.py` uma vez com internet."
                        )

                crop_model = BoneAgeCrop(CROP_MODEL_DIR)
                age_model = BoneAgeEnsemble(BONE_AGE_DIR)

                ref_path = BONE_AGE_DIR / "ref_img.png"
                ref_img = cv2.imread(str(ref_path), cv2.IMREAD_GRAYSCALE)
                if ref_img is None:
                    raise RuntimeError(f"Falha ao carregar imagem de referência em {ref_path}")

                # Testa se MPS executa o forward sem erro (alguns ops podem cair para CPU)
                if device == "mps":
                    try:
                        crop_model = crop_model.eval().to(device)
                        age_model = age_model.eval().to(device)
                        dummy_x = torch.zeros((1, 1, 512, 512), dtype=torch.float32, device=device)
                        dummy_s = torch.tensor([[512, 512]], dtype=torch.float32, device=device)
                        dummy_f = torch.tensor([0], dtype=torch.long, device=device)
                        with torch.inference_mode():
                            _ = crop_model(dummy_x, img_shape=dummy_s)
                            _ = age_model.net0(dummy_x, dummy_f, return_logits=True)
                    except Exception:
                        device = "cpu"
                        crop_model = crop_model.eval().to("cpu")
                        age_model = age_model.eval().to("cpu")
                else:
                    crop_model = crop_model.eval().to(device)
                    age_model = age_model.eval().to(device)

                self.crop_model = crop_model
                self.age_model = age_model
                self.ref_img = ref_img
                self.device = device
                self.loaded = True
            except Exception as exc:
                self.load_error = str(exc)
                raise
            finally:
                self.loading = False

    def _detect_crop_box(self, img_u8: np.ndarray) -> tuple[int, int, int, int]:
        h_orig, w_orig = img_u8.shape[:2]
        resized = self.crop_model.preprocess(img_u8)
        x_t = torch.from_numpy(resized).float().unsqueeze(0).unsqueeze(0).to(self.device)
        shape_t = torch.tensor([[h_orig, w_orig]], dtype=torch.float32, device=self.device)
        with torch.inference_mode():
            coords = self.crop_model(x_t, img_shape=shape_t)[0].detach().cpu().numpy()

        cx, cy, cw, ch = [int(v) for v in coords]
        # Clamping seguro dentro da imagem original
        cx = max(0, min(cx, w_orig - 1))
        cy = max(0, min(cy, h_orig - 1))
        cw = max(1, min(cw, w_orig - cx))
        ch = max(1, min(ch, h_orig - cy))

        # Se o detector devolver uma caixa degenerada (< 10% da imagem), usa a imagem inteira
        if cw < max(32, int(w_orig * 0.1)) or ch < max(32, int(h_orig * 0.1)):
            return 0, 0, w_orig, h_orig
        return cx, cy, cw, ch

    def _compute_gradcam_rgba(
        self,
        x_tensor: torch.Tensor,
        female_tensor: torch.Tensor,
        target_month_idx: int,
    ) -> np.ndarray:
        """
        Grad-CAM nativo em PyTorch sobre model.net1.backbone.stages[-1]
        (camada recomendada pelo autor do modelo para mapas de ativação mais nítidos).
        Retorna imagem BGRA (512x512) pronta para overlay com alpha proporcional à ativação.
        """
        net = self.age_model.net1
        target_layer = net.backbone.stages[-1]

        activations = []
        gradients = []

        def fwd_hook(_module, _inp, output):
            activations.append(output.detach())

        def bwd_hook(_module, _grad_in, grad_out):
            gradients.append(grad_out[0].detach())

        h_fwd = target_layer.register_forward_hook(fwd_hook)
        h_bwd = target_layer.register_full_backward_hook(bwd_hook)

        try:
            net.zero_grad(set_to_none=True)
            with torch.enable_grad():
                x_req = x_tensor.detach().clone().requires_grad_(True)
                logits = net(x_req, female_tensor, return_logits=True)
                cls_idx = max(0, min(int(target_month_idx), logits.size(1) - 1))
                score = logits[0, cls_idx]
                score.backward()

            act = activations[0][0]  # (C, H, W)
            grad = gradients[0][0]  # (C, H, W)
            weights = grad.mean(dim=(1, 2), keepdim=True)  # GAP
            cam = F.relu((weights * act).sum(dim=0))  # (H, W)
            cam_np = cam.detach().cpu().numpy().astype(np.float32)

            if cam_np.max() > 1e-8:
                cam_np = (cam_np - cam_np.min()) / (cam_np.max() - cam_np.min())
            else:
                cam_np = np.zeros_like(cam_np)

            # Redimensiona para 512x512 e suaviza levemente para leitura radiológica limpa
            cam_512 = cv2.resize(cam_np, (512, 512), interpolation=cv2.INTER_CUBIC)
            cam_512 = np.clip(cam_512, 0.0, 1.0)
            cam_512 = cv2.GaussianBlur(cam_512, (15, 15), 0)
            if cam_512.max() > 1e-8:
                cam_512 = cam_512 / cam_512.max()

            cam_u8 = (cam_512 * 255).astype(np.uint8)
            color_bgr = cv2.applyColorMap(cam_u8, cv2.COLORMAP_TURBO)

            # Alpha suave: áreas abaixo de 18% ficam transparentes para não sujar o fundo do raio-X
            alpha = np.clip((cam_512 - 0.18) / 0.82, 0.0, 1.0)
            alpha_u8 = (np.power(alpha, 0.85) * 230).astype(np.uint8)

            bgra = np.dstack([color_bgr, alpha_u8])
            return bgra
        finally:
            h_fwd.remove()
            h_bwd.remove()
            net.zero_grad(set_to_none=True)

    def predict(
        self,
        img_u8: np.ndarray,
        sex: str,
        *,
        laterality: str = "L",
        hand_region: str = "full",
        manual_crop_norm: Optional[tuple[float, float, float, float]] = None,
        use_histogram_matching: bool = True,
        generate_heatmap: bool = True,
    ) -> InferenceResult:
        self.ensure_loaded()
        t0 = time.perf_counter()

        h_orig, w_orig = img_u8.shape[:2]
        flip_for_right = (laterality or "L").upper() == "R"
        region = (hand_region or "full").strip().lower()
        used_manual = False

        # 1) Primeiro isola a região escolhida na imagem original (sem espelhar ainda)
        if manual_crop_norm is not None:
            nx, ny, nw, nh = manual_crop_norm
            cx = max(0, min(int(round(nx * w_orig)), w_orig - 1))
            cy = max(0, min(int(round(ny * h_orig)), h_orig - 1))
            cw = max(32, min(int(round(nw * w_orig)), w_orig - cx))
            ch = max(32, min(int(round(nh * h_orig)), h_orig - cy))
            cropped = img_u8[cy : cy + ch, cx : cx + cw]
            if flip_for_right:
                cropped = cv2.flip(cropped, 1)
            used_manual = True
        else:
            offset_x = 0
            if region == "left_half":
                sub_w = max(32, int(round(w_orig * 0.52)))
                roi_img = img_u8[:, :sub_w]
            elif region == "right_half":
                offset_x = max(0, int(round(w_orig * 0.48)))
                roi_img = img_u8[:, offset_x:]
            else:
                roi_img = img_u8

            # 2) Espelha apenas a mão selecionada se for lateralidade Direita (padrão G&P é mão esquerda)
            work_img = cv2.flip(roi_img, 1) if flip_for_right else roi_img
            rx, ry, rw, rh = self._detect_crop_box(work_img)
            cropped = work_img[ry : ry + rh, rx : rx + rw]

            # Mapeia coordenadas de volta para a imagem original para referência
            roi_w = roi_img.shape[1]
            cx = offset_x + ((roi_w - rx - rw) if flip_for_right else rx)
            cy, cw, ch = ry, rw, rh

        # Histogram matching com a radiografia de referência (melhora MAE de 4.47 -> 4.16m)
        if use_histogram_matching and self.ref_img is not None:
            matched = match_histograms_gray(cropped, self.ref_img)
            matched = np.clip(matched, 0, 255).astype(np.uint8)
        else:
            matched = cropped

        # Preprocess oficial (LongestMaxSize 512 + PadIfNeeded 512x512 com borda preta)
        prep_model = self.age_model.preprocess(matched)
        # Versão visual limpa (mesmo recorte/padding sem alterar o contraste original do radiologista)
        prep_visual = self.age_model.preprocess(cropped)

        x_t = torch.from_numpy(prep_model).float().unsqueeze(0).unsqueeze(0).to(self.device)
        female_flag = 1 if sex.upper().startswith("F") else 0
        female_t = torch.tensor([female_flag], dtype=torch.long, device=self.device)

        fold_ages: list[float] = []
        fold_probs: list[np.ndarray] = []

        with torch.inference_mode():
            for i in range(self.age_model.num_models):
                net = getattr(self.age_model, f"net{i}")
                logits = net(x_t, female_t, return_logits=True)
                probs = F.softmax(logits, dim=1)[0].detach().cpu().numpy()
                months_axis = np.arange(probs.shape[0], dtype=np.float64)
                expected_age = float((probs * months_axis).sum())
                fold_ages.append(round(expected_age, 2))
                fold_probs.append(probs)

        avg_probs = np.mean(fold_probs, axis=0)
        months_axis = np.arange(avg_probs.shape[0], dtype=np.float64)
        bone_age = float(np.mean(fold_ages))
        ensemble_std = float(np.std(fold_ages, ddof=0))
        posterior_var = float(((months_axis - bone_age) ** 2 * avg_probs).sum())
        posterior_std = float(np.sqrt(max(0.0, posterior_var)))

        cdf = np.cumsum(avg_probs)
        p10 = float(np.searchsorted(cdf, 0.10))
        p50 = float(np.searchsorted(cdf, 0.50))
        p90 = float(np.searchsorted(cdf, 0.90))

        # Nível de confiança baseado na concordância entre os 3 folds do ensemble
        if ensemble_std <= 2.5 and posterior_std <= 9.0:
            confidence = "alta"
        elif ensemble_std <= 5.5:
            confidence = "moderada"
        else:
            confidence = "baixa"

        heatmap_b64: Optional[str] = None
        if generate_heatmap:
            # Lock para evitar colisão de hooks de backward caso cheguem 2 requisições simultâneas
            with self._lock:
                bgra = self._compute_gradcam_rgba(x_t, female_t, int(round(bone_age)))
            heatmap_b64 = _encode_png_b64(bgra)

        # Preview da imagem original (redimensionado para no máx. 1024px para UI leve)
        scale = min(1.0, 1024.0 / max(h_orig, w_orig))
        if scale < 1.0:
            orig_preview = cv2.resize(
                img_u8,
                (max(1, int(w_orig * scale)), max(1, int(h_orig * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            orig_preview = img_u8

        # Curva de probabilidade em torno da predição (±36 meses) para gráfico compacto
        lo_m = max(0, int(bone_age) - 36)
        hi_m = min(len(avg_probs) - 1, int(bone_age) + 36)
        prob_curve = [
            {"month": int(m), "prob": round(float(avg_probs[m]), 5)}
            for m in range(lo_m, hi_m + 1)
        ]

        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        return InferenceResult(
            bone_age_months=round(bone_age, 2),
            fold_predictions_months=fold_ages,
            ensemble_std_months=round(ensemble_std, 2),
            posterior_std_months=round(posterior_std, 2),
            p10_months=round(p10, 1),
            p50_months=round(p50, 1),
            p90_months=round(p90, 1),
            confidence_level=confidence,
            crop_box_px=[cx, cy, cw, ch],
            crop_box_norm=[
                round(cx / w_orig, 4),
                round(cy / h_orig, 4),
                round(cw / w_orig, 4),
                round(ch / h_orig, 4),
            ],
            used_manual_crop=used_manual,
            used_histogram_matching=use_histogram_matching,
            inference_ms=elapsed_ms,
            device=self.device,
            original_b64=_encode_png_b64(orig_preview),
            cropped_b64=_encode_png_b64(prep_visual),
            heatmap_rgba_b64=heatmap_b64,
            probability_curve=prob_curve,
        )


engine = BoneAgeEngine()
