"""The STS masters' row types; hartlib.ops.operations reads them (wiki/decisions/ADR-039-data-masters-in-git.md)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StsStation:
    name: str
    station_nbr: int
    sort_seq: int
    color1: int
    color2: int
    instructions: str


@dataclass(frozen=True)
class StsLocation:
    code: str
    station_name: str
    track: str
    spot: str
    rpt_station: str
    color: str
    remarks: str


@dataclass(frozen=True)
class StsShipment:
    code: str
    description: str
    commodity: str
    car_code: str
    loading_location: str
    unloading_location: str
    min_interval: float
    max_interval: float
    min_amount: int
    max_amount: int
    min_load_time: int | None
    max_load_time: int | None
    min_unload_time: int | None
    max_unload_time: int | None
    special_instructions: str
    remarks: str
    consignment_id: int


@dataclass(frozen=True)
class StsJob:
    name: str
    description: str


@dataclass(frozen=True)
class StsMasters:
    stations: dict[str, StsStation]
    locations: dict[str, StsLocation]
    shipments: dict[str, StsShipment]
    jobs: dict[str, StsJob]
