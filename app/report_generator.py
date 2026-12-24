"""Gerador de laudo estruturado de referência (Greulich & Pyle, 1959 — padrão brasileiro)."""

from __future__ import annotations

from typing import Optional

from app.gp_standards import ClinicalAssessment, format_age_pt


def _fmt_pt_num(val: float, decimals: int = 1, signed: bool = False) -> str:
    fmt = f"{val:+.{decimals}f}" if signed else f"{val:.{decimals}f}"
    return fmt.replace(".", ",")


def generate_reports(
    assessment: ClinicalAssessment,
    *,
    laterality: str = "L",
    include_normal_morphology: bool = False,
    additional_findings: str = "",
) -> dict[str, str]:
    """
    Gera duas versões validadas de pré-laudo de idade óssea:
      - 'estruturado': laudo radiológico completo estruturado (referência CBR / Greulich & Pyle)
      - 'conciso': versão objetiva pronta para colar no prontuário/RIS (ex.: Tasy)
    """
    sex_adj = "feminino" if assessment.sex == "F" else "masculino"

    if laterality == "R":
        lado_titulo = "MÃO E PUNHO DIREITOS"
        lado_texto = "mão e punho direitos"
        lado_obs = (
            "Nota técnica: exame realizado à direita; ressalta-se que o padrão normativo de "
            "Greulich & Pyle foi estabelecido originalmente para a mão e o punho esquerdos."
        )
    else:
        lado_titulo = "MÃO E PUNHO ESQUERDOS"
        lado_texto = "mão e punho esquerdos"
        lado_obs = ""

    plate1 = assessment.closest_plates[0]
    plate2 = assessment.closest_plates[1] if len(assessment.closest_plates) > 1 else None

    # Se estiver praticamente intermediária entre duas placas padrão, descreve a transição
    if plate2 and plate1["distance_months"] >= 2.5 and abs(plate2["distance_months"] - plate1["distance_months"]) <= 4.0:
        ordered_pair = sorted([plate1, plate2], key=lambda p: p["months"])
        atlas_desc = (
            f"padrão de maturação esquelética intermediário entre as placas de "
            f"{ordered_pair[0]['label']} e {ordered_pair[1]['label']} "
            f"(estimativa pontual de {assessment.bone_age_formatted})"
        )
    elif plate1["label"] == assessment.bone_age_formatted:
        atlas_desc = (
            f"padrão de maturação esquelética compatível com a placa padrão de "
            f"{plate1['label']}"
        )
    else:
        atlas_desc = (
            f"padrão de maturação esquelética mais compatível com a placa padrão de "
            f"{plate1['label']} (estimativa pontual de {assessment.bone_age_formatted})"
        )

    achados_linhas = [
        (
            f"Análise comparativa dos centros de ossificação dos ossos do carpo, metacarpos, "
            f"falanges e epífises distais do rádio e da ulna evidencia {atlas_desc} do Atlas "
            f"de Greulich & Pyle para o sexo {sex_adj}."
        )
    ]

    if include_normal_morphology:
        achados_linhas.append(
            "Estrutura, mineralização e morfologia ósseas preservadas para a faixa etária, "
            "sem evidência de lesões ósseas focais, linhas de fratura ou alterações displásicas evidentes ao método."
        )

    extra = (additional_findings or "").strip()
    if extra:
        achados_linhas.append(extra)

    if lado_obs:
        achados_linhas.append(lado_obs)

    # Conclusão / correlação com idade cronológica e DP (Brush Foundation)
    conclusao_linhas = [
        f"- Idade óssea estimada (Greulich & Pyle): {assessment.bone_age_formatted} ({_fmt_pt_num(assessment.bone_age_months, 1)} meses)."
    ]

    if assessment.chronological_age_months is not None and assessment.sd_months is not None:
        ca_fmt = assessment.chronological_age_formatted
        sd_val = assessment.sd_months
        z_val = assessment.z_score
        diff_abs = abs(assessment.diff_months or 0.0)

        conclusao_linhas.append(
            f"- Idade cronológica: {ca_fmt} ({_fmt_pt_num(assessment.chronological_age_months, 1)} meses)."
        )

        if assessment.classification == "normal":
            if z_val is not None and z_val > 1.0:
                status_frase = (
                    f"Idade óssea dentro dos limites da normalidade para a idade cronológica "
                    f"(±2 desvios-padrão), situando-se na faixa superior (+{_fmt_pt_num(diff_abs, 1)} meses; Z = {_fmt_pt_num(z_val, 2, signed=True)} DP)."
                )
            elif z_val is not None and z_val < -1.0:
                status_frase = (
                    f"Idade óssea dentro dos limites da normalidade para a idade cronológica "
                    f"(±2 desvios-padrão), situando-se na faixa inferior (-{_fmt_pt_num(diff_abs, 1)} meses; Z = {_fmt_pt_num(z_val, 2, signed=True)} DP)."
                )
            else:
                status_frase = (
                    f"Idade óssea compatível com a idade cronológica, dentro dos limites da normalidade "
                    f"(±2 desvios-padrão; Z = {_fmt_pt_num(z_val, 2, signed=True)} DP)."
                )
        elif assessment.classification == "advanced":
            status_frase = (
                f"Idade óssea adiantada em relação à idade cronológica, acima de +2 desvios-padrão "
                f"(adiantamento de {format_age_pt(diff_abs)} / +{_fmt_pt_num(diff_abs, 1)} meses; Z = {_fmt_pt_num(z_val, 2, signed=True)} DP)."
            )
        else:
            status_frase = (
                f"Idade óssea atrasada em relação à idade cronológica, abaixo de -2 desvios-padrão "
                f"(atraso de {format_age_pt(diff_abs)} / -{_fmt_pt_num(diff_abs, 1)} meses; Z = {_fmt_pt_num(z_val, 2, signed=True)} DP)."
            )

        conclusao_linhas.append(f"- Correlação: {status_frase}")
        conclusao_linhas.append(
            f"- Referência normativa (Brush Foundation / Greulich & Pyle): desvio-padrão de "
            f"{_fmt_pt_num(sd_val, 1)} meses para a faixa etária (intervalo de ±2 DP: {assessment.normal_range_formatted})."
        )
        if assessment.table_note:
            conclusao_linhas.append(f"- Observação: {assessment.table_note}")
    else:
        conclusao_linhas.append(
            "- Correlação com a idade cronológica: avaliar em conjunto com a idade cronológica e dados clínicos do paciente."
        )

    estruturado = "\n".join(
        [
            f"RADIOGRAFIA DE {lado_titulo} PARA AVALIAÇÃO DA IDADE ÓSSEA",
            "",
            "TÉCNICA:",
            (
                f"Incidência póstero-anterior (PA) da {lado_texto}, avaliada comparativamente "
                f"aos padrões normativos do Atlas de Desenvolvimento Esquelético da Mão e do Punho "
                f"de Greulich & Pyle (2ª edição, 1959) para o sexo {sex_adj}."
            ),
            "",
            "ACHADOS:",
            *achados_linhas,
            "",
            "CONCLUSÃO:",
            *conclusao_linhas,
        ]
    )

    # Versão concisa pronta para colar no RIS / Tasy
    conciso_partes = [
        f"RADIOGRAFIA DE {lado_titulo} (IDADE ÓSSEA — MÉTODO DE GREULICH & PYLE)",
        "",
        f"Análise da {lado_texto} (sexo {sex_adj}) pelo método de Greulich & Pyle evidencia idade óssea estimada em {assessment.bone_age_formatted} (placa de referência mais próxima: {plate1['label']}).",
    ]
    if include_normal_morphology:
        conciso_partes.append(
            "Demais estruturas ósseas avaliadas com morfologia e mineralização preservadas."
        )
    if extra:
        conciso_partes.append(extra)
    if lado_obs:
        conciso_partes.append(lado_obs)

    if assessment.chronological_age_months is not None and assessment.sd_months is not None:
        conciso_partes.append("")
        if assessment.classification == "normal":
            resumo_status = "compatível com a idade cronológica (dentro de ±2 DP)"
        elif assessment.classification == "advanced":
            resumo_status = "adiantada em relação à idade cronológica (> +2 DP)"
        else:
            resumo_status = "atrasada em relação à idade cronológica (< -2 DP)"
        conciso_partes.append(
            f"Conclusão: Idade óssea estimada em {assessment.bone_age_formatted} "
            f"(idade cronológica: {assessment.chronological_age_formatted}), {resumo_status} "
            f"[DP = {_fmt_pt_num(assessment.sd_months, 1)} meses; Z = {_fmt_pt_num(assessment.z_score, 2, signed=True)} DP; faixa normal: {assessment.normal_range_formatted}]."
        )
    else:
        conciso_partes.append("")
        conciso_partes.append(
            f"Conclusão: Idade óssea estimada em {assessment.bone_age_formatted} pelo método de Greulich & Pyle."
        )

    conciso = "\n".join(conciso_partes)
    return {
        "estruturado": estruturado,
        "conciso": conciso,
    }
