#!/usr/bin/env hart-python
"""Signal twin scenarios from the Signal Mast Logic: every SML pair checked in one twin JMRI.

The pairs use the Layout Editor, so their protected blocks and turnouts exist only inside JMRI once layout-block
routing settles. The twin profile runs ``jython/sml_dump.py`` after the tables load; it writes each pair as JMRI
resolved it (blocks, turnouts, sensors, masts and their required states) to ``sml_dump.json``. With that one JMRI
kept up, each pair gets these cases:

- ``clear``: every block sensor inactive and every turnout closed, then the pair's turnouts, blocks and sensors set
  to the states the logic requires. The source mast must show a Basic aspect that is not Stop (ADR-011).
- ``occupied``: the clear state with one occupancy sensor of the protected blocks active, for each sensor in turn
  (blocks on one sensor in one case). The mast must show Stop, and a proceed aspect again once the sensor clears.
- ``conflict``: the clear state with one of the pair's turnouts set the other way. The mast must show Stop. A flip
  that lines another of the source's routes is not a conflict, so the next turnout is tried; a pair with none left
  is skipped and says so.

With ``--probe`` the profile also runs ``jython/sml_probe.py``, and after each clear case the run asks it for the
pair's Signal Mast Logic state (``probe.py``); the answers go to ``probe.json`` and ``probe.txt``. ``--smoke`` keeps
one occupied case per sensor. The twin copy's logic delay is ``--logic-delay``; a failed case exits 1.

Nothing else is expected: which proceed aspect shows (Clear, Approach, Diverging...) depends on the next mast and
the route, so it is recorded, not judged. Results go to ``<scratch>/scenarios.json`` and ``scenarios.txt``. The
safety checks of ``run_twin.prepare`` (twin copy, profile, operating flag) run before JMRI starts; nothing here
reaches a broker or a host.

    python3 tools/signal_twin/scenarios.py --scratch <empty folder> [--only "Mast 4RA"] [--limit 5] [--probe] [--smoke]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from collections.abc import Callable, Mapping
from typing import Any, Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
from run_twin import (  # noqa: E402
    ACTIVE,
    CLOSED,
    INACTIVE,
    LAUNCHERS,
    THROWN,
    DeviceSetter,
    JsonClient,
    Names,
    Pause,
    Settle,
    TwinSession,
    all_block_sensors,
    await_aspect,
    settle_times,
    shared_feedback,
    turnout_feedback,
)
from probe import PROBE_DIR, Prober, entry, probe_text  # noqa: E402
from twin_profile import SML_DUMP_SCRIPT, SML_PROBE_SCRIPT  # noqa: E402
from twin_tables import TwinError, paths  # noqa: E402
from hartlib.core.errors import HartlibError  # noqa: E402
from hartlib.layout.tables_sml import DISCOVERED, read_discovered  # noqa: E402

STOP = "Stop"
PROCEED = frozenset({"Clear", "Approach", "Diverging Clear", "Diverging Approach"})
BASIC_ASPECTS = PROCEED | {STOP, "Unlit"}  # JMRI's xml/signals/basic/aspects.xml, checked at start
DUMP_NAME = "sml_dump.json"
Kind = Literal["resolve", "clear", "occupied", "conflict"]
Expect = Literal["proceed", "stop", "skip"]
Status = Literal["pass", "fail", "skip"]


class Item(NamedTuple):
    name: str
    system: str
    state: int
    auto: bool
    sensor: str | None = None  # a block's occupancy sensor


class Pair(NamedTuple):
    source: str
    source_system: str
    dest: str
    enabled: bool
    blocks: tuple[Item, ...]
    turnouts: tuple[Item, ...]
    sensors: tuple[Item, ...]
    masts: tuple[tuple[str, str], ...]  # (mast, the aspect it must show): recorded, not set
    problems: tuple[str, ...]

    @property
    def label(self) -> str:
        return f"{self.source} -> {self.dest}"


class Case(NamedTuple):
    pair: Pair
    kind: Kind
    expect: Expect
    sensors: dict[str, int]
    turnouts: dict[str, int]
    blocks: tuple[str, ...] = ()
    turnout: str | None = None
    note: str = ""
    sensor: str | None = None


class CaseResult(NamedTuple):
    case: Case
    status: Status
    aspect: str | None
    seconds: float
    release_aspect: str | None = None


def check_basic_aspects(jmri_home: Path) -> None:
    """Refuse a JMRI whose Basic aspect list is not the one this module judges (ADR-011)."""
    path = jmri_home / "xml/signals/basic/aspects.xml"
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise TwinError(f"cannot read the Basic aspects {path}: {exc}") from exc
    found = {(a.findtext("name") or "").strip() for a in root.iter("aspect")}
    if found != BASIC_ASPECTS:
        raise TwinError(f"{path} lists aspects {sorted(found)}, not the Basic set {sorted(BASIC_ASPECTS)}")


def _items(raw: list[dict[str, Any]], what: str, problems: list[str], block: bool = False) -> tuple[Item, ...]:
    out = []
    for r in raw:
        if "error" in r or "state" not in r:
            problems.append(f"{what} {r.get('name', '?')}: {r.get('error', 'no state')}")
            continue
        if int(r["state"]) not in (2, 4):  # ACTIVE/INACTIVE or CLOSED/THROWN; anything else fails the pair, not the run
            problems.append(f"{what} {r.get('name', '?')}: required state {r['state']} is not one the twin can set")
            continue
        if block and not r.get("sensor"):
            problems.append(f"block {r['name']} has no occupancy sensor")
            continue
        out.append(Item(r["name"], r["system"], int(r["state"]), bool(r["auto"]), r.get("sensor")))
    return tuple(out)


def _masts(raw: list[dict[str, Any]], problems: list[str]) -> tuple[tuple[str, str], ...]:
    """The pair's masts; an entry JMRI could not read (``{"error": ...}``) is a problem of that pair only."""
    out = []
    for m in raw:
        if "name" not in m:
            problems.append(f"mast: {m.get('error', 'no name')}")
            continue
        out.append((m["name"], str(m.get("state"))))
    return tuple(out)


