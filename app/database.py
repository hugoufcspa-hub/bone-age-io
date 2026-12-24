"""Banco SQLite 100% local e anonimizado para benchmark clínico (IA vs. Laudo Manual)."""

from __future__ import annotations

import csv
import io
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import DB_PATH


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS validations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_code TEXT NOT NULL,
                created_at TEXT NOT NULL,
                sex TEXT NOT NULL,
                chronological_age_months REAL,
                ai_bone_age_months REAL NOT NULL,
                ai_fold_std_months REAL,
                manual_bone_age_months REAL,
                blind_mode INTEGER NOT NULL DEFAULT 0,
                laterality TEXT DEFAULT 'L',
                input_type TEXT DEFAULT 'DICOM',
                ai_classification TEXT DEFAULT 'unknown',
                manual_classification TEXT DEFAULT 'unknown',
                notes TEXT DEFAULT ''
            )
            """
        )
        conn.commit()


def _next_case_code(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM validations").fetchone()
    return f"CASO-{(row['max_id'] + 1):04d}"


def save_validation(
    *,
    sex: str,
    ai_bone_age_months: float,
    ai_fold_std_months: Optional[float] = None,
    chronological_age_months: Optional[float] = None,
    manual_bone_age_months: Optional[float] = None,
    blind_mode: bool = False,
    laterality: str = "L",
    input_type: str = "DICOM",
    ai_classification: str = "unknown",
    manual_classification: str = "unknown",
    case_code: Optional[str] = None,
    notes: str = "",
    db_path: Path = DB_PATH,
) -> dict:
    init_db(db_path)
    created_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with _connect(db_path) as conn:
        code = (case_code or "").strip() or _next_case_code(conn)
        cur = conn.execute(
            """
            INSERT INTO validations (
                case_code, created_at, sex, chronological_age_months,
                ai_bone_age_months, ai_fold_std_months, manual_bone_age_months,
                blind_mode, laterality, input_type,
                ai_classification, manual_classification, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                created_at,
                sex.upper(),
                chronological_age_months,
                round(float(ai_bone_age_months), 2),
                round(float(ai_fold_std_months), 2) if ai_fold_std_months is not None else None,
                round(float(manual_bone_age_months), 2) if manual_bone_age_months is not None else None,
                1 if blind_mode else 0,
                laterality or "L",
                input_type or "DICOM",
                ai_classification or "unknown",
                manual_classification or "unknown",
                (notes or "").strip()[:500],
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM validations WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)


