"""Vygeneruje logo MicWatch: kapsula mikrofónu poskladaná z indikátora úrovne.

Z jedného popisu tvarov vznikne SVG (docs a UI) aj PNG a ICO (odkaz na ploche).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SIZE = 512
SCALE = 4  # kreslí sa väčšie a zmenší, aby boli hrany hladké

# čierna a biela ako logo Rádia 9
BACKGROUND = "#000000"
WHITE = "#ffffff"

# (x, y, šírka, výška, polomer, farba)
CAPSULE = (176, 66, 160, 250, 80)
SEGMENTS = ((66, 62, WHITE), (142, 36, WHITE), (192, 36, WHITE), (242, 74, WHITE))
STAND = (
    (242, 378, 28, 56, 10, WHITE),  # nožička
    (172, 420, 168, 28, 14, WHITE),  # podstavec
)
CRADLE = (128, 120, 384, 376)  # oblúk okolo kapsuly: kružnica, spodná polovica
CRADLE_WIDTH = 28
CRADLE_Y = 214


def capsule_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    x, y, w, h, r = (v * size // SIZE for v in CAPSULE)
    ImageDraw.Draw(mask).rounded_rectangle((x, y, x + w, y + h), r, fill=255)
    return mask


def render() -> Image.Image:
    size = SIZE * SCALE
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), 112 * SCALE, fill=BACKGROUND)

    stripes = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    stripe = ImageDraw.Draw(stripes)
    for y, height, color in SEGMENTS:
        stripe.rectangle((0, y * SCALE, size, (y + height) * SCALE), fill=color)
    image.paste(stripes, (0, 0), Image.composite(stripes.getchannel("A"), Image.new("L", (size, size), 0), capsule_mask(size)))

    left, top, right, bottom = (v * SCALE for v in CRADLE)
    draw.arc((left, top, right, bottom), 0, 180, fill=WHITE, width=CRADLE_WIDTH * SCALE)
    middle = (top + bottom) // 2
    half = CRADLE_WIDTH * SCALE // 2
    for x in (left + half, right - half):
        draw.rounded_rectangle((x - half, CRADLE_Y * SCALE - half, x + half, middle + half), half, fill=WHITE)
    for x, y, w, h, r, color in STAND:
        draw.rounded_rectangle((x * SCALE, y * SCALE, (x + w) * SCALE, (y + h) * SCALE), r * SCALE, fill=color)
    return image.resize((SIZE, SIZE), Image.LANCZOS)


def svg() -> str:
    x, y, w, h, r = CAPSULE
    left, top, right, bottom = CRADLE
    half = CRADLE_WIDTH / 2
    middle = (top + bottom) / 2
    radius = (right - left) / 2 - half
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" role="img" aria-label="MicWatch">',
        f'<rect width="{SIZE}" height="{SIZE}" rx="112" fill="{BACKGROUND}"/>',
        f'<clipPath id="c"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/></clipPath>',
        '<g clip-path="url(#c)">',
        *(f'<rect x="{x}" y="{sy}" width="{w}" height="{sh}" fill="{color}"/>' for sy, sh, color in SEGMENTS),
        "</g>",
        f'<path d="M{left + half} {CRADLE_Y}V{middle}a{radius} {radius} 0 0 0 {2 * radius} 0V{CRADLE_Y}" '
        f'fill="none" stroke="{WHITE}" stroke-width="{CRADLE_WIDTH}" stroke-linecap="round"/>',
        *(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="{pr}" fill="{color}"/>' for px, py, pw, ph, pr, color in STAND),
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def main() -> None:
    image = render()
    ui = ROOT / "micwatch" / "ui"
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    (ui / "logo.svg").write_text(svg(), encoding="utf-8")
    (assets / "micwatch.svg").write_text(svg(), encoding="utf-8")
    image.save(assets / "micwatch.png")
    image.save(assets / "micwatch.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    main()
