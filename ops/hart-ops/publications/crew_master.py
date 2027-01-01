"""The crew master, ops/hart-ops/data/crew.json, and the views built from it (ADR-039).

The master holds the crew jobs (key: `code`, the train symbol for a crew job), the destination colors (key: `id`), the
TT-23 timetable, the spot sheet, EQ-01 and the station map text. Two kinds of reader use it:

- build() is the one writer of www/data/crew.json: build_crew_json.py (make publications, check.sh) and
  hartops.map_revision (the schematic step of make panels, after a title block change) both call it. Its text is
  site_view(): the master less every `docx` object, with the spot
  sheet's industry names and anchors from ops/hart-ops/data/industries.csv, a job's `site_note` (a sentence only the
  site prints) and the yardmaster and dispatcher rules appended to their summaries, each industry's history, traffic
  and spots and each interchange yard's suppliers and customers from industry_facts (rulings 7 and 8 of 2026-11-28), each lineup row's route put before its action, and the schematic's revision and date
  from the title block, which the caller passes in (hartops.map_revision.fields). The masters come through
  hartops.operations only, which imports no hartops.map_revision, so hartops.map_revision can import this module.
- the rebuild_*.py docx scripts read the jobs, colors and timetable through the functions below. A `docx` object in
  the master holds what only the printed sheet uses (a photo, a map track's permanent number and loads) or wording the sheet prints differently from the site
  (a crew job's intro, engine line or steps, a sequence row's action, EQ-01's lead items); each such wording is an open
  owner question. Colors and the timetable have none: the sheet prints the site's words.

Standard library and hartlib only, so the site build and the checks import it without python-docx.
"""

from __future__ import annotations

import csv
import dataclasses
import errno
import json
import os
import re
from pathlib import Path
from typing import NamedTuple

import industry_facts  # a sibling module: its folder is on sys.path for every caller; it puts hartlib there too
from industry_facts import car_names
from hartops import operations
from hartlib.root import REPO_ROOT

PUB = Path(__file__).resolve().parent
REPO = REPO_ROOT
MASTER = REPO / "ops/hart-ops/data/crew.json"
INDUSTRIES = operations.INDUSTRIES


def load(path: Path = MASTER) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_industries(path: Path = INDUSTRIES) -> dict[str, dict]:
    """{industry_id: its industries.csv fields} through hartops.operations.read_industry_sheet. A missing file raises
    FileNotFoundError, as build() says."""
    if not Path(path).is_file():
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(path))
    return {i.industry_id: dataclasses.asdict(i) for i in operations.read_industry_sheet(Path(path))}


def job(master: dict, job_id: str) -> dict:
    for j in master["jobs"]:
        if j["id"] == job_id:
            return j
    raise KeyError(f"{MASTER.name}: no job {job_id!r}")


def _drop_docx(value):
    if isinstance(value, dict):
        return {k: _drop_docx(v) for k, v in value.items() if k != "docx"}
    if isinstance(value, list):
        return [_drop_docx(v) for v in value]
    return value


def _site_job(j: dict) -> dict:
    out = {}
    for k, v in j.items():
        if k in ("rules", "site_note"):
            continue
        if k == "summary":
            v = " ".join([v, *([j["site_note"]] if j.get("site_note") else []), *j.get("rules", [])])
        if k == "lineup":
            v = [
                {
                    "n": r["n"],
                    "train": r["train"],
                    "action": f"{r['route']} {r['action']}",
                    **({"colors": r["colors"]} if "colors" in r else {}),
                }
                for r in v
            ]
        out[k] = v
    return out


IDLE_TEXT = {"off spot": ("None: cars wait here off spot", "None"), "storage": ("None: cars are stored here", "None")}


def site_spots(industry_id: str) -> list[list[str]]:
    """The spot table the site prints: spot, usage, cars, in, out (industry_facts.spots)."""
    return [
        [
            s.spot,
            s.usage,
            ", ".join(s.cars),
            *(IDLE_TEXT[s.idle] if s.idle else (car_names(s.inbound), car_names(s.outbound))),
        ]
        for s in industry_facts.spots(industry_id)
    ]


def traffic(ind: dict) -> str:
    """A spot sheet industry's traffic: what its STS shipments bring and take, then the master's traffic_note."""
    return " ".join(t for t in (industry_facts.traffic(ind["industry_id"]), ind.get("traffic_note", "")) if t)


def spot_industry(master: dict, industry_id: str) -> dict:
    """The master's spot sheet entry of one industry; a KeyError names it when the master has none."""
    for ind in master["spotsheet"]["industries"]:
        if ind["industry_id"] == industry_id:
            return ind
    raise KeyError(f"{MASTER.name}: no spot sheet industry {industry_id!r}")


def party_station(master: dict, name: str) -> str:
    """The STS party station of the interchange yard the master names `name` (Scully Yard: McKees Rocks-PA)."""
    for o in master["spotsheet"]["offline"]:
        if o["name"] == name:
            return o["party_station"]
    raise KeyError(f"{MASTER.name}: no interchange yard {name!r}")


