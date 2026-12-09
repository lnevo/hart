from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

FIX_LINE = re.compile(r"^[ \t]*Fixes main red:[ \t]*(.*?)[ \t]*$", re.M)
RUN_ID = re.compile(r"[0-9]+")
RUN_URL = re.compile(r"https://github\.com/(?P<slug>[\w.-]+/[\w.-]+)/actions/runs/(?P<id>[0-9]+)(?:/\S*)?")


class Refusal(Exception):
    pass


def named_run(ref: str, slug: str) -> int | None:
    ref = ref.strip().strip("<>`")
    if RUN_ID.fullmatch(ref):
        return int(ref)
    url = RUN_URL.fullmatch(ref)
    return int(url["id"]) if url and url["slug"].casefold() == slug.casefold() else None


def fix_forward(body: str, slug: str, main: str, ci: ModuleType, gh: Callable[[list[str], int], str]) -> str:
    try:
        run = ci.newest_run(slug, main, gh)
    except ci.CiPassError as e:
        raise Refusal(f"Main's red run could not be read again to match a 'Fixes main red:' line ({e})") from e
    if run.status != "completed" or run.conclusion not in ci.RED:
        raise Refusal(f"Main's newest push run {run.id} is now {run.status} {run.conclusion}: run make land again")
    expected = f"'Fixes main red: {run.id}' (the push run for {main[:12]}: {ci.run_url(slug, run)})"
    refs = FIX_LINE.findall(body)
    if not refs:
        raise Refusal(f"A PR that fixes it forward says {expected} in its description")
    if any(named_run(ref, slug) != run.id for ref in refs):
        named = ", ".join(repr(ref) for ref in refs)
        raise Refusal(f"Its 'Fixes main red:' line names {named}, not the red run: expected {expected}")
    return (
        f"main is red ({main[:12]}, run {run.id}); the PR's description says 'Fixes main red: {run.id}', so this "
        "fix-forward PR may land (owner, 2026-12-09)"
    )


def gate(
    ci: ModuleType, root: Path, gh: Callable[[list[str]], str], fails: type[Exception], body: str
) -> tuple[str, str, str]:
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
        return slug, line, ""
    fixes = fix_forward(body, slug, main, ci, ci_gh)
    return slug, fixes, fixes
