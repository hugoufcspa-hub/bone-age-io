"""Teste de fumaça em CI para o executável empacotado (Windows .exe / macOS .app)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import httpx
import numpy as np


def _dump_log() -> None:
    candidates = [
        Path(os.environ.get("APPDATA", Path.home())) / "BoneAgeIO" / "boneage_io.log",
        Path.home() / "Library" / "Application Support" / "BoneAgeIO" / "boneage_io.log",
    ]
    for p in candidates:
        if p.exists():
            print(f"=== LOG INTERNO ({p}) ===", file=sys.stderr)
            print(p.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)


def main() -> int:
    exe_path = Path(sys.argv[1])
    if not exe_path.exists():
        print(f"Executável não encontrado: {exe_path}", file=sys.stderr)
        return 1

    env = os.environ.copy()
    env["BONEAGE_NO_WINDOW"] = "1"
    env["BONEAGE_PORT"] = "8795"

    proc = subprocess.Popen([str(exe_path)], env=env)
    try:
        ready = False
        for i in range(60):
            if proc.poll() is not None:
                print(f"Executável encerrou precocemente com código {proc.returncode}", file=sys.stderr)
                _dump_log()
                return 1
            try:
                r = httpx.get("http://127.0.0.1:8795/api/status", timeout=2.0)
                if r.status_code == 200 and r.json().get("ok"):
                    print(f"Servidor do executável respondeu em {i + 1}s!")
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(1.0)

        if not ready:
            print("Timeout aguardando inicialização do executável.", file=sys.stderr)
            _dump_log()
            return 1

        # 1) Verifica HTML com BoneAge IO e botão 2 mãos
        home = httpx.get("http://127.0.0.1:8795/", timeout=10.0)
        home.raise_for_status()
        assert "BoneAge IO" in home.text, "Título BoneAge IO ausente"
        assert 'data-lat="B">2 mãos</button>' in home.text, "Botão 2 mãos ausente"

        # 2) Testa inferência real + geração de laudo
        img = np.zeros((512, 400), dtype=np.uint8)
        cv2.rectangle(img, (120, 80), (280, 440), 180, -1)
        ok, buf = cv2.imencode(".png", img)
        assert ok
        resp = httpx.post(
            "http://127.0.0.1:8795/api/analyze",
            files={"file": ("smoke.png", buf.tobytes(), "image/png")},
            data={
                "sex": "F",
                "laterality": "L",
                "chronological_age_months": "120",
                "generate_heatmap": "false",
            },
            timeout=90.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        print(
            "SMOKE OK:",
            payload["assessment"]["bone_age_formatted"],
            "| ms:",
            payload["inference"]["inference_ms"],
            "| device:",
            payload["inference"]["device"],
        )
        assert "GREULICH & PYLE" in payload["reports"]["estruturado"].upper()
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
