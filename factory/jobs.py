#!/usr/bin/env python3
"""The job list (wiki/pipelines/factory-status.md): ~/.cache/hart/jobs.tsv."""

from __future__ import annotations

import re
import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

FILE = Path(os.environ.get("HART_JOBS_FILE") or Path.home() / ".cache/hart/jobs.tsv")
COLUMNS = ("id", "department", "owner", "state", "eta", "title", "pr", "updated")
STATES = ("queued", "building", "review", "owner", "done", "dropped")
SYNC_SECONDS = 300
DEPARTMENTS = (
    "Drafting",
    "Signal & Communications",
    "Mechanical",
    "Traffic",
    "Public Relations",
    "Secretary's Office",
    "Corporate History",
    "Engineering",
)
PREFIXES = (
    ("jmri/build/schematic/", "Drafting"),
    ("tools/hartlib/", "Drafting"),
    ("cats/data/", "Traffic"),
    ("cats/", "Drafting"),
    ("jmri/layouts/hart/data/", "Traffic"),
    ("jmri/layouts/hart/output/", "Drafting"),
    ("docs/wiring/", "Signal & Communications"),
    ("docs/ctc/", "Signal & Communications"),
    ("ops/", "Traffic"),
    ("www/history/", "Corporate History"),
    ("www/assets/history/", "Corporate History"),
    ("archive/", "Corporate History"),
    ("www/admin/", "Secretary's Office"),
    ("www/", "Public Relations"),
    ("wiki/", "Secretary's Office"),
    ("docs/", "Secretary's Office"),
    ("factory/status/", "Secretary's Office"),
    ("factory/", "Engineering"),
    (".claude/", "Engineering"),
    (".github/", "Engineering"),
    ("Makefile", "Engineering"),
    ("tools/", "Engineering"),
)
WHOLE = ("sts", "ops")
KEYWORDS = (
    (("signal", "mast", "sml", "lcos", "mqtt"), "Signal & Communications"),
    (("roster", "loco", "decoder", "speedmatch"), "Mechanical"),
    (("sts", "ops"), "Traffic"),
)


def department_of(paths: list[str]) -> str:
    counts = dict.fromkeys(DEPARTMENTS, 0)
    for path in paths:
        hit = max((p for p in PREFIXES if path.startswith(p[0])), key=lambda p: len(p[0]), default=None)
        lower = path.lower()
        word = next(
            (
                d
                for words, d in KEYWORDS
                if any(re.search(rf"(?<![a-z]){w}" + ("(?![a-z])" if w in WHOLE else ""), lower) for w in words)
            ),
            None,
        )
        found = word if word and (not hit or hit[0] == "docs/") else hit[1] if hit else None
        if found:
            counts[found] += 1
    best = max(counts.values())
    return next(d for d in DEPARTMENTS if counts[d] == best) if best else ""


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    lines = [ln.split("\t") for ln in path.read_text().splitlines() if ln]
    return [dict(zip(COLUMNS, ln + [""] * (len(COLUMNS) - len(ln)))) for ln in lines]


