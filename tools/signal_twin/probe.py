"""The signal twin's SML probe (``scenarios.py --probe``): ask the twin JMRI for one pair's Signal Mast Logic state.

JMRI's JSON server reports a mast's aspect, held and lit flags but nothing of its Signal Mast Logic, so with
``--probe`` the twin profile also runs ``jython/sml_probe.py``. After each clear case the scenarios write
``<profile>/probe/request-<n>.json`` naming the pair; the script answers with ``reply-<n>.json``: the destination's
enabled, active and valid flags, the source's active destination, the path's maximum speed, both masts' aspects,
the facing and protecting layout blocks with their sensors, and each block, turnout, sensor and mast the pair
requires with the state it requires and the state it has. ``probe_text`` turns the replies into ``probe.txt``; the
replies go to ``probe.json``. The script reads only; this module only writes request files in the twin profile.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

PROBE_DIR = "probe"
SERVE_ERROR = "serve.error"    # jython/sml_probe.py's ERROR: its request loop failed and no reply will come
ANY_BLOCK_STATE = 3        # a required block state the SML takes as satisfied by any state
NAMES = {"block": {1: "unknown", 2: "occupied", 3: "any", 4: "unoccupied", 8: "inconsistent"},
         "turnout": {1: "unknown", 2: "closed", 4: "thrown", 8: "inconsistent"},
         "sensor": {1: "unknown", 2: "active", 4: "inactive", 8: "inconsistent"}}


class Prober:
    """Writes one request file per pair and waits up to ``wait`` seconds for the script's reply. Once a request
    gets no reply (a timeout, or the script's ``serve.error``), the script is taken as down: later requests return
    that error at once instead of waiting again."""

    def __init__(self, folder: Path, wait: float, poll: float = 0.2) -> None:
        self.folder, self.wait, self.poll = folder, wait, poll
        self.count = 0
        self.down: str | None = None

    def ask(self, source: str, dest: str) -> dict[str, Any]:
        if self.down is not None:
            return {"error": f"probe skipped: {self.down}"}
        try:
            return self._ask(source, dest)
        except OSError as exc:
            self.down = f"cannot use the probe folder {self.folder}: {exc}"
            return {"error": self.down}

    def _ask(self, source: str, dest: str) -> dict[str, Any]:
        self.count += 1
        self.folder.mkdir(parents=True, exist_ok=True)
        stem = f"{self.count:04d}.json"
        tmp = self.folder / f"request-{stem}.tmp"
        tmp.write_text(json.dumps({"source": source, "dest": dest}), encoding="utf-8")
        os.replace(tmp, self.folder / f"request-{stem}")
        reply = self.folder / f"reply-{stem}"
        deadline = time.monotonic() + self.wait
        while not reply.exists():
            failed = self.folder / SERVE_ERROR
            if failed.exists():
                self.down = f"the probe script stopped: {failed.read_text('utf-8').strip()}"
                return {"error": self.down}
            if time.monotonic() > deadline:
                self.down = f"no probe reply in {self.wait:.0f} s ({reply.name})"
                return {"error": self.down}
            time.sleep(self.poll)
        try:
            data = json.loads(reply.read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"error": f"cannot read {reply.name}: {exc}"}
        return data if isinstance(data, dict) else {"error": f"{reply.name} is not an object"}


def state_name(kind: str, value: Any) -> str:
    if kind == "mast" or not isinstance(value, int):
        return str(value)
    return NAMES.get(kind, {}).get(value, str(value))


def unsatisfied(reply: dict[str, Any]) -> list[dict[str, Any]]:
    """The required states the pair does not have now (or could not be read), as the SML checks them."""
    out = []
    for c in reply.get("checks", []):
        if "error" in c or "want" not in c:
            out.append(c)
        elif c["want"] != c.get("have") and not (c["kind"] == "block" and c["want"] == ANY_BLOCK_STATE):
            out.append(c)
    return out


def _yes(value: Any) -> str:
    return "yes" if value is True else "no" if value is False else str(value)


def _mast(m: dict[str, Any] | None) -> str:
    if not m:
        return "-"
    return f"{m.get('name')}: {m.get('aspect')} (held {_yes(m.get('held'))}, lit {_yes(m.get('lit'))})"


def _layout_block(what: str, lb: dict[str, Any] | None) -> str:
    if not lb:
        return f"{what}: none"
    if "error" in lb:
        return f"{what}: {lb['error']}"
    text = (f"{what} {lb.get('name')}: occupancy {state_name('sensor', lb.get('occupancy'))}, "
            f"sensor {lb.get('sensor', '-')} {state_name('sensor', lb.get('sensor_state'))}, "
            f"block {state_name('block', lb.get('block_state'))}")
    shared = lb.get("sensor_shared_with")
    return text + (f"; sensor shared with {', '.join(shared)}" if shared else "")


def _check(c: dict[str, Any]) -> str:
    name = f"{c['kind']} {c.get('name', '?')}" + (" (auto)" if c.get("auto") else "")
    if "error" in c:
        return f"{name}: {c['error']}"
    return (f"{name} wants {state_name(c['kind'], c['want'])}, has {state_name(c['kind'], c.get('have'))}"
            + (f" [sensor {c['sensor']}]" if c.get("sensor") else ""))


def entry(pair: str, status: str, aspect: str | None, reply: dict[str, Any]) -> dict[str, Any]:
    return {"pair": pair, "case": "clear", "status": status, "aspect": aspect, "probe": reply}


def probe_text(entries: list[dict[str, Any]]) -> str:
    lines = [f"SML probe: {len(entries)} clear cases"]
    for e in entries:
        r = e["probe"]
        lines.append(f"{e['pair']}: clear {e['status']}, saw {e['aspect']}")
        if "error" in r:
            lines.append(f"  probe error: {r['error']}")
            continue
        lines.append(f"  SML: enabled {_yes(r.get('enabled'))}, active {_yes(r.get('active'))}, valid "
                     f"{_yes(r.get('valid'))}; active destination {r.get('active_destination') or 'none'}; "
                     f"max speed {r.get('max_speed')}")
        lines.append("  destinations: " + ", ".join(
            f"{d.get('name')} (enabled {_yes(d.get('enabled'))}, active {_yes(d.get('active'))})"
            for d in r.get("destinations", [])))
        lines.append(f"  source {_mast(r.get('source'))}; destination {_mast(r.get('dest'))}")
        lines.append("  " + _layout_block("facing block", r.get("facing_block")))
        lines.append("  " + _layout_block("protecting block", r.get("protecting_block")))
        checks, bad = r.get("checks", []), unsatisfied(r)
        if bad:
            lines.append(f"  not satisfied ({len(bad)} of {len(checks)}):")
            lines += [f"    {_check(c)}" for c in bad]
        else:
            lines.append(f"  every required state is satisfied ({len(checks)})")
    return "\n".join(lines) + "\n"
