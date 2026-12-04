#!/usr/bin/env python3
"""The process budget: a fixed cap on the descriptions every session loads, a cap on process code that falls each
quarter, and one in, one out for four kinds of process file.

    python3 tools/audit/check_process_budget.py            fail when a total is over its cap or a kind grew
    python3 tools/audit/check_process_budget.py --update   write the first baseline; refuses when one exists

The rules are the owner's rulings in docs/pipeline-map/checks-and-remote.md, "Process budget".

Caps. tools/audit/process_budget.json holds a start date and a start count for each total:
- description-words: the words of the frontmatter `description` of every tracked skill (.claude/skills/<name>/SKILL.md)
  and named agent (.claude/agents/<name>.md), the text every session loads; a body loads only when used, and
  check_agent_docs.py caps each file. This cap is fixed: it does not fall by quarter.
- process-lines: the lines of every tracked .py file under tools/ops/, tools/agent/, .claude/hooks/ and tools/audit/,
  leaving out the files under a tests/ folder.
The process-lines cap on a day is start * 0.9^k, rounded down, where k is the number of full quarters since the start date (a
quarter ends on the same day of the month three months on, or the month's last day when it has no such day). A total
over its cap fails with the numbers and the date of the next cut. A total under its cap passes with a note. Days
are UTC dates, so runners in other time zones agree. Lanes do not lower baselines (ADR-041), and this one needs no
wave-end sweep either: its cap falls by date.

Near the cap (an owner ruling, on the same page): a total within 5% of its cap and not over it prints a WARN line
that does not fail (a raised kind is shown, not warned: one in, one out already blocks adding one). Every run that reads the baseline ends with a `headroom:` line
(check_after_edit.py shows it after an edit; near_caps() feeds make orient's caps line).

One in, one out. A PR that adds a hook (a .claude/hooks/*.py script that a hook command runs: one in .claude/settings.json, or in a named agent's frontmatter; a module the hooks only import is
not one), a named agent (.claude/agents/<name>.md), a check (a [[step]] of tools/pipeline/checks.toml,
which tools/check.sh runs) or an ADR (wiki/decisions/ADR-*.md) retires or merges one of the same kind: no kind's
count may be higher than at the base. The base is the merge base with origin/main, or HEAD~ when there is none
(GitHub's pull request checkout: HEAD is the merge commit, HEAD~ the base branch), as check_agent_docs.py finds it.
When neither resolves the rule is skipped with a note, except under CI (GITHUB_ACTIONS set),
where it fails: the workflow fetches the base. It is also skipped when the base has no baseline file (the rule starts
with the commit that adds it). The merge base uses origin/main as last fetched; `make ready` fetches first.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import re
import sys
import tomllib
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Literal, NamedTuple, get_args

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.files import GitError, tracked_files  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from portal_inputs import ChangedFilesError, GitCouldNotRun, git_lines, git_paths  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BASELINE_REL = "tools/audit/process_budget.json"
CHECKS_REL = "tools/pipeline/checks.toml"
# what it reads besides the baseline, checks.toml and the settings (the step's quiet_inputs in
# tools/pipeline/checks.toml are these)
SCAN_GLOBS = (".claude/skills/**/*.md", "tools/ops/**/*.py", "tools/agent/**/*.py", ".claude/hooks/**/*.py",
              "tools/audit/**/*.py", ".claude/agents/*.md", "wiki/decisions/ADR-*.md")
Total = Literal["description-words", "process-lines"]
TOTALS: tuple[str, ...] = get_args(Total)
Kind = Literal["hooks", "agents", "checks", "ADRs"]
KINDS: tuple[str, ...] = get_args(Kind)
FIXED_TOTALS = ("description-words",)     # caps that do not fall by quarter
DESCRIBED = re.compile(r"\.claude/skills/[^/]+/SKILL\.md|\.claude/agents/[^/]+\.md")
# a frontmatter `description:` value, with any indented continuation lines (a folded YAML block)
DESCRIPTION = re.compile(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)", re.M)
PROCESS_LINES = re.compile(r"(?:tools/ops|tools/agent|\.claude/hooks|tools/audit)/.+\.py")
TESTS = re.compile(r"(?:.+/)?tests/.+")
SETTINGS_REL = ".claude/settings.json"
HOOK_SCRIPT = re.compile(r"\.claude/hooks/[^/\s\"']+\.py")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---", re.S)
FRONT_COMMAND = re.compile(r"^\s*command:\s*(.+)$", re.M)
KIND_FILES: dict[str, re.Pattern[str]] = {
    "agents": re.compile(r"\.claude/agents/[^/]+\.md"),
    "ADRs": re.compile(r"wiki/decisions/ADR-[^/]+\.md"),
}
KIND_DIRS = (".claude/hooks", ".claude/agents", "wiki/decisions", SETTINGS_REL)
BASE_REFS = (("merge-base", "HEAD", "origin/main"), ("rev-parse", "--verify", "-q", "HEAD~"))
CUT_NUM, CUT_DEN = 9, 10            # each quarter's cap is 9/10 of the one before
QUARTER_MONTHS = 3
NEAR_SHARE = (19, 20)               # within 5% of a cap: total * 20 >= cap * 19
HEADROOM = "headroom: "
LABELS = {"description-words": "descriptions", "process-lines": "process lines"}


class BudgetError(Exception):
    """The files, git or the baseline cannot be read; the message names which and why."""


class Baseline(NamedTuple):
    start: dt.date
    counts: dict[str, int]
    raised: Mapping[str, int] = MappingProxyType({})   # a kind the owner let grow: its count may rise to this without one going out


class Cap(NamedTuple):
    cap: int
    cuts: int               # full quarters since the start
    next_cap: int
    next_cut: dt.date


def add_months(day: dt.date, months: int) -> dt.date:
    """`day` moved on by `months`, on the month's last day when it has no such day (31 Jan + 1 month = 28 or 29 Feb)."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return dt.date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def cap_on(start_count: int, start: dt.date, today: dt.date) -> Cap:
    """The cap on `today` for a total that started at `start_count` on `start`, and the next cut."""
    if today < start:
        raise BudgetError(f"{BASELINE_REL}: the start date {start} is after today ({today})")
    cuts = 0
    while add_months(start, QUARTER_MONTHS * (cuts + 1)) <= today:
        cuts += 1

    def after(k: int) -> int:
        num = den = 1
        for _ in range(k):          # whole numbers: no float rounding
            num, den = num * CUT_NUM, den * CUT_DEN
        return start_count * num // den

    return Cap(after(cuts), cuts, after(cuts + 1), add_months(start, QUARTER_MONTHS * (cuts + 1)))


