"""The "HELIX TO <level>" words the plugin draws at each helix track's end, taken off the finished drawing where
preferences.json's helix_to_labels is false: a sheet keeps its tag (H1) alone, and the Layout Editor panel prints the
tag at the same end in place of the words. The drawing is laid out with the words, so no track moves."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from hartlib.layout import layer_files

HELIX_TO = "HELIX TO "  # how the plugin words an end label
SHEET_WORDS = re.compile(rf"<text [^>]*>{HELIX_TO}[^<]*</text>\n?")


class HelixLabelError(Exception):
    """The plugin's helix labels are not the ones the bands' helix ends ask for; the message names the band."""


def words_off(data: Path) -> bool:
    whole = json.loads(layer_files.path("preferences", data).read_text(encoding="utf-8"))
    return whole.get("main_upper", {}).get(layer_files.HELIX_TO_LABELS) is False


def sheet(svg: str, data: Path) -> str:
    """The sheet `svg` as `data`'s preferences have it: without the words where they are off."""
    return SHEET_WORDS.sub("", svg) if words_off(data) else svg


def panel(le_mod: Any, P: Any, bands: list[Any], data: Path) -> None:
    """Where the words are off, each helix label of the drawn panel `P` becomes its track's tag, against the same side
    of its circle. HelixLabelError when a band's labels are not one to a helix end."""
    if not words_off(data):
        return
    for bi, (title, band, _opts) in enumerate(bands):
        # why: the plugin draws a band's ends in the order of their node ids (le_band)
        ends = [d for _, d in sorted(band["nodes"].items()) if d.get("sub") == "helix"]
        labels = [lb for lb in P.labels if lb["band"] == bi and lb["text"].startswith(HELIX_TO)]
        if len(ends) != len(labels):
            raise HelixLabelError(f"{title}: {len(labels)} helix labels drawn for {len(ends)} helix ends")
        for d, lb in zip(ends, labels):
            words, lb["text"] = lb["text"], d["helix_tag"]
            if d["outs"]:  # its track runs right, so the label ends at its circle
                lb["xy"][0] += le_mod.room_width(words, lb["size"]) - le_mod.room_width(lb["text"], lb["size"])
            x0, y0, x1, y1 = le_mod.le_labels.label_box(lb)
            lb["box"] = (x0, y0, x1 - x0, y1 - y0)
