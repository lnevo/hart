"""make drift LIVE=1: the report against copies fetched read only from the Pi and the STS (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from drift_kinds import industry, loco, registry, train
from drift_kinds.core import HART_ROOT, Side, redirected
from drift_kinds.sts import STS_SNAPSHOT

from car_repo import OPS_MERGED
from hartlib.root import use

use("ops/hart-ops/sts")
import sts_snapshot  # noqa: E402

# why: the repo copies whose originals are on the Pi; pull_ops.sh and pull_roster.sh bring the same files back
PI_COPIES = tuple(
    dict.fromkeys((loco.DECODERPRO, *loco.ENGINE_ROSTERS, OPS_MERGED, train.OPS_TRAINS, industry.OPS_LOCATIONS))
)
# why: pull_roster.sh copies JMRI_UserFiles/roster.xml to roster/, pull_ops.sh JMRI_UserFiles/operations/ to operations/
PI_FOLDERS = (loco.DECODERPRO.parent, OPS_MERGED.parent.parent)
# why: the ssh settings of tools/hosts/deploy/common.sh: no password prompt, and a host that is down fails in 15 s
SSH_OPTS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=15")
FETCH_TIMEOUT = 180
STS_SNAPSHOT_PY = Path(sts_snapshot.__file__).resolve()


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
    try:
        out = subprocess.run(
            ["bash", "-c", script], cwd=HART_ROOT, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise LiveError(f"cannot run tools/env/load_env.sh: {err}") from err
    lines = out.stdout.splitlines()
    if out.returncode != 0 or len(lines) < 2 or not lines[0].strip() or not lines[1].strip():
        raise LiveError(
            f"cannot read HART_PI_SSH and HART_PI_USERFILES from tools/env/load_env.sh: {out.stderr.strip()}"
        )
    return lines[0].strip(), lines[1].strip().rstrip("/")


def pi_path(copy: Path, userfiles: str) -> str:
    folder = next(f for f in PI_FOLDERS if copy.is_relative_to(f))
    return f"{userfiles}/{copy.relative_to(folder).as_posix()}"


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
) -> dict[Path, Source]:
    host, userfiles = settings()
    folder.mkdir()
    remote = {copy: pi_path(copy, userfiles) for copy in PI_COPIES}
    error = fetch(host, list(remote.values()), folder)
    when = now()
    sources = {}
    for copy, there in remote.items():
        path = folder / copy.name
        source = Source(f"Pi {copy.name}", f"{host}:{there}", path)
        if not path.is_file():
            source.error = f"not fetched from the Pi: {error or 'no file came'}"
        elif problem := readable(path):
            source.error = problem
            # why: the kind then reports the copy as not compared, with this error, instead of stopping the report
            path.unlink()
        else:
            source.fetched_at = when
        sources[copy] = source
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


def header(sources: list[Source]) -> list[str]:
    lines = ["Live copies, read only into a temporary folder that is deleted after this report:"]
    lines += [source.line() for source in sources]
    lines.append("Every other copy below is the repo's file.")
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
    sides_of: Callable[[], list[Side]] = registry.collect,
) -> tuple[list[Side], list[Source]]:
    reason = operating()
    if reason is not None:
        raise LiveError(f"the operating flag is set ({reason}); no host is read")
    with temporary_folder(parent) as tmp:
        pi = fetch_pi(tmp / "pi", settings, fetch, now)
        sts = fetch_sts(tmp / "sts", pull)
        sources = [*pi.values(), sts]
        with redirected({copy: source.path for copy, source in pi.items()} | {STS_SNAPSHOT: sts.path}):
            sides = sides_of()
        relabel(sides, sources, tmp)
    return sides, sources
