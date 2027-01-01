"""The car-cards plugin with HART's folders and settings (ADR-018, amendment 2027-01-01).

The plugin (external/model-railroad-skills) crops and levels a car, cleans a loco's backdrop, reads the lettering,
sharpens the print copy, runs the crop picker, and draws the car cards, train cards and waybill labels. HART's roads
are matched in ``road_marks``.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import car_paths
from car_paths import ASSETS
from card_errors import CardPipelineError
from car_records import IntakeContext
from card_template_records import CardRecord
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
from cards import config, image, layout, loco, ocr, picker, trains, waybills  # noqa: E402

__all__ = [
    "CARDS_PER_PAGE",
    "CONFIG",
    "PhotoPaths",
    "image",
    "loco",
    "ocr",
    "page_count",
    "photo_paths",
    "picker",
    "picker_page",
    "recut",
    "write_cards",
    "write_waybills",
]

SETTINGS = {
    "railroad": {
        "name": "HART",
        "short_name": "HART",
        "logo": str(ASSETS / "Logo.png"),
        "form": "Form HART-CC-001    Rev A",
    },
    "icons": {
        "road_name": str(ASSETS / "icon_railroad.png"),
        "road_number": str(ASSETS / "icon_number.png"),
        "description": str(ASSETS / "icon_pencil.png"),
    },
}
CONFIG = config.from_dict(SETTINGS, car_paths.ROOT)
CARDS_PER_PAGE = layout.sheet_spec(CONFIG).columns * layout.sheet_spec(CONFIG).rows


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


def page_count(cards: int) -> int:
    """Pages that hold ``cards`` cards."""
    return (cards + CARDS_PER_PAGE - 1) // CARDS_PER_PAGE


def _write(draw: Callable[[Path], object], output: Path) -> None:
    """Draw beside ``output`` and move the file into place, so a failed run leaves the old one."""
    temp_path = output.with_suffix(".tmp.docx")
    try:
        draw(temp_path)
    except SystemExit as exc:
        raise CardPipelineError(str(exc)) from exc
    os.replace(temp_path, output)


def _card(record: CardRecord, photo: Path | None) -> layout.Card:
    """One card: a record with Orders is a train card, whose picture area lists them."""
    if "Orders" in record:
        train = {
            "type": record["Type"],
            "road_name": record["RoadName"],
            "road_number": record["RoadNumber"],
            "description": record["Description"],
            "orders": record["Orders"],
        }
        return trains.train_cards([train])[0]
    return layout.Card("car", record["Type"], record["RoadName"], record["RoadNumber"], record["Description"], photo)


def write_cards(cards: Sequence[tuple[CardRecord, Path | None]], output: Path) -> None:
    """Write car and train cards to ``output`` (.docx), CARDS_PER_PAGE to a page."""
    if not cards:
        raise CardPipelineError(f"no cards to write to {output}")
    _write(lambda path: layout.build_sheet([_card(*card) for card in cards], path, CONFIG), output)


def write_waybills(rows: Sequence[Mapping[str, str]], settings: Mapping[str, object], output: Path) -> None:
    """Write each shipment's empty and freight bill to ``output`` (.docx), the last page filled with blank bills.

    ``rows`` have the plugin's waybill columns (``waybills.COLUMNS``); ``settings`` is its [waybills] table.
    """

    def draw(path: Path) -> None:
        cfg = config.from_dict({**SETTINGS, "waybills": dict(settings)}, car_paths.ROOT)
        waybills.build_waybills([dict(row) for row in rows], path, cfg)

    _write(draw, output)
