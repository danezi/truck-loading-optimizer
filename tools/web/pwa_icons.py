"""Draw the icons of the installable web app (NF-04, ADR-0046).

Self-made, no outside asset: a cargo box seen from the front corner, white on the primary colour
of the light theme (``--primary`` in ``apps/web/src/styles/tokens.css``, converted from OKLCH).
The drawing is integer geometry and the PNG files carry no metadata, so the same Pillow version
gives the same bytes on every run.

Usage::

    uv run python tools/web/pwa_icons.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "apps" / "web" / "public" / "icons"

# oklch(0.52 0.17 255) of tokens.css (--primary) in sRGB; a test keeps them equal.
PRIMARY = (0x02, 0x67, 0xC7)
WHITE = (0xFF, 0xFF, 0xFF)
# The faces of the box: lighter on top, as lit from above, so the shape reads without outlines.
TOP = (0xDB, 0xE9, 0xF8)
SIDE = (0xB5, 0xD0, 0xEE)

# The drawing is made on a large canvas and scaled down: smooth edges without anti-aliasing code.
CANVAS = 1024


def _box(draw: ImageDraw.ImageDraw, scale: float) -> None:
    """Draw the box centred on the canvas; ``scale`` 1 fills the usual icon area."""
    c = CANVAS / 2

    def p(x: float, y: float) -> tuple[int, int]:
        return round(c + x * scale), round(c + y * scale)

    # An isometric cube: top rhombus, left (front) and right (side) faces.
    top = [p(0, -300), p(260, -150), p(0, 0), p(-260, -150)]
    left = [p(-260, -150), p(0, 0), p(0, 300), p(-260, 150)]
    right = [p(0, 0), p(260, -150), p(260, 150), p(0, 300)]
    draw.polygon(left, fill=WHITE)
    draw.polygon(right, fill=SIDE)
    draw.polygon(top, fill=TOP)
    # The tape across the top: what makes it a parcel and not a block.
    tape = [p(-140, -230), p(-90, -258), p(170, -108), p(120, -80)]
    draw.polygon(tape, fill=SIDE)


def draw(size: int, *, maskable: bool) -> Image.Image:
    """One icon.

    Args:
        size: Width and height in pixels.
        maskable: For launchers that cut the icon to a circle or a squircle: the background fills
            the square and the box stays inside the safe zone (the inner 80 %).

    Returns:
        The icon, RGB for maskable (no transparency allowed), RGBA otherwise.
    """
    image = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw_ = ImageDraw.Draw(image)
    if maskable:
        draw_.rectangle((0, 0, CANVAS, CANVAS), fill=PRIMARY)
        _box(draw_, 0.95)
    else:
        draw_.rounded_rectangle((0, 0, CANVAS - 1, CANVAS - 1), radius=CANVAS // 5, fill=PRIMARY)
        _box(draw_, 1.1)
    result = image.resize((size, size), Image.Resampling.LANCZOS)
    return result.convert("RGB") if maskable else result


ICONS = {
    # The browser tab: drawn at its size, not scaled down by the browser from a large one.
    "icon-32.png": (32, False),
    "icon-192.png": (192, False),
    "icon-512.png": (512, False),
    "icon-maskable-512.png": (512, True),
    # iOS ignores the manifest's icons and cuts its own corners: a full square.
    "apple-touch-icon.png": (180, True),
}


def main() -> int:
    """Write the icons."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, (size, maskable) in ICONS.items():
        path = OUTPUT / name
        # optimize=False and no pnginfo: no time stamp or tool name in the file.
        draw(size, maskable=maskable).save(path, format="PNG", optimize=False)
        print(f"{path.relative_to(ROOT)}: {size} px")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