def update(change) -> str:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILE.with_name(FILE.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = read_rows(FILE)
        message = change(rows)
        tmp = FILE.with_name(FILE.name + f".{os.getpid()}.tmp")
        tmp.write_text("".join("\t".join(r[c] for c in COLUMNS) + "\n" for r in rows))
        os.replace(tmp, FILE)
        with open(FILE.with_name("jobs.log"), "a") as log:
            log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')}\t{message}\n")
    return message


def clean(text: str) -> str:
    return " ".join(text.split())


def check(field: str, value: str, allowed: tuple[str, ...]) -> None:
    if value and value not in allowed:
        sys.exit(f"jobs: bad {field} {value!r}; allowed: {', '.join(allowed)}")


def add(args: argparse.Namespace) -> None:
    check("department", args.dept, DEPARTMENTS)
    check("state", args.state, STATES)

    def change(rows: list[dict[str, str]]) -> str:
        number = max((int(r["id"][2:]) for r in rows), default=0) + 1
        row = dict.fromkeys(COLUMNS, "") | {
            "id": f"J-{number}",
            "department": args.dept,
            "owner": args.owner,
            "state": args.state,
            "eta": args.eta,
            "title": clean(args.title),
            "updated": time.strftime("%Y-%m-%d %H:%M"),
        }
        rows.append({k: clean(v) for k, v in row.items()})
        print(row["id"])
        return f"{row['id']} added {row['state']} {row['title']}"

    update(change)


def set_fields(rows: list[dict[str, str]], job: str, values: dict[str, str]) -> str:
    row = next((r for r in rows if r["id"] == job), None)
    if row is None:
        sys.exit(f"jobs: no job {job}")
    row.update({k: clean(v) for k, v in values.items() if v is not None})
    row["updated"] = time.strftime("%Y-%m-%d %H:%M")
    return f"{job} " + " ".join(f"{k}={v}" for k, v in values.items() if v is not None)


def change_row(args: argparse.Namespace) -> None:
    values = {"state": args.state, "eta": args.eta, "owner": args.owner, "pr": args.pr, "department": args.dept}
    check("state", args.state or "", STATES)
    check("department", args.dept or "", DEPARTMENTS)
    update(lambda rows: set_fields(rows, args.id, values))


def show(_: argparse.Namespace) -> None:
    rows = read_rows(FILE)
    live = [r for r in rows if r["state"] not in ("done", "dropped")]
    for dept in DEPARTMENTS + ("",):
        group = [r for r in live if r["department"] == dept]
        for r in group:
            print(
                f"{r['id']:<6} {dept or 'Unsorted':<24} {r['state']:<9} {r['eta']:<10} {r['owner']:<14} {r['title']}"
                + (f" (PR {r['pr']})" if r["pr"] else "")
            )
    print(f"{len(live)} in progress, {len(rows) - len(live)} done or dropped")


def sync(_: argparse.Namespace) -> None:
    stamp = FILE.with_name("jobs.sync")
    if stamp.exists() and time.time() - stamp.stat().st_mtime < SYNC_SECONDS:
        return
    if not any(r["pr"] and r["state"] not in ("done", "dropped") for r in read_rows(FILE)):
        return
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    out = subprocess.run(
        ["gh", "pr", "list", "--state", "all", "--limit", "200", "--json", "number,state,files"],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    ).stdout
    prs = {str(p["number"]): p for p in json.loads(out)}

    def change(rows: list[dict[str, str]]) -> str:
        moved = []
        for r in rows:
            pr = prs.get(r["pr"])
            if not pr or r["state"] in ("done", "dropped"):
                continue
            r["department"] = department_of([f["path"] for f in pr["files"]]) or r["department"]
            if pr["state"] in ("MERGED", "CLOSED"):
                r["state"] = "done" if pr["state"] == "MERGED" else "dropped"
                r["updated"] = time.strftime("%Y-%m-%d %H:%M")
                moved.append(f"{r['id']}={r['state']}")
        return "sync " + (" ".join(moved) or "no change")

    update(change)


def unmatched(_: argparse.Namespace) -> None:
    root = subprocess.run(
        ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    tracked = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True, check=True).stdout.split()
    for prefix, dept in PREFIXES:
        if not any(t.startswith(prefix) for t in tracked):
            print(f"{prefix} ({dept}) matches no tracked file")


def main() -> None:
    top = argparse.ArgumentParser()
    sub = top.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("title")
    a.add_argument("--dept", default="")
    a.add_argument("--owner", default="Dispatcher")
    a.add_argument("--eta", default="")
    a.add_argument("--state", default="queued")
    a.set_defaults(run=add)
    s = sub.add_parser("set")
    s.add_argument("id")
    for flag in ("state", "eta", "owner", "pr", "dept"):
        s.add_argument(f"--{flag}")
    s.set_defaults(run=change_row)
    for name, fn in (("list", show), ("sync", sync), ("prefixes", unmatched)):
        sub.add_parser(name).set_defaults(run=fn)
    args = top.parse_args()
    if args.cmd == "sync":
        try:
            sync(args)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as err:
            print(f"jobs sync: {err}", file=sys.stderr)
        return
    args.run(args)


if __name__ == "__main__":
    main()
