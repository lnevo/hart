from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

BASE = "origin/main"
GIT_TIMEOUT = 20
SSH_DOWN = 255  # why: ssh's own status when the host did not answer (or refused the key)
# why: what the Pi and Mac checks compare a host with (Store splits, tables.xml, Operations files, roster master)
INGEST_REFS = (
    "jmri/layouts/hart/data/store_splits.csv",
    "jmri/layouts/hart/output/tables.xml",
    "jmri/layouts/hart/operations",
    "jmri/layouts/hart/roster",
)
STS_DUMP = re.compile(r"^sts_db3_(\d{8}-\d{6})\.sql\.gz$")
Result = tuple[Optional[int], str, str]
Run = Callable[[list[str], int], Result]


@dataclass
class DeployNote:
    text: str
    paths: int = 0


DeployBlock = tuple[str, dict[str, str], list[DeployNote]]


def first_line(text: str) -> str:
    return next((l.strip() for l in text.splitlines() if l.strip()), "no message")


def summarize_deploy(out: str, code: int, err: str) -> list[str]:
    lines = [line for block in deploy_blocks(out) for line in deploy_block_lines(*block)]
    if not lines:
        return [f"deploy status printed nothing (exit {code}: {first_line(err)})"]
    if code not in (0, 1):  # why: exit 1 is a host without a stamp, already in its own line
        lines.append(f"deploy_status.sh exit {code}: {first_line(err)}")
    return lines


def deploy_blocks(out: str) -> list[DeployBlock]:
    blocks: list[DeployBlock] = []
    for raw in out.splitlines():
        if raw.startswith("== "):
            blocks.append((raw[3:].strip(), {}, []))
        elif not blocks or not raw.strip():
            continue
        elif raw.startswith("    "):
            notes = blocks[-1][2]
            if notes and notes[-1].text.endswith(":"):
                notes[-1].paths += 1
            else:
                notes.append(DeployNote(raw.strip()))
        elif re.match(r"^  [a-z_0-9]+=", raw):
            key, _, value = raw.strip().partition("=")
            blocks[-1][1][key] = value
        else:
            blocks[-1][2].append(DeployNote(raw.strip()))
    return blocks


def deploy_block_lines(host: str, fields: dict[str, str], notes: list[DeployNote]) -> list[str]:
    commit = fields.get("commit")
    head = f"{host}: {commit[:8]} at {fields.get('date', '?')} ({fields.get('source', '?')})" if commit else f"{host}:"
    lines = [head]
    for note in notes:
        text, count = note.text, note.paths
        if count:
            text = f"{text[:-1]} {count} path{'s' if count > 1 else ''} (make deploy-status lists them)"
        lines.append("  " + text)
    return lines


def site_deploy_lines(run: Run, root_main: Path, where: Callable[[str], str]) -> list[str]:
    # why: ADR-040's .deploy-manifest.json gives the site's commit; origin/main may have www/ commits it lacks
    path = root_main / ".deploy-manifest.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8")).get("deploy")
    except FileNotFoundError:
        return ["website: no deploy record"]
    except (OSError, ValueError) as exc:
        return [f"website: cannot read {path.name} ({exc})"]
    if not isinstance(record, dict) or not record.get("commit"):
        return ["website: the last deploy kept counts only (before ADR-040)"]
    commit = str(record["commit"])
    dirty = ", uncommitted changes" if record.get("dirty") else ""
    head = f"{commit[:8]} at {record.get('finished', '?')} ({record.get('branch', '?')}, "
    lines = [f"website: {head}{where(str(record.get('worktree', '?')))}{dirty})"]
    code, out, err = run(["git", "rev-list", "--count", f"{commit}..{BASE}", "--", "www"], GIT_TIMEOUT)
    if code != 0:
        return lines + [f"  cannot compare the deployed commit with {BASE} ({first_line(err)})"]
    if out.strip() not in ("", "0"):
        lines.append(f"  {BASE} has {out.strip()} commit(s) under www/ that the site lacks")
    code, _, err = run(["git", "merge-base", "--is-ancestor", commit, BASE], GIT_TIMEOUT)
    if code == 1:
        lines.append(f"  NOTE: the deployed commit is not on {BASE}")
    elif code != 0:
        lines.append(f"  cannot tell whether the deployed commit is on {BASE} ({first_line(err)})")
    return lines


