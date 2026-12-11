from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

FIX_LINE = re.compile(r"^[ \t]*Fixes main red:[ \t]*(.*?)[ \t]*$", re.M)
RUN_ID = re.compile(r"[0-9]+")
RUN_URL = re.compile(r"https://github\.com/(?P<slug>[\w.-]+/[\w.-]+)/actions/runs/(?P<id>[0-9]+)(?:[/?#]\S*)?")
USES = "fix_forward.json"  # why: {run id: PR} in land's log folder, so a used run stays used across sessions


class Refusal(Exception):
    pass


class Pr(NamedTuple):
    number: int
    body: str


class Gate(NamedTuple):
    slug: str
    line: str
    run: int


def uses_file() -> Path:
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land") / USES


def read_uses(path: Path) -> dict[str, int]:
    try:
        uses = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Refusal(f"{path} cannot be read ({e}), so the red run's earlier use is unknown") from e
    if not isinstance(uses, dict) or not all(isinstance(v, int) for v in uses.values()):
        raise Refusal(f"{path} is not a {{run id: PR}} table, so the red run's earlier use is unknown")
    return uses


def record(run: int, number: int, path: Path | None = None) -> str:
    path = path or uses_file()
    text = f"fix-forward PR #{number} armed while main was red (run {run})"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # why: land jobs run in the background; the lock keeps two records from losing each other's entry
        with open(path.with_suffix(".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            uses = {**read_uses(path), str(run): number}
            fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    out.write(json.dumps(uses, indent=1, sort_keys=True) + "\n")
                os.replace(tmp, path)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(tmp)
                raise
    except (OSError, Refusal) as e:
        return f"{text}; its use was not recorded in {path}: {e}"
    return text


def named_run(ref: str, slug: str) -> int | None:
    ref = ref.strip().strip("<>`")
    if RUN_ID.fullmatch(ref):
        return int(ref)
    url = RUN_URL.fullmatch(ref)
    return int(url["id"]) if url and url["slug"].casefold() == slug.casefold() else None


def fix_forward(pr: Pr, slug: str, main: str, ci: ModuleType, gh: Callable[[list[str], int], str]) -> int:
    try:
        run = ci.newest_run(slug, main, gh)
    except ci.CiPassError as e:
        raise Refusal(f"main's red run could not be read again to match a 'Fixes main red:' line ({e})") from e
    if run.status != "completed" or run.conclusion not in ci.RED:
        raise Refusal(f"main's newest push run {run.id} is now {run.status} {run.conclusion}: run make land again")
    expected = (
        f"'Fixes main red: {run.id}' in its description, the bare run id or the run's URL "
        f"(the push run for {main[:12]}: {ci.run_url(slug, run)})"
    )
    refs = FIX_LINE.findall(pr.body)
    if not refs:
        raise Refusal(f"its description has no 'Fixes main red:' line; a fix-forward PR says {expected}")
    if any(named_run(ref, slug) != run.id for ref in refs):
        named = ", ".join(repr(ref) for ref in refs)
        raise Refusal(f"its 'Fixes main red:' line names {named}, not the red run; expected {expected}")
    used = read_uses(uses_file()).get(str(run.id))
    if used is not None and used != pr.number:
        raise Refusal(f"run {run.id} was already used by #{used}; wait for main's next push run")
    return int(run.id)


def gate(ci: ModuleType, root: Path, gh: Callable[[list[str]], str], fails: type[Exception], pr: Pr) -> Gate:
    def ci_gh(args: list[str], _timeout: int) -> str:
        try:
            return gh(args)
        except fails as e:
            raise ci.Unreadable(str(e)) from e

    try:
        slug = ci.repo_slug(root)
        main = str(json.loads(gh(["api", f"repos/{slug}/commits/main"])).get("sha", ""))
    except ci.CiPassError as e:
        raise fails(f"cannot name the GitHub repository: {e}") from e
    red, line = ci.main_red(main, root, ci_gh)
    if not red:
        return Gate(slug, line, 0)
    run = fix_forward(pr, slug, main, ci, ci_gh)
    return Gate(slug, f"main is red ({main[:12]}, run {run}); PR #{pr.number} fixes it forward, so it may land", run)
