#!/usr/bin/env hart-python
"""Skill trigger prompts against the descriptions: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_agent_docs  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
TRIGGERS = "factory/audit/skill_triggers.toml"
SCAN_GLOBS = check_agent_docs.DESCRIBED
MIN_PICK = 2
MIN_MISS = 2
NONE = "none"
BATCH = 20
TIMEOUT = 300


@dataclass(frozen=True)
class Pick:
    prompt: str
    keys: tuple[str, ...]


@dataclass(frozen=True)
class Miss:
    prompt: str
    instead: str | None


@dataclass(frozen=True)
class Entry:
    id: str
    pick: tuple[Pick, ...]
    miss: tuple[Miss, ...]


class TriggersError(Exception):
    pass


def entry_id(rel: str) -> str:
    p = PurePosixPath(rel)
    return f"skill:{p.parent.name}" if p.name == "SKILL.md" else f"agent:{p.stem}"


def descriptions() -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in check_agent_docs.described_files():
        ident = entry_id(rel)
        if ident in out:
            raise TriggersError(f"{rel}: a second file with the id {ident}")
        out[ident] = check_agent_docs.description((ROOT / rel).read_text(encoding="utf-8")) or ""
    return out


def parse(data: dict) -> list[Entry]:
    entries = []
    for ident, table in data.items():
        if not isinstance(table, dict):
            raise TriggersError(f"{ident}: not a table")
        try:
            pick = tuple(Pick(p["prompt"], tuple(p.get("keys", ()))) for p in table.get("pick", ()))
            miss = tuple(Miss(m["prompt"], m.get("instead")) for m in table.get("miss", ()))
        except (KeyError, TypeError) as err:
            raise TriggersError(f"{ident}: a prompt with no 'prompt' ({err})") from err
        entries.append(Entry(ident, pick, miss))
    return entries


def load(path: Path) -> list[Entry]:
    try:
        return parse(tomllib.loads(path.read_text(encoding="utf-8")))
    except (OSError, tomllib.TOMLDecodeError) as err:
        raise TriggersError(f"{path}: {err}") from err


def has(text: str, key: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(key.lower()), text.lower()) is not None


def problems(entries: list[Entry], described: dict[str, str]) -> list[str]:
    out: list[str] = []
    ids = {e.id for e in entries}
    out += [f"{i}: no entry in {TRIGGERS}; add pick and miss prompts" for i in sorted(described.keys() - ids)]
    out += [
        f"{i}: no skill or agent has this id; remove the entry or fix its id" for i in sorted(ids - described.keys())
    ]
    seen: dict[str, str] = {}
    for e in entries:
        if len(e.pick) < MIN_PICK:
            out.append(f"{e.id}: {len(e.pick)} pick prompt(s), at least {MIN_PICK}")
        if len(e.miss) < MIN_MISS:
            out.append(f"{e.id}: {len(e.miss)} near-miss prompt(s), at least {MIN_MISS}")
        own = described.get(e.id)
        for p in e.pick:
            if p.prompt in seen and seen[p.prompt] != e.id:
                out.append(f"{e.id}: pick prompt {p.prompt!r} is also a pick prompt of {seen[p.prompt]}")
            seen.setdefault(p.prompt, e.id)
            if not p.keys:
                out.append(f"{e.id}: pick prompt {p.prompt!r} has no keys")
                continue
            out += [f"{e.id}: key {k!r} is not in the prompt {p.prompt!r}" for k in p.keys if not has(p.prompt, k)]
            if own is not None:
                out += [f"{e.id}: key {k!r} is not in its description" for k in p.keys if not has(own, k)]
            out += [
                f"{e.id}: {other} also claims {p.prompt!r} (its description holds every key: {', '.join(p.keys)})"
                for other, text in sorted(described.items())
                if other != e.id and all(has(text, k) for k in p.keys)
            ]
        picks = {p.prompt for p in e.pick}
        for m in e.miss:
            if m.instead is not None and m.instead != NONE and m.instead not in ids:
                out.append(f"{e.id}: near-miss {m.prompt!r} names instead={m.instead!r}, not an entry or {NONE!r}")
            if m.instead == e.id or m.prompt in picks:
                out.append(f"{e.id}: near-miss {m.prompt!r} is also a pick for this entry")
    return out


def cases(entries: list[Entry], only: set[str]) -> list[tuple[str, str, str]]:
    out = []
    for e in entries:
        if only and e.id not in only:
            continue
        out += [(p.prompt, e.id, f"={e.id}") for p in e.pick]
        out += [(m.prompt, e.id, f"={m.instead}" if m.instead else f"!{e.id}") for m in e.miss]
    return out


def ask_text(described: dict[str, str], prompts: list[str]) -> str:
    menu = "\n".join(f"- {i}: {d}" for i, d in sorted(described.items()))
    asked = "\n".join(f"{n}. {p}" for n, p in enumerate(prompts, 1))
    return (
        "A coding assistant has these skills and agents. It picks one by its description.\n\n"
        f"{menu}\n\nFor each numbered user message below, give the one id it should load or launch first, or "
        f'"{NONE}" when none fits. Answer with only a JSON array of the ids, in order, nothing else.\n\n{asked}\n'
    )


def answers(raw: str, count: int) -> list[str]:
    try:
        text = json.loads(raw)["result"]
        found = re.search(r"\[.*\]", text, re.S)
        picks = json.loads(found.group(0)) if found else None
    except (ValueError, KeyError, TypeError) as err:
        raise TriggersError(f"claude -p output is not a result with a JSON array ({err}): {raw[:200]}") from err
    if not isinstance(picks, list) or len(picks) != count:
        raise TriggersError(f"expected a JSON array of {count} ids, got: {text[:200]}")
    return [str(p).strip() for p in picks]


def claude_argv(model: str | None) -> list[str]:
    argv = ["claude", "-p", "--output-format", "json", "--tools", "", "--no-session-persistence"]
    return argv + (["--model", model] if model else [])


def passed(want: str, got: str) -> bool:
    return got == want[1:] if want.startswith("=") else got != want[1:]


def live(entries: list[Entry], described: dict[str, str], only: set[str], model: str | None, dry: bool) -> int:
    unknown = sorted(only - {e.id for e in entries})
    if unknown:
        raise TriggersError(f"--only names ids with no entry in {TRIGGERS}: {', '.join(unknown)}")
    todo = cases(entries, only)
    if not todo:
        raise TriggersError("no prompts to ask")
    failed = 0
    for start in range(0, len(todo), BATCH):
        chunk = todo[start : start + BATCH]
        text = ask_text(described, [c[0] for c in chunk])
        if dry:
            print(shlex.join(claude_argv(model)) + " <<EOF\n" + text + "EOF")
            continue
        try:
            run = subprocess.run(
                claude_argv(model), input=text, capture_output=True, text=True, check=False, timeout=TIMEOUT
            )
        except subprocess.TimeoutExpired as err:
            raise TriggersError(f"claude -p gave no answer in {TIMEOUT} s") from err
        if run.returncode != 0:
            raise TriggersError(f"claude -p exited {run.returncode}: {run.stderr.strip()[:300]}")
        for (prompt, ident, want), got in zip(chunk, answers(run.stdout, len(chunk))):
            if not passed(want, got):
                failed += 1
                rule = f"should pick {want[1:]}" if want.startswith("=") else f"should not pick {ident}"
                print(f"{ident}: {prompt!r} picked {got}; {rule}")
    if not dry:
        print(f"{len(todo) - failed} of {len(todo)} prompts picked as the file says")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--live", action="store_true", help="ask Claude for the real picks (by hand only)")
    ap.add_argument("--only", nargs="*", default=[], help="with --live: only these entry ids")
    ap.add_argument("--model", help="with --live: the model claude -p uses")
    ap.add_argument("--dry-run", action="store_true", help="with --live: print the claude -p calls, run none")
    args = ap.parse_args(argv)
    try:
        entries = load(ROOT / TRIGGERS)
        described = descriptions()
        found = problems(entries, described)
        for line in found:
            print(f"skill-triggers: {line}")
        if found:
            return 1
        if args.live:
            return live(entries, described, set(args.only), args.model, args.dry_run)
    except (TriggersError, check_agent_docs.AgentDocsError, OSError) as err:
        print(f"skill-triggers: {err}", file=sys.stderr)
        return 2
    print(f"skill-triggers: {len(entries)} skills and agents, each with its sample prompts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