def parse_dump(data: list[dict[str, Any]]) -> list[Pair]:
    """The pairs of an ``sml_dump.json``; a pair JMRI could not resolve keeps its problems and fails its case."""
    if not isinstance(data, list):
        raise TwinError("the SML dump is not a list of pairs")
    pairs = []
    for raw in data:
        problems: list[str] = []
        try:
            pair = Pair(
                raw["source"],
                raw["source_system"],
                raw["dest"],
                bool(raw["enabled"]),
                _items(raw["blocks"], "block", problems, block=True),
                _items(raw["turnouts"], "turnout", problems),
                _items(raw["sensors"], "sensor", problems),
                _masts(raw["masts"], problems),
                (),
            )
        except (KeyError, TypeError) as exc:
            raise TwinError(f"the SML dump has a malformed pair {raw!r:.200}: {exc!r}") from exc
        if not raw.get("use_layout_editor"):
            problems.append("does not use the Layout Editor")
        if not pair.blocks:
            problems.append("JMRI resolved no protected block")
        pairs.append(pair._replace(problems=tuple(problems)))
    return pairs


def read_dump(profile: Path, proc: subprocess.Popen[bytes], timeout: float) -> list[Pair]:
    """Wait for the dump the profile's script writes once the SML settles; an error file or a JMRI exit ends it."""
    done, error = profile / DUMP_NAME, profile / "sml_dump.error"
    deadline = time.monotonic() + timeout
    while not done.exists():
        if error.exists():
            raise TwinError(f"the SML dump failed in JMRI: {error.read_text('utf-8').strip()}")
        code = proc.poll()
        if code is not None:
            raise TwinError(f"JMRI exited ({code}) before the SML dump was written")
        if time.monotonic() > deadline:
            raise TwinError(f"no SML dump in {profile} after {timeout:.0f} s")
        time.sleep(1.0)
    try:
        return parse_dump(json.loads(done.read_text("utf-8")))
    except json.JSONDecodeError as exc:
        raise TwinError(f"cannot read the SML dump {done}: {exc}") from exc


