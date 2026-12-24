"""Gera o app de desktop (macOS .app ou Windows .exe) com PyInstaller.

Uso (dentro do ambiente com `pip install -r requirements-desktop.txt`):
    python scripts/download_models.py   # 1 vez, com internet (se a pasta models/ ainda não existir)
    python scripts/build_app.py

Saída: dist/BoneAge IO/  (Windows)  ou  dist/BoneAge IO.app  (macOS)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    sep = os.pathsep
    for needed in (
        ROOT / "models" / "bone-age" / "model.safetensors",
        ROOT / "models" / "bone-age-crop" / "model.safetensors",
    ):
        if not needed.exists():
            sys.exit(f"Modelo ausente: {needed}\nRode antes: python scripts/download_models.py")

    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", "BoneAge IO",
        f"--add-data=app/static{sep}app/static",
        f"--add-data=models{sep}models",
        "--collect-all", "torchvision",
        "--collect-submodules", "timm.models",
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "pydicom",
        "--collect-all", "pylibjpeg", "--collect-all", "libjpeg", "--collect-all", "openjpeg",
        "--copy-metadata", "pylibjpeg", "--copy-metadata", "pylibjpeg-libjpeg", "--copy-metadata", "pylibjpeg-openjpeg",
        "--hidden-import", "multipart", "--hidden-import", "python_multipart",
    ]

    if sys.platform == "darwin":
        icns = ROOT / "assets" / "icon.icns"
        if icns.exists():
            cmd += ["--icon", str(icns)]
        cmd += ["--osx-bundle-identifier", "br.boneageio.app"]
    elif sys.platform == "win32":
        ico = ROOT / "assets" / "icon.ico"
        if ico.exists():
            cmd += ["--icon", str(ico)]
        cmd += [
            "--collect-all", "webview",
            "--collect-all", "clr_loader",
            "--collect-all", "pythonnet",
        ]

    for mod in (
        "transformers", "albumentations", "albucore", "skimage", "scipy",
        "matplotlib", "tkinter", "pandas", "IPython",
    ):
        cmd += ["--exclude-module", mod]
    cmd.append("desktop.py")

    print(" ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
