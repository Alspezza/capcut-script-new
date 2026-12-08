"""Генерация иконки приложения (нужен Pillow: pip install pillow).

Использование: python assets/generate_icon.py
Создаёт assets/icon.png, assets/icon.ico, assets/icon.icns.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SIZE = 1024


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def make_icon() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Фон с лёгким градиентом.
    bg = Image.new("RGB", (SIZE, SIZE), "#0a1422")
    bg_draw = ImageDraw.Draw(bg)
    for y in range(SIZE):
        t = y / SIZE
        r = int(10 + 8 * t)
        g = int(20 + 14 * t)
        b = int(34 + 26 * t)
        bg_draw.line((0, y, SIZE, y), fill=(r, g, b))
    img.paste(bg, (0, 0), rounded_mask(SIZE, 190))

    # Сетка.
    grid = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid)
    step = 86
    for x in range(step, SIZE, step):
        gdraw.line((x, 120, x, SIZE - 120), fill=(70, 180, 220, 26), width=2)
    for y in range(step, SIZE, step):
        gdraw.line((120, y, SIZE - 120, y), fill=(70, 180, 220, 26), width=2)
    img.alpha_composite(Image.composite(grid, Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0)), rounded_mask(SIZE, 190)))

    # HUD-уголки.
    cyan = (64, 210, 240, 255)
    inset = 195
    arm = 150
    width = 14
    draw = ImageDraw.Draw(img)
    for cx, cy, dx, dy in (
        (inset, inset, 1, 1),
        (SIZE - inset, inset, -1, 1),
        (inset, SIZE - inset, 1, -1),
        (SIZE - inset, SIZE - inset, -1, -1),
    ):
        draw.line((cx, cy, cx + dx * arm, cy), fill=cyan, width=width)
        draw.line((cx, cy, cx, cy + dy * arm), fill=cyan, width=width)
        draw.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(220, 250, 255, 255))

    # Осциллограмма.
    heights = [0.16, 0.30, 0.46, 0.62, 0.80, 0.62, 0.44, 0.26, 0.18, 0.26, 0.46, 0.70, 0.92, 0.72, 0.50, 0.34, 0.22]
    n = len(heights)
    bar_w = 26
    gap = 22
    total = n * bar_w + (n - 1) * gap
    start_x = (SIZE - total) // 2
    center_y = SIZE // 2 + 10
    for i, h in enumerate(heights):
        half = int(h * 250)
        x0 = start_x + i * (bar_w + gap)
        shade = 0.55 + 0.45 * math.sin(i / (n - 1) * math.pi)
        color = (
            int(70 + 40 * shade),
            int(190 + 50 * shade),
            int(235 + 20 * shade),
            255,
        )
        draw.rounded_rectangle(
            (x0, center_y - half, x0 + bar_w, center_y + half),
            radius=bar_w // 2,
            fill=color,
        )

    # Тонкая линия-уровень.
    draw.line((start_x - 20, center_y, start_x + total + 20, center_y), fill=(220, 250, 255, 90), width=3)

    return img


def main() -> int:
    icon = make_icon()
    icon.save(HERE / "icon.png")

    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [icon.resize((s, s), Image.LANCZOS) for s in ico_sizes]
    frames[-1].save(HERE / "icon.ico", format="ICO", sizes=[(s, s) for s in ico_sizes])

    if sys.platform == "darwin" and shutil.which("iconutil"):
        iconset = HERE / "icon.iconset"
        if iconset.exists():
            shutil.rmtree(iconset)
        iconset.mkdir()
        pairs = [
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
        for size, name in pairs:
            icon.resize((size, size), Image.LANCZOS).save(iconset / name)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(HERE / "icon.icns")], check=True)
        shutil.rmtree(iconset)
    print("Готово: icon.png, icon.ico" + (", icon.icns" if (HERE / "icon.icns").exists() else ""))
    return 0


if __name__ == "__main__":
    os.chdir(HERE)
    raise SystemExit(main())