def read_baseline(path: Path) -> Baseline | None:
    """The committed start date and counts, or None when there is no baseline file yet."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as err:
        raise BudgetError(f"cannot read {path}: {err}") from err
    return parse_baseline(data, str(path))


def parse_baseline(data: object, where: str) -> Baseline:
    if not isinstance(data, dict) or not {"start", "counts"} <= set(data) <= {"start", "counts", "raised"}:
        raise BudgetError(f"{where}: must be an object with the keys start and counts, and optionally raised")
    try:
        start = dt.date.fromisoformat(data["start"])
    except (TypeError, ValueError) as err:
        raise BudgetError(f"{where}: start must be a date as YYYY-MM-DD, not {data['start']!r}") from err
    counts = data["counts"]
    if (not isinstance(counts, dict) or set(counts) != set(TOTALS)
            or any(type(n) is not int or n < 1 for n in counts.values())):
        raise BudgetError(f"{where}: counts must hold exactly {', '.join(TOTALS)}, each a whole number above 0")
    raised = data.get("raised", {})
    if (not isinstance(raised, dict) or not set(raised) <= set(KINDS)
            or any(type(n) is not int or n < 1 for n in raised.values())):
        raise BudgetError(f"{where}: raised maps kinds ({', '.join(KINDS)}) to whole numbers above 0")
    return Baseline(start, dict(counts), dict(raised))


def baseline_text(baseline: Baseline) -> str:
    data: dict[str, object] = {"start": baseline.start.isoformat(), "counts": baseline.counts}
    if baseline.raised:
        data["raised"] = dict(baseline.raised)
    return json.dumps(data, indent=1) + "\n"


def _read(root: Path, rel: str) -> str:
    try:
        return (root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        raise BudgetError(f"cannot read {rel}: {err}") from err


def line_count(text: str) -> int:
    """Lines as wc -l and git count them: newlines, plus a last line with none (not str.splitlines, which also splits
    on form feeds and other separators)."""
    return text.count("\n") + (1 if text and not text.endswith("\n") else 0)


def present(root: Path, files: Iterable[str]) -> list[str]:
    """The tracked files that are in the checkout (one deleted but not yet staged is gone)."""
    return [rel for rel in files if (root / rel).is_file()]


def description_words(text: str) -> int:
    """The words of the frontmatter `description` (a YAML block marker such as `>` not counted); 0 with none."""
    front = FRONTMATTER.match(text)
    found = DESCRIPTION.search(front.group(1)) if front else None
    return len([w for w in found.group(1).split() if w not in (">", "|", ">-", "|-")]) if found else 0


def totals(root: Path, files: Iterable[str]) -> dict[str, int]:
    """description-words and process-lines over `files` (repo-relative, as git lists them)."""
    out = dict.fromkeys(TOTALS, 0)
    for rel in present(root, files):
        if DESCRIBED.fullmatch(rel):
            out["description-words"] += description_words(_read(root, rel))
        elif PROCESS_LINES.fullmatch(rel) and not TESTS.fullmatch(rel):
            out["process-lines"] += line_count(_read(root, rel))
    return out


def kind_files(files: Iterable[str]) -> dict[str, set[str]]:
    """The files of each file kind among `files`; checks and hooks are counted from what names them (step_names,
    hook_scripts)."""
    out: dict[str, set[str]] = {kind: set() for kind in KIND_FILES}
    for rel in files:
        for kind, pattern in KIND_FILES.items():
            if pattern.fullmatch(rel):
                out[kind].add(rel)
    return out


def settings_commands(text: str, where: str) -> list[str]:
    """The hook commands of a .claude/settings.json text: hooks -> event -> [{hooks: [{command}]}]."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as err:
        raise BudgetError(f"{where}: not JSON: {err}") from err
    events = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(events, dict):
        raise BudgetError(f"{where}: hooks must be an object of event -> list of matchers")
    out = []
    for event, matchers in events.items():
        if not isinstance(matchers, list) or any(not isinstance(m, dict) or not isinstance(m.get("hooks", []), list)
                                                 for m in matchers):
            raise BudgetError(f"{where}: hooks.{event} must be a list of matchers, each with a list of hooks")
        for hook in (h for m in matchers for h in m.get("hooks", [])):
            if not isinstance(hook, dict) or not isinstance(hook.get("command", ""), str):
                raise BudgetError(f"{where}: hooks.{event}: each hook must be an object with a command string")
            out.append(hook.get("command", ""))
    return out