def _site_industry(ind: dict) -> dict:
    """A spot sheet industry of the site: the master's own fields, with its verified history, its traffic (the
    STS shipments, then the master's traffic_note) and, unless the master gives its tracks (trackHead), its spots."""
    iid = ind["industry_id"]
    out: dict = {}
    for k, v in ind.items():
        if k in ("industry_id", "traffic_note"):
            continue
        if k == "served":
            out[k] = v
            out["history"] = industry_facts.history(iid)
            out["traffic"] = traffic(ind)
            if "trackHead" not in ind:
                out["spots"] = site_spots(iid)
            continue
        out[k] = v
    return out


def _site_offline(o: dict) -> dict:
    """An interchange yard of the site: its suppliers and customers come from STS's party station (party_station)."""
    out: dict = {}
    for k, v in o.items():
        if k == "party_station":
            continue
        out[k] = v
        if k == "about":
            out["inbound"], out["outbound"] = industry_facts.parties(o["party_station"])
            out["through_in"], out["through_out"] = industry_facts.through_parties(o["party_station"])
    return out


NOTE = (
    "Built from ops/hart-ops/data/crew.json, industries.csv, industry_history.csv, sts_locations.csv, "
    "sts_shipments.csv and spot_assignments.csv by "
    "ops/hart-ops/publications/build_crew_json.py (ADR-039). Edit those, then rebuild; never edit this file."
)


def site_view(master: dict, industries: dict[str, dict], schematic: tuple[str, str]) -> dict:
    """The content of www/data/crew.json. schematic is (revision, effective) from the title block."""
    m = _drop_docx(master)
    out: dict = {"_note": NOTE}
    for key, value in m.items():
        if key == "_about":
            continue
        if key == "spotsheet":
            value = dict(value)
            rows = []
            for ind in value["industries"]:
                row = industries.get(ind["industry_id"])
                if row is None:
                    raise ValueError(
                        f"{MASTER.name}: spot sheet industry {ind['industry_id']!r} is not in {INDUSTRIES.name}"
                    )
                rows.append({"id": row["slug"], "name": row["name"], **_site_industry(ind)})
            value["industries"] = rows
            value["offline"] = [_site_offline(o) for o in value["offline"]]
        elif key == "jobs":
            value = [_site_job(j) for j in value]
        elif key == "schematic":
            value = {**value, "revision": schematic[0], "effective": schematic[1]}
        out[key] = value
    out["customers"] = industry_facts.customers()
    return out


def dump(data) -> str:
    """The file text: the format hartops.map_revision writes too."""
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


SITE = REPO / "www/data/crew.json"


def build(schematic: tuple[str, str], master: Path | None = None, industries: Path | None = None) -> str:
    """The text of www/data/crew.json; schematic is (revision, effective) from the title block. Raises ValueError
    starting with the file at fault (the master or industries.csv) and naming the problem: each one
    crew_schema.problems() finds, a file that is not JSON or CSV with the columns it needs. A missing file raises
    OSError, which names it."""
    from crew_schema import problems  # a sibling module: its folder is on sys.path for every caller

    master, industries = master or MASTER, industries or INDUSTRIES
    try:
        m = load(master)
    except json.JSONDecodeError as e:
        raise ValueError(f"{_rel(master)}: not JSON ({e})") from e
    try:
        ind = read_industries(industries)
    except (KeyError, csv.Error, operations.OpsDataError) as e:
        raise ValueError(f"{_rel(industries)}: unreadable ({type(e).__name__}: {e})") from e
    bad = problems(m, ind)
    if bad:
        raise ValueError(f"{_rel(master)}: the crew master has problems:\n  " + "\n  ".join(bad))
    try:
        view = site_view(m, ind, schematic)
    except (KeyError, TypeError) as e:
        raise ValueError(f"{_rel(master)}: does not build ({type(e).__name__}: {e})") from e
    except industry_facts.FactsError as e:
        raise ValueError(str(e)) from e
    return dump(view)


def _rel(path: Path) -> str:
    path = Path(path).resolve()
    return path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else str(path)


# ---- the docx views -------------------------------------------------------------------------------------------


def hex6(color: str) -> str:
    """'#0000CD' -> '0000CD', '#fff' -> 'FFFFFF'."""
    h = color.lstrip("#").upper()
    return "".join(c * 2 for c in h) if len(h) == 3 else h


class Swatch(NamedTuple):
    """One destination colour of the master: its printed label, fill and ink as RRGGBB hex, and destination."""

    label: str
    fill: str
    ink: str
    dest: str


def swatches(master: dict) -> dict[str, Swatch]:
    """The master's destination colours by id ('pink', 'blue', ...), in its order."""
    return {c["id"]: Swatch(c["label"], hex6(c["hex"]), hex6(c["ink"]), c["dest"]) for c in master["colors"]}


class TrackIndustries(NamedTuple):
    """An industry track of a station map: its permanent number, its colour ids and the loads line under its rail."""

    number: str
    colors: tuple[str, ...]
    loads: str


