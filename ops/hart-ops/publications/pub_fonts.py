"""Font paths and the font loader of the drawn publications (SM-01 and the whole-railroad station map).

The maps are drawn on the Mac with its system fonts. For SM-01 a missing font raises
FontMissing: the PIL bitmap default would change every label, so the drawing stops instead.
The whole-railroad map loads through local_station_maps.kit._font, which falls back
to the PIL default with a warning.
"""

from __future__ import annotations

from functools import cache

from PIL import ImageFont

GEORGIA = "/System/Library/Fonts/Supplemental/Georgia.ttf"
GEORGIA_BOLD = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
ARIAL_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


class FontMissing(RuntimeError):
    """A font a publication draws with cannot be loaded."""


@cache
def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """The TrueType font at ``path`` in ``size`` px, loaded once per path and size."""
    try:
        return ImageFont.truetype(path, size)
    except OSError as exc:
        raise FontMissing(f"cannot load font {path} at {size} px: {exc}") from exc