def frontmatter_commands(text: str) -> list[str]:
    """The `command:` values in a named agent's frontmatter (its hooks); [] when it has no frontmatter."""
    front = FRONTMATTER.match(text)
    return FRONT_COMMAND.findall(front.group(1)) if front else []


def hook_scripts(commands: Iterable[str], files: set[str]) -> set[str]:
    """The .claude/hooks/*.py scripts the hook commands run, among the tracked `files`."""
    return {m for command in commands for m in HOOK_SCRIPT.findall(command)} & files


def kinds_of(names: set[str], read: Callable[[str], str], where: str) -> dict[str, set[str]]:
    """The members of each kind among the tracked `names`, reading checks.toml, the settings and the agents with
    `read` (a path -> its text); `where` names the tree in errors."""
    kinds = kind_files(names)
    kinds["checks"] = step_names(read(CHECKS_REL), f"{CHECKS_REL}{where}")
    commands = settings_commands(read(SETTINGS_REL), f"{SETTINGS_REL}{where}") if SETTINGS_REL in names else []
    for agent in sorted(kinds["agents"]):
        commands += frontmatter_commands(read(agent))
    kinds["hooks"] = hook_scripts(commands, names)
    return kinds


def step_names(text: str, where: str) -> set[str]:
    """The names of the [[step]] tables of a checks.toml text."""
    try:
        steps = tomllib.loads(text).get("step", [])
    except tomllib.TOMLDecodeError as err:
        raise BudgetError(f"{where}: not TOML: {err}") from err
    if not isinstance(steps, list) or any(not isinstance(s, dict) or not isinstance(s.get("name"), str)
                                          for s in steps):
        raise BudgetError(f"{where}: each [[step]] must have a name")
    return {s["name"] for s in steps}