def not_checked(result: Result, host: str) -> str | None:
    # why: why a check gave no answer ("Pi unreachable, not checked (...)"), or None when it answered
    code, out, err = result
    if code == 0:
        return None
    if code is None:
        return f"{host} check {err}, not checked"
    if code == SSH_DOWN:
        return f"{host} unreachable, not checked ({first_line(err)})"
    return f"cannot check (exit {code}: {first_line(err or out)})"


def ingest_base_note(run: Run) -> str | None:
    # why: the checks compare a host with this checkout, so a split merged since origin/main would still show waiting
    code, out, err = run(["git", "diff", "--quiet", BASE, "--", *INGEST_REFS], GIT_TIMEOUT)
    if code == 0:
        return None
    if code == 1:
        return (
            f"NOTE: compared with this checkout, whose Store splits, tables.xml or Operations files differ from "
            f"{BASE}; merge it in for exact answers"
        )
    return f"NOTE: compared with this checkout; cannot tell whether it matches {BASE} ({first_line(err)})"


def pi_line(source: str, why: str | None, waiting: str, fix: str) -> str:
    return f"{source}, Pi: {why or waiting} ({fix})"


def ingest_lines(pi: Result, mac: Result, sts: str) -> list[str]:
    # why: one line per source: what a host holds that the repo lacks, and the command that brings it in
    why = not_checked(pi, "Pi")
    words = set(pi[1].split()) if why is None else set()
    if why is None and words - {"ops", "tables", "roster"}:
        why = f"cannot read the check's answer {pi[1].strip()!r}"
    store = "a PanelPro Store not yet split in (pulled or not)"
    lines = [pi_line("JMRI tables", why, store if "tables" in words else "nothing waiting", "make tables-pull-pi")]
    code, out, _ = mac
    answer = out.strip()
    if code == 0 and answer in ("waiting", "nothing", "absent"):
        state = {
            "waiting": store,
            "nothing": "nothing waiting",
            "absent": "nothing waiting (no ~/JMRI_UserFiles/tables.xml)",
        }[answer]
    else:
        state = not_checked(mac, "Mac") or f"cannot read the check's answer {answer!r}"
    lines.append(f"JMRI tables, Mac: {state} (make tables-pull)")
    ops = "the Pi's session changed the Operations files since the last deploy or pull"
    lines.append(pi_line("Operations Pro", why, ops if "ops" in words else "nothing waiting", "make ops-pull"))
    lines.append(
        f"STS, Pi: not checked: the live database keeps no change marker, only a dump shows a change; "
        f"{sts} (make sts-pull)"
    )
    roster = "DecoderPro changed the roster since the last deploy (a programming session or a new loco)"
    lines.append(
        pi_line("DecoderPro roster", why, roster if "roster" in words else "nothing waiting", "make roster-pull")
    )
    return lines


def last_sts_pull(root_main: Path) -> str:
    # why: pi_sts_pull_backups.sh writes sts_db3_<time>.sql.gz into STS_PI_COPY/db, else the main checkout's copy
    folder = Path(os.environ.get("STS_PI_COPY") or root_main / "external/sts-docker-data/pi") / "db"
    try:
        stamps = [m.group(1) for m in (STS_DUMP.match(p.name) for p in folder.iterdir()) if m]
    except FileNotFoundError:
        return "no dump pulled to this Mac yet"
    except OSError as err:
        return f"cannot read {folder} ({err})"
    times = []
    for stamp in stamps:
        try:
            times.append(datetime.strptime(stamp, "%Y%m%d-%H%M%S"))
        except ValueError:  # why: a hand-named file with digits that are no date
            continue
    return f"last dump {max(times):%Y-%m-%d %H:%M}" if times else "no dump pulled to this Mac yet"
