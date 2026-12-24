"""Configurações centrais do BoneAge IO (execução 100% local e offline)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))

if FROZEN:
    # App empacotado (PyInstaller): recursos somente-leitura dentro do pacote,
    # dados do usuário numa pasta gravável do perfil do usuário.
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    if sys.platform == "win32":
        USER_DIR = Path(os.environ.get("APPDATA", Path.home())) / "BoneAgeIO"
    elif sys.platform == "darwin":
        USER_DIR = Path.home() / "Library" / "Application Support" / "BoneAgeIO"
    else:
        USER_DIR = Path.home() / ".boneage-gp"
else:
    RESOURCE_DIR = Path(__file__).resolve().parent.parent
    USER_DIR = RESOURCE_DIR

BASE_DIR = RESOURCE_DIR
DATA_DIR = USER_DIR / "data"
try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

DB_PATH = DATA_DIR / "benchmark.db"

# Pesos embutidos (Apache-2.0 — Ian Pan, RSNA Pediatric Bone Age, MAE 4,16 meses)
MODELS_DIR = RESOURCE_DIR / "models"
BONE_AGE_DIR = MODELS_DIR / "bone-age"
CROP_MODEL_DIR = MODELS_DIR / "bone-age-crop"
BONE_AGE_REPO = "ianpan/bone-age"
CROP_MODEL_REPO = "ianpan/bone-age-crop"

# Bind estritamente local por padrão (privacidade / LGPD)
HOST = os.getenv("BONEAGE_HOST", "127.0.0.1")
PORT = int(os.getenv("BONEAGE_PORT", "8765"))