def scan(root: Path) -> tuple[dict[str, int], dict[str, set[str]]]:
    """(totals, the members of each kind) in the checkout at `root`."""
    try:
        files = tracked_files(root, *(f":(glob){g}" for g in SCAN_GLOBS), SETTINGS_REL)
    except GitError as err:
        raise BudgetError(str(err)) from err
    kinds = kinds_of(set(present(root, files)), lambda rel: _read(root, rel), "")
    return totals(root, files), kinds


def find_base(root: Path) -> str | None:
    """The merge base with origin/main, else HEAD~; None when neither resolves. BudgetError when git cannot run."""
    for args in BASE_REFS:
        try:
            out: list[str] = git_lines(root, *args)
        except GitCouldNotRun as err:
            raise BudgetError(str(err)) from err
        except ChangedFilesError:
            continue
        if out:
            return out[0].split()[0]
    return None


def base_kinds(root: Path, base: str) -> dict[str, set[str]] | None:
    """The members of each kind at commit `base`; None when the base has no baseline file (the rule is not yet on)."""
    try:
        names = set(git_paths(root, "ls-tree", "-r", "--name-only", base, "--", BASELINE_REL, CHECKS_REL, *KIND_DIRS))
        if BASELINE_REL not in names:
            return None
        if CHECKS_REL not in names:
            raise BudgetError(f"{base[:12]} has {BASELINE_REL} but no {CHECKS_REL}")
    except ChangedFilesError as err:
        raise BudgetError(str(err)) from err

    def read(rel: str) -> str:
        # git_lines drops blank lines, which changes no step name, hook command or frontmatter line
        try:
            return "\n".join(git_lines(root, "show", f"{base}:{rel}")) + "\n"
        except ChangedFilesError as err:
            raise BudgetError(str(err)) from err

    return kinds_of(names, read, f" at {base[:12]}")


def one_in_one_out(now: dict[str, set[str]], before: dict[str, set[str]], base: str,
                   raised: Mapping[str, int] | None = None) -> list[str]:
    """A FAIL line for each kind with more members than at the base and than its raised count, naming the new ones."""
    out = []
    for kind in KINDS:
        if len(now[kind]) > len(before[kind]) and len(now[kind]) > (raised or {}).get(kind, 0):
            added = ", ".join(sorted(now[kind] - before[kind]))
            out.append(f"one in, one out: {kind} {len(before[kind])} -> {len(now[kind])} against {base[:12]} "
                       f"(new: {added}); retire or merge one of the same kind in this PR")
    return out


def cap_lines(now: dict[str, int], baseline: Baseline, today: dt.date) -> tuple[list[str], list[str]]:
    """(FAIL lines, OK lines) for the two totals against their caps on `today`."""
    fails, oks = [], []
    for total in TOTALS:
        start_count = baseline.counts[total]
        cap = cap_on(start_count, baseline.start, today)
        if total in FIXED_TOTALS:
            cap = Cap(start_count, 0, start_count, cap.next_cut)
            detail = f"cap {start_count} (fixed)"
        else:
            detail = (f"cap {cap.cap} ({start_count} on {baseline.start}, cut {cap.cuts} time(s)); "
                      f"the next cut, to {cap.next_cap}, lands on {cap.next_cut}")
        if now[total] > cap.cap:
            fails.append(f"{total}: {now[total]}, over the {detail}; trim or retire to get under it")
        else:
            oks.append(f"{total}: {now[total]}, {cap.cap - now[total]} under the {detail}")
    return fails, oks


