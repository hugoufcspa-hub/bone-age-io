"""Teste automatizado ponta a ponta do BoneAge IO (DICOM, LGPD, IA real, Grad-CAM, laudo e API)."""

from __future__ import annotations

import datetime
import io
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ai_engine import engine
from app.database import compute_benchmark_stats, export_validations_csv, init_db, save_validation
from app.dicom_utils import load_radiograph
from app.gp_standards import evaluate_clinical_status, format_age_pt, interpolate_brush_sd
from app.report_generator import generate_reports


def make_synthetic_dicom_bytes(
    img_u8: np.ndarray,
    *,
    sex: str = "F",
    birth_date: str = "20150101",
    study_date: str = "20240101",
    photometric: str = "MONOCHROME2",
    laterality: str = "L",
    patient_name: str = "PACIENTE^SECRETO^LGPD",
) -> bytes:
    """Cria um arquivo DICOM válido em memória contendo PHI fictícia para testar remoção."""
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    file_meta.MediaStorageSOPInstanceUID = generate_uid()
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    file_meta.ImplementationClassUID = generate_uid()

    ds = FileDataset("test.dcm", {}, file_meta=file_meta, preamble=b"\0" * 128)
    ds.SOPClassUID = file_meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = file_meta.MediaStorageSOPInstanceUID
    ds.PatientName = patient_name
    ds.PatientID = "PRONTUARIO-999999"
    ds.PatientSex = sex
    ds.PatientBirthDate = birth_date
    ds.StudyDate = study_date
    ds.Modality = "CR"
    ds.ImageLaterality = laterality

    arr = img_u8.astype(np.uint16) * 16  # Simula 12-bit PACS (0..4080)
    if photometric == "MONOCHROME1":
        arr = 4095 - arr

    ds.Rows, ds.Columns = arr.shape
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = photometric
    ds.PixelRepresentation = 0
    ds.BitsAllocated = 16
    ds.BitsStored = 12
    ds.HighBit = 11
    ds.PixelData = arr.tobytes()

    buf = io.BytesIO()
    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def test_gp_standards() -> None:
    print("[1/5] Validando tabelas Brush Foundation (Greulich & Pyle 1959)...")
    sd_b_10y, _ = interpolate_brush_sd(120.0, "M")
    assert abs(sd_b_10y - 9.79) < 0.01, f"Esperado 9.79, obtido {sd_b_10y}"
    sd_g_10y, _ = interpolate_brush_sd(120.0, "F")
    assert abs(sd_g_10y - 11.73) < 0.01, f"Esperado 11.73, obtido {sd_g_10y}"

    assert format_age_pt(106.0) == "8 anos e 10 meses"
    assert format_age_pt(12.0) == "1 ano"
    assert format_age_pt(11.8) == "1 ano"

    ev_norm = evaluate_clinical_status(122.0, "M", 120.0)
    assert ev_norm.classification == "normal"

    ev_adv = evaluate_clinical_status(148.0, "M", 120.0)
    assert ev_adv.classification == "advanced"

    ev_del = evaluate_clinical_status(90.0, "M", 120.0)
    assert ev_del.classification == "delayed"
    print("  OK — Tabelas, interpolação, Z-score e formatação clínica validados.")


def fetch_sample_radiograph() -> np.ndarray:
    url = "https://huggingface.co/spaces/ianpan/bone-age-greulich-and-pyle/resolve/main/examples/2639.png"
    sample_path = ROOT / "data" / "sample_hand_rsna_2639.png"
    if not sample_path.exists():
        print("  Baixando radiografia pública de exemplo (RSNA #2639)...")
        urllib.request.urlretrieve(url, str(sample_path))
    img = cv2.imread(str(sample_path), cv2.IMREAD_GRAYSCALE)
    assert img is not None, "Falha ao ler imagem de exemplo."
    return img


def test_dicom_and_phi() -> np.ndarray:
    print("[2/5] Validando leitura DICOM (MONOCHROME1/2, idade cronológica, remoção de PHI)...")
    sample_img = fetch_sample_radiograph()

    dcm_m2 = make_synthetic_dicom_bytes(sample_img, sex="F", birth_date="20140615", study_date="20240615", photometric="MONOCHROME2")
    img2, meta2 = load_radiograph(dcm_m2, filename="exame_teste.dcm")
    assert meta2.input_type == "DICOM"
    assert meta2.sex == "F"
    assert meta2.laterality == "L"
    assert meta2.chronological_age_months is not None and abs(meta2.chronological_age_months - 120.0) < 0.5
    assert "PACIENTE" not in str(meta2.to_dict())
    assert "999999" not in str(meta2.to_dict())

    dcm_m1 = make_synthetic_dicom_bytes(sample_img, sex="F", photometric="MONOCHROME1")
    img1, meta1 = load_radiograph(dcm_m1, filename="exame_m1.dcm")
    assert meta1.inverted_monochrome1 is True
    # Após correção de MONOCHROME1, deve ser praticamente idêntico ao MONOCHROME2
    diff = float(np.mean(np.abs(img1.astype(np.float32) - img2.astype(np.float32))))
    assert diff < 2.0, f"Correção MONOCHROME1 divergiu demais (diff={diff:.2f})"
    print(f"  OK — DICOM 12-bit lido, idade={meta2.chronological_age_months}m, MONOCHROME1 diff={diff:.2f}, PHI zerada.")
    return sample_img


