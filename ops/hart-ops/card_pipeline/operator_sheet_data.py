"""The text tables of the operator sheet (generate_operator_sheet.py): industry logos, page order, summaries,
the Shenango track rows and the yard and desk pages."""

from __future__ import annotations

from typing import NotRequired, TypedDict

import car_paths  # noqa: F401  (puts ops/hart-ops/publications on sys.path)
import hartlib_path  # noqa: E402

hartlib_path.ensure_on_path()
from hartlib import operations  # noqa: E402
import crew_master  # noqa: E402
import industry_facts  # noqa: E402


class TrackRow(TypedDict):
    """One row of a track table (an industry with no numbered spots)."""

    track: str
    cars: str
    inbound: str
    outbound: str


class TrainJob(TypedDict):
    """A train on a yard page: its name and the bullet lines under it."""

    name: str
    lines: list[str]


class YardPage(TypedDict):
    """A yard or desk reference page. Colours are RRGGBB; logo is a file in operator_logos/."""

    title: str
    subtitle: str
    accent: str
    text: str
    logo: str | None
    logo_width: float
    role: list[str]
    sections: NotRequired[list[tuple[str, list[str]]]]
    trains: NotRequired[list[TrainJob]]
    blocking: NotRequired[list[str]]
    jobs: NotRequired[list[str]]


# The island industries of the sheet, in their order, with their logos: ops/hart-ops/data/industries.csv
# (hartlib.operations), keyed here by each industry's name, which the page prints (the accurate name, which STS prints
# too once the push tool has sent sts_locations.csv; ruling 33 of the data review plan).
# Each page's paragraphs are the industry's verified history rows (industry_history.csv) and its traffic: its STS
# shipments and the crew master's traffic_note (crew_master.traffic).
def _lead_lower(text: str) -> str:
    """'Plastic pellets (HP) ...' -> 'plastic pellets (HP) ...' after the sheet's 'Traffic:'; 'LPG (TA) ...' keeps it."""
    return text if text.split(" ", 1)[0].isupper() else text[:1].lower() + text[1:]


_SHEET = operations.read_industry_sheet()
_CREW = crew_master.load()
INDUSTRY_LOGOS: dict[str, tuple[str, float]] = {r.name: (r.logo, r.logo_width) for r in _SHEET}
SHEET_INDUSTRY_ORDER: dict[str, int] = {r.name: r.sheet_order for r in _SHEET}
SHEET_INDUSTRY_IDS: dict[str, str] = {r.name: r.industry_id for r in _SHEET}   # name -> industry_id
INDUSTRY_SUMMARIES: dict[str, list[str]] = {
    r.name: [*industry_facts.history(r.industry_id),
                 "Traffic: " + _lead_lower(crew_master.traffic(crew_master.spot_industry(_CREW, r.industry_id)))]
    for r in _SHEET}

# The coke works' track table: the crew master's (its trackHead is Track, Cars, In, Out).
SHENANGO_TRACK_ROWS: list[TrackRow] = [
    {"track": t, "cars": c, "inbound": i, "outbound": o}
    for t, c, i, o in crew_master.spot_industry(_CREW, "shenango")["spots"]]


def _parties(title: str) -> tuple[list[str], list[str]]:
    """The suppliers and customers of the island industries at an interchange yard's STS party station."""
    return industry_facts.parties(crew_master.party_station(_CREW, title))


_SCULLY, _DEMMLER = _parties("Scully Yard"), _parties("Demmler Yard")