def headroom(now: dict[str, int], kinds: dict[str, set[str]], baseline: Baseline,
             today: dt.date) -> list[tuple[str, bool]]:
    """(item, near) for each total ("descriptions 1071/1100") and raised kind ("agents 11 (raised 11)"); near when a
    total is within 5% of its cap and not over it. A raised kind is never near: one in, one out holds it."""
    out = []
    for total in TOTALS:
        start = baseline.counts[total]
        cap = start if total in FIXED_TOTALS else cap_on(start, baseline.start, today).cap
        out.append((f"{LABELS[total]} {now[total]}/{cap}",
                    now[total] * NEAR_SHARE[1] >= cap * NEAR_SHARE[0] and now[total] <= cap))
    out += [(f"{kind} {len(kinds[kind])} (raised {count})", False)
            for kind, count in baseline.raised.items()]
    return out


def near_caps(root: Path = ROOT, today: dt.date | None = None) -> list[str]:
    """The headroom items that are near their cap, for make orient; [] with no baseline. BudgetError as scan."""
    baseline = read_baseline(root / BASELINE_REL)
    if baseline is None:
        return []
    now, kinds = scan(root)
    return [item for item, at in headroom(now, kinds, baseline, today or dt.datetime.now(dt.timezone.utc).date())
            if at]


def main(argv: list[str] | None = None, root: Path = ROOT, today: dt.date | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--update", action="store_true",
                    help="write the first baseline (today's counts, starting today); refuses when one exists")
    args = ap.parse_args(argv)
    today = today or dt.datetime.now(dt.timezone.utc).date()
    path = root / BASELINE_REL
    try:
        baseline = read_baseline(path)
        now, kinds = scan(root)
        if args.update:
            if baseline is not None:
                print(f"refused: {BASELINE_REL} exists; its caps fall by date, and lanes do not lower it (ADR-041)")
                return 1
            try:
                path.write_text(baseline_text(Baseline(today, now)), encoding="utf-8")
            except OSError as err:
                raise BudgetError(f"cannot write {BASELINE_REL}: {err}") from err
            print(f"wrote the first baseline, {BASELINE_REL}: " + ", ".join(f"{t} {now[t]}" for t in TOTALS))
            return 0
        if baseline is None:
            print(f"FAIL no baseline at {BASELINE_REL}: run {Path(__file__).name} --update once to write the first one")
            return 1
        fails, oks = cap_lines(now, baseline, today)
        base = find_base(root)
        before = base_kinds(root, base) if base else None
    except BudgetError as err:
        print(f"FAIL {err}")
        return 1
    if base is None and os.environ.get("GITHUB_ACTIONS"):
        fails.append("one in, one out: no merge base with origin/main and no HEAD~ under CI; the workflow must fetch "
                     "the base (fetch-depth 2)")
    elif base is None:
        oks.append("one in, one out skipped: no merge base with origin/main and no HEAD~")
    elif before is None:
        oks.append(f"one in, one out skipped: {base[:12]} has no {BASELINE_REL} (the rule starts with it)")
    else:
        fails += one_in_one_out(kinds, before, base, baseline.raised)
        oks.append("one in, one out: " + ", ".join(f"{k} {len(before[k])} -> {len(kinds[k])}" for k in KINDS))
    for line in fails:
        print(f"FAIL {line}")
    for line in oks:
        print(line)
    room = headroom(now, kinds, baseline, today)
    for item in (item for item, at in room if at):
        print(f"WARN {item}: within 5% of its cap; trim or retire before adding")
    print(HEADROOM + "; ".join(item for item, _ in room))
    if fails:
        return 1
    print("OK: the process budget holds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
