"""The car-cards plugin's photo code with HART's folders (ADR-018, amendment 2027-01-01).

The plugin (external/model-railroad-skills) crops and levels a car, cleans a loco's backdrop, reads the lettering,
sharpens the print copy and runs the crop picker. HART's roads are matched in ``road_marks``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import car_paths
from car_paths import CardPipelineError
from car_records import IntakeContext
from hartlib.root import REPO_ROOT, use

PLUGIN = "external/model-railroad-skills/plugins/car-cards"


def require_plugin(root: Path = REPO_ROOT) -> None:
    if not (root / PLUGIN / "cards").is_dir():
        raise CardPipelineError(
            f"Missing the car-cards plugin {root / PLUGIN}: "
            "run git submodule update --init external/model-railroad-skills"
        )


require_plugin()
use(PLUGIN)
from cards import config, image, loco, ocr, picker  # noqa: E402

__all__ = ["CONFIG", "PhotoPaths", "image", "loco", "ocr", "photo_paths", "picker", "picker_page", "recut"]

CONFIG = config.from_dict({}, car_paths.ROOT)


@dataclass(frozen=True)
class PhotoPaths:
    """HART's picture folders under the names the plugin reads them by (its ``cards.paths.Paths``)."""

    converted: Path
    crops: Path
    final: Path
    print_copies: Path

    def rel(self, path: Path) -> str:
        """A picture's path as review.csv stores it: absolute."""
        return str(path)


def photo_paths(images: Path, final: Path) -> PhotoPaths:
    return PhotoPaths(images, car_paths.CAR_IMAGES_DIR, final, car_paths.CARD_FILL_PRINT_DIR)


def prepare_picker(batch: Path, rows: Sequence[dict[str, str]], ctx: IntakeContext, force: bool = False) -> int:
    """Write the picker's view of each photo; how many photos have one."""
    picker.prepare(batch, rows, photo_paths(ctx.IMAGES_DIR, ctx.FINAL_DIR), CONFIG, force)
    views = picker_views(batch, rows)
    for r in rows:
        if r.get("image") and r["photo"] not in views:
            print(f"  {r['photo']}: no source photo in {ctx.IMAGES_DIR}")
    return len(views)


def picker_views(batch: Path, rows: Sequence[dict[str, str]]) -> set[str]:
    """The photos with a picker view of the kind they have now."""
    data = picker.read_data(batch)
    return {
        r["photo"]
        for r in rows
        if data.get(r["photo"], {}).get("kind") == r["kind"] and (batch / data[r["photo"]]["view"]).is_file()
    }


def picker_page(batch: Path, rows: Sequence[dict[str, str]]) -> tuple[str, str, str, set[str]]:
    """CSS, HTML and script of Adjust crop for the review page, and the photos that get its button."""
    views = picker_views(batch, rows)
    if not views:
        return "", "", "", views
    css, markup, script = picker.page_parts(batch)
    for command in ("crop ", "sheet-import"):
        script = script.replace(f"cards {command}", f"bin/cars {command}")
    return css, markup, script, views


def recut(batch: Path, row: dict[str, str], ctx: IntakeContext) -> str:
    """Re-cut the card image for a row's ``crop``. Updates the row's image and blur; returns the image."""
    try:
        picker.apply(batch, row, row["crop"], photo_paths(ctx.IMAGES_DIR, ctx.FINAL_DIR), CONFIG)
    except SystemExit as exc:
        raise CardPipelineError(str(exc)) from exc
    return row["image"]
