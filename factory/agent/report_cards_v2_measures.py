"""Measures for the v2 report cards, each a count or share a script takes: wiki/projects/kpi-v2.md."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import resource
import statistics
import subprocess
import sys
import time
import tomllib
import urllib.parse
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import capacity
import decisions
import progress_prune

LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")
READERS = re.compile(r"load_workbook|read_excel")
MEMORY = Path.home() / ".claude/projects/-Users-lnevo-hart/memory"
LEFTOVER_AFTER = timedelta(hours=24)
LIVE_WORK = frozenset({"open-pr", "no-pr-ahead", "no-pr-dirty"})  # why: worktree_rules.LIVE_WORK; a test matches them
UNPROMPTED_AFTER = timedelta(hours=1)
# why: the gate measures main's tree with this branch's code: tools/ held these tools before W5, docs/data/ before W2
BEFORE_FACTORY = {
    "factory/repo/": "tools/ops/",
    "factory/audit/": "tools/audit/",
    "factory/agent/": "tools/agent/",
    "factory/data/": "docs/data/",
}


def in_tree(root: Path, rel: str) -> str:
    if (root / rel).exists():
        return rel
    for new, old in BEFORE_FACTORY.items():
        if rel.startswith(new) and (root / (was := old + rel.removeprefix(new))).exists():
            return was
    return rel


def run(cmd: list[str], cwd: Path, timeout: int = 600) -> str:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False).stdout


def tracked(root: Path, *globs: str) -> list[str]:
    return [p for p in run(["git", "ls-files", "--", *globs], root).splitlines() if p]


def words(path: Path) -> int:
    return len(path.read_text(encoding="utf-8", errors="replace").split()) if path.is_file() else 0


def broken_md_links(root: Path) -> int:
    bad = 0
    for rel in tracked(root, "wiki/**/*.md", "wiki/*.md", "docs/**/*.md", "docs/*.md", "AGENTS.md", "*/AGENTS.md"):
        if rel.startswith(("archive/", "docs/archive/")):
            continue
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
        text = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)
        for target in LINK.findall(text):
            full = ((root / rel).parent / urllib.parse.unquote(target)).resolve()
            if re.match(r"^[a-z]+:", target) or target.startswith("/") or _in_absent_submodule(root, full):
                continue
            if not full.exists():
                bad += 1
    return bad


def _in_absent_submodule(root: Path, full: Path) -> bool:
    try:
        top = full.relative_to(root.resolve()).parts[:2]
    except ValueError:
        return False
    return len(top) == 2 and top[0] == "external" and not any((root / top[0] / top[1]).iterdir())


def stale_project_pages(root: Path, days: int = 14, clock: int | None = None) -> int:
    # why: the PR gate passes one clock (head's commit time) to both sides, so base and head age pages alike
    head = clock if clock is not None else int(run(["git", "log", "-1", "--format=%ct"], root).strip() or 0)
    stale = 0
    for rel in tracked(root, "wiki/projects/*.md"):
        if rel.endswith("README.md"):
            continue
        last = int(run(["git", "log", "-1", "--format=%ct", "--", rel], root).strip() or head)
        stale += head - last > days * 86400
    return stale


def rulings(root: Path) -> dict[str, float]:
    import tomllib

    rows = tomllib.loads((root / "wiki/rulings.toml").read_text(encoding="utf-8")).get("ruling", [])
    judged = sum(1 for r in rows if r.get("enforcer") == ["judgment"])
    return {"rulings": len(rows), "rulings_judgment_share": judged / len(rows) if rows else 0.0}


def agents_md_chain(sizes: dict[str, int]) -> int:
    # why: a task loads root AGENTS.md and those on its folder's path, not every one (repo-trim R0, advisor)
    def chain(rel: str) -> int:
        parts = rel.split("/")[:-1]
        return sum(sizes.get("/".join([*parts[:k], "AGENTS.md"]), 0) for k in range(1, len(parts) + 1))

    return sizes.get("AGENTS.md", 0) + max((chain(rel) for rel in sizes if rel != "AGENTS.md"), default=0)


def instructions(root: Path) -> dict[str, float]:
    found = tracked(root, "AGENTS.md", "*/AGENTS.md", "*/*/AGENTS.md", "*/*/*/AGENTS.md")
    skills = [root / p for p in tracked(root, ".claude/skills/*/SKILL.md")]
    sizes = [words(p) for p in skills]
    named = [root / p for p in tracked(root, ".claude/agents/*.md")]
    no_turns = sum(1 for p in named if "maxTurns" not in p.read_text(encoding="utf-8"))
    return {
        "agents_md_words": agents_md_chain({rel: words(root / rel) for rel in found}),
        "root_agents_words": words(root / "AGENTS.md"),
        "largest_skill_words": max(sizes, default=0),
        "skills_over_1000_words": sum(1 for s in sizes if s > 1000),
        "agents_without_max_turns": no_turns,
    }


def code(root: Path, commit: str) -> dict[str, float]:
    import report_cards_code as cc

    card = cc.code_card(cc.commit_files(root, commit, cc.ruff_binary(root)), cc.load_rubric())
    meas = card["measurements"]
    graded = max(meas["files_graded"], 1)
    lines = max(meas["lines_graded"], 1)
    return {
        "code_grade_point": card["grade_point"],
        "code_files": meas["files_graded"],
        "c_and_d_share": meas["c_and_d_files"] / graded,
        "files_over_1000_lines": meas["files_over_1000_lines"],
        "test_functions_per_kloc": meas["test_functions"] / (lines / 1000),
        **{f"code_{k}": meas[k] for k in ("c_and_d_files", "a_range_files")},
        # why: the grade points each penalty costs on the 10-point scale; table rows only, never scored
        **{f"code_cost_{k}": round(v * 2.5, 4) for k, v in card["costs"].items()},
    }


def tested_share(root: Path) -> float:
    import report_cards_code as cc

    rubric = cc.load_rubric()
    meas = cc.commit_files(root, "HEAD", None)
    seen = cc.stems_seen(meas)
    graded = [p for p in meas if cc.is_graded(p, rubric)]
    return sum(1 for p in graded if cc.is_tested(p, seen)) / max(len(graded), 1)


def data(root: Path, live: bool = True) -> dict[str, float]:
    rows = list(
        csv.DictReader(io.StringIO((root / in_tree(root, "factory/data/entities.csv")).read_text(encoding="utf-8")))
    )
    paths = [m.split(" ")[0] for m in (r["master"] for r in rows)]
    in_repo = [p for p in paths if "/" in p and not p.startswith("the ")]
    exists = [p for p in in_repo if (root / p).exists()]
    csvs = [p for p in exists if p.endswith(".csv")]
    sidecar = [p for p in csvs if (root / p.replace(".csv", ".columns.csv")).exists()]
    jsons = [p for p in exists if p.endswith(".json")]
    check_json = (root / in_tree(root, "factory/repo/check_json.py")).read_text(encoding="utf-8")
    masters = {r["master"].split(" ")[0]: r["master"] for r in rows}
    json_checked = [p for p in jsons if Path(p).name in check_json or "checked by" in masters[p]]
    out = run([sys.executable, in_tree(root, "factory/repo/check_data.py")], root)
    passed = re.search(r"(\d+) of (\d+) sidecars pass", out)
    retired = re.search(r"retired keys: (\d+) problem", out)
    readers = [
        line.split(":")[0]
        for line in run(["git", "grep", "-l", "-E", READERS.pattern, "--", "*.py"], root).splitlines()
        if not line.startswith(("archive/", "external/")) and "/tests/" not in line
    ]
    return {
        "kinds": len(rows),
        "catalogue_master_exists_share": len(exists) / max(len(in_repo), 1),
        "kinds_with_key_share": sum(1 for r in rows if r["key"].strip()) / max(len(rows), 1),
        "csv_masters_with_sidecar_share": len(sidecar) / max(len(csvs), 1),
        "json_masters_checked_share": len(json_checked) / max(len(jsons), 1),
        "spreadsheet_readers": len(readers),
        **({"sidecars_pass_share": int(passed[1]) / int(passed[2])} if passed else {}),
        **({"retired_key_problems": int(retired[1])} if retired else {}),
        **(drift(root) if live else {}),
    }


def drift(root: Path) -> dict[str, float]:
    main = Path(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], root).strip()).parent
    # why: only the live run compares the Pi and STS sides; while operating the card is left incomplete (R3)
    if run(["bash", "tools/hosts/operating.sh", "status"], main).strip() != "not operating":
        return {}
    raw = run(["make", "-s", "drift", "LIVE=1", "ALL=1", "JSON=-"], main)
    try:
        got = json.loads(raw[raw.index("{") :])
    except ValueError:
        return {}
    return drift_clean(got)


def drift_clean(got: Mapping[str, Any]) -> dict[str, float]:
    kinds = {k: v for k, v in got.items() if isinstance(v, dict) and "missing" in v}
    if not kinds or not got.get("live"):
        return {}
    keys = ("duplicates", "missing", "extra", "mismatches")
    clean = sum(1 for v in kinds.values() if not any(int(v.get(key, 0)) for key in keys))
    return {"drift_kinds": len(kinds), "drift_clean_share": clean / len(kinds)}


def security(root: Path) -> dict[str, float]:
    texts = [(root / p).read_text(encoding="utf-8") for p in tracked(root, ".github/workflows/*.yml")]
    got: dict[str, float] = {"actions_unpinned": unpinned_actions(texts)}
    public = subprocess.run(
        [sys.executable, in_tree(root, "factory/audit/check_public_text.py")],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    hosts = subprocess.run(
        [sys.executable, "-m", "unittest", in_tree(root, "factory/audit/tests/test_private_hosts.py")],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    for key, done, found in (
        ("private_text_fails", public, check_found),
        ("private_hosts_fails", hosts, unittest_found),
    ):
        verdict = found(done.returncode, done.stdout + done.stderr)
        if verdict is None:
            print(
                f"{key}: not measured, the check did not run: {(done.stdout + done.stderr).strip()[-300:]}",
                file=sys.stderr,
            )
        else:
            got[key] = verdict
    return got


def check_found(code: int, out: str) -> int | None:
    # why: a crash or a missing dependency also exits 1; it leaves the measure out (card incomplete), not a finding
    if code == 0:
        return 0
    return None if "Traceback" in out else 1


def unittest_found(code: int, out: str) -> int | None:
    if code == 0:
        return 0
    return 1 if re.search(r"FAILED \(failures=\d+\)", out) else None


USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)")
PINNED = re.compile(r"@[0-9a-f]{40}$|^docker://\S+@sha256:[0-9a-f]{64}$")


def unpinned_actions(texts: list[str]) -> int:
    uses = [m.group(1).strip("'\"") for t in texts for line in t.splitlines() if (m := USES.match(line))]
    return sum(1 for u in uses if not u.startswith("./") and not PINNED.search(u))


def alerts(root: Path) -> dict[str, float]:
    got: dict[str, float] = {}
    for name, path in (("dependabot", "dependabot"), ("secret_scanning", "secret-scanning")):
        url = f"repos/{{owner}}/{{repo}}/{path}/alerts?state=open&per_page=100"
        done = subprocess.run(
            ["gh", "api", "--paginate", url, "--jq", "length"], cwd=root, capture_output=True, text=True, check=False
        )
        counts = done.stdout.split()
        if done.returncode == 0 and counts and all(c.isdigit() for c in counts):
            got[f"{name}_open_alerts"] = sum(int(c) for c in counts)
        else:
            print(f"{name}_open_alerts: not measured: {done.stderr.strip()[-300:]}", file=sys.stderr)
    return {**got, **codeql_alerts(root)}


# why: CodeQL gives a rule a security severity (critical to low) or, for a quality rule, error, warning or note
CODEQL_HIGH = {"critical", "high", "error"}


def codeql_alerts(root: Path) -> dict[str, float]:
    url = "repos/{owner}/{repo}/code-scanning/alerts?state=open&per_page=100"
    jq = '.[] | (.rule.security_severity_level // .rule.severity // "unknown")'
    done = subprocess.run(
        ["gh", "api", "--paginate", url, "--jq", jq], cwd=root, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        print(f"codeql_open_alerts: not measured: {done.stderr.strip()[-300:]}", file=sys.stderr)
        return {}
    levels = done.stdout.split()
    high = sum(1 for v in levels if v in CODEQL_HIGH)
    return {"codeql_high_alerts": high, "codeql_other_alerts": len(levels) - high}


def ci(root: Path, days: int = 7) -> dict[str, float]:
    import agent_outcomes as ao

    fields = "conclusion,createdAt,updatedAt,status"
    raw = run(["gh", "run", "list", "--limit", "100", "--workflow", "check", "--json", fields], root)
    runs = [r for r in json.loads(raw or "[]") if r["status"] == "completed"]
    decided = [r for r in runs if r["conclusion"] in ("success", "failure")]
    green = [_minutes(r) for r in runs if r["conclusion"] == "success"]
    return {
        "ci_runs_decided": len(decided),
        "ci_fail_share": sum(r["conclusion"] == "failure" for r in decided) / max(len(decided), 1),
        "ci_median_green_minutes": statistics.median(green) if green else 99.0,
        **ao.main_faults(root, datetime.now(UTC), days),
    }


REVOKES = (
    "main_red_recurrences"  # why: its fall is a fix's credit taken back, which report_cards_ratchet never ages out
)


def _minutes(r: Mapping[str, str]) -> float:
    a, b = (datetime.fromisoformat(r[k].replace("Z", "+00:00")) for k in ("createdAt", "updatedAt"))
    return (b - a).total_seconds() / 60


def merges(root: Path, days: int) -> dict[str, float]:
    since = f"{days} days ago"
    n = len(run(["git", "log", "origin/main", "--merges", f"--since={since}", "--format=%h"], root).split())
    reverts = len(run(["git", "log", "origin/main", f"--since={since}", "--format=%h", "--grep=^Revert"], root).split())
    return {"merges": n, "reverts_per_100_merges": 100 * reverts / max(n, 1)}


def outcomes(root: Path, since: date) -> dict[str, float]:
    days_n = str((date.today() - since).days + 1)
    got = json.loads(
        run([sys.executable, in_tree(root, "factory/agent/agent_outcomes.py"), "--json", "--days", days_n], root)
    )
    fr = json.loads(
        run([sys.executable, in_tree(root, "factory/agent/friction.py"), "--json", "--since", since.isoformat()], root)
    )
    days = fr["days"].values()
    lands = sum(d["lands"] for d in days)
    blocks = sum(d["blocks"] for d in days)
    window = ["--since", since.isoformat(), "--until", date.today().isoformat()]
    launches = json.loads(
        run([sys.executable, in_tree(root, "factory/repo/agent_launch_count.py"), "--json", *window], root)
    )
    total = max(launches["chosen"]["total"], 1)
    stops = sum(d["turn_limits"] for d in days)
    return {
        **outcome_shares(got),
        "refused_per_100_lands": 100 * sum(d["refused"] for d in days) / max(lands, 1),
        "allowed_on_retry_share": sum(d["blocks_allowed_on_retry"] for d in days) / max(blocks, 1),
        "turn_limit_stops": stops,
        "general_purpose_share": launches["chosen"]["general_purpose"] / total,
        "stops_per_100_launches": 100 * stops / total,
    }


def outcome_shares(got: Mapping[str, Any]) -> dict[str, float]:
    # why: a source agent_outcomes.py could not read, or a share of nothing, leaves its measure out (card incomplete)
    out: dict[str, float] = {}
    for key, source, field, none_why in (
        ("lane_first_time_share", "land", "first_time_share", "no lane PRs closed in the window"),
        ("findings_confirmed_share", "reviews", "confirmed_share", "no review findings in the window"),
    ):
        part = got.get(source)
        value = part.get(field) if isinstance(part, Mapping) else None
        if isinstance(value, int | float):
            out[key] = value
            continue
        why = none_why if isinstance(part, Mapping) else f"agent_outcomes.py gave no {source}"
        why = (got.get("not_measured") or {}).get(source, why)
        print(f"{key}: not measured: {why}", file=sys.stderr)
    return out


def cpu_seconds(cmd: list[str], cwd: Path, timeout: int = 60) -> tuple[float, float]:
    # why: user+sys of the command and the children it waited for, so time behind other jobs is not counted
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t = time.monotonic()
    run(cmd, cwd, timeout=timeout)
    wall = time.monotonic() - t
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime), wall


def orient_runs(root: Path) -> list[tuple[float, float]]:
    cmd = [sys.executable, in_tree(root, "factory/repo/orient.py"), "--short"]
    return [cpu_seconds(cmd, root) for _ in range(3)]


def machine(root: Path) -> dict[str, float]:
    runs = orient_runs(root)
    return {
        "orient_cpu_seconds": statistics.median(c for c, _ in runs),
        # why: wall time follows the load of other jobs (the 12-11 daily ran while agents were busy), so it is not scored
        "orient_wall_seconds": statistics.median(w for _, w in runs),
        "orient_load_1min": os.getloadavg()[0],
        # why: recorded unscored (decision 2 of wiki/projects/housekeeping-rest.md); many live lanes are no leftover
        "worktrees_live": capacity.worktrees_live(lambda *a: (0, run(["git", *a], root))) or 0,
        **housekeeping(root, datetime.now(UTC)),
        **memory(root),
        **trim(root),
    }


def housekeeping(root: Path, now: datetime) -> dict[str, float]:
    # why: a read that fails leaves its measure out, so the card is incomplete rather than clean
    got: dict[str, float] = {}
    actual = worktree_paths(root)  # why: read before the sweep, so a worktree made during it is not counted
    entries = sweep_entries(root)
    if entries is not None and actual is not None:
        missing = unaccounted(entries, actual)
        got["worktree_leftovers"] = worktree_leftovers(entries, now, actual)
        got["worktrees_unaccounted"] = len(missing)
        for path in missing:
            print(f"worktrees_unaccounted: the sweep left out {path}", file=sys.stderr)
    progress = progress_leftovers(root, now)
    if progress is not None:
        got["progress_leftovers"] = progress
    got.update(reconcile_counts(root))
    got["questions_unprompted"] = questions_unprompted(now)
    return got


def sweep_entries(root: Path) -> list[Any] | None:
    # why: a sweep that skipped (no gh) or left a submodule out reports too few entries, so it is no measure
    try:
        raw = run(
            [
                sys.executable,
                in_tree(root, "factory/agent/worktrees.py"),
                "sweep",
                "--dry-run",
                "--json",
                "--keep",
                str(root),
            ],
            root,
            300,
        )
        report = json.loads(raw)
        entries, whole = report["entries"], report.get("complete")
    except (subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
        entries, whole = None, False
    if not isinstance(entries, list) or whole is not True:
        print("worktree_leftovers: not measured: the sweep did not read every worktree", file=sys.stderr)
        return None
    return entries


def worktree_leftovers(entries: list[Any], now: datetime, actual: set[str] | None = None) -> int:
    # why: a worktree the sweep does not name is a leftover it cannot see (hk-merged-note)
    count = len(unaccounted(entries, actual or set()))
    for e in entries:
        if not isinstance(e, Mapping) or e.get("reason") in LIVE_WORK:
            continue
        if e.get("action") == "kept" or (
            e.get("action") == "waiting" and (since := _when(e.get("since"))) and now - since > LEFTOVER_AFTER
        ):
            count += 1
    return count


def unaccounted(entries: list[Any], actual: set[str]) -> list[str]:
    # why: the sweep lists every worktree, open work included, so a path it leaves out is a gap at any age
    named = {_real(e.get("path")) for e in entries if isinstance(e, Mapping)}
    return sorted(actual - named)


def worktree_paths(root: Path) -> set[str] | None:
    # why: git's list and the folder are the ground truth the sweep's report is checked against
    try:
        common = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], root, 30)
        listed = run(["git", "worktree", "list", "--porcelain"], root, 30)
    except (OSError, subprocess.SubprocessError):
        common = listed = ""
    if not common.strip() or not listed.startswith("worktree "):
        print("worktree_leftovers: not measured: git could not list the worktrees", file=sys.stderr)
        return None
    home = _real(Path(common.strip()).parent / ".claude/worktrees")
    paths = {_real(line[len("worktree ") :]) for line in listed.splitlines() if line.startswith("worktree ")}
    paths = {p for p in paths if p.startswith(home + os.sep)}
    if Path(home).is_dir():
        paths |= {_real(p) for p in Path(home).iterdir() if not p.name.startswith(".")}
    return paths


def _real(raw: Any) -> str:
    return os.path.realpath(str(raw)) if raw else ""


def _when(raw: Any) -> datetime | None:
    try:
        got = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    return got if got.tzinfo else got.replace(tzinfo=UTC)


def progress_leftovers(root: Path, now: datetime) -> int | None:
    # why: the prune's own dry run is its rule (stale_after, names in use, active pages), so a kept file is no leftover
    try:
        lines = progress_prune.prune(dry_run=True, now=now, repo=root)
    except progress_prune.PruneError as err:
        print(f"progress_leftovers: not measured: {err}", file=sys.stderr)
        return None
    return sum(1 for line in lines if line.startswith(("would archive ", "left ")))


def reconcile_counts(root: Path) -> dict[str, float]:
    try:
        counts = json.loads(
            run([sys.executable, in_tree(root, "factory/agent/reconcile.py"), "--dry-run", "--json"], root, 300)
        )
    except (subprocess.TimeoutExpired, ValueError):
        counts = {}
    got: dict[str, float] = {}
    for key in ("stale_rows", "passed_etas"):
        value = counts.get(key) if isinstance(counts, Mapping) else None
        if isinstance(value, int):
            got[key] = value
        else:
            print(f"{key}: not measured: the reconciler's dry run gave no count (GitHub not read?)", file=sys.stderr)
    return got


def questions_unprompted(now: datetime, folder: Path | None = None, shown: Path | None = None) -> int:
    # why: decisions.nudge writes each id it shows a session into that session's shown file
    place = shown or decisions.shown_file("any").parent
    seen: set[str] = set()
    for f in place.iterdir() if place.is_dir() else []:
        try:
            seen.update(f.read_text(encoding="utf-8").split())
        except OSError:
            continue
    late = (q for q in decisions.recent_questions(now, folder) if q["id"] not in seen)
    return sum(1 for q in late if (at := _when(q["at"])) and now - at > UNPROMPTED_AFTER)


def memory(root: Path) -> dict[str, float]:
    files = [p for p in MEMORY.glob("*.md")] if MEMORY.is_dir() else []
    text = {p: p.read_text(encoding="utf-8", errors="replace") for p in files}
    refs = [m for t in text.values() for m in re.findall(r"`((?:tools|wiki|docs|jmri|ops|www|\.claude)/[^`\s]+)`", t)]
    main = Path(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], root).strip()).parent
    dead = sum(1 for r in refs if not (main / r.rstrip("/")).exists())
    cutoff = (datetime.now(UTC) - timedelta(days=14)).date().isoformat()
    dated = [d for t in text.values() for d in re.findall(r"\b(20\d\d-\d\d-\d\d)\b", t)]
    return {
        "memory_files": len(files),
        "memory_words": sum(len(t.split()) for t in text.values()),
        "memory_dead_refs": dead,
        "memory_dates_over_14_days_share": sum(d < cutoff for d in dated) / max(len(dated), 1),
    }


def ux(cache: Path, prefix: str, version: str) -> dict[str, float]:
    runs = sorted(cache.glob(f"{prefix}-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    # why: a --pages run keeps its paths as slice "0" and measures only those pages, so it is no score for the card
    full = (got for p in runs if "0" not in (got := json.loads(p.read_text(encoding="utf-8"))).get("slices", {"0": []}))
    got = next(full, None)
    if got is None:
        return {}
    # why: a run scored under another UX rubric is no measure for this card; ux-1 runs from before the field have none
    if got.get("rubric", "ux-1") != version:
        return {}
    return ux_areas(got)


def ux_areas(got: Mapping[str, Any]) -> dict[str, float]:
    # why: under ux-5 the run's facts register pass gives the two content shares; the card scores them by its own tables
    facts = got.get("facts")
    out = {f"ux_{a['key']}": float(a["score"]) for a in got["areas"] if not (facts and a["key"] in ("facts", "value"))}
    out["ux_pages"] = len(got["pages"])
    if facts:
        out["content_answered_share"] = float(facts["content_answered_share"])
        out["audience_answered_share"] = float(facts["audience_answered_share"])
        out["content_items"] = float(facts["facts"])
        out["audience_items"] = float(facts["questions"])
    return out


def content(path: Path, checklist: Path) -> dict[str, float]:
    # why: the checklist's ids are the denominators (UC-L4); an id with no row leaves its share absent
    if not path.is_file():
        return {}
    worth = {"fixed": 1.0, "confirmed": 1.0, "partly": 0.5, "not found": 0.0, "contradicted": -1.0}
    heard = {"yes": 1.0, "partly": 0.5, "no": 0.0}
    listed = tomllib.loads(checklist.read_text(encoding="utf-8"))
    facts = [e["id"] for kind in ("conflict", "claim") for e in listed.get(kind, [])]
    questions = [e["id"] for e in listed.get("question", [])]
    rows = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))
    answer = {r["id"]: r["answer"] for r in rows}
    got = {"content_items": float(len(facts)), "audience_items": float(len(questions))}
    if facts and all(i in answer for i in facts):
        got["content_answered_share"] = sum(worth.get(answer[i], 0.0) for i in facts) / len(facts)
    if questions and all(i in answer for i in questions):
        got["audience_answered_share"] = sum(heard.get(answer[i], 0.0) for i in questions) / len(questions)
    return got


def trim(root: Path) -> dict[str, float]:
    # why: Reusable seams and Lean factory score the repo-trim scoreboard's own figures (owner 12-13), read from
    # why: factory/audit/trim_score.py; one it prints as not measured (no F0 cache, a shallow clone) is left out
    import trim_score as ts

    import check_habits as habits

    try:
        f = ts.load(root, ts.CACHE)
        items = {i.name: i.value for c in (ts.c5(f), ts.c12(f), ts.c13(f), ts.c14(f)) for i in c.items}
        foreign = ts.foreign_only_lines(f)
        # why: owner D1214-e747: Lean factory counts waste; the habits ratchet's path-edit count leaves out the
        # why: standard hartlib line, so what is left in Factory files is the non-standard sys.path edits
        edits = sum(c.get("path-edit", 0) for rel, c in habits.scan(root).items() if rel.startswith("factory/"))
        lone = unreached(root, f.tracked, f.text, ts.is_test, habits.imported_stems)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        habits.HabitsError,
        subprocess.SubprocessError,
    ) as err:
        print(f"report cards: trim_score did not run: {err!r}", file=sys.stderr)
        return {}
    return {
        **trim_figures(items, foreign, ts.F0_BAR, tuple(ts.HELPERS)[:2]),
        "factory_path_edits": float(edits),
        "factory_unreached_files": float(len(lone)),
    }


def unreached(
    root: Path, files: list[str], text: Callable[[str], str], is_test: Callable[[str], bool], stems: Callable[..., Any]
) -> list[str]:
    # why: owner D1214-e747 (a small new function, allowed): a Factory module is reached when another file imports
    # why: its name (check_habits.imported_stems) or a tracked file other than it and its tests names its path.
    # why: review #2585: a test's import is no use, and the size ledgers and the pipeline map list every file
    imported = stems({p: text(p) for p in files if p.endswith(".py") and not is_test(p)})
    mods = [p for p in files if p.startswith("factory/") and p.endswith(".py") and not is_test(p)]
    left = [p for p in mods if Path(p).stem not in imported and not p.endswith("__init__.py")]
    named = {p: run(["git", "grep", "-l", "-F", "--", p], root).split() for p in left}
    return [p for p in left if not [x for x in named[p] if x != p and not is_test(x) and not x.startswith(LEDGERS)]]


LEDGERS = ("factory/audit/factory_since_f0.csv", "factory/audit/factory_ceiling.csv", "factory/pipeline/map/")


TRIM_ITEMS = {"rows": "baseline rows", "f0": "F0-scope lines", "checks": "check steps with a catch in 60 days"}


def trim_figures(
    items: Mapping[str, str], foreign: int | None, bar: int, helpers: tuple[str, ...] = ()
) -> dict[str, float]:
    # why: helpers are trim_score.HELPERS' git() and main_checkout() names, the items criterion 13 prints
    labels = {**TRIM_ITEMS, **{h: h for h in helpers}}
    found = {k: next((v for n, v in items.items() if n.startswith(p)), "") for k, p in labels.items()}
    nums = {k: [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", v)] for k, v in found.items()}
    out: dict[str, float] = {}
    if foreign is not None:
        out["foreign_test_lines"] = float(foreign)
    if len(nums["rows"]) == 1:
        out["boundary_baseline_rows"] = float(nums["rows"][0])
    if len(nums["f0"]) == 1:
        out["factory_f0_scope_over_bar"] = nums["f0"][0] / bar
    if len(nums["checks"]) == 2 and nums["checks"][1]:
        out["checks_earning_share"] = nums["checks"][0] / nums["checks"][1]
    # why: owner D1214-e747: trim_score's target is one git() and one main_checkout() in factory/ and one in the
    # why: hooks, so every copy past one on a side is a duplicate
    sides = [nums[h] for h in helpers]
    if sides and all(len(s) == 2 for s in sides):
        out["factory_helper_copies"] = float(sum(max(n - 1, 0) for s in sides for n in s))
    return out


Collector = Callable[..., Any]
