"""STS master rows, read by hartlib.operations: wiki/decisions/ADR-039-data-masters-in-git.md."""

from __future__ import annotations

from dataclasses import dataclass

STS_STATION_COLUMNS = ["name", "station_nbr", "sort_seq", "color1", "color2", "instructions"]
STS_LOCATION_COLUMNS = ["code", "station_name", "track", "spot", "rpt_station", "color", "remarks"]
STS_SHIPMENT_COLUMNS = [
    "code",
    "description",
    "commodity",
    "car_code",
    "loading_location",
    "unloading_location",
    "min_interval",
    "max_interval",
    "min_amount",
    "max_amount",
    "min_load_time",
    "max_load_time",
    "min_unload_time",
    "max_unload_time",
    "special_instructions",
    "remarks",
    "consignment_id",
]
STS_JOB_COLUMNS = ["name", "description"]
SHIPMENT_WHOLE = ("min_amount", "max_amount", "consignment_id")
SHIPMENT_TIMES = ("min_load_time", "max_load_time", "min_unload_time", "max_unload_time")  # blank: STS holds none


@dataclass(frozen=True)
class StsStation:
    name: str  # the key (South Yard, Mckeesport-PA)
    station_nbr: int  # two stations may share one
    sort_seq: int
    color1: int
    color2: int
    instructions: str  # may run over several lines


@dataclass(frozen=True)
class StsLocation:
    code: str  # the key (ARIS-PELLETS)
    station_name: str  # an sts_stations.csv name
    track: str
    spot: str
    rpt_station: str  # the shipper or receiver STS prints on a waybill
    color: str  # a CSS colour name, or ""
    remarks: str


@dataclass(frozen=True)
class StsShipment:
    code: str  # the key; interchange shipments start IX-
    description: str
    commodity: str
    car_code: str
    loading_location: str  # an sts_locations.csv code
    unloading_location: str  # an sts_locations.csv code
    min_interval: float
    max_interval: float
    min_amount: int
    max_amount: int
    min_load_time: int | None  # None: STS holds none
    max_load_time: int | None
    min_unload_time: int | None
    max_unload_time: int | None
    special_instructions: str
    remarks: str
    consignment_id: int


@dataclass(frozen=True)
class StsJob:
    name: str  # the key, a trains.csv train_symbol
    description: str  # may run over several lines