def track_industries(master: dict, map_id: str) -> list[TrackIndustries]:
    """The tracks of the master's map `map_id` that have loads (their `docx`), in its order."""
    (tracks,) = (m["tracks"] for m in master["maps"] if m["id"] == map_id)
    return [
        TrackIndustries(t["docx"]["number"], tuple(t["colors"]), "  ·  ".join(t["docx"]["loads"]))
        for t in tracks
        if "docx" in t
    ]


def fill_hex(master: dict, color_id: str) -> str:
    """The RRGGBB fill of one master colour; a KeyError names the colour and the master when it has none."""
    try:
        return swatches(master)[color_id].fill
    except KeyError as exc:
        raise KeyError(f"{MASTER.name}: no color {color_id!r}") from exc


def color_key(master: dict) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(interchange, island) swatches of the abridged color key: (fill, label) in the master's order."""

    def rows(group):
        return [(hex6(c["hex"]), c["dest"]) for c in master["colors"] if c["group"] == group]

    return rows("interchange"), rows("island")


def tt23_rows(master: dict) -> list[tuple[str, str, str]]:
    return [tuple(r) for r in master["timetable"]["rows"]]


def tt23_back_page(master: dict) -> dict[str, str]:
    """The subtitle and note the back page of the crew, YM and DS sheets prints under its timetable (the site's)."""
    tt = master["timetable"]
    return {"subtitle": tt["subtitle"], "note": tt["note"]}


def publication(j: dict) -> dict[str, str]:
    return {"title": j["title"], "pub_id": j["pub"], "revision": j["revision"], "effective": j["effective"]}


def docx_name(j: dict) -> str:
    """The docx file name, from the job's source link (../docs/ops/<name>)."""
    return Path(j["source"]).name


def crews(master: dict) -> list[dict]:
    """The crew jobs as rebuild_crew_instructions prints them (photo is a file name under jmri/resources/roster)."""
    out = []
    for j in master["jobs"]:
        if j["kind"] != "crew":
            continue
        d = j.get("docx", {})
        engine = j["engine"]["label"] if j.get("engine") else ""
        out.append(
            {
                "train": j["code"],
                "pub_id": j["pub"],
                "file": docx_name(j),
                "subtitle": j["name"],
                "engine": d.get("engine", engine.replace(" · ", "  ·  ")),
                "photo": d.get("photo"),
                "intro": d.get("intro", j["summary"]),
                "steps": d.get("steps", j["steps"]),
                "publication": publication(j),
            }
        )
    return out


def block_legend(master: dict) -> list[tuple[str, str, str, str, str]]:
    """YM-01's blocking list: (label, fill, text, destination, block), in the job's color order, which the site shows
    too, then the job's legend_extra rows (colors with no id, such as NONE), which it shows too."""
    ym = job(master, "yardmaster")
    colors = {c["id"]: c for c in master["colors"]}
    rows = [
        (colors[i]["label"], hex6(colors[i]["hex"]), hex6(colors[i]["ink"]), colors[i]["dest"], colors[i]["train"])
        for i in ym["colors"]
    ]
    rows += [(e["label"], hex6(e["hex"]), hex6(e["ink"]), e["dest"], e["train"]) for e in ym.get("legend_extra", [])]
    return rows


def yard_sequence(master: dict) -> list[tuple[str, str, str]]:
    """YM-01's sequence: (n, train, action), the action ending in its colors' names unless the sheet words it."""
    colors = {c["id"]: c for c in master["colors"]}
    out = []
    for r in job(master, "yardmaster")["sequence"]:
        names = ", ".join(colors[c]["label"].title() for c in r.get("colors", []))
        action = r.get("docx", {}).get("action") or (f"{r['action']} ({names})" if names else r["action"])
        out.append((r["n"], r["train"], action))
    return out


def lineup(master: dict) -> list[tuple[str, str, str, str]]:
    """DS-01's lineup: (n, train, route, action)."""
    return [(r["n"], r["train"], r["route"], r["action"]) for r in job(master, "dispatcher")["lineup"]]


SMALL = {"a", "an", "and", "at", "for", "of", "on", "the", "to"}


def heading_case(text: str) -> str:
    """'2.1 Preparing the scale' -> '2.1 Preparing the Scale': EQ-01 prints its part headings in title case."""
    words = text.split(" ")
    return " ".join(
        w if (i and w in SMALL) else re.sub(r"[A-Za-z]+", lambda m: m[0][0].upper() + m[0][1:], w)
        for i, w in enumerate(words)
    )


def scale_blocks(master: dict) -> list[dict]:
    """EQ-01's body as blocks (kind h1, intro, h2 or steps), without layout: the script adds that by section."""
    sc = master["scale"]
    blocks: list[dict] = []
    for n, sec in enumerate(sc["sections"]):
        blocks.append({"kind": "h1", "text": sec["heading"].upper()})
        if n == 0:
            blocks.append({"kind": "intro", "text": sc["summary"]})
        for part in sec["parts"]:
            blocks.append({"kind": "h2", "text": heading_case(part["h"])})
            lead = part.get("docx", {}).get("lead_items", 0)
            for item in part["items"][:lead]:
                blocks.append({"kind": "intro", "text": item})
            blocks.append({"kind": "steps", "items": part["items"][lead:]})
    return blocks
