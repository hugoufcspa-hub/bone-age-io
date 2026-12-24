"""Adiciona LEIA-ME.txt e compacta dist/BoneAge IO em BoneAgeIO-Windows.zip."""

from __future__ import annotations

import shutil
from pathlib import Path

README = """BoneAge IO — Idade Óssea (Greulich & Pyle) — Windows 10/11

COMO USAR
1. Extraia TODA a pasta "BoneAge IO" para o seu computador (ex.: C:\\BoneAge IO).
2. Dê duplo clique em "BoneAge IO.exe".
   (Se o Windows SmartScreen mostrar alerta na 1ª execução, clique em
   "Mais informações" > "Executar assim mesmo".)
3. Arraste qualquer arquivo DICOM (.dcm) para a janela — o laudo é gerado na hora.
4. Para exames com 2 mãos juntas, selecione "2 mãos" em Lateralidade (no topo).

100% OFFLINE E PRIVADO
- Não precisa instalar Python nem ter internet; os modelos de IA já estão embutidos.
- Nenhuma radiografia ou dado de paciente sai do seu computador.

AVISO CLÍNICO
Ferramenta de apoio diagnóstico (pré-laudo). Não substitui a revisão médica
(fraturas, displasias, mineralização) e não possui registro na ANVISA.
"""


def main() -> None:
    dist_app = Path("dist/BoneAge IO")
    if not dist_app.exists():
        raise SystemExit(f"Pasta não encontrada: {dist_app}")
    (dist_app / "LEIA-ME.txt").write_text(README, encoding="utf-8")
    shutil.make_archive("BoneAgeIO-Windows", "zip", root_dir="dist", base_dir="BoneAge IO")
    out = Path("BoneAgeIO-Windows.zip")
    print(f"ZIP gerado: {out} ({out.stat().st_size / (1024 * 1024):.1f} MB)")


if __name__ == "__main__":
    main()
