"""Exporta os pesos Greulich & Pyle (Apache-2.0) para a pasta `models/` (rodar 1 vez, com internet).

Só é necessário ao montar o projeto do zero; o app empacotado já leva os modelos embutidos.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from huggingface_hub import hf_hub_download  # noqa: E402  (dependência apenas de desenvolvimento)

FILES = {
    "ianpan/bone-age": ("bone-age", ["model.safetensors", "config.json", "ref_img.png"]),
    "ianpan/bone-age-crop": ("bone-age-crop", ["model.safetensors", "config.json"]),
}


def main() -> None:
    for repo, (folder, names) in FILES.items():
        dest = ROOT / "models" / folder
        dest.mkdir(parents=True, exist_ok=True)
        for name in names:
            if (dest / name).exists():
                print(f"[ok] {folder}/{name} já existe")
                continue
            print(f"Baixando {repo}/{name} ...")
            path = hf_hub_download(repo_id=repo, filename=name)
            shutil.copyfile(path, dest / name)
    print("Modelos prontos em", ROOT / "models")


if __name__ == "__main__":
    main()
