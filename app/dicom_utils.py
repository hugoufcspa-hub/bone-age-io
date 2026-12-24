"""Leitura segura de DICOM e imagens radiográficas com anonimização LGPD em memória."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Optional, Tuple

import cv2
import numpy as np
from PIL import Image


@dataclass
class RadiographMetadata:
    input_type: str  # "DICOM" ou "IMAGE"
    sex: Optional[str] = None  # "M" ou "F"
    chronological_age_months: Optional[float] = None
    laterality: Optional[str] = None  # "L", "R", "B"
    modality: Optional[str] = None
    photometric_interpretation: Optional[str] = None
    transfer_syntax: Optional[str] = None
    bits_stored: Optional[int] = None
    width: int = 0
    height: int = 0
    inverted_monochrome1: bool = False
    phi_stripped: bool = True
    warnings: list[str] = None

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_dicom_date(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    s = str(val).strip()
    digits = re.sub(r"\D", "", s)
    if len(digits) >= 8:
        try:
            return datetime.strptime(digits[:8], "%Y%m%d")
        except ValueError:
            return None
    return None


def _parse_dicom_age_months(patient_age: Optional[str]) -> Optional[float]:
    """Converte tag DICOM PatientAge (ex.: 008Y, 096M, 030W, 180D) em meses."""
    if not patient_age:
        return None
    m = re.match(r"^\s*(\d+)\s*([YMWDymwd])\s*$", str(patient_age))
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2).upper()
    if unit == "Y":
        return round(value * 12.0, 2)
    if unit == "M":
        return round(value, 2)
    if unit == "W":
        return round(value * 7.0 / 30.4375, 2)
    if unit == "D":
        return round(value / 30.4375, 2)
    return None


def _infer_laterality(ds) -> Optional[str]:
    for tag in ("ImageLaterality", "Laterality"):
        val = getattr(ds, tag, None)
        if val:
            s = str(val).strip().upper()
            if s in ("L", "R", "B"):
                return s
    # Tentativa cautelosa pela descrição do estudo/série (sem salvar a descrição)
    desc_parts = [
        str(getattr(ds, "SeriesDescription", "") or ""),
        str(getattr(ds, "StudyDescription", "") or ""),
        str(getattr(ds, "BodyPartExamined", "") or ""),
    ]
    desc = " ".join(desc_parts).upper()
    has_left = bool(re.search(r"\b(ESQ|ESQUERD[AO]?|LEFT|LT)\b", desc))
    has_right = bool(re.search(r"\b(DIR|DIREIT[AO]?|RIGHT|RT)\b", desc))
    if has_left and not has_right:
        return "L"
    if has_right and not has_left:
        return "R"
    if has_left and has_right:
        return "B"
    return None


def _is_probably_dicom(raw_bytes: bytes, filename: str) -> bool:
    if len(raw_bytes) > 132 and raw_bytes[128:132] == b"DICM":
        return True
    lower = (filename or "").lower()
    if lower.endswith((".dcm", ".dicom", ".ima")):
        return True
    # Verifica se não tem magic bytes comuns de PNG/JPEG/BMP/WebP/TIFF
    if raw_bytes.startswith((b"\x89PNG", b"\xff\xd8\xff", b"BM", b"RIFF", b"II*\x00", b"MM\x00*")):
        return False
    # Tenta checar via pydicom
    try:
        from pydicom.misc import is_dicom
        return is_dicom(io.BytesIO(raw_bytes))
    except Exception:
        return False


def _to_uint8_grayscale(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr)
    # Multi-frame: usa o primeiro frame
    if arr.ndim == 4:
        arr = arr[0]
    if arr.ndim == 3:
        if arr.shape[-1] in (3, 4):
            rgb = arr[..., :3].astype(np.float32)
            arr = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        elif arr.shape[0] in (3, 4) and arr.shape[1] > 16 and arr.shape[2] > 16:
            rgb = np.transpose(arr[:3], (1, 2, 0)).astype(np.float32)
            arr = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        else:
            arr = arr[0]

    arr = arr.astype(np.float32)
    finite_mask = np.isfinite(arr)
    if not np.all(finite_mask):
        fill = float(np.median(arr[finite_mask])) if np.any(finite_mask) else 0.0
        arr = np.where(finite_mask, arr, fill)

    vmin = float(arr.min())
    vmax = float(arr.max())
    if vmax - vmin < 1e-6:
        return np.zeros(arr.shape, dtype=np.uint8)
    norm = (arr - vmin) / (vmax - vmin)
    return np.clip(norm * 255.0, 0, 255).astype(np.uint8)


def load_radiograph(
    raw_bytes: bytes,
    filename: str = "",
    force_invert: bool = False,
) -> Tuple[np.ndarray, RadiographMetadata]:
    """
    Lê DICOM ou imagem comum (PNG/JPEG/TIFF/BMP/WebP) completamente em memória.
    Nenhuma informação identificável (nome, prontuário, nascimento) é retornada ou gravada.
    """
    if not raw_bytes:
        raise ValueError("Arquivo vazio.")

    if _is_probably_dicom(raw_bytes, filename):
        return _load_dicom(raw_bytes, force_invert=force_invert)
    return _load_standard_image(raw_bytes, force_invert=force_invert)


def _load_dicom(raw_bytes: bytes, force_invert: bool = False) -> Tuple[np.ndarray, RadiographMetadata]:
    import pydicom
    from pydicom.pixels import apply_modality_lut, apply_voi_lut

    ds = pydicom.dcmread(io.BytesIO(raw_bytes), force=True)
    if not hasattr(ds, "PixelData"):
        raise ValueError("Arquivo DICOM não contém imagem (PixelData ausente).")

    warnings: list[str] = []

    try:
        arr = ds.pixel_array
    except Exception as exc:
        ts_name = str(getattr(getattr(ds, "file_meta", None), "TransferSyntaxUID", "desconhecida"))
        raise ValueError(
            f"Não foi possível decodificar os pixels do DICOM (TransferSyntax: {ts_name}). "
            f"Detalhes: {exc}"
        ) from exc

    # Aplica LUTs padronizadas (respeitando janela do equipamento quando disponível)
    try:
        arr = apply_modality_lut(arr, ds)
    except Exception:
        pass
    try:
        arr = apply_voi_lut(arr, ds)
    except Exception:
        pass

    photometric = str(getattr(ds, "PhotometricInterpretation", "") or "").strip().upper()
    arr = np.asarray(arr, dtype=np.float32)

    inverted_m1 = False
    if photometric == "MONOCHROME1":
        arr = arr.max() - arr
        inverted_m1 = True

    img_u8 = _to_uint8_grayscale(arr)
    if force_invert:
        img_u8 = 255 - img_u8

    # Extração de sexo (sem guardar nome/ID)
    raw_sex = str(getattr(ds, "PatientSex", "") or "").strip().upper()
    sex: Optional[str] = None
    if raw_sex.startswith("F"):
        sex = "F"
    elif raw_sex.startswith("M"):
        sex = "M"

    # Cálculo exato da idade cronológica em memória (descartando datas imediatamente)
    birth_dt = _parse_dicom_date(getattr(ds, "PatientBirthDate", None))
    study_dt = (
        _parse_dicom_date(getattr(ds, "StudyDate", None))
        or _parse_dicom_date(getattr(ds, "AcquisitionDate", None))
        or _parse_dicom_date(getattr(ds, "SeriesDate", None))
        or _parse_dicom_date(getattr(ds, "ContentDate", None))
    )
    age_months: Optional[float] = None
    if birth_dt and study_dt and study_dt >= birth_dt:
        days = (study_dt - birth_dt).days
        age_months = round(days / 30.4375, 2)
    else:
        age_months = _parse_dicom_age_months(getattr(ds, "PatientAge", None))

    laterality = _infer_laterality(ds)
    if laterality == "R":
        warnings.append(
            "DICOM indica lateralidade DIREITA (R). O padrão Greulich & Pyle foi validado para mão e punho ESQUERDOS."
        )
    elif laterality == "B":
        warnings.append(
            "DICOM indica exame bilateral (2 mãos). Modo 2 mãos ativado — escolha Metade esq., Metade dir. ou Recortar área acima."
        )
    elif img_u8.shape[1] / max(1, img_u8.shape[0]) >= 1.15:
        warnings.append(
            "Radiografia em formato largo (possível exame com 2 mãos). Modo 2 mãos ativado — ajuste em Lateralidade se for mão única."
        )

    if age_months is not None and age_months > 240:
        warnings.append(
            f"Idade cronológica extraída ({age_months / 12:.1f} anos) está acima da faixa pediátrica do atlas de Greulich & Pyle."
        )

    ts_uid = getattr(getattr(ds, "file_meta", None), "TransferSyntaxUID", None)
    ts_name = getattr(ts_uid, "name", str(ts_uid)) if ts_uid else None

    meta = RadiographMetadata(
        input_type="DICOM",
        sex=sex,
        chronological_age_months=age_months,
        laterality=laterality,
        modality=str(getattr(ds, "Modality", "") or "") or None,
        photometric_interpretation=photometric or None,
        transfer_syntax=ts_name,
        bits_stored=int(getattr(ds, "BitsStored", 0)) or None,
        width=int(img_u8.shape[1]),
        height=int(img_u8.shape[0]),
        inverted_monochrome1=inverted_m1,
        phi_stripped=True,
        warnings=warnings,
    )
    return img_u8, meta


def _load_standard_image(raw_bytes: bytes, force_invert: bool = False) -> Tuple[np.ndarray, RadiographMetadata]:
    np_buf = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(np_buf, cv2.IMREAD_GRAYSCALE)
    if img is None:
        try:
            pil_img = Image.open(io.BytesIO(raw_bytes)).convert("L")
            img = np.array(pil_img, dtype=np.uint8)
        except Exception as exc:
            raise ValueError(f"Formato de imagem não reconhecido: {exc}") from exc

    if force_invert:
        img = 255 - img

    warnings = [
        "Imagem enviada em formato comum (não-DICOM). Verifique se não há dados de paciente nas bordas e informe sexo e idade cronológica manualmente."
    ]
    meta = RadiographMetadata(
        input_type="IMAGE",
        width=int(img.shape[1]),
        height=int(img.shape[0]),
        phi_stripped=True,
        warnings=warnings,
    )
    return img, meta
