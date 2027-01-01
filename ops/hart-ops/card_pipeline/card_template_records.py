"""The record a car, locomotive or train card is drawn from. Every field is text, as the repository holds it."""

from __future__ import annotations

from typing import NotRequired, TypedDict


class CardRecord(TypedDict):
    """An equipment card's four fields; a train card also lists its work orders (an empty list prints ruled lines)."""

    Type: str
    RoadName: str
    RoadNumber: str
    Description: str
    Orders: NotRequired[list[str]]
