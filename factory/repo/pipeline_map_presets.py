from __future__ import annotations

from pathlib import Path

PRESET_KINDS = ("pipeline", "tool", "reference")
PAGES = "wiki/pipelines"

# why: these two lists are the open gaps and only shrink; page_problems fails an entry that no longer applies
PAGES_NOT_YET_WRITTEN = (
    "wiki/pipelines/crew-to-website.md",
    "wiki/pipelines/factory-status.md",
)
PAGES_WITHOUT_PRESET = ("wiki/pipelines/jmri-anyrail.md",)


def presets_problems(presets: object, ids: set[str], seen_edges: set[tuple[str, str]]) -> list[str]:
    if not isinstance(presets, list):
        return ["presets must be a list"]
    problems = []
    lined: dict[str, str] = {}  # why: the page finds a preset's line by its focus, so two lines may not share one
    for i, pr in enumerate(presets):
        focus = pr.get("focus") if isinstance(pr, dict) else None
        if isinstance(pr, dict) and "line" in pr and isinstance(focus, str):
            if focus in lined:
                problems.append(
                    f"preset {pr.get('label')!r}: focus {focus!r} already has a line in preset {lined[focus]!r}"
                )
            lined.setdefault(focus, str(pr.get("label")))
        if not isinstance(pr, dict):
            problems.append(f"preset {i + 1} must be an object: {pr!r}")
            continue
        problems += preset_problems(i, pr, ids, seen_edges)
    return problems


def preset_problems(i: int, pr: dict, ids: set[str], seen_edges: set[tuple[str, str]]) -> list[str]:
    problems = []
    if (
        not isinstance(pr.get("label"), str)
        or not pr["label"]
        or not isinstance(pr.get("focus"), str)
        or pr["focus"] not in ids
    ):
        problems.append(f"preset {i + 1} needs a label and a focus that is a node: {pr}")
    for side in ("up", "down"):
        v = pr.get(side)
        if not (v == "all" or (isinstance(v, int) and not isinstance(v, bool) and v >= 0)):
            problems.append(f'preset {pr.get("label")!r}: {side} must be a step count or "all"')
    if "line" in pr:
        problems.extend(
            f"preset {pr.get('label')!r}: {p}" for p in line_problems(pr["line"], pr.get("focus"), ids, seen_edges)
        )
    if "also" in pr:
        problems.extend(
            f"preset {pr.get('label')!r}: {p}" for p in also_problems(pr["also"], pr.get("line"), ids, seen_edges)
        )
    return problems


def line_problems(line: object, focus: object, ids: set[str], edges: set[tuple[str, str]]) -> list[str]:
    """What is wrong with a preset's main line ("line": the box ids in order, which a Start button lights): each id a
    node, the focus among them, no id twice, and each id linked to the next by an edge in that direction (any kind,
    side links included)."""
    if not isinstance(line, list) or not line or not all(isinstance(v, str) for v in line):
        return ["line must be a list of node ids"]
    problems = [f"line: {v!r} is not a node" for v in line if v not in ids]
    if focus not in line:
        problems.append(f"line does not hold the focus {focus!r}")
    problems.extend(f"line: {v!r} is listed twice" for v in sorted({v for v in line if line.count(v) > 1}))
    problems.extend(
        f"line: no link from {a!r} to {b!r}"
        for a, b in zip(line, line[1:])
        if a in ids and b in ids and (a, b) not in edges
    )
    return problems


def also_problems(also: object, line: object, ids: set[str], edges: set[tuple[str, str]]) -> list[str]:
    """What is wrong with the boxes a preset lights beside its line ("also"): a line to sit beside, each id a node, not
    on the line, not listed twice, and linked to or from a line box."""
    if not isinstance(also, list) or not all(isinstance(v, str) for v in also):
        return ["also must be a list of node ids"]
    if not isinstance(line, list) or not line:
        return ["also needs a line"]
    on = set(line)
    problems = [f"also: {v!r} is not a node" for v in also if v not in ids]
    problems.extend(f"also: {v!r} is on the line" for v in also if v in on)
    problems.extend(f"also: {v!r} is listed twice" for v in sorted({v for v in also if also.count(v) > 1}))
    problems.extend(
        f"also: {v!r} has no link to or from the line"
        for v in also
        if v in ids and v not in on and not any((v, w) in edges or (w, v) in edges for w in on)
    )
    return problems


def preset_status(pr: dict, status: dict[str, str]) -> str:
    if status.get(str(pr.get("focus")), "live") == "parked":
        return "parked"
    line: list[str] = pr["line"] if isinstance(pr.get("line"), list) else []
    return "part parked" if any(status.get(b, "live") == "parked" for b in line) else "live"


def with_status(presets: list[dict], nodes: list[dict]) -> list[dict]:
    status = {n["id"]: n.get("status", "live") for n in nodes}
    return [
        {**pr, "status": preset_status(pr, status), "pending": pr.get("page") in PAGES_NOT_YET_WRITTEN}
        for pr in presets
    ]


def preset_page_problems(pr: dict, root: Path) -> list[str]:
    label, page = pr.get("label"), pr.get("page")
    problems = []
    if pr.get("kind") not in PRESET_KINDS:
        problems.append(f"preset {label!r}: kind {pr.get('kind')!r} is not one of {', '.join(PRESET_KINDS)}")
    if not isinstance(pr.get("group"), str) or not pr["group"]:
        problems.append(f"preset {label!r} needs a group (its menu heading)")
    if not isinstance(page, str) or not page:
        return problems + [f"preset {label!r} needs a page"]
    there = (root / page).is_file()
    if there and page in PAGES_NOT_YET_WRITTEN:
        problems.append(f"{page} exists now: remove it from PAGES_NOT_YET_WRITTEN in pipeline_map_presets.py")
    elif not there and page not in PAGES_NOT_YET_WRITTEN:
        problems.append(f"preset {label!r}: page {page} does not exist")
    return problems


def page_problems(presets: list[dict], root: Path) -> list[str]:
    problems = [p for pr in presets for p in preset_page_problems(pr, root)]
    named = {pr.get("page") for pr in presets}
    pages = {f"{PAGES}/{p.name}" for p in (root / PAGES).glob("*.md") if p.name != "README.md"}
    bare = sorted(pages - named - set(PAGES_WITHOUT_PRESET))
    problems += [f"{rel} has no preset in factory/pipeline/map/presets.toml" for rel in bare]
    fix = "remove it from PAGES_WITHOUT_PRESET in pipeline_map_presets.py"
    for rel in PAGES_WITHOUT_PRESET:
        if rel in named:
            problems.append(f"{rel} has a preset now: {fix}")
        elif rel not in pages:
            problems.append(f"{rel} is not a page: {fix}")
    problems += [
        f"{rel} is in PAGES_NOT_YET_WRITTEN but no preset names it: remove it from pipeline_map_presets.py"
        for rel in PAGES_NOT_YET_WRITTEN
        if rel not in named
    ]
    return problems
