"""analyze.py's runner log readers, standard library only; docs/jmri/speedmatching/README.md"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable, Sequence

from analyze_records import Event, LogError, PassRecord, RunRecord, StepRecord


_LINE = re.compile(r"^([\d.]+) (.*)$")
_RUN = re.compile(r"RUN loco=(.*) direction=(\w+)")
_CFG = re.compile(r"(\w+)=([^\s@]+)")
STATES = ("ACTIVE", "INACTIVE", "UNKNOWN", "INCONSISTENT")
# CFG names the runner logs -> the keyword names used here
CFG_KEYS = {
    "k": ("k", int),
    "rel": ("rel", float),
    "max": ("max_n", int),
    "settle": ("settle", int),
    "route": ("route", str),
    "low_max": ("low_max", int),
    "high_span": ("high_span", int),
    # distance mode (jython/distance_runner.py)
    "mode": ("mode", str),
    "target_mm": ("target_mm", float),
    "min_blocks": ("min_blocks", int),
    "max_s": ("max_s", float),
}


_OLD_EXT = re.compile(r"(East|West)[ _-]Main[ _-]Ext", re.I)


def check_names(lines: Iterable[str], source: str = "") -> None:
    """LogError for a log that still uses the old extension-track names East/West Main Ext: its East and
    West extension blocks would not match and the laps would come out short or missing."""
    if any(_OLD_EXT.search(line) for line in lines):
        raise LogError(
            "%s uses the old names East/West Main Ext; convert it first with "
            "speedmatch/rename_extension_tracks.py --apply" % (source or "a log")
        )


class _LogParser:
    """The state of parse_log() while it reads one log: the runs so far, the current run and step,
    and every sensor's last state. One method per message kind (HANDLERS)."""

    def __init__(self, loco: str | None, direction: str | None, source: str) -> None:
        self.loco, self.direction, self.source = loco, direction, source
        self.runs: list[RunRecord] = []
        self.run: RunRecord | None = None
        self.cur: StepRecord | None = None  # the current step
        self.seen: dict[int, int] = {}  # step -> times seen in this run
        self.active: dict[str, str] = {}  # sensor -> last state
        self.sensed: dict[int, set[str]] = {}  # id(run) -> sensor names the run logged, for check_route_sensors
        self.last_active: Event | None = None

    def new_run(self, loco: str, direction: str, t: float) -> RunRecord:
        run: RunRecord = {
            "loco": loco,
            "direction": direction,
            "steps": [],
            "cfg": {},
            "lengths": None,
            "log": self.source,
            "complete": False,
            "t0": t,
        }
        self.runs.append(run)
        return run

    def on_run(self, t: float, msg: str) -> None:
        mm = _RUN.match(msg)
        if not mm:
            return
        self.run = self.new_run(mm.group(1), mm.group(2), t)
        self.seen.clear()
        self.active.clear()
        self.cur = None

    def on_step(self, t: float, msg: str) -> None:
        if self.run is None:
            if self.loco is None or self.direction is None:
                raise LogError("%s has no RUN line: give loco and direction" % (self.source or "the log"))
            self.run = self.new_run(self.loco, self.direction, t)
        n = int(msg.split()[1])
        self.seen[n] = self.seen.get(n, 0) + 1
        self.cur = {"step": n, "occurrence": self.seen[n], "events": []}
        if self.run["cfg"].get("mode") == "distance":
            self.cur["measuring"] = False  # events count from this step's MEASURE line to its FREEZE
        self.run["steps"].append(self.cur)

    def on_cfg(self, t: float, msg: str) -> None:
        run = self.run
        if run is None:
            return
        for key, val in _CFG.findall(msg[4:]):
            if key in CFG_KEYS:
                name, conv = CFG_KEYS[key]
                run["cfg"][name] = conv(val)
        if run["cfg"].get("mode") == "pass":  # a pass-job log has no steps: not a run
            print(
                "note: %s is a pass-job log (mode=pass), skipped here; use infer_block_lengths.py "
                "--pass-log" % (self.source or "log"),
                file=sys.stderr,
            )
            self.runs.remove(run)
            self.run = self.cur = None

    def on_lengths(self, t: float, msg: str) -> None:
        if self.run is not None:
            self.run["lengths"] = json.loads(msg[8:])

    def on_stop(self, t: float, msg: str) -> None:
        if self.run is not None:
            self.run["complete"] = msg.strip() == "STOP all steps complete"

    def on_warmup(self, t: float, msg: str) -> None:
        self.cur = None

    def on_freeze(self, t: float, msg: str) -> None:
        if self.cur is not None and "measuring" in self.cur:  # distance mode: the runner took no block after this line
            self.cur["measuring"] = False

    def on_stepdone(self, t: float, msg: str) -> None:
        if self.cur is None:
            return
        m = re.match(r"STEPDONE \d+ reason=(\w*)", msg)
        self.cur["done_reason"] = m.group(1) if m else ""
        if "measuring" in self.cur:  # distance mode: later events belong to the next step
            self.cur["measuring"] = False

    def on_settle(self, t: float, msg: str) -> None:
        if self.cur is not None:
            self.cur["measuring"] = False  # distance mode: events count only from MEASURE on

    def on_measure(self, t: float, msg: str) -> None:
        if self.cur is None or self.last_active is None:
            return
        # the runner logs the SENS line of the event first, then MEASURE for it
        m = re.match(r"MEASURE \d+ from=(.*)$", msg)
        self.cur["measuring"] = True
        if m and self.last_active[1] == m.group(1):
            self.cur["events"].append(self.last_active)

    def on_sens(self, t: float, msg: str) -> None:
        name, st = msg[5:].rsplit(" ", 1)
        if self.run is not None:
            self.sensed.setdefault(id(self.run), set()).add(name)
        if st == "ACTIVE" and self.active.get(name) != "ACTIVE":
            self.last_active = Event(t, name)
            if self.cur is not None and self.cur.get("measuring", True):
                self.cur["events"].append(self.last_active)
        if st in STATES:  # any state counts: UNKNOWN between two ACTIVEs is a new ACTIVE
            self.active[name] = st

    # the message prefix each handler takes, checked in this order
    HANDLERS = (
        ("RUN ", on_run),
        ("STEP ", on_step),
        ("CFG ", on_cfg),
        ("LENGTHS ", on_lengths),
        ("STOP ", on_stop),
        ("WARMUP ", on_warmup),
        ("FREEZE ", on_freeze),
        ("STEPDONE ", on_stepdone),
        ("SETTLE ", on_settle),
        ("MEASURE ", on_measure),
        ("SENS ", on_sens),
    )

    def line(self, line: str) -> None:
        m = _LINE.match(line.strip())
        if not m:
            return
        t, msg = float(m.group(1)), m.group(2)
        for prefix, handler in self.HANDLERS:
            if msg.startswith(prefix):
                handler(self, t, msg)
                return


