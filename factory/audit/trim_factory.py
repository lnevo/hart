"""Criterion 14 of make trim-score (wiki/projects/repo-trim.md, "F0 to F3"): catches, change days, plugin candidates."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path

# why: D9's plugin trigger: a folder that changed on at most this many of the last 28 days
QUIET_DAYS = 4
USE = re.compile(r"hartlib\.root\.use\(([^)]*)\)")
QUOTED = re.compile(r"[\"']([^\"']+)[\"']")
HARTLIB = re.compile(r"^\s*(?:from|import)\s+hartlib(?:\.(\w+))?(?:\s+import\s+([\w, ]+))?", re.M)
# why: the bootstrap puts tools/hartlib/src on sys.path to reach hartlib.root itself
HARTLIB_SRC = "tools/hartlib/src"
SYS_PATH = re.compile(r"sys\.path\.\w+\(.*", re.M)


def git_out(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False).stdout


def since(days: int, today: date | None = None) -> str:
    return ((today or date.today()) - timedelta(days=days)).isoformat()


def renames(root: Path, days: int) -> dict[str, str]:
    out: dict[str, str] = {}
    log = git_out(root, "log", f"--since={since(days)}", "--diff-filter=R", "-M", "--name-status", "--format=", "HEAD")
    for row in reversed(log.splitlines()):
        parts = row.split("\t")
        if len(parts) == 3 and parts[0].startswith("R"):
            out[parts[1]] = parts[2]
    return out


def today_name(path: str, moved: dict[str, str]) -> str:
    seen = set()
    while path in moved and path not in seen:
        seen.add(path)
        path = moved[path]
    return path


# why: factory/ was made from tools/ on 2026-12-10 (W5); a file's changes count under its name of today
def change_days(root: Path, days: int = 28) -> dict[str, int]:
    log = git_out(root, "log", f"--since={since(days - 1)}", "--format=@%ad", "--date=short", "--name-only", "HEAD")
    return folder_days(log, renames(root, days))


def folder_days(log: str, moved: dict[str, str]) -> dict[str, int]:
    seen: dict[str, set[str]] = {}
    day = ""
    for row in log.splitlines():
        if row.startswith("@"):
            day = row[1:]
        elif (p := today_name(row, moved)).startswith("factory/") and p.count("/") >= 2:
            seen.setdefault(p.split("/")[1], set()).add(day)
    return {k: len(v) for k, v in sorted(seen.items())}


def hart_imports(text: str, own: str) -> set[str]:
    out = set()
    for m in HARTLIB.finditer(text):
        names = [m.group(1)] if m.group(1) else [n.strip() for n in (m.group(2) or "").split(",")]
        out |= {f"hartlib.{n}" for n in names if n and n != "root"}
    for line in (*USE.findall(text), *SYS_PATH.findall(text)):
        paths = [p for p in QUOTED.findall(line) if "/" in p and p not in (own, HARTLIB_SRC)]
        out |= {p for p in paths if not p.startswith(own + "/")}
    return out


def plugin_candidates(
    tracked: Iterable[str], text: Callable[[str], str], days: dict[str, int], is_test: Callable[[str], bool]
) -> list[str]:
    reach: dict[str, set[str]] = {}
    for p in tracked:
        parts = p.split("/")
        if p.endswith(".py") and parts[0] == "factory" and len(parts) > 2 and not is_test(p):
            reach.setdefault(parts[1], set()).update(hart_imports(text(p), f"factory/{parts[1]}"))
    return [d for d, r in sorted(reach.items()) if days.get(d, 0) <= QUIET_DAYS and not r]


def enforced(rulings: list[dict], steps: list[dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in rulings:
        for e in r.get("enforcer", []):
            for s in steps:
                tool = e.startswith("tool:") and e[5:] in s.get("cmd", [])
                if e == f"check:{s.get('name')}" or tool:
                    out.setdefault(s["name"], []).append(str(r.get("id")))
    return out


def catch_table(f0: Path, steps: list[dict], rulings: list[dict]) -> list[tuple[str, int, list[str]]] | None:
    try:
        counts = json.loads((f0 / "catches.json").read_text(encoding="utf-8"))["steps"]
    except (OSError, ValueError, KeyError):
        return None
    rules = enforced(rulings, steps)
    return [(s["name"], counts.get(s["name"], {}).get("catches", 0), rules.get(s["name"], [])) for s in steps]


def retire_candidates(table: list[tuple[str, int, list[str]]]) -> list[str]:
    return [name for name, n, rules in table if n == 0 and not rules]
