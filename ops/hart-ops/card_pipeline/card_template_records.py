"""The records the card builders fill a sticker slot from, keyed as the mail-merge fields are.

``CardRecord`` is an equipment or train card (build_card) and ``CcLabelRecord`` a CC/WB shipment label
(build_cc_waybill_label). Every value is text, as the merge fields and the STS shipments hold it.
"""

from __future__ import annotations

from typing import NotRequired, TypedDict


class CardRecord(TypedDict):
    """An equipment card's four fields; a train card also sets Blank and lists its work orders."""

    Type: str
    RoadName: str
    RoadNumber: str
    Description: str
    Blank: NotRequired[str]
    Orders: NotRequired[list[str]]


class CcLabelRecord(TypedDict, total=False):
    """One CC/WB shipment label: an empty bill (to the loading spot) or a freight bill (to the unloading spot)."""

    BillKind: str
    ShipmentCode: str
    ToLocation: str
    Station: str
    Track: str
    Spot: str
    Flow: str
    CarCode: str
    Consignment: str
    FromLocation: str
    FromStation: str
    Color: str
    Description: str
    Special: str
    LogoParty: str
    LogoPath: str