def test_ai_inference_and_report(sample_img: np.ndarray) -> None:
    print("[3/5] Validando inferência real Greulich & Pyle (auto-crop + histogram matching + 3-fold + Grad-CAM)...")
    res = engine.predict(sample_img, "F", use_histogram_matching=True, generate_heatmap=True)
    print(
        f"  Resultado IA (exemplo feminino RSNA #2639): {res.bone_age_months:.1f} meses "
        f"({format_age_pt(res.bone_age_months)}) | Folds={res.fold_predictions_months} "
        f"| DP ensemble={res.ensemble_std_months:.2f}m | Confiança={res.confidence_level} "
        f"| Tempo={res.inference_ms}ms ({res.device})"
    )
    assert 0.0 < res.bone_age_months < 240.0
    assert len(res.fold_predictions_months) == 3
    assert res.heatmap_rgba_b64 is not None and len(res.heatmap_rgba_b64) > 500

    ev = evaluate_clinical_status(res.bone_age_months, "F", chronological_age_months=120.0)
    reports = generate_reports(ev, laterality="L", include_normal_morphology=True)
    assert "GREULICH & PYLE" in reports["estruturado"].upper()
    assert "Brush Foundation" in reports["estruturado"]
    assert "Conclusão:" in reports["conciso"]
    print("  OK — Inferência, Grad-CAM e laudos (estruturado e conciso) validados.")


def test_benchmark_db() -> None:
    print("[4/5] Validando banco SQLite de benchmark (MAE, viés, Bland-Altman, CSV)...")
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "test_bench.db"
        init_db(db)
        save_validation(
            sex="F", chronological_age_months=120, ai_bone_age_months=122.0,
            manual_bone_age_months=120.0, blind_mode=True,
            ai_classification="normal", manual_classification="normal", db_path=db,
        )
        save_validation(
            sex="M", chronological_age_months=96, ai_bone_age_months=92.0,
            manual_bone_age_months=96.0, blind_mode=True,
            ai_classification="normal", manual_classification="normal", db_path=db,
        )
        stats = compute_benchmark_stats(db)
        assert stats["n_compared"] == 2
        assert abs(stats["mae_months"] - 3.0) < 0.01
        assert abs(stats["bias_months"] - (-1.0)) < 0.01
        assert stats["clinical_concordance_pct"] == 100.0
        csv_out = export_validations_csv(db)
        assert "CASO-0001" in csv_out and "CASO-0002" in csv_out
    print("  OK — Estatísticas clínicas (MAE, viés, Bland-Altman, CSV) validadas.")


def test_fastapi_endpoints(sample_img: np.ndarray) -> None:
    print("[5/5] Validando rotas da API FastAPI com DICOM sintético...")
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    r_status = client.get("/api/status")
    assert r_status.status_code == 200 and r_status.json()["ok"] is True

    dcm_bytes = make_synthetic_dicom_bytes(sample_img, sex="F", birth_date="20140101", study_date="20240101")
    r_inspect = client.post("/api/inspect", files={"file": ("hand_test.dcm", dcm_bytes, "application/dicom")})
    assert r_inspect.status_code == 200
    assert r_inspect.json()["metadata"]["sex"] == "F"
    assert "PACIENTE" not in r_inspect.text

    r_analyze = client.post(
        "/api/analyze",
        files={"file": ("hand_test.dcm", dcm_bytes, "application/dicom")},
        data={"generate_heatmap": "true", "use_histogram_matching": "true"},
    )
    assert r_analyze.status_code == 200
    payload = r_analyze.json()
    assert payload["assessment"]["bone_age_months"] > 0
    assert "RADIOGRAFIA DE MÃO E PUNHO ESQUERDOS" in payload["reports"]["estruturado"]
    assert "PACIENTE" not in r_analyze.text

    r_home = client.get("/")
    assert r_home.status_code == 200 and "BoneAge IO" in r_home.text
    print("  OK — Todos os endpoints da API e o frontend responderam corretamente.")


if __name__ == "__main__":
    test_gp_standards()
    img = test_dicom_and_phi()
    test_ai_inference_and_report(img)
    test_benchmark_db()
    test_fastapi_endpoints(img)
    print("\n✅ TODOS OS TESTES PASSARAM COM SUCESSO!")