def sml_pairs(root: ET.Element) -> set[tuple[str, str]]:
    """The (source, destination) pairs a tables or discovered-SML tree stores."""
    return {
        (sml.get("source", ""), dest.get("destination", ""))
        for sml in root.iter("signalmastlogic")
        for dest in sml.iter("destinationMast")
    }


def pair_counts(
    stored: set[tuple[str, str]], discovered: set[tuple[str, str]], runtime: set[tuple[str, str]]
) -> dict[str, Any]:
    def names(pairs: set[tuple[str, str]]) -> list[str]:
        return [f"{s} -> {d}" for s, d in sorted(pairs)]

    return {
        "stored": len(stored),
        "discovered": len(discovered),
        "runtime": len(runtime),
        "stored_not_discovered": names(stored - discovered),
        "discovered_not_stored": names(discovered - stored),
        "stored_not_in_jmri": names(stored - runtime),
        "in_jmri_not_stored": names(runtime - stored),
    }


def _set(points: dict[str, int], name: str, state: int, shared: Mapping[str, tuple[str, ...]]) -> None:
    """Set a turnout and every turnout that shares its feedback sensors (``run_twin.shared_feedback``)."""
    for n in (name, *shared.get(name, ())):
        points[n] = state


def clear_state(
    pair: Pair, block_sensors: list[str], turnouts: list[str], shared: Mapping[str, tuple[str, ...]] | None = None
) -> tuple[dict[str, int], dict[str, int]]:
    """Every block sensor inactive and every turnout closed, then the pair's required states on top; a turnout
    that shares a route turnout's feedback sensors takes the route turnout's state."""
    sensors = dict.fromkeys(block_sensors, INACTIVE)
    sensors.update({b.sensor: b.state for b in pair.blocks if b.sensor})  # Block OCCUPIED/UNOCCUPIED = 2/4
    sensors.update({s.system: s.state for s in pair.sensors})
    points = dict.fromkeys(turnouts, CLOSED)
    for t in pair.turnouts:
        _set(points, t.system, t.state, shared or {})
    return sensors, points


def _lines(other: Pair, points: dict[str, int]) -> bool:
    return all(points.get(t.system) == t.state for t in other.turnouts)


def plan_cases(
    pairs: list[Pair],
    block_sensors: list[str],
    turnouts: list[str],
    shared: Mapping[str, tuple[str, ...]] | None = None,
) -> list[Case]:
    """The cases of every pair, in run order (see the module text). ``shared``: ``run_twin.shared_feedback``."""
    by_source: dict[str, list[Pair]] = {}
    for p in pairs:
        by_source.setdefault(p.source, []).append(p)
    cases: list[Case] = []
    for pair in pairs:
        if pair.problems or not pair.enabled:
            cases.append(
                Case(
                    pair,
                    "resolve",
                    "skip" if not pair.problems else "proceed",
                    {},
                    {},
                    note="; ".join(pair.problems) or "pair disabled",
                )
            )
            continue
        sensors, points = clear_state(pair, block_sensors, turnouts, shared)
        cases.append(Case(pair, "clear", "proceed", sensors, points))
        on_sensor: dict[str, list[str]] = {}
        for block in pair.blocks:
            if block.state == INACTIVE and block.sensor is not None:
                on_sensor.setdefault(block.sensor, []).append(block.name)
        for sensor, names in on_sensor.items():
            occupied = {**sensors, sensor: ACTIVE}
            cases.append(Case(pair, "occupied", "stop", occupied, points, blocks=tuple(names), sensor=sensor))
        others = [o for o in by_source[pair.source] if o is not pair]
        for t in pair.turnouts:
            flipped = dict(points)
            _set(flipped, t.system, THROWN if t.state == CLOSED else CLOSED, shared or {})
            lined = [o.dest for o in others if _lines(o, flipped)]
            if not lined:
                cases.append(Case(pair, "conflict", "stop", sensors, flipped, turnout=t.name))
                break
        else:
            note = (
                "no turnout to set against the route"
                if not pair.turnouts
                else "every turnout flip lines another route from the source"
            )
            cases.append(Case(pair, "conflict", "skip", sensors, points, note=note))
    return cases