def update_manual_reading(
    validation_id: int,
    manual_bone_age_months: float,
    manual_classification: str = "unknown",
    notes: Optional[str] = None,
    db_path: Path = DB_PATH,
) -> Optional[dict]:
    init_db(db_path)
    with _connect(db_path) as conn:
        existing = conn.execute("SELECT * FROM validations WHERE id = ?", (validation_id,)).fetchone()
        if not existing:
            return None
        new_notes = existing["notes"] if notes is None else notes.strip()[:500]
        conn.execute(
            """
            UPDATE validations
            SET manual_bone_age_months = ?, manual_classification = ?, notes = ?
            WHERE id = ?
            """,
            (round(float(manual_bone_age_months), 2), manual_classification, new_notes, validation_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM validations WHERE id = ?", (validation_id,)).fetchone()
        return _row_to_dict(row)


def delete_validation(validation_id: int, db_path: Path = DB_PATH) -> bool:
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM validations WHERE id = ?", (validation_id,))
        conn.commit()
        return cur.rowcount > 0


def list_validations(limit: int = 500, db_path: Path = DB_PATH) -> list[dict]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM validations ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["blind_mode"] = bool(d["blind_mode"])
    if d["manual_bone_age_months"] is not None:
        diff = round(d["ai_bone_age_months"] - d["manual_bone_age_months"], 2)
        d["diff_ai_minus_manual"] = diff
        d["abs_error_months"] = round(abs(diff), 2)
    else:
        d["diff_ai_minus_manual"] = None
        d["abs_error_months"] = None
    return d


def _subset_metrics(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        return {"n": 0, "mae_months": None, "rmse_months": None, "bias_months": None}
    diffs = [r["ai_bone_age_months"] - r["manual_bone_age_months"] for r in rows]
    abs_errs = [abs(d) for d in diffs]
    mae = sum(abs_errs) / n
    rmse = math.sqrt(sum(d * d for d in diffs) / n)
    bias = sum(diffs) / n
    return {
        "n": n,
        "mae_months": round(mae, 2),
        "rmse_months": round(rmse, 2),
        "bias_months": round(bias, 2),
    }


def compute_benchmark_stats(db_path: Path = DB_PATH) -> dict:
    rows = list_validations(limit=10000, db_path=db_path)
    compared = [r for r in rows if r["manual_bone_age_months"] is not None]
    n_total = len(rows)
    n_comp = len(compared)
    n_blind = sum(1 for r in compared if r["blind_mode"])

    if n_comp == 0:
        return {
            "n_total": n_total,
            "n_compared": 0,
            "n_blinded": 0,
            "mae_months": None,
            "rmse_months": None,
            "bias_months": None,
            "sd_diff_months": None,
            "loa_lower_months": None,
            "loa_upper_months": None,
            "within_6m_pct": None,
            "within_12m_pct": None,
            "pearson_r": None,
            "clinical_concordance_pct": None,
            "clinical_concordance_n": 0,
            "by_sex": {"M": _subset_metrics([]), "F": _subset_metrics([])},
            "by_age_band": {},
            "points": [],
        }

    diffs = [r["ai_bone_age_months"] - r["manual_bone_age_months"] for r in compared]
    ai_vals = [r["ai_bone_age_months"] for r in compared]
    man_vals = [r["manual_bone_age_months"] for r in compared]

    mae = sum(abs(d) for d in diffs) / n_comp
    rmse = math.sqrt(sum(d * d for d in diffs) / n_comp)
    bias = sum(diffs) / n_comp

    if n_comp > 1:
        sd_diff = math.sqrt(sum((d - bias) ** 2 for d in diffs) / (n_comp - 1))
    else:
        sd_diff = 0.0

    loa_lower = bias - 1.96 * sd_diff
    loa_upper = bias + 1.96 * sd_diff

    within_6 = 100.0 * sum(1 for d in diffs if abs(d) <= 6.0) / n_comp
    within_12 = 100.0 * sum(1 for d in diffs if abs(d) <= 12.0) / n_comp

    # Correlação de Pearson
    pearson_r = None
    if n_comp >= 2:
        mean_a = sum(ai_vals) / n_comp
        mean_m = sum(man_vals) / n_comp
        num = sum((a - mean_a) * (m - mean_m) for a, m in zip(ai_vals, man_vals))
        den_a = math.sqrt(sum((a - mean_a) ** 2 for a in ai_vals))
        den_m = math.sqrt(sum((m - mean_m) ** 2 for m in man_vals))
        if den_a > 1e-9 and den_m > 1e-9:
            pearson_r = round(num / (den_a * den_m), 4)

    # Concordância diagnóstica (±2 DP)
    class_pairs = [
        r for r in compared
        if r["ai_classification"] in ("normal", "advanced", "delayed")
        and r["manual_classification"] in ("normal", "advanced", "delayed")
    ]
    concordance_pct = None
    if class_pairs:
        matches = sum(1 for r in class_pairs if r["ai_classification"] == r["manual_classification"])
        concordance_pct = round(100.0 * matches / len(class_pairs), 1)

    # Estratificação por faixa etária (usando idade manual como referência)
    bands = {
        "< 5 anos": [r for r in compared if r["manual_bone_age_months"] < 60],
        "5–10 anos": [r for r in compared if 60 <= r["manual_bone_age_months"] < 120],
        "10–15 anos": [r for r in compared if 120 <= r["manual_bone_age_months"] < 180],
        "≥ 15 anos": [r for r in compared if r["manual_bone_age_months"] >= 180],
    }

    points = [
        {
            "id": r["id"],
            "case_code": r["case_code"],
            "sex": r["sex"],
            "ai": r["ai_bone_age_months"],
            "manual": r["manual_bone_age_months"],
            "mean": round((r["ai_bone_age_months"] + r["manual_bone_age_months"]) / 2.0, 2),
            "diff": round(r["ai_bone_age_months"] - r["manual_bone_age_months"], 2),
            "blind_mode": r["blind_mode"],
        }
        for r in reversed(compared)
    ]

    return {
        "n_total": n_total,
        "n_compared": n_comp,
        "n_blinded": n_blind,
        "mae_months": round(mae, 2),
        "rmse_months": round(rmse, 2),
        "bias_months": round(bias, 2),
        "sd_diff_months": round(sd_diff, 2),
        "loa_lower_months": round(loa_lower, 2),
        "loa_upper_months": round(loa_upper, 2),
        "within_6m_pct": round(within_6, 1),
        "within_12m_pct": round(within_12, 1),
        "pearson_r": pearson_r,
        "clinical_concordance_pct": concordance_pct,
        "clinical_concordance_n": len(class_pairs),
        "by_sex": {
            "M": _subset_metrics([r for r in compared if r["sex"] == "M"]),
            "F": _subset_metrics([r for r in compared if r["sex"] == "F"]),
        },
        "by_age_band": {label: _subset_metrics(sub) for label, sub in bands.items()},
        "points": points,
    }


def export_validations_csv(db_path: Path = DB_PATH) -> str:
    rows = list_validations(limit=100000, db_path=db_path)
    buf = io.StringIO()
    # BOM UTF-8 para abrir corretamente com acentos no Excel (Windows/Mac)
    buf.write("\ufeff")
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "Codigo_Caso",
            "Data_Hora",
            "Sexo",
            "Lateralidade",
            "Tipo_Entrada",
            "Idade_Cronologica_Meses",
            "Idade_Ossea_IA_Meses",
            "DP_Ensemble_IA_Meses",
            "Idade_Ossea_Manual_Meses",
            "Diferenca_IA_Menos_Manual_Meses",
            "Erro_Absoluto_Meses",
            "Modo_Cego",
            "Classificacao_IA",
            "Classificacao_Manual",
            "Observacoes",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["case_code"],
                r["created_at"],
                r["sex"],
                r["laterality"],
                r["input_type"],
                r["chronological_age_months"] if r["chronological_age_months"] is not None else "",
                r["ai_bone_age_months"],
                r["ai_fold_std_months"] if r["ai_fold_std_months"] is not None else "",
                r["manual_bone_age_months"] if r["manual_bone_age_months"] is not None else "",
                r["diff_ai_minus_manual"] if r["diff_ai_minus_manual"] is not None else "",
                r["abs_error_months"] if r["abs_error_months"] is not None else "",
                "Sim" if r["blind_mode"] else "Nao",
                r["ai_classification"],
                r["manual_classification"],
                r["notes"],
            ]
        )
    return buf.getvalue()
