"""Regenerates assets/icon.ico - an original design (controller face-button motif +
cheat-cartridge badge), not a reproduction of any PlayStation/PCSX2 trademarked logo.
Run from the repo root: python assets/generate_icon.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

SCALE = 4
SIZE = 256 * SCALE
OUTPUT = Path(__file__).parent / "icon.ico"


def build_icon() -> Image.Image:
    top = (16, 22, 46)
    bottom = (28, 36, 68)
    grad = Image.new("RGB", (SIZE, SIZE))
    gpix = grad.load()
    for y in range(SIZE):
        t = y / SIZE
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        for x in range(SIZE):
            gpix[x, y] = (r, g, b)

    mask = Image.new("L", (SIZE, SIZE), 0)
    mdraw = ImageDraw.Draw(mask)
    radius = 56 * SCALE
    mdraw.rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=radius, fill=255)

    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    draw = ImageDraw.Draw(img)

    border_color = (90, 110, 170, 255)
    draw.rounded_rectangle(
        [5 * SCALE, 5 * SCALE, SIZE - 5 * SCALE, SIZE - 5 * SCALE],
        radius=radius - 5 * SCALE,
        outline=border_color,
        width=4 * SCALE,
    )

    cx, cy = SIZE // 2, SIZE // 2
    offset = 58 * SCALE
    accent = (150, 205, 255, 255)
    lw = 8 * SCALE

    # Triangle (top)
    tsize = 34 * SCALE
    tx, ty = cx, cy - offset
    tri = [(tx, ty - tsize), (tx - tsize * 0.87, ty + tsize * 0.6), (tx + tsize * 0.87, ty + tsize * 0.6)]
    draw.polygon(tri, outline=accent, width=lw)

    # Circle (right)
    csize = 30 * SCALE
    ccx, ccy = cx + offset, cy
    draw.ellipse([ccx - csize, ccy - csize, ccx + csize, ccy + csize], outline=accent, width=lw)

    # Cross (bottom)
    xsize = 26 * SCALE
    xcx, xcy = cx, cy + offset
    draw.line([(xcx - xsize, xcy - xsize), (xcx + xsize, xcy + xsize)], fill=accent, width=lw)
    draw.line([(xcx - xsize, xcy + xsize), (xcx + xsize, xcy - xsize)], fill=accent, width=lw)

    # Square (left)
    ssize = 26 * SCALE
    scx, scy = cx - offset, cy
    draw.rectangle([scx - ssize, scy - ssize, scx + ssize, scy + ssize], outline=accent, width=lw)

    # Badge: retro cheat cartridge/chip
    bx, by = SIZE - 62 * SCALE, SIZE - 62 * SCALE
    badge_r = 46 * SCALE
    draw.ellipse(
        [bx - badge_r, by - badge_r, bx + badge_r, by + badge_r],
        fill=(255, 196, 30, 255),
        outline=(16, 22, 46, 255),
        width=5 * SCALE,
    )

    chip_dark = (60, 30, 10, 255)
    body_w, body_h = 30 * SCALE, 24 * SCALE
    bx0, by0 = bx - body_w / 2, by - body_h / 2
    bx1, by1 = bx + body_w / 2, by + body_h / 2
    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=3 * SCALE, fill=chip_dark)

    pin_w, pin_h = 5 * SCALE, 3 * SCALE
    for i in range(3):
        py = by0 + body_h * (i + 1) / 4 - pin_h / 2
        draw.rectangle([bx0 - pin_w, py, bx0, py + pin_h], fill=chip_dark)
        draw.rectangle([bx1, py, bx1 + pin_w, py + pin_h], fill=chip_dark)

    notch_r = 2.4 * SCALE
    draw.ellipse(
        [bx0 + 4 * SCALE - notch_r, by0 + 4 * SCALE - notch_r, bx0 + 4 * SCALE + notch_r, by0 + 4 * SCALE + notch_r],
        fill=(255, 196, 30, 255),
    )

    return img


def main() -> None:
    img = build_icon()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    img.resize((256, 256), Image.LANCZOS).save(
        OUTPUT, format="ICO", sizes=[(s, s) for s in sizes]
    )
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