def _matches(expect: Expect, aspect: str | None) -> bool:
    return aspect == STOP if expect == "stop" else aspect in PROCEED


def run_cases(
    client: JsonClient,
    setter: DeviceSetter,
    cases: list[Case],
    wait: float,
    settle: Settle,
    after_clear: Callable[[CaseResult], None] | None = None,
) -> list[CaseResult]:
    """Run the cases in order, each read ``settle`` after its change. One whose aspect matched already waits the hold,
    so the old aspect cannot pass it; an occupied case then clears its sensor and expects a proceed aspect again.
    ``after_clear`` (the ``--probe`` hook) gets each clear case's result while its devices are still set."""
    last: dict[str, str | None] = {}
    results = []
    for case in cases:
        mast = case.pair.source_system
        if case.expect == "skip" or case.kind == "resolve":
            status: Status = "skip" if case.expect == "skip" else "fail"
            results.append(CaseResult(case, status, None, 0.0))
            continue
        t0 = time.monotonic()
        setter.apply(case.sensors, case.turnouts)
        expect = case.expect

        def want(a: str | None, e: Expect = expect) -> bool:
            return _matches(e, a)

        # why: a conflict case changes only route turnouts out of line from the clear state before it
        first = settle.out if case.kind == "conflict" else settle.into
        hold = settle.hold if mast not in last or want(last[mast]) else 0.0
        aspect, ok = await_aspect(client, mast, want, wait, Pause(first, hold))
        last[mast] = aspect
        release = None
        if case.kind == "occupied" and case.sensor is not None:
            setter.apply({**case.sensors, **{b.sensor: b.state for b in case.pair.blocks if b.sensor}}, case.turnouts)
            release, back = await_aspect(client, mast, lambda a: a in PROCEED, wait, Pause(settle.into))
            last[mast] = release
            ok = ok and back
        results.append(CaseResult(case, "pass" if ok else "fail", aspect, round(time.monotonic() - t0, 2), release))
        if after_clear is not None and case.kind == "clear":
            after_clear(results[-1])
    return results


def result_json(r: CaseResult) -> dict[str, Any]:
    p = r.case.pair
    return {
        "pair": p.label,
        "kind": r.case.kind,
        "status": r.status,
        "expect": r.case.expect,
        "aspect": r.aspect,
        "release_aspect": r.release_aspect,
        "seconds": r.seconds,
        "occupied_blocks": list(r.case.blocks),
        "sensor": r.case.sensor,
        "turnout": r.case.turnout,
        "note": r.case.note,
        "blocks": [b.name for b in p.blocks],
        "turnouts": {t.name: "thrown" if t.state == THROWN else "closed" for t in p.turnouts},
    }


def counts(results: list[CaseResult]) -> dict[str, dict[str, int]]:
    out: dict[str, Counter[str]] = {}
    for r in results:
        out.setdefault(r.case.kind, Counter())[r.status] += 1
    return {k: dict(v) for k, v in sorted(out.items())}


def summary_text(report: dict[str, Any], results: list[CaseResult], shown: int = 20) -> str:
    pc = report["pairs"]
    lines = [
        f"SML pairs: {pc['stored']} stored in the tables, {pc['discovered']} in discovered_sml.xml, "
        f"{pc['runtime']} in JMRI",
        f"JMRI ready in {report['start_to_ready_s']} s, SML dump in {report['dump_s']} s, "
        f"cases in {report['cases_s']} s, stop: {report['stop']}",
        f"{'smoke' if report['smoke'] else 'full'} run, SML logic delay {report['logic_delay_ms']} ms in the twin copy",
    ]
    for key in ("stored_not_discovered", "discovered_not_stored", "stored_not_in_jmri", "in_jmri_not_stored"):
        if pc[key]:
            lines.append(f"{key.replace('_', ' ')}: {', '.join(pc[key])}")
    for kind, c in report["counts"].items():
        lines.append(f"{kind}: " + ", ".join(f"{n} {s}" for s, n in sorted(c.items())))
    failed = [r for r in results if r.status == "fail"]
    lines.append(f"{len(failed)} failed" + (f"; the first {shown}:" if len(failed) > shown else ":" if failed else ""))
    for r in failed[:shown]:
        j = result_json(r)
        held = j["occupied_blocks"]
        what = (
            f" block{'s' if len(held) > 1 else ''} {', '.join(held)}"
            if held
            else f" turnout {j['turnout']}"
            if j["turnout"]
            else ""
        )
        route = ", ".join(f"{k} {v}" for k, v in j["turnouts"].items()) or "no turnouts"
        lines.append(
            f"  FAIL {j['pair']} {j['kind']}{what}: expected {j['expect']}, saw {j['aspect']}"
            + (f", after release {j['release_aspect']}" if j["kind"] == "occupied" else "")
            + f" [blocks {', '.join(j['blocks']) or '-'}; {route}]"
            + (f" {j['note']}" if j["note"] else "")
        )
    return "\n".join(lines) + "\n"


