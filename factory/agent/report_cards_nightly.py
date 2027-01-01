#!/usr/bin/env hart-python
"""The nightly report card run: wiki/report-cards.md"""

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_ax as ax  # noqa: E402
import report_cards_code as cc  # noqa: E402
import report_cards_project as project  # noqa: E402
from report_cards_code import Measures, Tree, gather, run  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
REF = "origin/main"
FILE = "nightly.jsonl"
UX_RUBRIC = "ux-6"
UX_LIMIT_S = 90 * 60
VISITOR_LIMIT_S = 45 * 60
VISITOR = ("visitor_found_share", "visitor_labels_share", "visitor_pages_share")
# why: the visitor test takes the place of these two areas; a night without it is scored on them, on their own line
VISITOR_REPLACES = ("Clarity for a first-time reader", "Value to readers")
UX_BACKUP_LABEL = "v2-nightly"
# why: a label names one comparable line of points; data lost drift and reads the repo only, so it starts a new one
# why: the code card takes no points off a file with no test, as v2 did
# why: the project card holds other areas than before; lean is shown and gets no score
# why: the ux points scored by hand are v2, and v3 is graded by the first-time visitor test
LABELS = {"code": "v3", "data": "v2-repo", "project": "v6", "lean": "counts-v2", "ux": "v3-visitor", "ax": "v5"}
UNSCORED = ("lean",)
READERS = re.compile(r"load_workbook|read_excel")