# Yard / desk reference pages (after island industries).
# The offline company lists are the STS party stations' (McKees Rocks-PA, Mckeesport-PA) suppliers and customers.
YARD_PAGES: list[YardPage] = [
    {
        "title": "Scully Yard",
        "subtitle": "POHC interchange · McKees Rocks offline",
        "accent": "FFA500",  # STS orange
        "text": "000000",
        "logo": "pohc.png",
        "logo_width": 1.25,
        "role": [
            "POHC gateway. NVL takes its session-start block here. McKees Rocks-PA "
            "party tracks hold offline suppliers and customers.",
            "Connections beyond the offline tracks are typically POHC and NS.",
        ],
        "sections": [
            (
                "McKees Rocks — inbound (suppliers)",
                _SCULLY[0],
            ),
            (
                "McKees Rocks — outbound (customers)",
                _SCULLY[1],
            ),
        ],
        "jobs": [
            "NVL — assign/pickup session block at Scully, then run to South Yard.",
        ],
    },
    {
        "title": "Demmler Yard",
        "subtitle": "CSX interchange · Mckeesport offline",
        "accent": "0000CD",  # STS mediumblue
        "text": "0000CD",
        "logo": "csx.png",
        "logo_width": 1.55,
        "role": [
            "CSX gateway. D749 lifts its inbound block here at session start. "
            "Mckeesport-PA party tracks hold offline suppliers and customers.",
            "Connections beyond the offline tracks are typically CSX "
            "(URR territory historically adjacent at Mckeesport).",
        ],
        "sections": [
            (
                "Mckeesport — inbound (suppliers)",
                _DEMMLER[0],
            ),
            (
                "Mckeesport — outbound (customers)",
                _DEMMLER[1],
            ),
        ],
        "jobs": [
            "D749 — pickup Demmler block → South Yard setout to open the session; "
            "later return from McKeesport side and terminate West Yard.",
        ],
    },
    {
        "title": "South Yard",
        "subtitle": "Classification hub · session start",
        "accent": "D3D3D3",  # STS lightgrey
        "text": "000000",
        "logo": "hart.png",
        "logo_width": 0.72,
        "role": [
            "Session open / class yard. West Lead = SOUTH-SCALE (CK1 weigh at 4 MPH, "
            "stretch, no brakes). Exchange: Demmler/CSX off; Island/Shenango on.",
        ],
        "trains": [
            {
                "name": "D749 — CSX turn",
                "lines": [
                    "Lift West Yard consist → Demmler pickup → South setout to open ops; "
                    "interchange per YM; west when cleared.",
                    "Return from McKeesport; YM spots West or South; engine to terminal.",
                ],
            },
            {
                "name": "NVL — POHC Island local",
                "lines": [
                    "Scully → South; interchange per YM; work Island industries + "
                    "Shenango setouts.",
                    "Finish Island/Shenango deliveries before return homebound. Final "
                    "South interchange → Scully. Shenango deliver-only on return.",
                ],
            },
            {
                "name": "CK1 — Coke transfer",
                "lines": [
                    "Calibrate scale. Shenango: set out reloads, lift Shipping 1/2 coke → "
                    "weigh West Lead → class. Imbalanced → reload orders.",
                    "Same session: reloads South → Shenango when authorized.",
                ],
            },
        ],
        "blocking": [
            "1. D749 Demmler → South setout opens the session.",
            "2. NVL South exchange before Island work.",
            "3. Island/Shenango setouts before NVL return homebound assigns.",
            "4. CK1 weigh/resort; reloads to Shenango when ready.",
            "5. D749 return → West Yard.",
        ],
    },
    {
        "title": "Dispatcher",
        "subtitle": "HART Railroad · session control",
        "accent": "000000",
        "text": "000000",
        "logo": "hart.png",
        "logo_width": 0.72,
        "role": [
            "Authorize road moves, keep train order, and protect the South Yard block "
            "exchange. Crews work from switch lists; yardmaster owns South class tracks.",
        ],
        "sections": [
            (
                "Territory",
                [
                    "Scully Yard — POHC interchange (NVL start).",
                    "Neville Island / Shenango — NVL local; CK1 coke plant.",
                    "South Yard — class hub, session open, track scale (West Lead).",
                    "Demmler Yard — CSX interchange (D749 start / return).",
                    "West Yard — D749 overnight / terminate.",
                ],
            ),
            (
                "Session sequence",
                [
                    "D749: Demmler pickup → South setout opens ops; then west as cleared.",
                    "NVL: Scully block → South exchange → Island / Shenango work → return "
                    "to Scully (Shenango deliver-only on return).",
                    "CK1: Shenango shipping → South scale → class; reloads back when ready.",
                    "D749 return from McKeesport → West Yard.",
                ],
            ),
        ],
        "blocking": [
            "1. Hold NVL Island work until South has taken the D749 inbound setout "
            "and completed the block exchange.",
            "2. Island / Shenango deliveries before NVL builds the homebound.",
            "3. CK1 scale string clear of West Lead conflicts during weigh (4 MPH).",
            "4. One road move at a time across shared leads when crews meet at South.",
        ],
    },
]
