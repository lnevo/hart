#!/usr/bin/env hart-python
"""The repo-trim scoreboard: wiki/projects/repo-trim.md, "Definition of done"."""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/audit")
import domains
import manifest_base
import ratchet_base
import trim_factory

CACHE = Path.home() / ".cache/hart/trim/t0"
NOT = "not measured"
FACTORY = "factory"
CEILING_STEP = "factory-ceiling"
SINCE_F0 = "factory/audit/factory_since_f0.csv"
SINCE_COLUMNS = ["path", "lines_at_f0", "lines_now", "project", "reason"]
# why: F0 measured Factory at the repo-trim page commit "page after T0, T1 and F0" (2026-12-11)
F0_COMMIT = "03ab1888c1eea5f2a95abc1f8e74122c350f6648"
# why: the owner's answer Q1 (2026-12-12): 45,000 is the bar for the Factory code that existed at F0
F0_BAR = 45_000
CONTROL = "control"
ADR_IDS = {"layout", "documents", "ops", "site", "control", "factory", "core"}
NEW_AGENTS_MD = ("www/AGENTS.md", "tools/hosts/AGENTS.md", "docs/wiring/AGENTS.md")
SEAM_FILES = tuple(
    "factory/agent/lanes.py factory/status/work.py factory/repo/orient.py jmri/build/schematic/cats_panel.py"
    " jmri/build/schematic/device_map_staging.py jmri/build/schematic/device_map_masts.py .claude/hooks/shell_parse.py".split()
)
LAYOUT_SCRIPTS = "jmri/layouts/hart/scripts/"
ROOT_FILES = ("README", "Makefile", "requirements.txt", "LICENSE", "mypy.ini", "ruff.toml")
# why: the code report card's score on 2026-12-11, the day T0 measured
CODE_CARD_T0 = 9.54
HELPERS = {
    "git() wrappers": re.compile(r"^\s*def _?git\(", re.M),
    "main_checkout() copies": re.compile(r"^\s*def _?main_checkout\(", re.M),
    "PR-list readers": re.compile(r'"pr",\s*"list"'),
}
WORK_STATE = "factory/agent/work_state.py"
# why: work.py reads the state through work_projects.py, its part that builds the lanes
WORK_PARTS = ("factory/status/work.py", "factory/status/work_projects.py", "factory/status/work_github.py")
RENDERERS = {"orient": ("factory/repo/orient.py",), "work": WORK_PARTS, "lanes": ("factory/agent/lanes.py",)}
READS_STATE = re.compile(r"^\s*(?:import work_state\b|from work_state import )", re.M)
TOP_DEF = re.compile(r"^def (\w+)\(", re.M)
F0_COPIES = {"apply_lane_event", "pr_lane", "eta_at", "pull_requests"}  # why: the names F0 found defined twice
JYTHON = re.compile(r"^\s*(?:from|import)\s+(?:jmri|java|javax|apps)\b", re.M)
CORE = "core"
# why: the owner's answer Q3 (2026-12-11): Site and data-master modules in Core, which M-a and W2 move out
NOT_CORE = ("tools/hartlib/src/hartlib/film_pace.py", "tools/hartlib/src/hartlib/hand_tables.py")
# why: the owner's answer Q2 (2026-12-11): imports of Core don't count, which left 6,652 lines to move
FOREIGN_T0 = 6652
# why: the owner's answer Q4 (2026-12-11): a step younger than F0's 60-day window is kept until that date
REMEASURE = "2027-01-25"
# why: a step dates from its first run line in check.sh or entry in checks.toml, under any earlier name of either
STEP_FILES = ("factory/check.sh", "factory/pipeline/checks.toml")
STEP_LINE = re.compile(r'^\+(?:name = "([\w-]+)"|run ([\w-]+) )')


@dataclass(frozen=True)
class Item:
    name: str
    value: str
    target: str


@dataclass(frozen=True)
class Criterion:
    n: int
    title: str
    items: tuple[Item, ...]


