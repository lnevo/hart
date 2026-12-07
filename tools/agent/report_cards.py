#!/usr/bin/env python3
"""Report cards measured from code, with proposed scores for the rescore workflow: wiki/report-cards.md."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import tomllib
import warnings
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/audit")

import agent_outcomes  # noqa: E402
import check_habits  # noqa: E402
import check_py_sizes  # noqa: E402
import report_cards_measure as rm  # noqa: E402
import report_cards_page  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
RUBRIC = ROOT / "tools/agent/report_cards_rubric.toml"
SCORES = ROOT / "docs/report-cards/scores.json"
Table = Sequence[Sequence[float]]
Outcomes = Callable[[], dict[str, Any]]


class CardError(Exception):
    pass


def load_rubric(path: Path = RUBRIC) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as err:
        raise CardError(f"cannot read the rubric {path}: {err}") from err


def interp(x: float, table: Table, flat_start: bool = True) -> float:
    # why: a penalty is flat before its first point; an area table goes on past both ends, so better scores higher
    pts = sorted((float(a), float(b)) for a, b in table)
    if len(pts) == 1 or (flat_start and x <= pts[0][0]):
        return pts[0][1]
    if x <= pts[0][0]:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    return y1 + (y1 - y0) * (x - x1) / (x1 - x0)


WEIGHTS = ("habit", "habit_cap", "untested", "untyped_share", "complex", "args", "swallowed", "lint_cap")


def monotone_problems(rubric: Mapping[str, Any]) -> list[str]:
    try:
        return _table_problems(rubric) + _shape_problems(rubric)
    except (KeyError, TypeError, ValueError, AttributeError) as err:
        return [f"rubric shape: {type(err).__name__} {err}"]


def _step_problem(table: Table) -> str | None:
    # why: two points at one measure leave interp nothing to divide by
    pts = sorted((float(a), float(b)) for a, b in table)
    if len(pts) < 2:
        return "needs at least two [measure, score] points"
    if any(b[0] <= a[0] for a, b in zip(pts, pts[1:], strict=False)):
        return "has two points at the same measure"
    return None


def _table_problems(rubric: Mapping[str, Any]) -> list[str]:
    bad = []
    for name, table in rubric["code"]["file"]["penalty_tables"].items():
        if step := _step_problem(table):
            bad.append(f"code.file.penalty_tables.{name}: {step}")
            continue
        ys = [y for _, y in sorted(table)]
        if ys[0] != 0 or any(b >= a for a, b in zip(ys, ys[1:], strict=False)):
            bad.append(f"code.file.penalty_tables.{name}: must start at 0 and fall at every point")
    for cat, areas in rubric.get("areas", {}).items():
        for area, spec in areas.items():
            if step := _step_problem(spec["points"]):
                bad.append(f"areas.{cat}.{area}: {step}")
                continue
            ys = [y for _, y in sorted(spec["points"])]
            rising = spec["better"] == "higher"
            if any((b <= a) if rising else (b >= a) for a, b in zip(ys, ys[1:], strict=False)):
                bad.append(f"areas.{cat}.{area}: the score must move with every step of the measure")
    return bad


def _shape_problems(rubric: Mapping[str, Any]) -> list[str]:
    spec = rubric["code"]["file"]
    bad = [
        f"code.file.penalty_tables.{t}: missing"
        for t in ("size_share", "longest_def")
        if t not in spec["penalty_tables"]
    ]
    bad += [f"code.file.weights.{w}: missing" for w in WEIGHTS if w not in spec["weights"]]
    if not isinstance(rubric["code"]["parked_files"], list):
        bad.append("code.parked_files: must be a list")
    bad += [
        f"areas.{c}.{a}: needs measure"
        for c, areas in rubric["areas"].items()
        for a, s in areas.items()
        if "measure" not in s
    ]
    if not isinstance(rubric["judgment"], dict):
        bad.append("judgment: must be a table")
    return bad


def is_graded(path: str, rubric: Mapping[str, Any]) -> bool:
    return not check_habits.is_test(path) and path not in rubric["code"]["parked_files"]


def file_grade(path: str, m: Mapping[str, Any], seen: Mapping[str, set[str]], rubric: Mapping[str, Any]) -> float:
    spec = rubric["code"]["file"]
    tables = spec["penalty_tables"]
    weights = spec["weights"]
    share = m["lines"] / check_py_sizes.line_limit(path)
    points = 4.0 + interp(share, tables["size_share"])
    if m["kind"] != "py":
        return max(points, 0.0)
    stem = Path(path).stem
    habits = dict(m.get("habits", {}))
    if stem not in seen["imported"]:
        habits.pop("import-exit", None)
    points -= min(weights["habit"] * sum(habits.values()), weights["habit_cap"])
    if stem not in seen["tested"]:
        points -= weights["untested"]
    if m.get("parsed"):
        points += interp(m.get("longest_def", 0), tables["longest_def"])
        if m.get("defs"):
            points -= weights["untyped_share"] * m["untyped"] / m["defs"]
        ruff = m.get("ruff", {})
        complexity = sum(ruff.get(c, 0) for c in ("C901", "PLR0912", "PLR0915"))
        swallowed = sum(ruff.get(c, 0) for c in ("BLE001", "E722", "S110"))
        lint = weights["complex"] * complexity + weights["args"] * ruff.get("PLR0913", 0)
        lint += weights["swallowed"] * swallowed
        points -= min(lint, weights["lint_cap"])
    return max(points, 0.0)


def stems_seen(meas: Mapping[str, Mapping[str, Any]]) -> dict[str, set[str]]:
    imported: set[str] = set()
    tested: set[str] = set()
    for path, m in meas.items():
        stems = set(m.get("stems", ()))
        imported |= stems - {Path(path).stem}
        if check_habits.is_test(path):
            tested |= stems
    return {"imported": imported, "tested": tested}


def code_card(meas: Mapping[str, Mapping[str, Any]], rubric: Mapping[str, Any]) -> dict[str, Any]:
    seen = stems_seen(meas)
    grades = {p: file_grade(p, m, seen, rubric) for p, m in meas.items() if is_graded(p, rubric)}
    lines = {p: max(meas[p]["lines"], 1) for p in grades}
    total = sum(lines.values())
    value = sum(grades[p] * lines[p] for p in grades) / total if total else 0.0
    low = sorted(grades.items(), key=lambda kv: (kv[1], kv[0]))
    return {
        "scale": 4,
        "value": round(value, 3),
        "letter": report_cards_page.letter(round(value, 3), 4),
        "measurements": {
            "files_graded": len(grades),
            "lines_graded": total,
            "c_and_d_files": sum(1 for g in grades.values() if g < 2.7),
            "a_range_files": sum(1 for g in grades.values() if g >= 3.7),
            "parked_not_graded": sorted(p for p in meas if p in rubric["code"]["parked_files"]),
        },
        "lowest_files": [{"path": p, "grade": round(g, 2), "lines": lines[p]} for p, g in low[:15]],
    }


def words(text: str) -> int:
    return len(text.split())


def repo_measures(
    root: Path, entries: Sequence[rm.Entry], meas: Mapping[str, Mapping[str, Any]], rubric: Mapping[str, Any]
) -> dict[str, float]:
    by_path = {e.path: e.blob for e in entries}
    skills = [p for p in by_path if p.startswith(".claude/skills/") and p.endswith("/SKILL.md")]
    small = [p for p in ("AGENTS.md", "docs/data/entities.csv") if p in by_path]
    texts = rm.read_blobs(root, [by_path[p] for p in [*small, *skills]])
    agents_md = texts.get(by_path.get("AGENTS.md", ""), "")
    # why: these areas are lower-is-better, so a missing file would score 10
    if not agents_md.strip():
        raise CardError("the commit has no root AGENTS.md, or it is empty")
    if not skills:
        raise CardError("the commit has no .claude/skills/*/SKILL.md")
    graded = [p for p in meas if is_graded(p, rubric)]
    entities = texts.get(by_path.get("docs/data/entities.csv", ""), "")
    return {
        "adr_count": sum(1 for p in by_path if p.startswith("wiki/decisions/ADR-") and p.endswith(".md")),
        "root_agents_lines": rm.line_count(agents_md),
        "root_agents_words": words(agents_md),
        "test_functions": sum(m.get("tests", 0) for p, m in meas.items() if check_habits.is_test(p)),
        "test_files": sum(1 for p, m in meas.items() if check_habits.is_test(p) and m.get("tests")),
        "files_over_1000_lines": sum(1 for p in graded if meas[p]["lines"] > 1000),
        "code_files": len(graded),
        "skills": len(skills),
        "largest_skill_words": max((words(texts[by_path[p]]) for p in skills), default=0),
        "skill_words": sum(words(texts[by_path[p]]) for p in skills),
        "named_agents": sum(1 for p in by_path if p.startswith(".claude/agents/") and p.endswith(".md")),
        "entity_kinds": max(rm.line_count(entities) - 1, 0),
        "column_sidecars": sum(1 for p in by_path if p.endswith(".columns.csv")),
    }


def last_hand_table(scores: Mapping[str, Any], cat: str) -> dict[str, float]:
    for c in scores.get("categories", []):
        if c["id"] == cat and c.get("table"):
            out = {}
            for row in c["table"]["rows"]:
                numbers = [x for x in row[1:] if _num(x)]
                if numbers:
                    out[row[0]] = float(numbers[-1])
            return out
    return {}


def _num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def area_cards(measures: Mapping[str, float], rubric: Mapping[str, Any], scores: Mapping[str, Any]) -> dict[str, Any]:
    out = {}
    for cat, areas in rubric["areas"].items():
        rows = []
        for area, spec in areas.items():
            got = measures[spec["measure"]]
            score = min(max(interp(got, spec["points"], flat_start=False), 0.0), 10.0)
            rows.append({"area": area, "score": round(score, 1), "measured": f"{spec['measure']} {got:g}"})
        last = {k: float(v) for k, v in last_hand_table(scores, cat).items()}
        judged = [a for a in last if a not in areas]
        mixed = [r["score"] for r in rows] + [last[a] for a in judged]
        out[cat] = {
            "scale": 10,
            "areas": rows,
            "judgment_areas": judged,
            "value_with_last_judgment": round(sum(mixed) / len(mixed), 2) if judged and mixed else None,
        }
    return out


def measure(
    root: Path,
    ref: str,
    rubric: Mapping[str, Any],
    use_ruff: bool = True,
    cache: Path = rm.CACHE,
    scores_file: Path = SCORES,
    outcomes: Outcomes | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    commit = rm.resolve(root, ref)
    entries = rm.tree(root, commit)
    ruff = rm.ruff_binary(root) if use_ruff else None
    version = rm.check_ruff.version_of(ruff) if ruff else "none"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        meas, fresh = rm.measure_tree(root, entries, ruff, rm.cache_dir(version, cache))
    try:
        scores = json.loads(scores_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        scores = {}
    measures = repo_measures(root, entries, meas, rubric)
    code = code_card(meas, rubric)
    measures["code_grade_points"] = code["value"]
    cards: dict[str, Any] = {"code": code, **area_cards(measures, rubric, scores)}
    for cat, why in rubric["judgment"].items():
        cards.setdefault(cat, {})["judgment"] = why
    if outcomes is not None:
        # why: outcomes count the last days of work, not the commit, so calibrate and the tests leave them out
        cards.setdefault("ax", {})["outcomes"] = outcomes()
    return {
        "commit": commit,
        "rubric": str(RUBRIC.relative_to(ROOT)),
        "files_measured_now": fresh,
        "files_from_cache": len(meas) - fresh,
        "seconds": round(time.monotonic() - started, 1),
        "measurements": measures,
        "cards": cards,
    }


def calibrate(root: Path, rubric: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in rubric.get("calibration", []):
        got = measure(root, row["commit"], rubric)
        card = got["cards"][row["category"]]
        if "area" in row:
            value = next(a["score"] for a in card["areas"] if a["area"] == row["area"])
        else:
            value = card["value"]
        rows.append({**row, "computed": value, "difference": round(value - row["hand"], 3)})
    return rows


def proposal_path(commit: str, cache: Path = rm.CACHE) -> Path:
    return cache / f"proposed-{commit[:12]}.json"


def write_atomic(path: Path, text: str) -> None:
    # why: parallel rescore agents read the proposal while another run may be writing it
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Measure the report cards from code and propose scores.")
    ap.add_argument("command", nargs="?", default="measure", choices=("measure", "calibrate", "check"))
    ap.add_argument(
        "--commit", default="HEAD", help="the commit to measure (default HEAD; a rescore passes origin/main)"
    )
    ap.add_argument(
        "--out", type=Path, help=f"where the proposal goes (default {rm.CACHE}/proposed-<commit>.json, one per commit)"
    )
    args = ap.parse_args(argv)
    try:
        rubric = load_rubric()
        bad = monotone_problems(rubric)
        if bad or args.command == "check":
            print("\n".join(bad) or "rubric OK")
            return 1 if bad else 0
        if args.command == "calibrate":
            for r in calibrate(ROOT, rubric):
                where = r["category"] + (f" / {r['area']}" if "area" in r else "")
                print(f"{r['commit'][:9]}  {where:40} hand {r['hand']:<6} computed {r['computed']:<6} ({r['label']})")
            return 0
        got = measure(ROOT, args.commit, rubric, outcomes=agent_outcomes.collect)
    except (CardError, rm.MeasureError) as err:
        print(f"report_cards: {err}", file=sys.stderr)
        return 2
    out = args.out or proposal_path(got["commit"])
    write_atomic(out, json.dumps(got, indent=1, sort_keys=True) + "\n")
    code = got["cards"]["code"]
    print(f"{got['commit'][:9]}: code {code['value']} ({code['letter']}), {got['files_measured_now']} files measured")
    for cat, card in got["cards"].items():
        for a in card.get("areas", []):
            print(f"  {cat} / {a['area']}: {a['score']} ({a['measured']})")
    if row := got["cards"].get("ax", {}).get("outcomes", {}).get("row"):
        print(f"  ax / {row[0]}: {row[2]}")
    print(f"wrote {out}; docs/report-cards/scores.json is not changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
