"""make drift LIVE=1: the report against copies fetched read only from the Pi and the STS (docs/data/drift.md)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from drift_kinds import car, industry, loco, registry, spot, train
from drift_kinds.core import HART_ROOT, Kind, Side
from drift_kinds.sts import sts_sides

from car_repo import OPS_MERGED, read_rows
from hartlib.root import use

use("ops/hart-ops/sts")
import sts_snapshot  # noqa: E402

PI_FILES = {
    "engines": ("operations/OperationsEngineRoster.xml", "Operations Pro engines"),
    "cars": ("operations/OperationsCarRoster.xml", "Operations Pro cars"),
    "trains": ("operations/OperationsTrainRoster.xml", "Operations Pro trains"),
    "locations": ("operations/OperationsLocationRoster.xml", "Operations Pro locations"),
    "decoderpro": ("roster.xml", "DecoderPro roster"),
}
# why: the ssh settings of tools/hosts/deploy/common.sh: no password prompt, and a host that is down fails in 15 s
SSH_OPTS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=15")
FETCH_TIMEOUT = 180
STS_SNAPSHOT_PY = Path(sts_snapshot.__file__).resolve()

Copies = Mapping[str, Path]
# why: one function per kind that has a copy on a host; a kind not listed here keeps its repo copies
LIVE_KINDS: dict[str, Callable[[Copies], list[Side]]] = {
    "loco": lambda c: loco.loco_sides(decoderpro=c["decoderpro"], engine_rosters=(c["engines"],)),
    "car": lambda c: car.car_sides(
        read_rows()[0], rosters=(c["cars"], *(p for p in car.CAR_ROSTERS if p != OPS_MERGED))
    ),
    "train": lambda c: train.train_sides(ops=c["trains"]),
    "industry": lambda c: industry.industry_sides(ops=c["locations"]),
    "spot": lambda c: spot.spot_sides(ops=c["locations"]),
}


class LiveError(Exception):
    pass


@dataclass
class Source:
    name: str
    origin: str
    path: Path
    fetched_at: str = ""
    error: str = ""

    def line(self) -> str:
        if self.error:
            return f"  {self.name} ({self.origin}): not compared, {self.error}"
        return f"  {self.name} ({self.origin}): fetched {self.fetched_at}"


def operating_reason() -> str | None:
    try:
        return sts_snapshot.operating_reason()
    except sts_snapshot.SnapshotError as err:
        return str(err)


def pi_settings() -> tuple[str, str]:
    script = 'source tools/env/load_env.sh && printf "%s\\n%s\\n" "$HART_PI_SSH" "$HART_PI_USERFILES"'
    out = subprocess.run(["bash", "-c", script], cwd=HART_ROOT, capture_output=True, text=True, timeout=30, check=False)
    lines = out.stdout.splitlines()
    if out.returncode != 0 or len(lines) < 2 or not lines[0].strip() or not lines[1].strip():
        raise LiveError(
            f"cannot read HART_PI_SSH and HART_PI_USERFILES from tools/env/load_env.sh: {out.stderr.strip()}"
        )
    return lines[0].strip(), lines[1].strip().rstrip("/")


def scp_fetch(host: str, remote: list[str], dest: Path) -> str:
    cmd = ["scp", "-q", *SSH_OPTS, *(f"{host}:{path}" for path in remote), f"{dest}/"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=FETCH_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as err:
        return f"scp did not run: {err}"
    return "" if out.returncode == 0 else (out.stderr.strip() or f"scp exit {out.returncode}")


def sts_pull(out: Path) -> str:
    cmd = [sys.executable, str(STS_SNAPSHOT_PY), "pull", "--out", str(out)]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=FETCH_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as err:
        return f"sts_snapshot.py did not run: {err}"
    return "" if run.returncode == 0 else (run.stderr.strip() or f"sts_snapshot.py exit {run.returncode}")


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def readable(path: Path) -> str:
    try:
        ET.parse(path)
    except (OSError, ET.ParseError) as err:
        return f"the copy does not parse ({err})"
    return ""


def fetch_pi(
    folder: Path,
    settings: Callable[[], tuple[str, str]] = pi_settings,
    fetch: Callable[[str, list[str], Path], str] = scp_fetch,
    now: Callable[[], str] = now_utc,
) -> dict[str, Source]:
    host, userfiles = settings()
    folder.mkdir()
    remote = {name: f"{userfiles}/{sub}" for name, (sub, _) in PI_FILES.items()}
    error = fetch(host, list(remote.values()), folder)
    when = now()
    sources = {}
    for name, (sub, what) in PI_FILES.items():
        path = folder / Path(sub).name
        source = Source(f"Pi {what}", f"{host}:{remote[name]}", path)
        if not path.is_file():
            source.error = f"not fetched from the Pi: {error or 'no file came'}"
        elif problem := readable(path):
            source.error = problem
            # why: the kind then reports the copy as not compared, with this error, instead of stopping the report
            path.unlink()
        else:
            source.fetched_at = when
        sources[name] = source
    return sources


def fetch_sts(folder: Path, pull: Callable[[Path], str] = sts_pull) -> Source:
    error = pull(folder)
    source = Source("STS", "STS_API_URL", folder)
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        source.error = f"the STS did not answer: {error or err}"
        return source
    source.origin = str(meta.get("source") or "STS_API_URL") + (f", stack {meta['stack']}" if meta.get("stack") else "")
    source.fetched_at = str(meta.get("taken_at") or "")
    if error:
        source.error = f"the STS pull failed: {error}"
    return source


def live_sides(
    copies: Copies, sts: Path, kinds: tuple[Kind, ...] | None = None, live_kinds: Mapping[str, Callable] | None = None
) -> list[Side]:
    table = LIVE_KINDS if live_kinds is None else live_kinds
    sides: list[Side] = []
    for kind in registry.KINDS if kinds is None else kinds:
        sides += table[kind.name](copies) if kind.name in table else kind.sides()
    return sides + sts_sides(snapshot=sts)


def relabel(sides: list[Side], sources: list[Source], tmp: Path) -> None:
    for side in sides:
        for source in sources:
            prefix = str(source.path)
            if side.path != prefix and not side.path.startswith(prefix + "/"):
                continue
            side.path = source.origin + side.path[len(prefix) :]
            if source.error and not side.compared:
                side.note = source.error
            break
        if side.path.startswith(str(tmp)):
            side.path = "(live copy)" + side.path[len(str(tmp)) :]


def header(sources: list[Source], kinds: tuple[Kind, ...] | None = None) -> list[str]:
    repo_only = [k.name for k in (registry.KINDS if kinds is None else kinds) if k.name not in LIVE_KINDS]
    lines = ["Live copies, read only into a temporary folder that is deleted after this report:"]
    lines += [source.line() for source in sources]
    lines.append(
        "Every other copy below is the repo's file"
        + (f" (no live source yet for: {', '.join(repo_only)})" if repo_only else "")
        + "."
    )
    return lines


@contextmanager
def temporary_folder(parent: Path | None = None) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="hart-drift-live-", dir=parent) as name:
        tmp = Path(name).resolve()
        if tmp.is_relative_to(HART_ROOT.resolve()):
            raise LiveError(f"the temporary folder {tmp} is inside the repo; set TMPDIR to a folder outside it")
        yield tmp


def collect(
    operating: Callable[[], str | None] = operating_reason,
    settings: Callable[[], tuple[str, str]] = pi_settings,
    fetch: Callable[[str, list[str], Path], str] = scp_fetch,
    pull: Callable[[Path], str] = sts_pull,
    now: Callable[[], str] = now_utc,
    parent: Path | None = None,
    kinds: tuple[Kind, ...] | None = None,
    live_kinds: Mapping[str, Callable] | None = None,
) -> tuple[list[Side], list[Source]]:
    reason = operating()
    if reason:
        raise LiveError(f"the operating flag is set ({reason}); no host is read")
    with temporary_folder(parent) as tmp:
        pi = fetch_pi(tmp / "pi", settings, fetch, now)
        sts = fetch_sts(tmp / "sts", pull)
        copies = {name: source.path for name, source in pi.items()}
        sources = [*pi.values(), sts]
        sides = live_sides(copies, sts.path, kinds, live_kinds)
        relabel(sides, sources, tmp)
    return sides, sources
