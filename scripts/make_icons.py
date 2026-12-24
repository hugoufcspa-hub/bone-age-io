"""Gera ícones nativos do BoneAge IO (assets/icon.icns para macOS e assets/icon.ico para Windows)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)


def render_icon(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fundo arredondado escuro radiológico
    pad = int(size * 0.06)
    r = int(size * 0.22)
    draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=r, fill=(11, 15, 23, 255))

    # Borda sutil ciano
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=r,
        outline=(56, 189, 248, 130),
        width=max(2, size // 64),
    )

    # Emblema central gradiente ciano -> teal
    box_pad = int(size * 0.16)
    inner_r = int(size * 0.16)
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    span = max(1, (size - 2 * box_pad))
    for y in range(box_pad, size - box_pad):
        t = (y - box_pad) / span
        c_r = int(14 + (20 - 14) * t)
        c_g = int(165 + (184 - 165) * t)
        c_b = int(233 + (166 - 233) * t)
        gdraw.line([(box_pad, y), (size - box_pad, y)], fill=(c_r, c_g, c_b, 255))

    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([box_pad, box_pad, size - box_pad, size - box_pad], radius=inner_r, fill=255)
    img.paste(grad, (0, 0), mask)

    # Letras "IO" em destaque
    draw = ImageDraw.Draw(img)
    font = None
    for fpath in (
        "/System/Library/Fonts/SFNSRounded.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(fpath).exists():
            try:
                font = ImageFont.truetype(fpath, int(size * 0.40))
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()

    text = "IO"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (size - tw) / 2 - bbox[0]
    ty = (size - th) / 2 - bbox[1]
    draw.text((tx, ty), text, fill=(6, 19, 31, 255), font=font)
    return img


def main() -> None:
    base = render_icon(1024)
    base.save(ASSETS / "icon_1024.png")

    # Windows .ico (multi-resolução)
    base.save(
        ASSETS / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("Criado:", ASSETS / "icon.ico")

    # macOS .icns via iconutil
    if sys.platform == "darwin" and shutil.which("iconutil"):
        iconset = ASSETS / "BoneAgeIO.iconset"
        if iconset.exists():
            shutil.rmtree(iconset)
        iconset.mkdir()
        specs = [
            (16, "icon_16x16.png"),
            (32, "icon_16x16@2x.png"),
            (32, "icon_32x32.png"),
            (64, "icon_32x32@2x.png"),
            (128, "icon_128x128.png"),
            (256, "icon_128x128@2x.png"),
            (256, "icon_256x256.png"),
            (512, "icon_256x256@2x.png"),
            (512, "icon_512x512.png"),
            (1024, "icon_512x512@2x.png"),
        ]
        for sz, name in specs:
            base.resize((sz, sz), Image.Resampling.LANCZOS).save(iconset / name)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "icon.icns")], check=True)
        shutil.rmtree(iconset)
        print("Criado:", ASSETS / "icon.icns")


if __name__ == "__main__":
    main()
