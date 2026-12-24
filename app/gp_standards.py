"""Tabelas normativas de Greulich & Pyle (1959, 2ª ed. — Brush Foundation Study)."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional

# Placas padrão do Atlas Radiográfico de Greulich & Pyle (2ª ed., 1959) em meses
GP_ATLAS_PLATES_MONTHS: dict[str, list[int]] = {
    "M": [
        0, 3, 6, 9, 12, 15, 18, 24, 30, 32, 36, 42, 48, 54, 60,
        72, 84, 96, 108, 120, 132, 138, 150, 156, 162, 168, 180,
        192, 204, 216, 228,
    ],
    "F": [
        0, 3, 6, 9, 12, 15, 18, 24, 30, 36, 42, 50, 60, 69, 82,
        94, 106, 120, 132, 144, 156, 162, 168, 180, 192, 204, 216,
    ],
}

# Tabelas 1 e 2 (Brush Foundation Study — Greulich & Pyle, 1959)
# Mapeamento: idade cronológica (meses) -> desvio-padrão da idade óssea (meses)
BRUSH_SD_TABLE_MONTHS: dict[str, list[tuple[float, float]]] = {
    "M": [
        (3.0, 0.69),
        (6.0, 1.13),
        (9.0, 1.43),
        (12.0, 1.97),
        (18.0, 3.52),
        (24.0, 3.92),
        (30.0, 4.52),
        (36.0, 5.08),
        (42.0, 5.40),
        (48.0, 6.66),
        (54.0, 8.36),
        (60.0, 8.79),
        (72.0, 9.17),
        (84.0, 8.91),
        (96.0, 9.10),
        (108.0, 9.00),
        (120.0, 9.79),
        (132.0, 10.09),
        (144.0, 10.38),
        (156.0, 10.44),
        (168.0, 10.72),
        (180.0, 11.32),
        (192.0, 12.86),
        (204.0, 13.05),
    ],
    "F": [
        (3.0, 0.72),
        (6.0, 1.16),
        (9.0, 1.36),
        (12.0, 1.77),
        (18.0, 3.49),
        (24.0, 4.64),
        (36.0, 5.97),
        (48.0, 8.98),
        (60.0, 11.65),
        (72.0, 10.23),
        (84.0, 9.64),
        (96.0, 10.23),
        (108.0, 10.74),
        (120.0, 11.73),
        (132.0, 11.94),
        (144.0, 10.24),
        (156.0, 10.67),
        (168.0, 11.30),
        (180.0, 9.23),
        (192.0, 7.31),
    ],
}


def format_age_pt(months: float, round_to_month: bool = True) -> str:
    """Formata idade em meses para português clínico (ex.: '8 anos e 10 meses')."""
    if months < 0:
        months = 0.0
    if round_to_month:
        total = int(round(months))
    else:
        total = int(months)

    if total == 0:
        if months < 0.5:
            return "recém-nascido (0 meses)"
        return "1 mês"

    years = total // 12
    rem_months = total % 12

    parts = []
    if years == 1:
        parts.append("1 ano")
    elif years > 1:
        parts.append(f"{years} anos")

    if rem_months == 1:
        parts.append("1 mês")
    elif rem_months > 1:
        parts.append(f"{rem_months} meses")

    return " e ".join(parts)


def format_diff_pt(diff_months: float) -> str:
    """Formata diferença (idade óssea - idade cronológica) com sinal legível."""
    rounded = round(diff_months, 1)
    if abs(rounded) < 0.5:
        return "0 meses (compatível)"
    sign = "+" if rounded > 0 else "-"
    abs_m = abs(rounded)
    if abs_m >= 12.0:
        years = int(round(abs_m)) // 12
        rem = int(round(abs_m)) % 12
        y_str = f"{years} ano" if years == 1 else f"{years} anos"
        if rem == 0:
            human = y_str
        else:
            m_str = "1 mês" if rem == 1 else f"{rem} meses"
            human = f"{y_str} e {m_str}"
        return f"{sign}{abs_m:.1f} meses ({sign}{human})"
    return f"{sign}{abs_m:.1f} meses"


def get_closest_atlas_plates(bone_age_months: float, sex: str) -> list[dict]:
    """Retorna as 2 placas padrão mais próximas do Atlas de Greulich & Pyle."""
    sex_key = "F" if sex.upper().startswith("F") else "M"
    plates = GP_ATLAS_PLATES_MONTHS[sex_key]
    ordered = sorted(plates, key=lambda p: abs(p - bone_age_months))
    top2 = ordered[:2]
    return [
        {
            "months": int(p),
            "label": format_age_pt(float(p)),
            "distance_months": round(abs(bone_age_months - p), 1),
        }
        for p in top2
    ]


def interpolate_brush_sd(chronological_age_months: float, sex: str) -> tuple[float, Optional[str]]:
    """
    Interpola linearmente o desvio-padrão (DP) em meses segundo as tabelas da
    Brush Foundation (Greulich & Pyle, 1959) para idade cronológica e sexo.
    """
    sex_key = "F" if sex.upper().startswith("F") else "M"
    table = BRUSH_SD_TABLE_MONTHS[sex_key]

    age = float(chronological_age_months)
    note: Optional[str] = None

    if age <= table[0][0]:
        if age < table[0][0]:
            note = (
                f"Idade cronológica abaixo do limite inferior da tabela Brush Foundation "
                f"({int(table[0][0])} meses); utilizado DP de referência de {int(table[0][0])} meses."
            )
        return table[0][1], note

    if age >= table[-1][0]:
        if age > table[-1][0]:
            max_y = int(table[-1][0] // 12)
            note = (
                f"Idade cronológica acima do limite superior da tabela normativa Brush Foundation "
                f"({max_y} anos para o sexo {'feminino' if sex_key == 'F' else 'masculino'}); "
                f"interpretar com cautela pela proximidade da maturidade esquelética adulta."
            )
        return table[-1][1], note

    for i in range(len(table) - 1):
        a0, sd0 = table[i]
        a1, sd1 = table[i + 1]
        if a0 <= age <= a1:
            t = (age - a0) / (a1 - a0)
            sd = sd0 + t * (sd1 - sd0)
            return round(sd, 2), None

    return table[-1][1], None


@dataclass
class ClinicalAssessment:
    sex: str
    bone_age_months: float
    bone_age_formatted: str
    closest_plates: list[dict]
    chronological_age_months: Optional[float]
    chronological_age_formatted: Optional[str]
    diff_months: Optional[float]
    diff_formatted: Optional[str]
    sd_months: Optional[float]
    z_score: Optional[float]
    normal_min_months: Optional[float]
    normal_max_months: Optional[float]
    normal_range_formatted: Optional[str]
    classification: str  # "normal", "advanced", "delayed", "unknown"
    classification_label: str
    classification_detail: str
    table_note: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate_clinical_status(
    bone_age_months: float,
    sex: str,
    chronological_age_months: Optional[float] = None,
) -> ClinicalAssessment:
    sex_key = "F" if sex.upper().startswith("F") else "M"
    closest_plates = get_closest_atlas_plates(bone_age_months, sex_key)
    bone_fmt = format_age_pt(bone_age_months)

    if chronological_age_months is None:
        return ClinicalAssessment(
            sex=sex_key,
            bone_age_months=round(bone_age_months, 2),
            bone_age_formatted=bone_fmt,
            closest_plates=closest_plates,
            chronological_age_months=None,
            chronological_age_formatted=None,
            diff_months=None,
            diff_formatted=None,
            sd_months=None,
            z_score=None,
            normal_min_months=None,
            normal_max_months=None,
            normal_range_formatted=None,
            classification="unknown",
            classification_label="Idade cronológica não informada",
            classification_detail="Informe a idade cronológica para cálculo automático de desvio-padrão (±2 DP) e Z-score.",
            table_note=None,
        )

    ca = float(chronological_age_months)
    sd, table_note = interpolate_brush_sd(ca, sex_key)
    diff = bone_age_months - ca
    z = diff / sd if sd > 0 else 0.0
    norm_min = max(0.0, ca - 2.0 * sd)
    norm_max = ca + 2.0 * sd

    if z > 2.0:
        classification = "advanced"
        label = "Idade óssea adiantada (> +2 DP)"
        detail = (
            f"Idade óssea acima do limite superior da normalidade para a idade cronológica "
            f"(+{abs(diff):.1f} meses; Z = +{z:.2f} DP)."
        )
    elif z < -2.0:
        classification = "delayed"
        label = "Idade óssea atrasada (< -2 DP)"
        detail = (
            f"Idade óssea abaixo do limite inferior da normalidade para a idade cronológica "
            f"(-{abs(diff):.1f} meses; Z = {z:.2f} DP)."
        )
    else:
        classification = "normal"
        if z > 1.0:
            label = "Compatível / dentro da normalidade (entre +1 e +2 DP)"
            detail = (
                f"Dentro dos limites da normalidade (±2 DP), situando-se na faixa superior "
                f"(+{abs(diff):.1f} meses; Z = +{z:.2f} DP)."
            )
        elif z < -1.0:
            label = "Compatível / dentro da normalidade (entre -1 e -2 DP)"
            detail = (
                f"Dentro dos limites da normalidade (±2 DP), situando-se na faixa inferior "
                f"(-{abs(diff):.1f} meses; Z = {z:.2f} DP)."
            )
        else:
            label = "Compatível com a idade cronológica (±2 DP)"
            detail = (
                f"Dentro dos limites esperados da normalidade para a idade cronológica e sexo "
                f"(Z = {z:+.2f} DP)."
            )

    return ClinicalAssessment(
        sex=sex_key,
        bone_age_months=round(bone_age_months, 2),
        bone_age_formatted=bone_fmt,
        closest_plates=closest_plates,
        chronological_age_months=round(ca, 2),
        chronological_age_formatted=format_age_pt(ca),
        diff_months=round(diff, 2),
        diff_formatted=format_diff_pt(diff),
        sd_months=round(sd, 2),
        z_score=round(z, 2),
        normal_min_months=round(norm_min, 1),
        normal_max_months=round(norm_max, 1),
        normal_range_formatted=f"{format_age_pt(norm_min)} a {format_age_pt(norm_max)}",
        classification=classification,
        classification_label=label,
        classification_detail=detail,
        table_note=table_note,
    )