def smoke_cases(cases: list[Case]) -> list[Case]:
    seen: set[str] = set()
    out = []
    for case in cases:
        if case.kind == "occupied" and case.sensor is not None:
            if case.sensor in seen:
                continue
            seen.add(case.sensor)
        out.append(case)
    return out


def select(pairs: list[Pair], only: list[str], limit: int | None) -> list[Pair]:
    chosen = [p for p in pairs if not only or p.source in only]
    if only and not chosen:
        raise TwinError(f"no SML pair has a source named {', '.join(only)}")
    return chosen[:limit] if limit else chosen


def run(args: argparse.Namespace) -> tuple[dict[str, Any], list[CaseResult]]:
    check_basic_aspects(args.jmri_home)
    try:
        stored = sml_pairs(ET.parse(args.tables).getroot())
    except (OSError, ET.ParseError) as exc:
        raise TwinError(f"cannot read {args.tables}: {exc}") from exc
    if not stored:
        raise TwinError(f"{args.tables} has no Signal Mast Logic")
    try:
        logics, _ = read_discovered(args.discovered)
    except HartlibError as exc:
        raise TwinError(f"cannot read the discovered SML: {exc}") from exc
    discovered = {(lg.get("source", ""), d.get("destination", "")) for lg in logics for d in lg.iter("destinationMast")}
    session = TwinSession(
        args.scratch,
        args.tables,
        args.port,
        args.jmri_home,
        sorted(stored)[0][0],
        args.timeout,
        scripts(args.probe),
        args.jmri,
        args.logic_delay,
    )
    with session as s:
        if s.client is None or s.proc is None:
            raise TwinError("the twin session did not start JMRI")
        names = Names(s.root)
        feedback = turnout_feedback(s.root, names)
        block_sensors = all_block_sensors(s.root)
        setter = DeviceSetter(s.client, feedback)
        setter.set_all_known(block_sensors)  # every case starts from known states, as the layout does
        t0 = time.monotonic()
        pairs = read_dump(s.twin.profile, s.proc, args.timeout)
        dump_s = round(time.monotonic() - t0, 1)
        cases = plan_cases(
            select(pairs, args.only, args.limit), block_sensors, sorted(feedback), shared_feedback(feedback)
        )
        if args.smoke:
            cases = smoke_cases(cases)
        probed: list[dict[str, Any]] = []
        hook = probe_hook(Prober(s.twin.profile / PROBE_DIR, args.probe_wait), probed) if args.probe else None
        t1 = time.monotonic()
        results = run_cases(s.client, setter, cases, args.wait, settle_times(s.logic_delay_ms), hook)
        cases_s = round(time.monotonic() - t1, 1)
    runtime = {(p.source, p.dest) for p in pairs}
    report = {
        "pairs": pair_counts(stored, discovered, runtime),
        "renamed": s.renamed,
        "start_to_ready_s": s.start_to_ready_s,
        "dump_s": dump_s,
        "cases_s": cases_s,
        "stop": s.stop,
        "smoke": args.smoke,
        "logic_delay_ms": s.logic_delay_ms,
        "counts": counts(results),
        "results": [result_json(r) for r in results],
    }
    if args.probe:
        report["probe"] = probed  # main writes it to probe.json, not scenarios.json
    return report, results


