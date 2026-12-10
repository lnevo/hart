from __future__ import annotations

import shutil
from collections.abc import Iterable
from pathlib import Path

from card_errors import CardPipelineError


def free_name(folder: Path, name: str) -> Path:
    dest, n = folder / name, 2
    while dest.exists():
        dest, n = folder / f"{Path(name).stem}_{n}{Path(name).suffix}", n + 1
    return dest


def take_in(incoming: Path, images: Path, suffixes: Iterable[str]) -> list[Path]:
    if not incoming.is_dir():
        return []
    if images.exists() and images.resolve() == incoming.resolve():
        raise CardPipelineError(
            f"{images} is still a link to {incoming}; run ops/hart-ops/bin/setup_car_cards_workspace.sh to make it a folder"
        )
    wanted = {s.lower() for s in suffixes}
    photos = sorted(p for p in incoming.iterdir() if p.is_file() and p.suffix.lower() in wanted)
    if not photos:
        return []
    images.mkdir(parents=True, exist_ok=True)
    added = incoming / "added"
    added.mkdir(exist_ok=True)
    taken = []
    for p in photos:
        dest = images / p.name
        if dest.exists() and dest.read_bytes() != p.read_bytes():
            dest = free_name(images, p.name)
            print(f"{p.name}: a different photo of that name is already in {images}; taken in as {dest.name}")
        if not dest.exists():
            shutil.copy2(p, dest)
        shutil.move(str(p), str(free_name(added, p.name)))
        taken.append(dest)
    return taken
