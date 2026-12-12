"""Operations' paths outside the layout: wiki/decisions/ADR-044-platform-domains.md"""

from __future__ import annotations

import os
from pathlib import Path

from hartlib.root import REPO_ROOT


def car_images_final() -> Path:
    """HART_CAR_IMAGES_FINAL, else the repo copy (ADR-007)."""
    value = os.environ.get("HART_CAR_IMAGES_FINAL", "").strip()
    if value:
        return Path(value).expanduser().resolve()
    return REPO_ROOT / "ops" / "car-cards" / "car-images" / "CarImagesFinal"
