#!/usr/bin/env python3
"""Run the signal twin once: headless JMRI on the twin tables copy, one block occupied, one mast read over JSON.

Every run makes a fresh scratch folder with the twin tables copy (``twin_tables``) and a twin profile with no hardware
connection (``twin_profile``), checks both and the operating flag, and only then starts ``JmriFaceless`` from the JMRI
install on that profile and settings folder. The JSON server listens on ``--port``; the runner talks to it on
127.0.0.1 only. It never publishes to MQTT, commands a turnout, Stores, or uses a host. JMRI is stopped through its
own process group (the launcher and its java child), never by name.

    python3 tools/signal_twin/run_twin.py --scratch <empty folder> [--mast "Mast 4RA"] [--block "OS Switch 3"]

Prints the timings and aspects and writes them to ``<scratch>/result.json``.
"""
from __future__ import annotations

import argparse
import codecs
import json
import os
import signal
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_profile import TwinProfile, check_profile, write_profile  # noqa: E402
from twin_tables import TwinError, build_twin, check_twin_tables, paths, summary  # noqa: E402

OPERATING = paths.REPO_ROOT / "tools/hosts/operating.sh"
ACTIVE, INACTIVE = 2, 4          # JMRI JSON sensor states
CLOSED, THROWN = 2, 4            # JMRI JSON turnout states
HOST = "127.0.0.1"