@dataclass
class Facts:
    root: Path
    cache: Path
    tracked: list[str]
    man: domains.Manifest
    lines: dict[str, int] = field(default_factory=dict)
    owner: dict[str, str] = field(default_factory=dict)

    def text(self, path: str) -> str:
        try:
            return (self.root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""


def is_test(path: str) -> bool:
    parts = path.split("/")
    return "tests" in parts[:-1] or parts[-1].startswith("test_")


def count_lines(text: str) -> int:
    return text.count("\n") + (1 if text and not text.endswith("\n") else 0)


def load(root: Path, cache: Path) -> Facts:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout
    f = Facts(root, cache, [p for p in out.splitlines() if p], domains.load(root / "factory/pipeline/map/domains.toml"))
    for p in f.tracked:
        if p.endswith(".py"):
            f.lines[p] = count_lines(f.text(p))
            f.owner[p] = f.man.owner(p) or domains.NO_DOMAIN
    return f


def sums(f: Facts) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for p, n in f.lines.items():
        if f.owner[p] != domains.NO_DOMAIN:
            out.setdefault(f.owner[p], [0, 0])[1 if is_test(p) else 0] += n
    return out


def toml(f: Facts, path: str, key: str) -> list[dict]:
    try:
        rows = tomllib.loads(f.text(path)).get(key, [])
    except tomllib.TOMLDecodeError:
        return []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def scopes(row: dict) -> list[str]:
    s = row.get("scope", "all")
    return [s] if isinstance(s, str) else list(s)


def glob_domains(f: Facts, glob: str) -> set[str]:
    rx = manifest_base.glob_regex(glob)
    return {f.man.owner(p) or domains.NO_DOMAIN for p in f.tracked if rx.fullmatch(p)}


def c1(f: Facts) -> Criterion:
    active = [r for r in toml(f, "wiki/rulings.toml", "ruling") if r.get("state") != "dormant"]
    glob_rows = [r for r in active if scopes(r) not in (["all"], ["session"])]
    touched = {id(r): set().union(*(glob_domains(f, g) for g in scopes(r))) for r in glob_rows}
    crossing = sum(len(glob_domains(f, g) - {domains.NO_DOMAIN}) > 1 for r in glob_rows for g in scopes(r))
    glob_all = sum(scopes(r) == ["all"] for r in active)
    per = {d.id: glob_all + sum(d.id in touched[id(r)] for r in glob_rows) for d in f.man.domains}
    worst = max(per, key=lambda d: per[d], default="")
    # why: the Makefile includes one file per domain from factory/mk/ (lane CM-5c); make rules is in factory/mk/status.mk
    make_text = "".join(f.text(p) for p in ("Makefile", *sorted(p for p in f.tracked if p.startswith("factory/mk/"))))
    has_rules = re.search(r"^rules:", make_text, re.M) is not None
    items = [
        Item("active rows scoped all", str(glob_all), "<= 4 (from 30)"),
        Item("scope globs that cross domains", str(crossing), "0"),
        Item("make rules", "yes" if has_rules else "no", "yes, with a test, feeding lane briefs"),
        Item("rows a one-domain task prints (most)", f"{per.get(worst, 0)} ({worst})", "<= 12"),
    ]
    return Criterion(1, "Rules", tuple(items))


def c2(f: Facts) -> Criterion:
    state = {r.get("id"): r.get("state", "active") for r in toml(f, "wiki/rulings.toml", "ruling")}
    got = ", ".join(f"{i} {state.get(i, 'missing')}" for i in ("R31", "R48", "R49"))
    return Criterion(2, "R31, R48, R49 dormant", (Item("state", got, "all three dormant, each behind a guard"),))


def c3(f: Facts) -> Criterion:
    docs = [p for p in f.tracked if p.endswith("AGENTS.md") and p != "AGENTS.md"]
    owned = {f.man.owner(p) for p in docs} - {None}
    biggest = max(docs, key=lambda p: len(f.text(p).split()), default="")
    words = len(f.text("AGENTS.md").split()) + len(f.text(biggest).split())
    steps = toml(f, "factory/pipeline/checks.toml", "step")
    named = sum(s.get("domain") in ADR_IDS for s in steps)
    items = [
        Item("domains with an AGENTS.md", f"{len(owned)} of {len(f.man.domains)}", "all"),
        Item("new files present", f"{sum((f.root / p).is_file() for p in NEW_AGENTS_MD)} of 3", "3 of 3"),
        Item("root plus largest domain file, words", f"{words} ({biggest})", "under about 800"),
        Item("check steps with an ADR domain id", f"{named} of {len(steps)}", f"{len(steps)} of {len(steps)}"),
    ]
    return Criterion(3, "Agent docs", tuple(items))


def foreign_only_lines(f: Facts) -> int | None:
    try:
        hartlib.root.use("factory/audit")
        import check_boundaries as cb

        repo = cb.build(f.tracked, f.man)
        total = 0
        for p, n in f.lines.items():
            if is_test(p) and f.owner[p] != domains.NO_DOMAIN:
                reaches, _ = cb.scan(p, f.text(p), repo)
                targets = {repo.owner.get(r.target) for r in reaches if r.kind == "import"} - {None, CORE}
                total += n if targets and f.owner[p] not in targets else 0
        return total
    except (ImportError, AttributeError, SyntaxError, ValueError):
        return None


def c4(f: Facts) -> Criterion:
    n = foreign_only_lines(f)
    name = "lines of test files importing only other domains (Core not counted)"
    item = Item(name, NOT if n is None else f"{n:,}", f"0 of {FOREIGN_T0:,}")
    return Criterion(4, "Tests in place", (item,))


def c5(f: Facts) -> Criterion:
    with (f.root / "factory/audit/boundaries_baseline.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    reasons = sum(bool((r.get("reason") or "").strip()) for r in rows)
    ctl_layout = sum(f.man.owner(r["from"]) == CONTROL and f.man.lane_of(r["to"], f.tracked) == "layout" for r in rows)
    items = [
        Item("baseline rows", str(len(rows)), "<= 40 (from 248)"),
        Item("rows with a reason", f"{reasons} of {len(rows)}", "all"),
        Item("rows starting in a test", str(sum(is_test(r["from"]) for r in rows)), "0"),
        Item("rows from Control to Layout", str(ctl_layout), "0"),
    ]
    return Criterion(5, "Crossings", tuple(items))


def c6(f: Facts) -> Criterion:
    s = sums(f)
    code, tests = sum(v[0] for v in s.values()), sum(v[1] for v in s.values())
    ratios = {d: v[1] / v[0] for d, v in s.items() if v[0] and d != CONTROL}
    worst = max(ratios, key=lambda d: ratios[d], default="")
    left = redundant_left(f)
    items = [
        Item("test lines / code lines, repo-wide", f"{tests / max(code, 1):.3f} ({tests:,} / {code:,})", "<= 0.85"),
        Item("worst domain ratio (Control excluded)", f"{ratios.get(worst, 0):.2f} ({worst})", "<= 1.0"),
        Item("proven-redundant tests left (T0 cache, less the mutant killers)", left, "0, or the ratios above met"),
    ]
    return Criterion(6, "Tests trimmed", tuple(items))


def test_files(f: Facts) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in f.lines:
        if is_test(p):
            out.setdefault(Path(p).stem, []).append(p)
    return out


def still_there(test_id: str, files: dict[str, list[str]], f: Facts) -> tuple[bool, bool]:
    parts = test_id.split(".")
    paths = files.get(parts[0], [])
    if len(parts) < 2 or not paths:
        return False, False
    if len(paths) > 1:
        return False, True
    text = f.text(paths[0])
    names = [rf"^\s*class {re.escape(c)}\b" for c in parts[1:-1]] + [rf"^\s*(?:async\s+)?def {re.escape(parts[-1])}\("]
    return all(re.search(n, text, re.M) for n in names), False


def redundant_left(f: Facts) -> str:
    red = f.cache / "redundant.csv"
    if not red.is_file():
        return NOT
    with red.open(encoding="utf-8", newline="") as fh:
        ids = [r["test_id"] for r in csv.DictReader(fh) if r.get("test_id")]
    kill = f.cache / "redundant_killers.txt"
    killers = set(kill.read_text(encoding="utf-8").split()) if kill.is_file() else set()
    files = test_files(f)
    found = [(i, *still_there(i, files, f)) for i in ids if i not in killers]
    left = sum(present for _, present, _ in found)
    vague = sorted({i.split(".")[0] for i, _, amb in found if amb})
    gone = len(ids) - len(killers & set(ids)) - left - sum(amb for _, _, amb in found)
    out = f"{left} ({len(ids)} listed, {len(killers & set(ids))} kill a mutant, {gone} gone)"
    return out + (f"; ambiguous module names, not counted: {', '.join(vague)}" if vague else "")


def t0_coverage(cache: Path) -> str:
    md = cache / "coverage.md"
    if not md.is_file():
        return NOT
    rows = re.findall(r"^\| (\w+) \| \d+ \| \d+ \| ([\d.]+) \|", md.read_text(encoding="utf-8"), re.M)
    return ", ".join(f"{d} {pct}%" for d, pct in rows if d != domains.NO_DOMAIN) or NOT


def kill_set(cache: Path) -> str:
    runs = sorted(cache.glob("mutants-*.json"))
    if not runs:
        return NOT
    mutants = json.loads(runs[-1].read_text(encoding="utf-8")).get("mutants", [])
    return f"{sum(m.get('status') == 'killed' for m in mutants)} of {len(mutants)} killed ({runs[-1].name})"


def fewer_reading(text: str) -> str:
    sig = re.search(r"^def fewer_tests\((.*?)\)\s*->", text, re.M | re.S)
    if sig is None:
        return "fewer_tests not found"
    if "coverage" in sig.group(1):
        return "coverage not lower (T1); the test count holds where coverage is not compared"
    return "still counts tests"


def c7(f: Facts) -> Criterion:
    rows = toml(f, "wiki/rulings.toml", "ruling")
    files = {e[5:].split("::")[0] for r in rows for e in r.get("enforcer", []) if e.startswith("test:")}
    present = sum((f.root / p).is_file() for p in files)
    fewer = fewer_reading(f.text("factory/audit/tests_held.py"))
    items = [
        Item("line coverage per domain (T0 run)", t0_coverage(f.cache), "no lower than T0"),
        Item("branch coverage per domain", NOT, "no lower than T0"),
        Item("seeded-mutant kill set", kill_set(f.cache), "not smaller than T0"),
        Item("ruling enforcer test files present", f"{present} of {len(files)}", "all"),
        Item("tests_held.py fewer_tests", fewer, "coverage not lower"),
    ]
    return Criterion(7, "Protection kept", tuple(items))


def layout_modules(f: Facts) -> list[str]:
    pub = next((d.publishes for d in f.man.domains if d.id == "layout"), ())
    base = "tools/hartlib/src/hartlib/layout/"
    mods = [p for p in f.lines if p.startswith(base) and not is_test(p) and not p.endswith("__init__.py")]
    return [p for p in mods if any(p == x or p.startswith(x.rstrip("/") + "/") for x in pub)]


def c8(f: Facts) -> Criterion:
    code = sum(v[0] for v in sums(f).values())
    stray = [p for p in f.tracked if p.startswith("tools/") and f.man.owner(p) not in (CORE, CONTROL)]
    items = [
        Item("non-test Python lines", f"{code:,}", "<= 155,000 (provisional until S1)"),
        Item("hartlib.layout modules published", str(len(layout_modules(f))), "<= 12"),
        Item("Site or data modules in Core", str(sum(f.owner.get(p) == CORE for p in NOT_CORE)), "0"),
        Item("files under tools/ outside Core and Control", str(len(stray)), "0"),
    ]
    return Criterion(8, "Code", tuple(items))


def code_card(f: Facts) -> str:
    try:
        cats = json.loads(f.text("docs/report-cards/scores.json"))["categories"]
        last = next(c for c in cats if c["id"] == "code")["scores"][-1]
    except (ValueError, KeyError, IndexError, StopIteration):
        return NOT
    return f"{last['value']} ({last['date']})"


def c9(f: Facts) -> Criterion:
    big = [p for p, n in f.lines.items() if n >= 700 and not is_test(p) and f.owner[p] != domains.NO_DOMAIN]
    items = [
        Item("non-test files of 700+ lines", str(len(big)), "<= 14 (from 28)"),
        Item("code report card", code_card(f), f">= {CODE_CARD_T0} (T0)"),
    ]
    return Criterion(9, "Size", tuple(items))


def c10(f: Facts) -> Criterion:
    return Criterion(10, "Moves", (Item("W0 byte-identical in each move PR", NOT, "every move PR"),))


def c11(f: Facts) -> Criterion:
    return Criterion(11, "Scoreboard", (Item("criteria printed", f"{len(CRITERIA)} of 17", "17 of 17"),))


@dataclass(frozen=True)
class SinceF0:
    counted: int
    rows: int
    reported: tuple[str, ...]


def since_f0(f: Facts, commit: str | None = None) -> SinceF0 | None:
    commit = commit or F0_COMMIT
    reader = csv.DictReader(io.StringIO(f.text(SINCE_F0)))
    if reader.fieldnames != SINCE_COLUMNS:
        return None
    rows = list(reader)
    # why: without the F0 commit (a shallow clone) every file would look new at F0
    if git_text(f.root, "cat-file", "-e", f"{commit}^{{commit}}") is None:
        return None
    try:
        was = ratchet_base.texts(f.root, commit, [r["path"] for r in rows if r["path"]])
    except ratchet_base.BaseError:
        return None
    counted, reported = 0, []
    for n, r in enumerate(rows, start=2):
        p = r["path"] or ""
        try:
            claim = int(r["lines_now"] or "") - int(r["lines_at_f0"] or "")
        except ValueError:
            reported.append(f"line {n} {p}: lines_at_f0 or lines_now is not a whole number")
            continue
        if p not in f.lines:
            reported.append(f"{p}: gone")
            continue
        if f.owner[p] != FACTORY or is_test(p):
            reported.append(f"{p}: not a Factory non-test file")
            continue
        text = was.get(p)
        real = f.lines[p] - (count_lines(text) if text is not None else 0)
        if claim > real:
            reported.append(f"{p}: claims {claim:+,}, grew {real:+,}")
        counted += max(0, min(claim, real))
    return SinceF0(counted, len(rows), tuple(reported))


def c12(f: Facts) -> Criterion:
    lines = sum(v[0] for d, v in sums(f).items() if d == FACTORY)
    ceiling = any(s.get("name") == CEILING_STEP for s in toml(f, "factory/pipeline/checks.toml", "step"))
    s = since_f0(f)
    items = [
        Item("Factory non-test Python lines", f"{lines:,}", "printed (F0: 49,608)"),
        Item("lines added since F0 with a reason row, capped at each file's growth",
             NOT if s is None else f"{s.counted:,} ({s.rows} rows)", f"a row in {SINCE_F0} per new or grown file"),
        Item("F0-scope lines (Factory less the lines above)", NOT if s is None else f"{lines - s.counted:,}",
             f"<= {F0_BAR:,} (F0: from 49,608; D9 said 42,000)"),
        Item("reason rows reported (file gone, or claim above real growth)",
             NOT if s is None else "; ".join(s.reported) or "none", "none"),
        Item("ceiling check", "yes" if ceiling else "no", "fails a PR that raises it without a reason row"),
    ]  # fmt: skip
    return Criterion(12, "Factory size", tuple(items))


def c13(f: Facts) -> Criterion:
    items = []
    for name, rx in HELPERS.items():
        where = [p for p in f.lines if not is_test(p) and rx.search(f.text(p))]
        counts = [sum(p.startswith(top) for p in where) for top in ("factory/", ".claude/hooks/")]
        items.append(Item(f"{name} (factory/, .claude/hooks)", f"{counts[0]}, {counts[1]}", "1, 1"))
    items.append(Item("orient, work and lanes read one work-state module", work_state_read(f), "yes"))
    return Criterion(13, "Factory helpers", tuple(items))


def work_state_read(f: Facts) -> str:
    if WORK_STATE not in f.lines:
        return f"no: {WORK_STATE} is missing"
    shared = set(TOP_DEF.findall(f.text(WORK_STATE))) | F0_COPIES
    why = [
        f"{name} does not import it"
        for name, paths in RENDERERS.items()
        if not any(READS_STATE.search(f.text(p)) for p in paths)
    ]
    for p in (p for paths in RENDERERS.values() for p in paths):
        why += [f"{Path(p).name} defines {n}" for n in TOP_DEF.findall(f.text(p)) if n in shared]
    return f"no: {'; '.join(why)}" if why else "yes"


def git_text(root: Path, *args: str) -> str | None:
    run = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return run.stdout if run.returncode == 0 else None


def step_dates(root: Path) -> dict[str, str] | None:
    # why: a shallow clone lacks the commits that added the steps, so every step would look young
    if (git_text(root, "rev-parse", "--is-shallow-repository") or "true").strip() != "false":
        return None
    names = [git_text(root, "log", "--follow", "--name-only", "--format=", "--", p) for p in STEP_FILES]
    if any(n is None for n in names):
        return None
    paths = sorted({p for n in names for p in (n or "").split()} | set(STEP_FILES))
    log = git_text(root, "log", "--reverse", "-p", "--format=D %ad", "--date=short", "--", *paths)
    if log is None:
        return None
    first: dict[str, str] = {}
    day = ""
    for line in log.splitlines():
        hit = STEP_LINE.match(line)
        if line.startswith("D "):
            day = line[2:]
        elif hit:
            first.setdefault(hit.group(1) or hit.group(2), day)
    return first


def window_start(f0: Path) -> date | None:
    try:
        data = json.loads((f0 / "catches.json").read_text(encoding="utf-8"))
        return date.fromisoformat(str(data["generated"])[:10]) - timedelta(days=int(data["days"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def young_steps(f: Facts, steps: list[dict]) -> set[str] | None:
    start = window_start(f.cache.parent / "f0")
    added = None if start is None else step_dates(f.root)
    if start is None or added is None:
        return None
    return {n for s in steps if (n := str(s.get("name"))) in added and added[n] > start.isoformat()}


def c14(f: Facts) -> Criterion:
    steps = toml(f, "factory/pipeline/checks.toml", "step")
    table = trim_factory.catch_table(f.cache.parent / "f0", steps, toml(f, "wiki/rulings.toml", "ruling"))
    aged = young_steps(f, steps) if table is not None else None
    young = aged or set()
    kept = NOT if table is None else f"{sum(n > 0 or bool(r) or s in young for s, n, r in table)} of {len(table)}"
    left = [] if table is None else trim_factory.retire_candidates(table)
    retire = NOT if table is None else ", ".join(s for s in left if s not in young) or "none"
    # why: without F0's window or the git history no step's age is known, so none is kept for its age
    grace = NOT if aged is None else ", ".join(s for s in left if s in young) or "none"
    days = trim_factory.change_days(f.root)
    plugin = trim_factory.plugin_candidates(f.tracked, f.text, days, is_test)
    items = [
        Item("check steps with a catch in 60 days, a ruling, or younger than 60 days (F0 cache)", kept,
             "all; retired steps listed"),
        Item("retire candidates (no catch, no ruling, older than 60 days)", retire, "none left after F2"),
        Item("kept as younger than the 60-day window (no catch, no ruling)", grace, f"re-measure {REMEASURE}"),
        Item("change days in 28, by Factory folder", ", ".join(f"{k} {v}" for k, v in days.items()) or NOT, "printed"),
        Item(f"plugin candidates (<= {trim_factory.QUIET_DAYS} days, only hartlib.root)", ", ".join(plugin) or "none",
             "printed"),
    ]  # fmt: skip
    return Criterion(14, "Checks earn their place", tuple(items))


def c15(f: Facts) -> Criterion:
    over = [f"{Path(p).name} {f.lines.get(p, 0)}" for p in SEAM_FILES if f.lines.get(p, 0) > 600]
    item = Item("seam-table files over 600 lines", f"{len(over)}: {', '.join(over)}".rstrip(": "), "0 of 7")
    return Criterion(15, "Seams", (item,))


def not_jython(f: Facts) -> list[str]:
    out = []
    for p in f.tracked:
        name = p.rsplit("/", 1)[-1]
        if not p.startswith(LAYOUT_SCRIPTS) or (name.startswith("run_") and name.endswith(".sh")):
            continue
        if not p.endswith(".py") or not JYTHON.search(f.text(p)):
            out.append(p)
    return out


def c16(f: Facts) -> Criterion:
    moved = "yes" if any(p.startswith("jmri/speedmatch/") for p in f.tracked) else "no"
    items = [
        Item(f"files in {LAYOUT_SCRIPTS} not Jython or run_*.sh", str(len(not_jython(f))), "0, kept by a test"),
        Item("speedmatch at jmri/speedmatch", moved, "yes"),
        Item("--stage-only package and W0 byte-identical", NOT, "yes"),
    ]
    return Criterion(16, "Layout scripts", tuple(items))


def c17(f: Facts) -> Criterion:
    data = sum(p.startswith("docs/data/") for p in f.tracked)
    wiring = next((d.paths for d in f.man.domains if d.id == "documents"), ())
    extra = [g for g in wiring if not g.startswith(("docs/wiring", "docs/ap", "docs/benchwork"))]
    named = sum(name in f.text("wiki/platform.md") for name in ROOT_FILES)
    items = [
        Item("tracked files in docs/data", str(data), "0"),
        Item("Wiring paths outside docs/wiring, docs/ap, docs/benchwork", str(len(extra)), "0"),
        Item("root files named in wiki/platform.md", f"{named} of {len(ROOT_FILES)}", f"{len(ROOT_FILES)}"),
    ]
    return Criterion(17, "Docs by subject", tuple(items))


CRITERIA: tuple[Callable[[Facts], Criterion], ...] = (
    c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12, c13, c14, c15, c16, c17,
)  # fmt: skip


def render(criteria: Iterable[Criterion]) -> str:
    out = []
    for c in criteria:
        out.append(f"{c.n:>2}. {c.title}")
        out += [f"    {i.name}: {i.value}  (target: {i.target})" for i in c.items]
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", type=Path, default=CACHE, help=f"the T0 measurements (default {CACHE})")
    args = ap.parse_args(argv)
    facts = load(root, args.cache)
    print(render(c(facts) for c in CRITERIA), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
