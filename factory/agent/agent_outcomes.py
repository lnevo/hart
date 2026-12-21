#!/usr/bin/env hart-python
"""Agent outcomes over the last 7 days for the agent-experience report card: wiki/report-cards.md."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import block_split  # noqa: E402
from github_prs import PrListError, pr_list  # noqa: E402
import friction  # noqa: E402
from block_log import REPEAT_WINDOW  # noqa: E402
import lanes  # noqa: E402

DAYS = 7
LIMIT = 500
PR_FIELDS = "number,state,mergedAt,closedAt,title,body,files"
PAGES = "wiki/projects/"
LANE = re.compile(r"(?m)^Lane:\s*(.+?)\s*$")
# why: GitHub's revert PR body starts "Reverts owner/repo#N"; a line start keeps out a bump's quoted "> Reverts"
REVERTS = re.compile(r"(?im)^[ \t]*reverts?[ \t:]+(?:[\w.-]+/[\w.-]+)?#(\d+)\b")
REVIEWED = re.compile(r"(?m)^Reviewed:.*$")
FINDINGS = re.compile(r"(\d+) findings?\b")
FIXED_AFTER = re.compile(r"(\d+) fixed after finding-verifier")
CONFIRMED = re.compile(r"confirmed (\d+)|(\d+) confirmed")
PLAUSIBLE = re.compile(r"(\d+) plausible")
ALL_CONFIRMED = re.compile(r"\ball (?:\w+ )?confirmed\b")
Fetch = Callable[[str], list[dict[str, Any]]]


class OutcomeError(Exception):
    pass


def gh_prs(since: str, limit: int = LIMIT, until: datetime.date | None = None) -> list[dict[str, Any]]:
    # why: the search date is a UTC day and the window local, so search a day early; in_window drops the extra
    day = datetime.date.fromisoformat(since) - datetime.timedelta(days=1)
    # why: no PR has closed after today's UTC day, which is the last one to search
    until = until or datetime.datetime.now(datetime.UTC).date()
    # why: over 500 PRs close in a 7-day window, so each UTC day is its own search under the limit
    by_number: dict[object, dict[str, Any]] = {}
    while day <= until:
        for row in _gh_day(day, limit):
            by_number.setdefault(row.get("number"), row)
        day += datetime.timedelta(days=1)
    return list(by_number.values())


def _gh_day(day: datetime.date, limit: int) -> list[dict[str, Any]]:
    search = ("--state", "closed", "--limit", str(limit + 1), "--search", f"closed:{day}..{day}")
    try:
        rows = pr_list(*search, fields=PR_FIELDS, timeout=120, run=subprocess.run)
    except PrListError as err:
        raise OutcomeError(str(err)) from err
    if len(rows) > limit:
        raise OutcomeError(f"gh pr list: more than {limit} PRs closed on {day}; a day's search holds {limit}")
    return [r for r in rows if isinstance(r, dict)]


def in_window(stamp: object, since: str) -> bool:
    return isinstance(stamp, str) and bool(stamp) and friction.local_day(stamp) >= since


def lane_of(body: object) -> str | None:
    if not isinstance(body, str):
        return None
    # why: "Lane: U-2078 of unowned" and "Lane W3 of wiki/projects/x.md" name lanes U-2078 and W3, read as lanes.py does
    if found := lanes.pr_lane({"body": body}):
        return found[1]
    # why: "process-reset P-L18" and "P-L18" name one lane, so the lane is the last word
    found_line = LANE.search(body)
    return found_line[1].split()[-1] if found_line else None


def lane_key_of(body: object) -> tuple[str, str] | None:
    # why: P0 is every project's page lane, so a lane is (project, lane); a line naming no page has project ""
    if isinstance(body, str) and (found := lanes.pr_lane({"body": body})):
        return lanes.lane_key(lanes.events.project_slug(found[0]), found[1])
    lane = lane_of(body)
    return ("", lane.casefold()) if lane else None


def joined(lane_prs: list[tuple[Key, Mapping[str, Any]]]) -> list[tuple[Key, Mapping[str, Any]]]:
    # why: "Lane: P-L18" names no page; it is the lane of the one project another PR names P-L18 in, if just one
    projects: dict[str, set[str]] = {}
    for (project, lane), _p in lane_prs:
        if project:
            projects.setdefault(lane, set()).add(project)
    out = []
    for (project, lane), p in lane_prs:
        named = projects.get(lane, set())
        out.append(((next(iter(named)), lane) if not project and len(named) == 1 else (project, lane), p))
    return out


class Reverts(NamedTuple):
    at: dict[int, str]
    by: set[int]


def reverts(prs: Iterable[Mapping[str, Any]]) -> Reverts:
    # why: at maps each reverted PR to when the first merged revert naming it merged; by holds those revert PRs
    out = Reverts({}, set())
    for p in prs:
        at = p.get("mergedAt")
        if not isinstance(at, str) or not at:
            continue
        for found in REVERTS.finditer(f"{p.get('title') or ''}\n{p.get('body') or ''}"):
            if (number := int(found[1])) != p.get("number"):
                out.at[number] = min(out.at.get(number, at), at)
                out.by.add(p["number"])
    return out


Key = tuple[str, str]


def timeline(
    lane_prs: Iterable[tuple[Key, Mapping[str, Any]]], reverted: Reverts
) -> dict[Key, list[tuple[str, bool, int]]]:
    # why: each lane's merges (True) and failures (False: closed unmerged, or the time a revert of it merged)
    out: dict[Key, list[tuple[str, bool, int]]] = {}
    for lane, p in lane_prs:
        number, events = p["number"], out.setdefault(lane, [])
        if not p.get("mergedAt"):
            events.append((p["closedAt"], False, number))
            continue
        if number in reverted.at:
            events.append((reverted.at[number], False, number))
        # why: a revert PR on the lane undoes a merge; it does not land the lane's work again
        if number not in reverted.by:
            events.append((p["mergedAt"], True, number))
    return {lane: sorted(events) for lane, events in out.items()}


def relanded_prs(lines: Mapping[Key, list[tuple[str, bool, int]]]) -> list[int]:
    # why: a planned series merges several PRs on one lane; only the first merge after a failure is a re-land
    out = []
    for events in lines.values():
        failed = False
        for _at, merge, number in events:
            if merge and failed:
                out.append(number)
            failed = not merge
    return sorted(out)


def page_record(pr: Mapping[str, Any]) -> bool:
    # why: a PR that changes only project pages is the coordinator's record of a lane, not a lane PR landed again
    paths = [f.get("path") for f in pr.get("files") or [] if isinstance(f, dict)]
    return bool(paths) and all(isinstance(p, str) and p.startswith(PAGES) for p in paths)


def lane_closed(prs: Iterable[Mapping[str, Any]], since: str) -> list[tuple[Key, Mapping[str, Any]]]:
    # why: the lane PRs closed since `since`, each with its (project, lane) key
    closed_prs = [
        (lane_key_of(p.get("body")), p) for p in prs if in_window(p.get("closedAt"), since) and not page_record(p)
    ]
    return joined([(lane, p) for lane, p in closed_prs if lane is not None])


def land_outcomes(prs: Iterable[Mapping[str, Any]], since: str) -> dict[str, Any]:
    prs = list(prs)
    lane_prs = lane_closed(prs, since)
    merged = sum(1 for _lane, p in lane_prs if p.get("mergedAt"))
    lines = timeline(lane_prs, reverts(prs))
    relanded = relanded_prs(lines)
    closed = len(lane_prs)
    return {
        "lane_prs_closed": closed,
        "merged": merged,
        "closed_unmerged": closed - merged,
        "relanded": len(relanded),
        "relanded_prs": relanded,
        "series": sum(1 for events in lines.values() if sum(merge for _at, merge, _n in events) > 1),
        "first_time_share": round((merged - len(relanded)) / closed, 2) if closed else None,
    }


def _most(pattern: re.Pattern[str], text: str) -> int | None:
    # why: one count written twice ("2 confirmed; 2 fixed after finding-verifier") is 2: the largest, not the sum
    found = [int(next(g for g in m.groups() if g)) for m in pattern.finditer(text)]
    return max(found) if found else None


def round_confirmed(text: str, findings: int) -> int | None:
    fixed, confirmed, plausible = (_most(p, text) for p in (FIXED_AFTER, CONFIRMED, PLAUSIBLE))
    if fixed is None and confirmed is None and plausible is None:
        return findings if ALL_CONFIRMED.search(text) else None
    # why: "N fixed after finding-verifier" counts CONFIRMED plus PLAUSIBLE, so a split count is added up
    return max(fixed or 0, (confirmed or 0) + (plausible or 0))


def review_counts(line: str) -> tuple[int, int | None]:
    rounds = list(FINDINGS.finditer(line))
    if not rounds:
        # why: a verdict count with no findings count ("5 issues, 4 confirmed") has nothing to be a share of
        return (0, 0) if not round_confirmed(line, 0) else (0, None)
    findings = confirmed = 0
    ends = [m.start() for m in rounds[1:]] + [len(line)]
    # why: a line with rounds ("Round 1, 4 findings, ...; Round 2, 9 findings; ...") is read one round at a time
    for i, (found, end) in enumerate(zip(rounds, ends)):
        text = line[0 if i == 0 else found.start() : end]
        got = int(found[1])
        ok = round_confirmed(text, got)
        # why: a round with findings and no verdict count, or more confirmed than found, is listed as unparsed
        if (ok is None and got) or (ok or 0) > got:
            return findings + got, None
        findings, confirmed = findings + got, confirmed + (ok or 0)
    return findings, confirmed


def review_lines(prs: Iterable[Mapping[str, Any]], since: str) -> list[tuple[Mapping[str, Any], int, int | None]]:
    # why: each Reviewed: line of a PR merged since `since`: the PR, its findings and those confirmed (None: unparsed)
    return [
        (p, *review_counts(line))
        for p in prs
        if in_window(p.get("mergedAt"), since) and isinstance(p.get("body"), str)
        for line in REVIEWED.findall(p["body"])
    ]


def review_outcomes(prs: Iterable[Mapping[str, Any]], since: str) -> dict[str, Any]:
    findings = confirmed = lines = 0
    unparsed = []
    for p, got, ok in review_lines(prs, since):
        lines += 1
        if ok is None:
            unparsed.append(p["number"])
            continue
        findings += got
        confirmed += ok
    return {
        "reviewed_lines": lines,
        "findings": findings,
        "confirmed": confirmed,
        "confirmed_share": round(confirmed / findings, 2) if findings else None,
        "unparsed_prs": sorted(set(unparsed)),
    }


class Split(NamedTuple):
    by_rule: dict[str, dict[str, int]]
    false_by_day: dict[str, int]


def split_blocks(
    rows: Iterable[Mapping[str, object]], since: str, by_session: Mapping[str, list[friction.Sorted]]
) -> Split:
    # why: what the agent did next decides; a block no transcript holds falls back to its command's shape
    by_rule: dict[str, Counter[str]] = {}
    false_by_day: Counter[str] = Counter()
    for row in rows:
        try:
            day = friction.local_day(str(row["at"]))
        except (KeyError, ValueError):
            continue
        if day < since:
            continue
        kind = block_split.classify(row)
        if kind != "test":
            kind = friction.sort_block(row, by_session)
            kind = block_split.classify(row) if kind == "unknown" else kind
        by_rule.setdefault(f"{row.get('hook')}: {row.get('rule')}", Counter())[kind] += 1
        false_by_day[day] += kind == "false"
    ordered = sorted(by_rule.items(), key=lambda kv: -sum(kv[1].values()))
    return Split({rule: dict(kinds) for rule, kinds in ordered}, dict(sorted(false_by_day.items())))


def block_outcomes(events: Iterable[friction.Event], since: str, split: Split | None = None) -> dict[str, Any]:
    rules = Counter(e.what for e in events if e.kind == "block" and e.day >= since)
    kinds: Counter[str] = Counter()
    split = split or Split({}, {})
    for by_kind in split.by_rule.values():
        kinds.update(by_kind)
    return {
        "total": sum(rules.values()),
        "by_rule": dict(rules.most_common()),
        **{kind: kinds[kind] for kind in ("real", "false", "unknown", "test")},
        "split_by_rule": split.by_rule,
        "false_by_day": split.false_by_day,
    }


# why: DESIGN.md section 2: 10+ blocks with over half repeated means fix the match or remove (layout and host
# why: guards: always fix the match); it reports only
FIX_BLOCKS, FIX_SHARE = 10, 0.5
FIX_ONLY = {"layout-command", "field-command", "yardmaster-grant", "operating-flag", "ssh-not-read-only"}


def guard_outcomes(rows: Iterable[Mapping[str, object]], since: str) -> dict[str, dict[str, Any]]:
    # why: a block is repeated when the same rule blocks the same session again within REPEAT_WINDOW s: the Do instead
    # why: line did not get the agent past it. Running the alternative is not a repeat (the old went-on key, program
    # why: and first operand, counted git push after a blocked git push -f as going on)
    blocks: dict[str, list[tuple[str, datetime.datetime]]] = {}
    for row in rows:
        try:
            at = datetime.datetime.fromisoformat(str(row["at"]))
            day = friction.local_day(str(row["at"]))
        except (KeyError, ValueError):
            continue
        if day >= since and block_split.classify(row) != "test":
            blocks.setdefault(f"{row.get('hook')}: {row.get('rule')}", []).append((str(row.get("session")), at))
    out = {}
    for guard, keys in sorted(blocks.items(), key=lambda kv: -len(kv[1])):
        repeated = sum(
            any(s2 == s and 0 < (t2 - t).total_seconds() <= REPEAT_WINDOW for s2, t2 in keys) for s, t in keys
        )
        share = round(repeated / len(keys), 2)
        verdict = ""
        if len(keys) >= FIX_BLOCKS and share > FIX_SHARE:
            verdict = "fix the match" if guard.split(": ")[-1] in FIX_ONLY else "fix the match or remove"
        out[guard] = {"blocks": len(keys), "sessions": len({s for s, _ in keys}), "repeated": share, "verdict": verdict}
    return out


def guard_lines(by_guard: Mapping[str, Mapping[str, Any]]) -> list[str]:
    return ["guard | blocks | sessions | repeated | verdict"] + [
        f"{g} | {r['blocks']} | {r['sessions']} | {r['repeated']:.0%} | {r['verdict'] or '-'}"
        for g, r in by_guard.items()
    ]


def turn_outcomes(events: Iterable[friction.Event], since: str) -> dict[str, Any]:
    stopped = Counter(e.what for e in friction.unique(events) if e.kind == "turn limit" and e.day >= since)
    return {"total": sum(stopped.values()), "by_agent": dict(stopped.most_common())}


LOOP_DAYS = 20  # why: report_cards_recent.LOOKBACK_DAYS; a test matches them
FAULT_CHUNK_DAYS = 5  # why: GitHub's run list gives at most 1000 runs a query, and main has about 80 push runs a day
TEST_FAIL = re.compile(r"(?:FAIL|ERROR): (\w+) \(([\w.]+)\)")
GUARD_FAIL = re.compile(r"--- ([\w-]+) FAILED|^guard ([\w-]+) failed$", re.M)
SHARD = re.compile(r"\s*\d+/\d+.*$")
FAILED_IMPORT = "unittest.loader._FailedTest."  # why: how unittest names a test module it could not import
OPEN_FILE = Path.home() / ".cache/hart/report-cards/faults-open.json"
CHUNK_TTL = datetime.timedelta(hours=6)
ATTEMPT_FILE = Path.home() / ".cache/hart/report-cards/attempts.json"
ROLLUP = re.compile(r"passed$|^The shards' job results$")  # why: the check job's steps that only echo other jobs
INFRA = re.compile(r"^(Set up job|Complete job|Post |Run actions/|Run git -c url|Run pip install|hart-python on PATH)")
# why: a delta guard compares a commit with HEAD^1, so the next run passes on its own; its script, by guard name
DELTA = {
    "habits": "factory/audit/check_habits.py",
    "trim": "factory/ci/trim_coverage.py",
    "report-cards": "factory/agent/report_cards_gate.py",
}


class Seen(NamedTuple):
    # why: a main push run attempt (failed: each fault key to infra, None when green) or a drops.csv accept row's key
    at: str
    sha: str
    failed: Mapping[str, bool] | None
    accept: str = ""


def unittest_key(name: str, dotted: str) -> str:
    # why: Python 3.11 prints module.Class.test_x in the brackets, older ones module.Class
    return f"test:{dotted if dotted.endswith('.' + name) else f'{dotted}.{name}'}"


def job_keys(job: Mapping[str, Any], notes: Sequence[Mapping[str, Any]], others_failed: bool) -> dict[str, bool]:
    text = "\n".join(f"{n.get('title') or ''}\n{n.get('message') or ''}" for n in notes
                     if n.get("annotation_level") == "failure")  # fmt: skip
    keys = {unittest_key(*m) for m in TEST_FAIL.findall(text)} | {
        f"guard:{a or b}" for a, b in GUARD_FAIL.findall(text)
    }
    if keys:
        return dict.fromkeys(sorted(keys), False)
    steps = [str(s) for s in job.get("steps") or []] or ["(no step)"]
    if others_failed and all(ROLLUP.search(s) for s in steps):
        return {}
    name = SHARD.sub("", str(job.get("name")))
    return {f"step:{name}/{s}": bool(INFRA.match(s)) for s in steps}


@dataclass
class Fault:
    infra: bool
    open: str = ""  # why: the sha of the last failed run while the fault is open, "" once closed
    failed_at: str = ""
    closed: list[tuple[str, str]] = field(default_factory=list)
    recurred: list[str] = field(default_factory=list)


def ledger(seen: Iterable[Seen], proven: Callable[[str, bool, str, str], bool]) -> dict[str, Fault]:
    # why: one fault per key; a fail after a close is a recurrence; a green re-run of the failed commit is a flake
    state: dict[str, Fault] = {}
    for s in sorted(seen, key=lambda s: s.at):
        if s.accept:
            if (st := state.get(s.accept)) and st.open:
                st.open = ""
                st.closed.append((s.at, "accept"))
        elif s.failed is not None:
            for key, infra in s.failed.items():
                st = state.setdefault(key, Fault(infra))
                if not st.open and st.closed:
                    st.recurred.append(s.at)
                st.open, st.failed_at = s.sha, s.at
        else:
            for key, st in state.items():
                if st.open and (s.sha == st.open or proven(key, st.infra, st.open, s.sha)):
                    st.closed.append((s.at, "flake" if s.sha == st.open else "fixed"))
                    st.open = ""
    return state


def read_open(path: Path) -> list[Seen]:
    # why: the runs read go back LOOP_DAYS only, so a fault still open is carried from the last measure, not dropped
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = got.items() if isinstance(got, dict) else []
    return [Seen(str(v["at"]), str(v["sha"]), {k: bool(v["infra"])}) for k, v in rows if isinstance(v, dict)]


def write_open(path: Path, state: Mapping[str, Fault]) -> None:
    rows = {k: {"at": f.failed_at, "sha": f.open, "infra": f.infra} for k, f in sorted(state.items()) if f.open}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


def fault_measures(state: Mapping[str, Fault], now: datetime.datetime, days: int) -> dict[str, float]:
    since, loop_since = ((now - datetime.timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ") for n in (days, LOOP_DAYS))
    recurred = sum(1 for st in state.values() for at in st.recurred if at >= since)
    loops = sorted(k for k, st in state.items() if sum(at >= loop_since for at in st.recurred) >= 2)
    for key in sorted(k for k, st in state.items() if st.open):
        print(f"main_red_open: {key} (last failed at {state[key].open[:12]})", file=sys.stderr)
    for key in loops:
        print(f"main_red_recurrences: loop: {key} recurred 2 or more times in {LOOP_DAYS} days", file=sys.stderr)
    return {
        "main_red_open": sum(1 for st in state.values() if st.open),
        # why: a fix loop takes the band's bottom, the table's last point
        "main_red_recurrences": max(recurred, 2) if loops else recurred,
        "main_red_loops": len(loops),
    }


def delta_of(key: str) -> str | None:
    kind, _, rest = key.partition(":")
    name = rest if kind == "guard" else rest.split("/")[0]
    name = "trim" if name.startswith("trim") else name  # why: trim-measure is the trim guard's other job
    return name if kind in ("guard", "step") and name in DELTA else None


def git_out(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=300, check=False).stdout


def present(root: Path, key: str, sha: str) -> bool:
    kind, _, rest = key.partition(":")
    if kind == "guard":
        lines = git_out(root, "grep", "-h", "-E", r"^GUARDS=\(", sha, "--", "*guards.sh").splitlines()
        return any(rest in re.sub(r"^GUARDS=\(|\).*$", "", line).split() for line in lines)
    if kind != "test" or rest.count(".") < 2:
        return False
    *module, cls, name = rest.split(".")
    if rest.startswith(FAILED_IMPORT):
        # why: a test module that failed to import is named in the test's place; the fix is that module importing
        return bool(git_out(root, "grep", "-l", "-E", ".", sha, "--", f":(glob)**/{name}.py").strip())
    # why: git grep -E takes POSIX classes; \s and \b are not portable to it
    end, lead = "[^[:alnum:]_]", "^[[:space:]]*"
    found = [
        "grep",
        "-l",
        "-E",
        "--all-match",
        "-e",
        f"{lead}class {cls}{end}",
        "-e",
        f"{lead}(async )?def {name}{end}",
    ]
    return bool(git_out(root, *found, sha, "--", f":(glob)**/{'/'.join(module)}.py").strip())


def touched(root: Path, name: str, failed: str, green: str) -> bool:
    # why: D1213-c526: a commit after the fail changed the guard's script, or named it in a test or the CI files
    script = DELTA[name]
    old = script.replace("factory/", "tools/", 1)  # why: before W5 (ADR-044) these tools sat under tools/
    word = re.compile(rf"\b{re.escape(name)}\b|{re.escape(Path(script).stem)}")
    paths = [script, old, ":(glob)**/tests/test_*.py", ".github/workflows/*.yml", "factory/ci/guards.sh"]
    diff = git_out(root, "log", "-p", "--unified=0", "--no-color", "--format=", f"{failed}..{green}", "--", *paths)
    file = ""
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            file = line.rsplit(" b/", 1)[-1]
        elif line[:1] in "+-" and not line.startswith(("+++", "---")) and (file in (script, old) or word.search(line)):
            return True
    return False


def proven(root: Path, key: str, infra: bool, failed: str, green: str) -> bool:
    if git_out(root, "merge-base", failed, green).strip() != failed:
        return False  # why: a green run of an older or unrelated commit proves nothing
    if infra:
        return True
    if (name := delta_of(key)) is not None:
        return touched(root, name, failed, green) and (key.startswith("step:") or present(root, key, green))
    # why: D1213-acef: a step key has no test that reproduces it, so only an accept row closes it
    return not key.startswith("step:") and present(root, key, green)


def gh_lines(root: Path, url: str, jq: str) -> list[Any] | None:
    done = subprocess.run(["gh", "api", "--paginate", url, "--jq", jq], cwd=root, capture_output=True, text=True,
                          check=False)  # fmt: skip
    if done.returncode != 0:
        print(f"main_red_open: not measured: {done.stderr.strip()[-300:]}", file=sys.stderr)
        return None
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


def read_attempts(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_attempts(path: Path, data: Mapping[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # why: a lost cache only means the next scoring reads those attempts again


def chunk_runs(
    root: Path, today: datetime.date, start: int, kept: dict[str, Any], fresh: dict[str, Any]
) -> list[Any] | None:
    # why: a chunk wholly before today, read within CHUNK_TTL with every run completed, is reused; a re-run of an old run shows after the TTL
    repo = "repos/{owner}/{repo}/actions"
    a, b = (today - datetime.timedelta(days=n) for n in (start, max(start - FAULT_CHUNK_DAYS + 1, 0)))
    key, clock = f"{a}..{b}", datetime.datetime.now(datetime.UTC)
    held = kept.get(key)
    try:
        if isinstance(held, dict) and b < today and clock - datetime.datetime.fromisoformat(held["at"]) < CHUNK_TTL:
            fresh[key] = held
            return list(held["runs"])
    except (KeyError, TypeError, ValueError):
        pass
    url = f"{repo}/workflows/check.yml/runs?branch=main&event=push&per_page=100&created={key}"
    jq = ".workflow_runs[] | {id, sha: .head_sha, status, conclusion, attempt: .run_attempt, at: .updated_at}"
    if (got := gh_lines(root, url, jq)) is None:
        return None
    if b < today and all(r["status"] == "completed" for r in got):
        fresh[key] = {"at": clock.isoformat(), "runs": got}
    return got


def main_seen(root: Path, today: datetime.date, kept: Path = ATTEMPT_FILE) -> list[Seen] | None:
    repo, runs = "repos/{owner}/{repo}/actions", []
    old = read_attempts(kept)
    old_chunks = old.get("chunks") or {}
    chunks: dict[str, Any] = {}
    attempts: dict[str, Any] = {}
    for start in range(LOOP_DAYS - 1, -1, -FAULT_CHUNK_DAYS):
        if (got := chunk_runs(root, today, start, old_chunks, chunks)) is None:
            return None
        runs += got
    seen = [Seen(r["at"], r["sha"], None) for r in runs if r["status"] == "completed" and r["conclusion"] == "success"]
    done = old.get("attempts") or {}
    for r in (r for r in runs if r["status"] == "completed" and (r["conclusion"] == "failure" or r["attempt"] > 1)):
        for n in range(1, r["attempt"] + 1):
            key = f"{r['id']}/{n}"
            ended = tuple(done[key]) if isinstance(done.get(key), list) and len(done[key]) == 2 else None
            ended = ended or attempt_failed(root, f"{repo}/runs/{r['id']}/attempts/{n}/jobs?per_page=100")
            if ended is None:
                return None
            attempts[key] = list(ended)  # why: a finished attempt never changes, so it is read once
            seen += [Seen(ended[0], r["sha"], ended[1])] if ended[1] else []
    write_attempts(kept, {"attempts": attempts, "chunks": chunks})
    return seen


def attempt_failed(root: Path, url: str) -> tuple[str, dict[str, bool]] | None:
    # why: an attempt's failed jobs give its fault keys and its end; a read that fails leaves the measure out
    jq = '.jobs[] | {id, name, conclusion, at: .completed_at, steps: [.steps[] | select(.conclusion == "failure") | .name]}'
    if (jobs := gh_lines(root, url, jq)) is None:
        return None
    failed = [j for j in jobs if j["conclusion"] == "failure"]
    keys: dict[str, bool] = {}
    for j in failed:
        if (notes := gh_lines(root, f"repos/{{owner}}/{{repo}}/check-runs/{j['id']}/annotations", ".[]")) is None:
            return None
        keys |= job_keys(j, notes, len(failed) > 1)
    return max((str(j["at"]) for j in failed), default=""), keys


def fault_accepts(root: Path) -> list[Seen]:
    import report_cards_ratchet as ratchet

    # why: an accept row with card "fault" and the fault key as its baseline closes that key from the end of its day
    rows = ratchet.read_rows(root / "docs/report-cards/drops.csv")
    return [
        Seen(f"{r.date}T23:59:59Z", "", None, r.baseline) for r in rows if r.card == "fault" and r.verdict == "accept"
    ]


def main_faults(root: Path, now: datetime.datetime, days: int, kept: Path = OPEN_FILE) -> dict[str, float]:
    seen = main_seen(root, now.date())
    if seen is None:
        return {}
    state = ledger([*read_open(kept), *seen, *fault_accepts(root)], lambda *a: proven(root, *a))
    write_open(kept, state)
    return fault_measures(state, now, days)


def collect(
    today: datetime.date | None = None,
    days: int = DAYS,
    fetch: Fetch = gh_prs,
    blocks_path: Path | None = None,
    folders: list[Path] | None = None,
) -> dict[str, Any]:
    today = today or datetime.date.today()
    start = today - datetime.timedelta(days=days - 1)
    since = start.isoformat()
    out: dict[str, Any] = {"since": since, "until": today.isoformat(), "days": days, "unreadable": {}}
    missing: dict[str, str] = {}
    try:
        prs = fetch(since)
        out["land"], out["reviews"] = land_outcomes(prs, since), review_outcomes(prs, since)
    except OutcomeError as err:
        missing["land"] = missing["reviews"] = str(err)
    try:
        path = blocks_path or Path(friction.block_log_path())
        src = friction.read_blocks(path)
        by_session, unsorted = friction.read_sorted(folders or friction.transcript_folders(), start)
        split = split_blocks(block_split.read_rows(path), since, by_session)
        out["blocks"], out["unreadable"]["blocks"] = block_outcomes(src.events, since, split), src.unreadable
        out["blocks"]["by_guard"] = guard_outcomes(block_split.read_rows(path), since)
        out["unreadable"]["block_sorting"] = unsorted
    except friction.FrictionError as err:
        missing["blocks"] = str(err)
    try:
        src = friction.read_turn_limits(folders or friction.transcript_folders(), start)
        out["turn_limits"], out["unreadable"]["turn_limits"] = turn_outcomes(src.events, since), src.unreadable
    except friction.FrictionError as err:
        missing["turn_limits"] = str(err)
    out["not_measured"] = missing
    out["row"] = [f"Outcomes ({days} days to {today:%d %b})", "", measured_text(out)]
    return out


def measured_text(out: Mapping[str, Any]) -> str:
    parts = []
    if land := out.get("land"):
        share = land["first_time_share"]
        series = f", {land['series']} lanes in a series" if land.get("series") else ""
        parts.append(
            f"{land['lane_prs_closed']} lane PRs closed: {land['merged']} merged ({land['relanded']} re-landed{series}), "
            f"{land['closed_unmerged']} closed unmerged; first-time share {'none' if share is None else share}"
        )
    if blocks := out.get("blocks"):
        top = ", ".join(f"{rule} {n}" for rule, n in list(blocks["by_rule"].items())[:3])
        parts.append(
            f"{blocks['total']} guard blocks{f' ({top})' if top else ''}: {blocks['real']} real, "
            f"{blocks['false']} false ({blocks['false'] / out['days']:.1f} a day), {blocks['unknown']} not sorted, {blocks['test']} from tests"
        )
    if rev := out.get("reviews"):
        share = rev["confirmed_share"]
        unparsed = f", {len(rev['unparsed_prs'])} lines with no count" if rev["unparsed_prs"] else ""
        parts.append(
            f"{rev['findings']} review findings, {rev['confirmed']} confirmed by finding-verifier "
            f"(share {'none' if share is None else share}){unparsed}"
        )
    if turns := out.get("turn_limits"):
        parts.append(f"{turns['total']} turn-limit stops")
    parts += [f"{name} not measured" for name in out.get("not_measured", {})]
    return "; ".join(parts) + "."


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--days", type=int, default=DAYS, help=f"days to count, today included (default {DAYS})")
    ap.add_argument("--json", action="store_true", help="print every measure as JSON")
    a = ap.parse_args(argv)
    if a.days < 1:
        ap.error("--days takes 1 or more")
    out = collect(days=a.days)
    print(json.dumps(out, indent=1) if a.json else " | ".join(out["row"][::2]))
    if not a.json and "blocks" in out:
        print("\n".join(guard_lines(out["blocks"]["by_guard"])))
    for name, why in out["not_measured"].items():
        print(f"not measured: {name}: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