def scripts(probe: bool) -> tuple[Path, ...]:
    """The twin's Jython scripts: the SML dump, and the SML probe with ``--probe``."""
    return (SML_DUMP_SCRIPT, SML_PROBE_SCRIPT) if probe else (SML_DUMP_SCRIPT,)


def probe_hook(prober: Prober, out: list[dict[str, Any]]) -> Callable[[CaseResult], None]:
    """The ``run_cases`` hook that asks the probe for each clear case's pair and keeps the answer in ``out``."""

    def hook(r: CaseResult) -> None:
        p = r.case.pair
        out.append(entry(p.label, r.status, r.aspect, prober.ask(p.source_system, p.dest)))

    return hook


def write_report(scratch: Path, report: dict[str, Any], results: list[CaseResult]) -> str:
    """Write scenarios.json and scenarios.txt, and probe.json and probe.txt when the report holds probe answers."""
    probed = report.pop("probe", None)
    (scratch / "scenarios.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    text = summary_text(report, results)
    (scratch / "scenarios.txt").write_text(text, encoding="utf-8")
    if probed is not None:
        (scratch / "probe.json").write_text(json.dumps(probed, indent=1) + "\n", encoding="utf-8")
        (scratch / "probe.txt").write_text(probe_text(probed), encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scratch", type=Path, required=True, help="an empty or new folder for this run's files")
    parser.add_argument("--tables", type=Path, default=paths.TABLES_XML)
    parser.add_argument("--discovered", type=Path, default=DISCOVERED)
    parser.add_argument("--jmri-home", type=Path, default=Path("/Applications/JMRI"))
    parser.add_argument("--port", type=int, default=22057, help="JSON server port (not PanelPro's 2056)")
    parser.add_argument(
        "--jmri",
        choices=sorted(LAUNCHERS),
        default="gui",
        help="gui: the PanelPro app (loads the Layout Editor panels the SML pairs need); "
        "faceless: JmriFaceless (no panel, so no pair resolves)",
    )
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds to wait for JMRI and the SML dump")
    parser.add_argument("--wait", type=float, default=8.0, help="seconds a case waits for its aspect")
    parser.add_argument(
        "--logic-delay",
        type=int,
        default=100,
        help="SML logic delay in ms set in the twin copy only (the tables keep theirs); the settle times follow it",
    )
    parser.add_argument(
        "--smoke", action="store_true", help="every clear and conflict case, one occupied case per occupancy sensor"
    )
    parser.add_argument("--only", action="append", default=[], help="run only pairs from this source mast")
    parser.add_argument("--limit", type=int, help="run only the first N pairs")
    parser.add_argument(
        "--probe",
        action="store_true",
        help="after each clear case, read the pair's SML state in JMRI; writes probe.json, probe.txt",
    )
    parser.add_argument("--probe-wait", type=float, default=15.0, help="seconds to wait for each probe reply")
    args = parser.parse_args(argv)
    if args.probe_wait <= 0:
        parser.error("--probe-wait must be more than 0 seconds")
    if args.logic_delay <= 0:
        parser.error("--logic-delay must be more than 0 ms: the hold that keeps an old aspect from passing follows it")
    args.scratch = args.scratch.resolve()
    if args.scratch.exists() and any(args.scratch.iterdir()):
        print(f"scenarios: {args.scratch} is not empty; give a fresh folder", file=sys.stderr)
        return 2
    args.scratch.mkdir(parents=True, exist_ok=True)
    try:
        report, results = run(args)
    except TwinError as exc:
        print(f"scenarios: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"scenarios: I/O or JMRI JSON connection error (port {args.port}): {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("scenarios: interrupted, no report written; a twin JMRI it had started was stopped", file=sys.stderr)
        return 130
    probing = "probe" in report
    text = write_report(args.scratch, report, results)
    print(text, end="")
    print(
        f"scenarios: report {args.scratch / 'scenarios.txt'} and scenarios.json"
        + (f"; SML probe {args.scratch / 'probe.txt'} and probe.json" if probing else "")
    )
    return 1 if any(r.status == "fail" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