_PASS = re.compile(r"PASS step=(\d+) from=(.*) to=(.*)$")


def parse_pass_log(lines: Sequence[str], source: str = "") -> list[PassRecord]:
    """The passes in a pass-job log (jython/pass_runner.py). path is the PATH line before PASS (sensors
    expected from frm to to, [] in older logs), events every ACTIVE after the PASS line, reason the PASSDONE
    one ('' if the log has none). Every PASS line starts a pass."""
    check_names(lines, source)
    passes: list[PassRecord] = []
    loco = direction = ""
    cur: PassRecord | None = None
    active: dict[str, str] = {}
    path: list[str] = []
    for line in lines:
        m = _LINE.match(line.strip())
        if not m:
            continue
        t, msg = float(m.group(1)), m.group(2)
        if msg.startswith("RUN "):
            mm = _RUN.match(msg)
            if mm:
                loco, direction = mm.group(1), mm.group(2)
            active.clear()
            path = []
        elif msg.startswith("PATH "):
            path = msg[5:].strip().split(",")
        elif msg.startswith("PASS "):
            mm = _PASS.match(msg)
            if mm:
                cur = {
                    "loco": loco,
                    "direction": direction,
                    "step": int(mm.group(1)),
                    "frm": mm.group(2),
                    "to": mm.group(3),
                    "path": path,
                    "events": [],
                    "reason": "",
                    "log": source,
                }
                passes.append(cur)
        elif msg.startswith("PASSDONE ") and cur is not None:
            cur["reason"] = msg.split("reason=", 1)[-1].strip()
            cur = None
        elif msg.startswith("SENS "):
            _pass_sens(cur, active, t, msg)
    return passes


def _pass_sens(cur: PassRecord | None, active: dict[str, str], t: float, msg: str) -> None:
    name, st = msg[5:].rsplit(" ", 1)
    if cur is not None and st == "ACTIVE" and active.get(name) != "ACTIVE":
        cur["events"].append(Event(t, name))
    if st in STATES:
        active[name] = st
