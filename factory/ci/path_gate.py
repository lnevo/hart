#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/ci")
import changed_kind
import unit_decls

ROOT = changed_kind.ROOT
RULINGS = "wiki/rulings.toml"
TEST_PREFIX = "test:"
SHOWN = 5
CARDS = "report-cards"
MEDIA = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".ico", ".icns", ".mp4", ".stl", ".3mf")
GIT_BINARY_HEAD = 8000


@dataclass
class Gate:
    skip: dict[str, str] = field(default_factory=dict)
    run: dict[str, str] = field(default_factory=dict)
    keep: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"skip {k}: {why}" for k, why in self.skip.items()] + [f"run {k}: {why}" for k, why in self.run.items()]
        return out + [f"keep {f}: it enforces a ruling (wiki/rulings.toml)" for f in self.keep]


def enforcer_tests(root: Path = ROOT) -> list[str]:
    data = tomllib.loads((root / RULINGS).read_text(encoding="utf-8"))
    out: dict[str, None] = {}
    for ruling in data.get("ruling", []):
        for e in ruling.get("enforcer", []):
            if isinstance(e, str) and e.startswith(TEST_PREFIX):
                out[e.removeprefix(TEST_PREFIX).split("::", 1)[0]] = None
    return list(out)


def kind_of(test_file: str) -> str | None:
    folder = str(Path(test_file).parent.as_posix())
    job = unit_decls.TEST_FOLDERS.get(folder)
    return job.split(" ", 1)[0] if job else None


def kind_patterns(d: changed_kind.Declarations, kind: str) -> tuple[str, ...]:
    pats = [p for name, ps in d.units.items() if name.split(" ", 1)[0] == kind for p in ps]
    return tuple(dict.fromkeys((*pats, "factory/check.sh")))


def unknown(paths: Iterable[str], d: changed_kind.Declarations) -> list[str]:
    # why: no unit job declares it and it is no docs file; the check.sh steps' catch-all globs (**/*) do not count
    pats = [*(p for ps in d.units.values() for p in ps), "factory/check.sh"]
    out = []
    for raw in paths:
        p = changed_kind.plain(raw)
        if p is None or not (changed_kind.is_docs(p) or any(d.covers(pat, p) for pat in pats)):
            out.append(raw)
    return out


def run_all(why: str) -> Gate:
    return Gate(run=dict.fromkeys(unit_decls.GATED, why))


def plan(paths: list[str], event: str, d: changed_kind.Declarations, enforcers: list[str]) -> Gate:
    paths = [p for p in paths if p]
    if event != "pull_request":
        return run_all(f"a {event or 'unnamed'} run runs every job")
    if not paths:
        return run_all("no changed path: what changed is unknown")
    odd = unknown(paths, d)
    if odd:
        more = f" and {len(odd) - SHOWN} more" if len(odd) > SHOWN else ""
        return run_all(f"no declaration covers {', '.join(odd[:SHOWN])}{more}, so what reads it is unknown")
    gate = Gate()
    for kind in unit_decls.GATED:
        pats = kind_patterns(d, kind)
        hit = next((p for p in paths if any(d.covers(pat, p) for pat in pats)), None)
        if hit:
            gate.run[kind] = f"it reads {hit}"
        else:
            gate.skip[kind] = f"none of the {len(paths)} changed paths is among its {len(pats)} declared patterns"
    gate.keep = [f for f in enforcers if kind_of(f) in gate.skip]
    return gate


def unread_by_cards(raw: str, root: Path = ROOT) -> bool:
    p = changed_kind.plain(raw)
    if p is None or not p.lower().endswith(MEDIA):
        return False
    path = root / p
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        return b"\0" in f.read(GIT_BINARY_HEAD)


def cards_verdict(paths: list[str], event: str, root: Path = ROOT) -> tuple[bool, str]:
    # why: three scored measures scan the text of every tracked file, so only binary media is no input (D1222-11ba)
    paths = [p for p in paths if p]
    if event != "pull_request":
        return True, f"a {event or 'unnamed'} run skips nothing by path"
    if not paths:
        return True, "no changed path: what changed is unknown"
    read = next((p for p in paths if not unread_by_cards(p, root)), None)
    if read is not None:
        return True, f"a report card measure may read {read}"
    return False, f"no measure reads the {len(paths)} changed paths: binary media only"


def summary(gate: Gate, cards: tuple[bool, str]) -> str:
    rows = [f"| {k} | skipped | {why} |" for k, why in gate.skip.items()]
    rows += [f"| {k} | runs | {why} |" for k, why in gate.run.items()]
    rows.append(f"| {CARDS} | {'runs' if cards[0] else 'skipped'} | {cards[1]} |")
    keep = "".join(f"- `{f}` runs: it enforces a ruling\n" for f in gate.keep)
    head = "### Path gate (factory/ci/path_gate.py, D1214-12a6)\n\n| job | verdict | why |\n|---|---|---|\n"
    return head + "\n".join(rows) + "\n\n" + keep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="the unit jobs and report-cards job a pull request skips")
    ap.add_argument("-z", dest="nul", action="store_true", help="the paths on stdin are NUL-separated")
    ap.add_argument("--event", required=True, help="github.event_name")
    ap.add_argument("--github-output", type=Path, help="append skip=, keep= and cards= lines here")
    ap.add_argument("--summary", type=Path, help="append the verdict table here (the job summary)")
    a = ap.parse_args(argv)
    text = sys.stdin.read()
    paths = text.split("\0") if a.nul else text.splitlines()
    # why: no catch: a failure exits non-zero, and check.yml copies the outputs only after the step passed
    gate = plan(paths, a.event, changed_kind.load_declarations(), enforcer_tests())
    cards = cards_verdict(paths, a.event)
    print("\n".join([*gate.lines(), f"{'run' if cards[0] else 'skip'} {CARDS}: {cards[1]}"]))
    if a.github_output:
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"skip={' '.join(gate.skip)}\nkeep={' '.join(gate.keep)}\ncards={'run' if cards[0] else 'skip'}\n")
    if a.summary:
        with a.summary.open("a", encoding="utf-8") as f:
            f.write(summary(gate, cards))
    return 0


if __name__ == "__main__":
    sys.exit(main())
