"""Servidor FastAPI local do BoneAge IO (execução 100% em 127.0.0.1)."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Optional

import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.ai_engine import engine
from app.database import (
    compute_benchmark_stats,
    delete_validation,
    export_validations_csv,
    init_db,
    list_validations,
    save_validation,
    update_manual_reading,
)
from app.dicom_utils import load_radiograph
from app.gp_standards import evaluate_clinical_status
from app.report_generator import generate_reports

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="BoneAge IO — IA para Idade Óssea (Greulich & Pyle)",
    version="1.0.0",
    description="Aplicação 100% local para leitura, pré-laudo e validação clínica de idade óssea.",
)


@app.on_event("startup")
def _on_startup() -> None:
    init_db()


@app.get("/api/status")
def api_status() -> dict:
    return {"ok": True, "engine": engine.status()}


@app.post("/api/warmup")
def api_warmup() -> dict:
    try:
        engine.ensure_loaded()
        return {"ok": True, "engine": engine.status()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha ao carregar modelos: {exc}") from exc


@app.post("/api/inspect")
async def api_inspect(
    file: UploadFile = File(...),
    force_invert: bool = Form(False),
) -> dict:
    """
    Lê DICOM ou imagem em memória (sem salvar PHI) e retorna metadados clínicos
    + preview da radiografia antes mesmo da inferência (útil para Modo Cego e recorte manual).
    """
    raw = await file.read()
    try:
        img_u8, meta = load_radiograph(raw, filename=file.filename or "", force_invert=force_invert)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    h, w = img_u8.shape[:2]
    scale = min(1.0, 1024.0 / max(h, w))
    preview = (
        cv2.resize(img_u8, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        if scale < 1.0
        else img_u8
    )
    ok, buf = cv2.imencode(".png", preview)
    if not ok:
        raise HTTPException(status_code=500, detail="Falha ao gerar pré-visualização.")
    preview_b64 = base64.b64encode(buf.tobytes()).decode("ascii")

    return {
        "metadata": meta.to_dict(),
        "preview_b64": preview_b64,
    }


@app.post("/api/analyze")
async def api_analyze(
    file: UploadFile = File(...),
    sex: Optional[str] = Form(None),
    chronological_age_months: Optional[float] = Form(None),
    laterality: Optional[str] = Form(None),
    hand_region: str = Form("full"),
    force_invert: bool = Form(False),
    use_histogram_matching: bool = Form(True),
    generate_heatmap: bool = Form(True),
    include_normal_morphology: bool = Form(False),
    additional_findings: str = Form(""),
    crop_x: Optional[float] = Form(None),
    crop_y: Optional[float] = Form(None),
    crop_w: Optional[float] = Form(None),
    crop_h: Optional[float] = Form(None),
) -> dict:
    raw = await file.read()
    try:
        img_u8, meta = load_radiograph(raw, filename=file.filename or "", force_invert=force_invert)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    resolved_sex = (sex or meta.sex or "").strip().upper()
    if resolved_sex not in ("M", "F"):
        raise HTTPException(
            status_code=422,
            detail="Sexo biológico não encontrado no arquivo. Selecione Masculino (M) ou Feminino (F).",
        )

    resolved_ca = chronological_age_months
    if resolved_ca is None:
        resolved_ca = meta.chronological_age_months

    resolved_lat = (laterality or meta.laterality or "L").strip().upper()
    if resolved_lat not in ("L", "R"):
        resolved_lat = "L"

    manual_crop = None
    if all(v is not None for v in (crop_x, crop_y, crop_w, crop_h)):
        if crop_w > 0.05 and crop_h > 0.05:
            manual_crop = (float(crop_x), float(crop_y), float(crop_w), float(crop_h))

    try:
        inference = engine.predict(
            img_u8,
            resolved_sex,
            laterality=resolved_lat,
            hand_region=hand_region,
            manual_crop_norm=manual_crop,
            use_histogram_matching=use_histogram_matching,
            generate_heatmap=generate_heatmap,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erro durante a inferência da IA: {exc}") from exc

    assessment = evaluate_clinical_status(
        bone_age_months=inference.bone_age_months,
        sex=resolved_sex,
        chronological_age_months=resolved_ca,
    )
    reports = generate_reports(
        assessment,
        laterality=resolved_lat,
        include_normal_morphology=include_normal_morphology,
        additional_findings=additional_findings,
    )

    return {
        "metadata": meta.to_dict(),
        "inference": inference.to_dict(),
        "assessment": assessment.to_dict(),
        "reports": reports,
    }


class RegenerateReportRequest(BaseModel):
    bone_age_months: float = Field(..., ge=0.0, le=260.0)
    sex: str = Field(..., pattern="^[MFmf]$")
    chronological_age_months: Optional[float] = Field(None, ge=0.0, le=300.0)
    laterality: str = Field("L", pattern="^[LRlr]$")
    include_normal_morphology: bool = False
    additional_findings: str = ""


@app.post("/api/report/regenerate")
def api_regenerate_report(payload: RegenerateReportRequest) -> dict:
    """Permite recalcular desvio-padrão e atualizar o texto do laudo instantaneamente ao editar achados/idade."""
    assessment = evaluate_clinical_status(
        bone_age_months=payload.bone_age_months,
        sex=payload.sex.upper(),
        chronological_age_months=payload.chronological_age_months,
    )
    reports = generate_reports(
        assessment,
        laterality=payload.laterality.upper(),
        include_normal_morphology=payload.include_normal_morphology,
        additional_findings=payload.additional_findings,
    )
    return {
        "assessment": assessment.to_dict(),
        "reports": reports,
    }


class ValidationCreateRequest(BaseModel):
    case_code: Optional[str] = None
    sex: str = Field(..., pattern="^[MFmf]$")
    chronological_age_months: Optional[float] = Field(None, ge=0.0, le=300.0)
    ai_bone_age_months: float = Field(..., ge=0.0, le=260.0)
    ai_fold_std_months: Optional[float] = None
    manual_bone_age_months: Optional[float] = Field(None, ge=0.0, le=260.0)
    blind_mode: bool = False
    laterality: str = "L"
    input_type: str = "DICOM"
    notes: str = ""


class ValidationUpdateManualRequest(BaseModel):
    manual_bone_age_months: float = Field(..., ge=0.0, le=260.0)
    notes: Optional[str] = None


@app.post("/api/validations")
def api_create_validation(payload: ValidationCreateRequest) -> dict:
    sex_u = payload.sex.upper()
    ai_eval = evaluate_clinical_status(payload.ai_bone_age_months, sex_u, payload.chronological_age_months)
    man_class = "unknown"
    if payload.manual_bone_age_months is not None:
        man_eval = evaluate_clinical_status(
            payload.manual_bone_age_months, sex_u, payload.chronological_age_months
        )
        man_class = man_eval.classification

    record = save_validation(
        case_code=payload.case_code,
        sex=sex_u,
        chronological_age_months=payload.chronological_age_months,
        ai_bone_age_months=payload.ai_bone_age_months,
        ai_fold_std_months=payload.ai_fold_std_months,
        manual_bone_age_months=payload.manual_bone_age_months,
        blind_mode=payload.blind_mode,
        laterality=payload.laterality.upper(),
        input_type=payload.input_type.upper(),
        ai_classification=ai_eval.classification,
        manual_classification=man_class,
        notes=payload.notes,
    )
    return {"ok": True, "record": record, "stats": compute_benchmark_stats()}


@app.get("/api/validations")
def api_list_validations(limit: int = 500) -> dict:
    return {
        "items": list_validations(limit=limit),
        "stats": compute_benchmark_stats(),
    }


@app.patch("/api/validations/{validation_id}")
def api_update_validation(validation_id: int, payload: ValidationUpdateManualRequest) -> dict:
    items = list_validations(limit=10000)
    target = next((x for x in items if x["id"] == validation_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Registro não encontrado.")
    man_eval = evaluate_clinical_status(
        payload.manual_bone_age_months,
        target["sex"],
        target["chronological_age_months"],
    )
    updated = update_manual_reading(
        validation_id,
        payload.manual_bone_age_months,
        manual_classification=man_eval.classification,
        notes=payload.notes,
    )
    return {"ok": True, "record": updated, "stats": compute_benchmark_stats()}


@app.delete("/api/validations/{validation_id}")
def api_delete_validation(validation_id: int) -> dict:
    deleted = delete_validation(validation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Registro não encontrado.")
    return {"ok": True, "stats": compute_benchmark_stats()}


@app.get("/api/validations/export.csv")
def api_export_csv() -> PlainTextResponse:
    csv_text = export_validations_csv()
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="validacao_idade_ossea_gp.csv"'},
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(
        str(STATIC_DIR / "index.html"),
        headers={"Cache-Control": "no-store"},
    )