def code_measures(tree: Tree, rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    card = cc.code_card(cc.commit_files(tree.repo, tree.commit, cc.ruff_binary(tree.repo)), rubric)
    meas = {"code_grade_point": card["grade_point"], **card["measurements"]}
    return meas, {"costs": card["costs"]}


def has_sidecar(path: Path) -> bool:
    if path.with_name(f"{path.stem}.columns.csv").is_file():
        return True
    base = path.stem.removesuffix("_generated").removesuffix("_field")
    names = [f"{base}_generated.csv", f"{base}_field.csv", f"{base}.columns.csv"]
    alone = path.with_name(f"{base}.csv").is_file()  # why: check_data.py reads it before the pair
    return path.name in names and not alone and all(path.with_name(n).is_file() for n in names)


def catalogue_measures(root: Path) -> Measures:
    text = (root / "factory/data/entities.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise cc.MeasureError("the catalogue has no rows")
    masters = {r["master"].split(" ")[0]: r["master"] for r in rows}
    in_repo = [p for p in (r["master"].split(" ")[0] for r in rows) if "/" in p and not p.startswith("the ")]
    exists = [p for p in in_repo if (root / p).exists()]
    csvs = [p for p in exists if p.endswith(".csv")]
    sidecar = [p for p in csvs if has_sidecar(root / p)]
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
    retired = re.search(r"retired keys: (\d+) problem(.*)", out)
    got = {}
    if passed and int(passed[2]):
        got["sidecars_pass_share"] = int(passed[1]) / int(passed[2])
    if retired and "not checked" not in retired[2]:
        got["retired_key_problems"] = int(retired[1])
    return got


def reader_measures(root: Path, left_out: list[str]) -> Measures:
    found = run(["git", "grep", "-l", "-E", READERS.pattern, "--", "*.py"], root).splitlines()
    readers = [p for p in found if not p.startswith(("archive/", "external/")) and "/tests/" not in p]
    return {"spreadsheet_readers": len([p for p in readers if p not in left_out])}


def data_measures(tree: Tree, rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    return gather(
        {
            "catalogue": lambda: catalogue_measures(tree.checkout),
            "sidecars": lambda: sidecar_measures(tree.checkout),
            "spreadsheet_readers": lambda: reader_measures(
                tree.checkout, rubric["data_options"]["spreadsheet_readers_left_out"]
            ),
        }
    )


def ux_areas(got: Mapping[str, Any]) -> Measures:
    if got.get("rubric") != UX_RUBRIC or "0" in (got.get("slices") or "0") or not got["pages"]:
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
    measures = ux_areas(json.loads(Path(wrote[-1]).read_text(encoding="utf-8")))
    try:
        return {**measures, **visitor_measures(tree)}, {}
    except Exception as err:  # noqa: BLE001  # why: any failure of the visitor test leaves the backup score
        return measures, {"errors": {"visitor": cc.no_value("visitor", err)}}


def visitor_measures(tree: Tree) -> Measures:
    with tempfile.TemporaryDirectory(prefix="hart-visitor-") as tmp:
        keep = Path(tmp) / "visitor.json"
        run_group(["hart-python", "www/scripts/ux_visitor.py", "--keep", str(keep)], tree.checkout, VISITOR_LIMIT_S)
        text = keep.read_text(encoding="utf-8")
    got = json.loads(text)
    kept = Path.home() / ".cache/hart/ux-visitor"
    kept.mkdir(parents=True, exist_ok=True)
    (kept / f"{date.today().isoformat()}.json").write_text(text, encoding="utf-8")
    return {k: float(got[k]) for k in VISITOR}


COLLECT = {
    "code": code_measures,
    "data": data_measures,
    "project": project.project_measures,
    "lean": project.lean_counts,
    "ux": ux_measures,
    "ax": ax.ax_measures,
}


def table_score(x: float, points: cc.Table) -> float:
    return min(max(cc.interp(x, points, flat_start=False), 0.0), 10.0)


def by_visitor(measures: Measures) -> bool:
    return all(k in measures for k in VISITOR)


def label_of(card: str, measures: Measures) -> str:
    return UX_BACKUP_LABEL if card == "ux" and not by_visitor(measures) else LABELS[card]


def areas_of(card: str, measures: Measures, rubric: Mapping[str, Any]) -> list[dict[str, Any]]:
    if card == "code":
        spec = {"Line-weighted grade": {"code_grade_point": [[0, 0], [4, 10]]}}
    elif card == "ux" and by_visitor(measures):
        spec = {k: v for k, v in rubric["ux"].items() if k not in VISITOR_REPLACES} | rubric["ux_visitor"]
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
        areas = [] if card in UNSCORED else areas_of(card, measures, rubric)
    except Exception as err:  # noqa: BLE001  # why: any failure of one card leaves the others
        areas, extra = [], {"errors": {card: cc.no_value(card, err)}}
    scores = [a["score"] for a in areas]
    value = None if not scores or None in scores else round(sum(scores) / len(scores), 3)
    return {
        "value": value,
        "label": label_of(card, measures),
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
    # why: a damaged line goes back byte for byte, so only a line feed ends a line
    old = path.read_bytes().decode("utf-8", "surrogateescape").split("\n") if path.is_file() else []
    kept = []
    for text in filter(None, old):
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
    out = "".join(f"{t}\n" for t in [*kept, json.dumps(line, sort_keys=True)])
    tmp.write_bytes(out.encode("utf-8", "surrogateescape"))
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


def shown(card: str, got: Mapping[str, Any]) -> str:
    if card in UNSCORED:
        return ", ".join(f"{k} {round(v, 3)}" for k, v in got["measures"].items()) or "no value"
    return "no value" if got["value"] is None else str(got["value"])


def complete(card: str, got: Mapping[str, Any]) -> bool:
    return "errors" not in got["breakdown"] if card in UNSCORED else got["value"] is not None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score origin/main; ONLY=<card> or --only runs one card.")
    ap.add_argument("--only", default=os.environ.get("ONLY") or None, choices=list(COLLECT))
    args = ap.parse_args(argv)
    cards = [args.only] if args.only else list(COLLECT)
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        del os.environ[name]
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    cache_folder().mkdir(parents=True, exist_ok=True)
    with open(cache_folder() / "nightly.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("report cards: another run is going; this one ends", file=sys.stderr)
            return 2
        return score_main(cards)


def score_main(cards: list[str]) -> int:
    day = date.today().isoformat()
    try:
        run(["git", "fetch", "-q", "origin", "main"], ROOT)
        with tempfile.TemporaryDirectory(prefix="hart-report-cards-") as tmp:
            line = nightly(checkout_at(ROOT, REF, Path(tmp) / "tree"), cards, cache_folder(), day)
    except (OSError, subprocess.SubprocessError, cc.MeasureError) as err:
        print(f"report cards: {err}", file=sys.stderr)
        return 2
    for card, got in line["cards"].items():
        print(f"{card}: {shown(card, got)} ({got['label']})")
    print(f"wrote {cache_folder() / FILE} for {line['commit'][:12]}")
    return 0 if all(complete(card, got) for card, got in line["cards"].items()) else 1


if __name__ == "__main__":
    sys.exit(main())
