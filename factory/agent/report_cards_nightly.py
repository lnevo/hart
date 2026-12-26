#!/usr/bin/env hart-python
"""The nightly report card run: wiki/report-cards.md"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_code as cc  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
REF = "origin/main"
FILE = "nightly.jsonl"
UX_RUBRIC = "ux-6"
UX_LIMIT_S = 90 * 60
# why: a label names one comparable line of points; data lost drift and reads the repo only, so it starts a new one
LABELS = {"code": "v2", "data": "v2-repo", "ux": "v2"}
READERS = re.compile(r"load_workbook|read_excel")
Measures = dict[str, float]


class Tree(NamedTuple):
    repo: Path  # why: holds the objects and the script's own ruff pin
    checkout: Path
    commit: str


def run(cmd: list[str], cwd: Path, timeout: int = 600) -> str:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    if done.returncode != 0:
        raise cc.MeasureError(f"{' '.join(cmd[:3])}: exit {done.returncode}: {done.stderr.strip()[-200:]}")
    return done.stdout


def code_measures(tree: Tree, rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    card = cc.code_card(cc.commit_files(tree.repo, tree.commit, cc.ruff_binary(tree.repo)), rubric)
    meas = {"code_grade_point": card["grade_point"], **card["measurements"]}
    return meas, {"costs": card["costs"]}


def catalogue_measures(root: Path) -> Measures:
    text = (root / "factory/data/entities.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    masters = {r["master"].split(" ")[0]: r["master"] for r in rows}
    in_repo = [p for p in (r["master"].split(" ")[0] for r in rows) if "/" in p and not p.startswith("the ")]
    exists = [p for p in in_repo if (root / p).exists()]
    csvs = [p for p in exists if p.endswith(".csv")]
    sidecar = [p for p in csvs if (root / p.replace(".csv", ".columns.csv")).exists()]
    out = {
        "kinds": len(rows),
        "catalogue_master_exists_share": len(exists) / max(len(in_repo), 1),
        "kinds_with_key_share": sum(1 for r in rows if r["key"].strip()) / max(len(rows), 1),
        "csv_masters_with_sidecar_share": len(sidecar) / max(len(csvs), 1),
    }
    checker = root / "factory/repo/check_json.py"
    if checker.is_file():
        named = checker.read_text(encoding="utf-8")
        jsons = [p for p in exists if p.endswith(".json")]
        checked = [p for p in jsons if Path(p).name in named or "checked by" in masters[p]]
        out["json_masters_checked_share"] = len(checked) / max(len(jsons), 1)
    return out


def sidecar_measures(root: Path) -> Measures:
    # why: check_data.py exits 1 on a finding and still prints both counts, so the exit code is not read
    out = subprocess.run(
        [sys.executable, "factory/repo/check_data.py"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    ).stdout
    passed = re.search(r"(\d+) of (\d+) sidecars pass", out)
    retired = re.search(r"retired keys: (\d+) problem", out)
    got = {}
    if passed and int(passed[2]):
        got["sidecars_pass_share"] = int(passed[1]) / int(passed[2])
    if retired:
        got["retired_key_problems"] = int(retired[1])
    return got


def reader_measures(root: Path, left_out: list[str]) -> Measures:
    found = run(["git", "grep", "-l", "-E", READERS.pattern, "--", "*.py"], root).splitlines()
    readers = [p for p in found if not p.startswith(("archive/", "external/")) and "/tests/" not in p]
    return {"spreadsheet_readers": len([p for p in readers if p not in left_out])}


def data_measures(tree: Tree, rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    parts: list[Callable[[], Measures]] = [
        lambda: catalogue_measures(tree.checkout),
        lambda: sidecar_measures(tree.checkout),
        lambda: reader_measures(tree.checkout, rubric["data_options"]["spreadsheet_readers_left_out"]),
    ]
    got: Measures = {}
    errors = []
    for part in parts:
        try:
            got.update(part())
        except (OSError, ValueError, KeyError, subprocess.SubprocessError, cc.MeasureError) as err:
            errors.append(repr(err)[:200])
    return got, {"errors": errors} if errors else {}


def ux_areas(got: Mapping[str, Any]) -> Measures:
    if got.get("rubric") != UX_RUBRIC or "0" in got.get("slices", {"0": []}):
        raise cc.MeasureError(f"not a full {UX_RUBRIC} run")
    facts = got["facts"]
    out = {f"ux_{a['key']}": float(a["score"]) for a in got["areas"] if a["key"] not in ("facts", "value")}
    out["ux_pages"] = len(got["pages"])
    out["content_answered_share"] = float(facts["content_answered_share"])
    out["audience_answered_share"] = float(facts["audience_answered_share"])
    return out


def run_group(cmd: list[str], cwd: Path, limit: int) -> str:
    # why: its own process group, so a run over time takes make's Chrome with it
    path = os.pathsep.join([str(Path(sys.executable).parent), str(cwd / "factory/bin"), os.environ.get("PATH", "")])
    with subprocess.Popen(
        cmd,
        cwd=cwd,
        env={**os.environ, "PATH": path},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    ) as proc:
        try:
            out, _ = proc.communicate(timeout=limit)
        except BaseException:
            os.killpg(proc.pid, signal.SIGKILL)
            raise
    if proc.returncode != 0:
        raise cc.MeasureError(f"{' '.join(cmd[:2])}: exit {proc.returncode}: {out.strip()[-200:]}")
    return out


def ux_measures(tree: Tree, rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    out = run_group(["make", "ux-measure", "LOCAL=1"], tree.checkout, UX_LIMIT_S)
    wrote = re.findall(r"^wrote (\S+\.json)$", out, re.M)
    if not wrote:
        raise cc.MeasureError(f"ux-measure kept no result: {out.strip().splitlines()[-1:]}")
    return ux_areas(json.loads(Path(wrote[-1]).read_text(encoding="utf-8"))), {}


COLLECT = {"code": code_measures, "data": data_measures, "ux": ux_measures}


def table_score(x: float, points: cc.Table) -> float:
    return min(max(cc.interp(x, points, flat_start=False), 0.0), 10.0)


def areas_of(card: str, measures: Measures, rubric: Mapping[str, Any]) -> list[dict[str, Any]]:
    if card == "code":
        spec = {"Line-weighted grade": {"code_grade_point": [[0, 0], [4, 10]]}}
    else:
        spec = rubric[card]
    areas = []
    for area, tables in spec.items():
        parts = {k: table_score(measures[k], v) for k, v in tables.items() if k in measures}
        missing = sorted(k for k in tables if k not in measures)
        score = None if missing else sum(parts.values()) / len(parts)
        areas.append({"area": area, "score": score, "parts": parts, "not_measured": missing})
    return areas


def score_card(card: str, tree: Tree, rubric: Mapping[str, Any]) -> dict[str, Any]:
    measures: Measures = {}
    extra: dict[str, Any] = {}
    try:
        measures, extra = COLLECT[card](tree, rubric)
        areas = areas_of(card, measures, rubric)
    except Exception as err:  # noqa: BLE001  # why: any failure of one card leaves the others
        print(f"report cards: {card}: {err!r}", file=sys.stderr)
        areas, extra = [], {"errors": [repr(err)[:300]]}
    scores = [a["score"] for a in areas]
    value = None if not scores or None in scores else round(sum(scores) / len(scores), 3)
    return {
        "value": value,
        "label": LABELS[card],
        "commit": tree.commit,
        "rubric": rubric_hash(),
        "measures": measures,
        "breakdown": {"areas": areas, **extra},
    }


def rubric_hash(path: Path = cc.RUBRIC) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def cache_folder() -> Path:
    return Path(os.environ.get("HART_REPORT_CARDS_CACHE") or Path.home() / ".cache/hart/report-cards")


def record(folder: Path, line: dict[str, Any]) -> Path:
    # why: one line per date; a second run that night replaces its own cards and keeps the others
    path = folder / FILE
    old = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    kept = []
    for text in old:
        try:
            was = json.loads(text)
            same = was["date"] == line["date"] and isinstance(was["cards"], dict)
        except (ValueError, KeyError, TypeError):
            same = False
        if same:
            line = {**line, "cards": {**was["cards"], **line["cards"]}}
        else:
            kept.append(text)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text("".join(f"{t}\n" for t in [*kept, json.dumps(line, sort_keys=True)]), encoding="utf-8")
    os.replace(tmp, path)
    return path


def nightly(tree: Tree, cards: list[str], folder: Path, day: str) -> dict[str, Any]:
    rubric = cc.load_rubric()
    line: dict[str, Any] = {"date": day, "commit": tree.commit, "rubric": rubric_hash(), "cards": {}}
    for card in cards:
        line["cards"][card] = score_card(card, tree, rubric)
        record(folder, line)  # why: a later card that hangs or is killed loses none of the earlier ones
    return line


def checkout_at(repo: Path, ref: str, into: Path) -> Tree:
    commit = cc.resolve(repo, ref)
    run(["git", "clone", "-q", "--shared", "--no-checkout", str(repo), str(into)], repo)
    run(["git", "checkout", "-q", "--detach", commit], into)
    return Tree(repo, into, commit)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score origin/main; ONLY=<card> or --only runs one card.")
    ap.add_argument("--only", default=os.environ.get("ONLY") or None, choices=list(COLLECT))
    args = ap.parse_args(argv)
    cards = [args.only] if args.only else list(COLLECT)
    day = date.today().isoformat()
    try:
        run(["git", "fetch", "-q", "origin", "main"], ROOT)
        with tempfile.TemporaryDirectory(prefix="hart-report-cards-") as tmp:
            line = nightly(checkout_at(ROOT, REF, Path(tmp) / "tree"), cards, cache_folder(), day)
    except (OSError, subprocess.SubprocessError, cc.MeasureError) as err:
        print(f"report cards: {err}", file=sys.stderr)
        return 2
    for card, got in line["cards"].items():
        print(f"{card}: {'no value' if got['value'] is None else got['value']} ({got['label']})")
    print(f"wrote {cache_folder() / FILE} for {line['commit'][:12]}")
    return 1 if any(got["value"] is None for got in line["cards"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