def operating_status() -> str:
    """The first line of ``operating.sh status``: "not operating" or who is operating."""
    try:
        proc = subprocess.run([str(OPERATING), "status"], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TwinError(f"cannot read the operating flag with {OPERATING}: {exc}") from exc
    lines = (proc.stdout or proc.stderr).strip().splitlines()
    return lines[0] if lines else f"operating.sh status printed nothing (exit {proc.returncode})"


def block_sensor(tables: ET.Element, block: str) -> str:
    """The occupancy sensor of the layout block whose user name is ``block``, in the parsed twin copy."""
    for lb in tables.iter("layoutblock"):
        if (lb.findtext("userName") or "").strip() == block:
            sensor = lb.get("occupancysensor", "")
            if not sensor:
                raise TwinError(f"layout block {block!r} has no occupancy sensor")
            return sensor
    raise TwinError(f"no layout block named {block!r} in the twin tables")


def system_name(tables: ET.Element, tag: str, name: str) -> str:
    """The system name of the ``tag`` bean (sensor, signalmast) whose user or system name is ``name``."""
    for bean in tables.iter(tag):
        system = (bean.findtext("systemName") or "").strip()
        if name in (system, (bean.findtext("userName") or "").strip()):
            return system
    raise TwinError(f"no {tag} named {name!r} in the twin tables")


class JsonClient:
    """A JMRI JSON socket client: one object per message, replies read back by type and name."""

    def __init__(self, port: int, timeout: float) -> None:
        self.sock = socket.create_connection((HOST, port), timeout=timeout)
        self.buf = ""
        self.decoder = json.JSONDecoder()
        self.utf8 = codecs.getincrementaldecoder("utf-8")()  # a character split across two recv chunks

    def close(self) -> None:
        self.sock.close()

    def _next(self, deadline: float) -> Any:
        while True:
            text = self.buf.lstrip()
            if text:
                try:
                    obj, end = self.decoder.raw_decode(text)
                    self.buf = text[end:]
                    return obj
                except json.JSONDecodeError:
                    pass
            if time.monotonic() > deadline:
                raise TwinError("no reply from the JMRI JSON server in time")
            try:
                chunk = self.sock.recv(65536)
            except TimeoutError:  # the socket's own timeout is one quiet spell; the caller's deadline decides
                continue
            if not chunk:
                raise TwinError("JMRI closed the JSON connection")
            self.buf += self.utf8.decode(chunk)

    def request(self, kind: str, name: str, method: str = "get", wait: float = 10.0, **data: Any) -> dict[str, Any]:
        message = {"type": kind, "method": method, "data": {"name": name, **data}}
        self.sock.sendall((json.dumps(message) + "\n").encode("utf-8"))
        deadline = time.monotonic() + wait
        while True:
            reply = self._next(deadline)
            for item in reply if isinstance(reply, list) else [reply]:
                if item.get("type") == "error":
                    raise TwinError(f"JMRI JSON error for {kind} {name!r}: {item.get('data')}")
                if item.get("type") == kind and item.get("data", {}).get("name") == name:
                    return dict(item["data"])


def start_jmri(jmri_home: Path, twin: TwinProfile, log: Path) -> subprocess.Popen[bytes]:
    launcher = jmri_home / "JmriFaceless.command"
    if not launcher.is_file():
        raise TwinError(f"no JmriFaceless launcher at {launcher}")
    with log.open("wb") as out:
        return subprocess.Popen([str(launcher), f"--settingsdir={twin.settings}", f"--profile={twin.profile}"],
                                cwd=twin.settings, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)


def stop_jmri(proc: subprocess.Popen[bytes], grace: float = 30.0) -> str:
    """Stop the launcher's process group (it and its java child) by its id; return how it ended."""
    if proc.poll() is not None:
        return f"already exited ({proc.returncode})"
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        proc.wait(10)
        return f"exited before the stop ({proc.returncode})"
    try:
        proc.wait(grace)
        return "stopped (SIGTERM)"
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(10)
        return "killed (SIGKILL)"


def wait_ready(proc: subprocess.Popen[bytes], port: int, mast: str, timeout: float) -> JsonClient:
    """Wait until the JSON server answers for ``mast``: the tables load before the server starts (profile order)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise TwinError(f"JMRI exited ({proc.returncode}) before it was ready")
        try:
            client = JsonClient(port, 5.0)
        except OSError:
            time.sleep(0.5)
            continue
        client.request("signalMast", mast, wait=15.0)
        return client
    raise TwinError(f"JMRI JSON server on port {port} did not answer within {timeout:.0f} s")


def watch_aspect(client: JsonClient, mast: str, before: str | None, wait: float) -> str | None:
    """Poll the mast until its aspect differs from ``before`` or ``wait`` seconds pass; return the last aspect.
    With ``before`` None it polls the whole window, so the reading is the aspect the mast settled on."""
    deadline = time.monotonic() + wait
    aspect = before
    while time.monotonic() < deadline:
        aspect = client.request("signalMast", mast).get("aspect")
        if before is not None and aspect != before:
            break
        time.sleep(0.5)
    return aspect


def prepare(scratch: Path, tables: Path, port: int, scripts: tuple[Path, ...] = ()) -> tuple[TwinProfile, str]:
    """Build and check the twin copy and profile; refuse when the layout is being operated. ``scripts`` are the
    twin's own read-only Jython scripts the profile runs after the tables load (``twin_profile.ALLOWED_SCRIPTS``)."""
    copy = scratch / "twin" / "tables.xml"
    renames = build_twin(tables, copy)
    twin = write_profile(scratch / "jmri", copy, port, scripts)
    check_twin_tables(twin.tables)
    check_profile(twin)
    status = operating_status()
    if status != "not operating":
        raise TwinError(f"the operating flag says {status!r}; the twin does not start while the layout is operated")
    return twin, summary(renames)


class Feedback(NamedTuple):
    """A TWOSENSOR turnout's feedback sensors, by system name: ``thrown`` (sensor1) and ``closed`` (sensor2)."""
    thrown: str
    closed: str


class Names:
    """System names by user or system name, for one parsed tables tree, built once."""

    def __init__(self, tables: ET.Element) -> None:
        self.by_tag: dict[str, dict[str, str]] = {}
        for tag in ("sensor", "turnout", "signalmast"):
            index: dict[str, str] = {}
            for bean in tables.iter(tag):
                system = (bean.findtext("systemName") or "").strip()
                if system:
                    index[system] = system
                    user = (bean.findtext("userName") or "").strip()
                    if user:
                        index.setdefault(user, system)
            self.by_tag[tag] = index

    def system(self, tag: str, name: str) -> str:
        try:
            return self.by_tag[tag][name]
        except KeyError:
            raise TwinError(f"no {tag} named {name!r} in the twin tables") from None


def turnout_feedback(tables: ET.Element, names: Names) -> dict[str, Feedback | None]:
    """Each turnout's system name and its feedback sensors: None for DIRECT, a ``Feedback`` for TWOSENSOR. Any
    other mode (or an inverted TWOSENSOR) is refused: the twin would not know which sensor to set."""
    out: dict[str, Feedback | None] = {}
    for bean in tables.iter("turnout"):
        system = (bean.findtext("systemName") or "").strip()
        mode = bean.get("feedback", "DIRECT")
        if mode == "DIRECT":
            out[system] = None
        elif mode == "TWOSENSOR" and bean.get("inverted", "false") == "false":
            out[system] = Feedback(names.system("sensor", bean.get("sensor1", "")),
                                   names.system("sensor", bean.get("sensor2", "")))
        else:
            raise TwinError(f"turnout {system}: feedback {mode} inverted={bean.get('inverted')} "
                            "is not one the twin sets")
    return out


class DeviceSetter:
    """Posts sensor and turnout states over JSON, only where they differ from what it last posted.
    A turnout with feedback gets its feedback sensors set too, so its known state follows the command."""

    def __init__(self, client: JsonClient, feedback: Mapping[str, Feedback | None]) -> None:
        self.client = client
        self.feedback = dict(feedback)
        self.sensors: dict[str, int] = {}
        self.turnouts: dict[str, int] = {}

    def sensor(self, name: str, state: int) -> None:
        if state not in (ACTIVE, INACTIVE):
            raise TwinError(f"sensor {name}: state {state} is not ACTIVE or INACTIVE")
        if self.sensors.get(name) != state:
            self.client.request("sensor", name, "post", state=state)
            self.sensors[name] = state

    def turnout(self, name: str, state: int) -> None:
        if state not in (CLOSED, THROWN):
            raise TwinError(f"turnout {name}: state {state} is not CLOSED or THROWN")
        if name not in self.feedback:
            raise TwinError(f"turnout {name} is not in the twin tables")
        fb = self.feedback[name]
        if fb is not None:
            self.sensor(fb.thrown, ACTIVE if state == THROWN else INACTIVE)
            self.sensor(fb.closed, ACTIVE if state == CLOSED else INACTIVE)
        if self.turnouts.get(name) != state:
            self.client.request("turnout", name, "post", state=state)
            self.turnouts[name] = state

    def apply(self, sensors: Mapping[str, int], turnouts: Mapping[str, int]) -> None:
        """Set every named turnout and sensor (posting only the changes)."""
        for name, state in turnouts.items():
            self.turnout(name, state)
        for name, state in sensors.items():
            self.sensor(name, state)

    def set_all_known(self, sensors: list[str], state: int = INACTIVE, turnout_state: int = CLOSED) -> None:
        """Post a known state to every turnout in the tables and to ``sensors``, whatever was posted before."""
        self.sensors.clear()
        self.turnouts.clear()
        self.apply(dict.fromkeys(sensors, state), dict.fromkeys(self.feedback, turnout_state))


def await_aspect(client: JsonClient, mast: str, want: Callable[[str | None], bool], wait: float,
                 hold: float = 0.0) -> tuple[str | None, bool]:
    """Poll ``mast`` until ``want(aspect)`` holds and at least ``hold`` seconds have passed, or ``wait`` runs out;
    return the last aspect and whether it matched. ``hold`` covers an aspect that already matched before the change
    (the SML logic delay): without it the old aspect would pass."""
    start = time.monotonic()
    while True:
        aspect = client.request("signalMast", mast).get("aspect")
        elapsed = time.monotonic() - start
        if want(aspect) and elapsed >= hold:
            return aspect, True
        if elapsed >= wait:
            return aspect, False
        time.sleep(0.25)


class TwinSession:
    """One twin JMRI for many cases: ``with TwinSession(...) as s:`` builds and checks the copy and profile, checks
    the operating flag, starts JMRI and waits for the JSON server; on exit it stops JMRI by its process group."""

    def __init__(self, scratch: Path, tables: Path, port: int, jmri_home: Path, ready_mast: str,
                 timeout: float = 240.0, scripts: tuple[Path, ...] = ()) -> None:
        self.scratch, self.tables, self.port, self.jmri_home = scratch, tables, port, jmri_home
        self.ready_mast, self.timeout, self.scripts = ready_mast, timeout, scripts
        self.proc: subprocess.Popen[bytes] | None = None
        self.client: JsonClient | None = None
        self.stop = ""
        self.start_to_ready_s = 0.0

    def __enter__(self) -> TwinSession:
        self.twin, self.renamed = prepare(self.scratch, self.tables, self.port, self.scripts)
        self.root = ET.parse(self.twin.tables).getroot()
        self.names = Names(self.root)
        mast = self.names.system("signalmast", self.ready_mast)
        t0 = time.monotonic()
        self.proc = start_jmri(self.jmri_home, self.twin, self.scratch / "jmri.log")
        try:
            self.client = wait_ready(self.proc, self.port, mast, self.timeout)
        except BaseException:
            self.stop = stop_jmri(self.proc)
            raise
        self.start_to_ready_s = round(time.monotonic() - t0, 1)
        return self

    def __exit__(self, kind: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        if self.client is not None:
            self.client.close()
        if self.proc is not None:
            self.stop = stop_jmri(self.proc)


def run(args: argparse.Namespace) -> dict[str, Any]:
    t0 = time.monotonic()
    twin, renamed = prepare(args.scratch, args.tables, args.port)
    root = ET.parse(twin.tables).getroot()
    sensor = system_name(root, "sensor", block_sensor(root, args.block))
    mast = system_name(root, "signalmast", args.mast)
    result: dict[str, Any] = {"renamed": renamed, "mast": args.mast, "mast_system": mast, "block": args.block,
                              "sensor": sensor}
    t_start = time.monotonic()
    proc = start_jmri(args.jmri_home, twin, args.scratch / "jmri.log")
    result["pid"] = proc.pid
    try:
        client = wait_ready(proc, args.port, mast, args.timeout)
        result["start_to_ready_s"] = round(time.monotonic() - t_start, 1)
        time.sleep(args.settle)
        client.request("sensor", sensor, "post", state=INACTIVE)
        result["aspect_clear"] = watch_aspect(client, mast, None, args.settle)
        client.request("sensor", sensor, "post", state=ACTIVE)
        result["aspect_occupied"] = watch_aspect(client, mast, result["aspect_clear"], args.settle)
        client.close()
    except OSError as exc:
        raise TwinError(f"lost the JMRI JSON connection on port {args.port}: {exc}") from exc
    finally:
        result["stop"] = stop_jmri(proc)
    result["total_s"] = round(time.monotonic() - t0, 1)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scratch", type=Path, required=True, help="an empty or new folder for this run's files")
    parser.add_argument("--tables", type=Path, default=paths.TABLES_XML)
    parser.add_argument("--jmri-home", type=Path, default=Path("/Applications/JMRI"))
    parser.add_argument("--port", type=int, default=22056, help="JSON server port (not PanelPro's 2056)")
    parser.add_argument("--mast", default="Mast 4RA")
    parser.add_argument("--block", default="OS Switch 3", help="layout block whose sensor is occupied")
    parser.add_argument("--timeout", type=float, default=240.0, help="seconds to wait for JMRI to be ready")
    parser.add_argument("--settle", type=float, default=10.0, help="seconds to wait for a mast to change")
    args = parser.parse_args(argv)
    args.scratch = args.scratch.resolve()
    if args.scratch.exists() and any(args.scratch.iterdir()):
        print(f"run_twin: {args.scratch} is not empty; give a fresh folder", file=sys.stderr)
        return 2
    args.scratch.mkdir(parents=True, exist_ok=True)
    try:
        result = run(args)
    except TwinError as exc:
        print(f"run_twin: {exc}", file=sys.stderr)
        return 1
    (args.scratch / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
