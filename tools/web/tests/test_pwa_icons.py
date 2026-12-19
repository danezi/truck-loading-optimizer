"""The app icons are what the drawing script makes, and fit the launchers (NF-04, ADR-0046)."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pwa_icons


@pytest.mark.req("NF-04")
@pytest.mark.parametrize("name", sorted(pwa_icons.ICONS))
def test_committed_icons_are_the_drawing(name: str) -> None:
    """A changed drawing without new files, or edited files, fails: run the script again.

    The pixels are compared, not the file bytes: zlib compresses the same pixels differently on
    other platforms. One step per channel absorbs rounding of the resampling filter.
    """
    size, maskable = pwa_icons.ICONS[name]
    drawn = pwa_icons.draw(size, maskable=maskable)
    with Image.open(pwa_icons.OUTPUT / name) as committed:
        assert (committed.mode, committed.size) == (drawn.mode, drawn.size)
        difference = ImageChops.difference(committed.convert(drawn.mode), drawn)
    assert max(high for _, high in difference.getextrema()) <= 1


@pytest.mark.req("NF-04")
def test_maskable_icon_fills_the_square_and_keeps_the_box_in_the_safe_zone() -> None:
    """Launchers cut maskable icons to any shape inside the central 80 % circle."""
    image = pwa_icons.draw(512, maskable=True)
    assert image.mode == "RGB"
    # Every corner is background: nothing of the box is cut off.
    for corner in ((0, 0), (511, 0), (0, 511), (511, 511)):
        assert image.getpixel(corner) == pwa_icons.PRIMARY
    centre, radius = 256, 0.4 * 512
    for x in range(512):
        for y in range(512):
            if (x - centre) ** 2 + (y - centre) ** 2 > radius**2:
                pixel = image.getpixel((x, y))
                assert isinstance(pixel, tuple)
                assert max(abs(a - b) for a, b in zip(pixel, pwa_icons.PRIMARY, strict=True)) <= 2


def _oklch_to_hex(lightness: float, chroma: float, hue: float) -> str:
    """CSS Color 4 conversion of OKLCH to an sRGB hex colour (Björn Ottosson's matrices)."""
    a = chroma * math.cos(math.radians(hue))
    b = chroma * math.sin(math.radians(hue))
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    linear = (
        4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )

    def channel(x: float) -> int:
        x = min(1.0, max(0.0, x))
        encoded = 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        return round(255 * encoded)

    return "#" + "".join(f"{channel(x):02x}" for x in linear)


def _token(name: str, *, dark: bool = False) -> str:
    """The value of a colour token in the light (or dark) theme, as hex."""
    css = (pwa_icons.ROOT / "apps" / "web" / "src" / "styles" / "tokens.css").read_text("utf-8")
    if dark:
        css = css[css.index(".dark {") :]
    found = re.search(rf"--{name}:\s*oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)", css)
    assert found is not None, name
    lightness, chroma, hue = (float(part) for part in found.groups())
    return _oklch_to_hex(lightness, chroma, hue)


@pytest.mark.req("NF-04")
def test_install_colours_follow_the_tokens() -> None:
    """Manifest, page head and icons cannot use the tokens directly: they must not drift."""
    web = pwa_icons.ROOT / "apps" / "web"
    manifest = json.loads((web / "public" / "manifest.webmanifest").read_text("utf-8"))
    primary, background = _token("primary"), _token("background")
    assert manifest["theme_color"] == background
    assert manifest["background_color"] == background
    head = (web / "index.html").read_text("utf-8")
    for scheme, colour in (("light", background), ("dark", _token("background", dark=True))):
        assert f'media="(prefers-color-scheme: {scheme})" content="{colour}"' in head
    assert "#" + "".join(f"{c:02x}" for c in pwa_icons.PRIMARY) == primary
