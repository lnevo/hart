#!/usr/bin/env hart-python
"""Build the status portal (ADR-040 amendment of 2026-11-30) into one folder, ready for `deploy_hartrailroad.sh --portal` to copy to status/.

  OUT/index.html, net/, shared/          the network pages, from factory/status/site/ beside the code that runs, and the
                                         files of www/ they share with the site and its admin pages (SHARED)
  OUT/work/                              redirects to the admin pages that took its place
  OUT/data/work.json                     factory/status/work.py: projects, lanes, PRs, deploys, host load
  OUT/data/work-light.json, projects/    work_views.py: what the admin pages load of it; work.json is not published
  OUT/data/cards.json                    scores.json on origin/main and the nightly results, with the cutoffs; cards-detail.json: cards_read.py
  OUT/data/netdata.json                  the network project's file, as it wrote it ($HART_NETDATA, default below)
  OUT/data/layout.json                   factory/status/layout.py: the panel lamps (LCOS link, track power), read from JMRI

deploy_hartrailroad.sh copies the work files of data/ to the site's admin/data/ too.
The network data holds LAN addresses and device names: it is never committed here, only copied into OUT.
origin/main is fetched when `git ls-remote` shows a commit this checkout lacks; a failed fetch builds from the last one.
The data code runs from origin/main too, like the pages: CODE_PATHS at origin/main's commit are extracted to
CODE_CACHE/<sha> (again when one is missing there) and this script runs again from there (HART_REPO names this
checkout for git), so the pages and the data are never from two commits; cron's main checkout is not pulled (2026-12-02).

Usage: python3 factory/status/build.py OUT [--from-checkout] [--no-notice]
"""

from __future__ import annotations

import argparse
import functools
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import layout  # why: first, so hartlib comes from HART_REPO's checkout, which has the jmri/ a code copy lacks
import hartlib.root

CODE = hartlib.root.find_root(__file__)  # why: a code copy's root; REPO_ROOT is HART_REPO's checkout there
REPO = Path(os.environ.get("HART_REPO") or CODE)
hartlib.root.use("factory/agent", "factory/status", root=CODE)
import cards_read
import decisions
import decisions_feed
import gh_gate
import git_batch
import git_cmd
import headquarters
import merge_local
import news
import pi_reads
import sign_in
import step_timer
import summary
import work

NETDATA = Path(os.environ.get("HART_NETDATA") or Path.home() / "dev" / "net" / "out" / "netdata.json")
FETCH_TIMEOUT = 20  # why: a fetch that hangs must not take the cron's whole minute
FETCHED_ENV = "HART_STATUS_FETCHED"  # why: set for the re-run from origin/main's code, which then does not fetch again
GH_DOWN_ENV = "HART_STATUS_GH_DOWN"  # why: the outer run's GitHub verdict, so the re-run does not probe again
SITE = "factory/status/site"
# why: used by the admin pages too, so the one copy is the site's (www/), and the portal gets its own at build: it
# loads nothing from outside its folder, so another site can serve it
# why: the helpers go at the head of the portal's portal.js, so that one file stays complete on its own
HELPERS = "www/admin/portal-helpers.js"
SHARED = {
    "www/admin/mesh.js": "shared/mesh.js",
    "www/admin/schematic-bg.jpg": "shared/schematic-bg.jpg",
    "www/admin/alert-bell.js": "shared/alert-bell.js",
    "www/admin/hq-emblem.webp": "shared/emblem.webp",
    "www/js/theme.js": "shared/theme.js",
    **{
        f"www/astro/src/styles/admin/{n}.css": f"shared/{n}.css" for n in ("tokens", "frame", "mast", "banner", "shell")
    },
}
LESSONS = "wiki/lessons.md"
SCORES = "docs/report-cards/scores.json"
# why: lanes needs hartlib and orient_pages; run_progress.py imports timing_rows from factory/pipeline
CODE_PATHS = (
    "factory/status",
    "factory/agent",
    "factory/pipeline",
    "factory/repo",
    "tools/hartlib/src",
    "factory/audit",
    ".claude/hooks",
)
EXTRACTED = (*CODE_PATHS, "factory/ship_locks.py", "factory/ship_report.py", HELPERS, *SHARED)
CODE_CACHE = Path.home() / ".cache" / "hart" / "status-code"
CODE_KEPT = 3
POOLS = ("mac", "windows", "claude plan", "api", "codex", "grok", "cloud")
POOLS_WAIT = 15  # why: three times the 5 s measured with a silent Windows box, and a quarter of cron's minute
# why: make status-preview builds from main with branches merged
REF = os.environ.get("HART_STATUS_REF") or "origin/main"


# why: callers catch subprocess.SubprocessError, so a failure raises what subprocess.run(check=True) raised
git = functools.partial(git_cmd.git, cwd=REPO, say=git_cmd.raised, strip=False, timeout=60)


def fetch_if_due() -> None:
    # why: `git ls-remote` is one short call; the fetch runs only when origin/main has a commit this checkout lacks
    # why: the outer run already fetched (or failed to) this minute; with GitHub down a second try only adds its timeout
    if os.environ.get(FETCHED_ENV) or gh_gate.down():
        return
    try:
        if not merge_local.remote_moved(REPO):
            return
        git("fetch", "--quiet", "origin", "main", timeout=FETCH_TIMEOUT)
    except subprocess.SubprocessError as e:
        print(f"status build: fetch failed, building from the last fetch: {e}", file=sys.stderr)


def github_verdict() -> None:
    # why: one short connect test per run; the outer run's verdict, passed on in GH_DOWN_ENV, holds for the re-run
    if os.environ.get(GH_DOWN_ENV):
        gh_gate.mark_down(os.environ[GH_DOWN_ENV])
    elif not gh_gate.down():
        gh_gate.probe()


def read(path: str, from_checkout: bool) -> str:
    return (REPO / path).read_text(encoding="utf-8") if from_checkout else git_batch.shared(REPO, REF).read(path)


def cards(scores_text: str, built: str, lines: cards_read.Lines = ()) -> dict[str, Any]:
    # why: cards.json: cards_read.join with the grade cutoffs and the build time
    data = cards_read.join(json.loads(scores_text), lines, cards_read.day(built))
    data["grades"] = {
        "letters": list(cards_read.LETTERS),
        "cutoffs": {str(k): v for k, v in cards_read.CUTOFFS.items()},
    }
    data["built"] = built
    return data


def portal_notice(work_data: dict[str, Any]) -> list[str]:
    try:
        import owner_notify

        # why: the stamp owner_notify.py check reads to raise portal-stale
        return owner_notify.after_build(work_data["github"], work.events.now())
    # why: the notice is a side job (another lane's module); the portal still builds
    except (Exception, SystemExit) as e:
        return [f"owner notice not checked: {e}"]


def build(out: Path, from_checkout: bool = False, notice: bool = True, netdata: Path | None = None) -> list[str]:
    """Build the portal into `out`; return the warnings (a part that could not be built; the page shows its error)."""
    warnings: list[str] = []
    steps = step_timer.Steps("status build")  # why: the cron log shows where each minute's run spends its time
    with steps.step("github_probe"):
        github_verdict()
    if gh_gate.down():
        warnings.append(f"GitHub not reached, its gh calls and the fetch skipped this run: {gh_gate.down()}")
    if not from_checkout:
        with steps.step("fetch"):
            fetch_if_due()
    out.mkdir(parents=True, exist_ok=True)
    data = out / "data"
    data.mkdir(exist_ok=True)
    built = work.events.now().isoformat(timespec="seconds")
    # why: the Pi and pool reads are waits; they run beside the rest of the build and are joined at the end
    pool = ThreadPoolExecutor(max_workers=4)
    pi_job = pool.submit(pi_reads.read, REPO)
    layout_job = pool.submit(timed_layout, steps, data, built, netdata or NETDATA, lambda: pi_job.result()[0])
    pools_job = pool.submit(timed_pools, steps)
    sign_in_job = pool.submit(sign_in.read)
    with steps.step("pages"):
        shutil.copytree(CODE / SITE, out, dirs_exist_ok=True)
        for src, dest in SHARED.items():
            shutil.copyfile(CODE / src, out / dest)
        portal = out / "shared/portal.js"
        portal.write_text(
            (CODE / HELPERS).read_text(encoding="utf-8") + portal.read_text(encoding="utf-8"), encoding="utf-8"
        )
    with steps.step("work"):
        work_data = work.run(data / "work.json")
    if notice:  # why: only cron's minute build; a scratch or preview build raises no owner notice
        with steps.step("owner_notice"):
            warnings += portal_notice(work_data)
    with steps.step("cards"):
        scores, warnings_cards = cards_and_history(data, built, from_checkout)
    warnings += warnings_cards
    with steps.step("summary"):
        warnings += summary_json(data, work_data, scores)
    with steps.step("news"):
        warnings += news_json(data, work_data, from_checkout)
    with steps.step("headquarters"):
        warnings += headquarters_json(data, from_checkout, pools_job.result(), sign_in_job.result(), pi_job.result()[1])
    with steps.step("layout.wait"):
        warnings += layout_job.result()
    pool.shutdown()
    git_batch.close_all()
    steps.total()
    return warnings


def timed_pools(steps: step_timer.Steps) -> list[dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    failed: list[str] = []
    now = work.events.now()

    def read_pool(name: str) -> None:
        try:
            # why: a code copy made by an older build.py lacks the EXTRACTED files these two import
            import capacity
            import pool_lines

            found[name] = pool_lines.rows(capacity.snapshot, capacity.remote_snapshot, now, name)[0]
        except (Exception, SystemExit) as e:
            failed.append(type(e).__name__)

    with steps.step("pools"):
        readers = [threading.Thread(target=read_pool, args=(n,), daemon=True) for n in POOLS]
        for reader in readers:
            reader.start()
        deadline = time.monotonic() + POOLS_WAIT
        for reader in readers:
            reader.join(max(0.0, deadline - time.monotonic()))
    got = dict(found)
    reasons = sorted(set(failed)) + ([f"over {POOLS_WAIT} s"] if any(r.is_alive() for r in readers) else [])
    if len(got) < len(POOLS):
        missing = ", ".join(n for n in POOLS if n not in got)
        print(f"status build: no pool read for {missing}: {', '.join(reasons)}", file=sys.stderr)
    why = "its source could not be read"
    return [got.get(n) or {"name": n, "state": "no reading", "why": why, "age_min": None} for n in POOLS]


def headquarters_json(
    data: Path,
    from_checkout: bool,
    pools: Sequence[dict[str, object]] = (),
    signed_out: dict[str, Any] | None = None,
    pi_unsaved: list[str] | None = None,
) -> list[str]:
    ref = "HEAD" if from_checkout else REF

    reader = None if from_checkout else git_batch.shared(REPO, REF)

    def exists(path: str) -> bool:
        return (REPO / path).exists() if reader is None else reader.exists(path)

    # why: the rules' enforcer checks read the same few files again and again (~110 git show calls for ~60 files)
    text = functools.cache(lambda p: read(p, from_checkout))

    def run_git(*args: str, **kw: Any) -> str:
        # why: `log -1 -- <path>` at one sha never changes; the reader keeps it by sha for the next run
        if reader is not None and args[:2] == ("log", "-1"):
            return str(reader.memo("git:" + "\0".join(args), lambda: git(*args, **kw)))
        return str(git(*args, **kw))

    report, warnings = headquarters.build(work.events.now(), ref, run_git, text, exists)
    report["pools"] = list(pools)
    report["sign_in"] = signed_out
    report["pi_unsaved"] = pi_unsaved
    try:
        work.write_json(data / "headquarters.json", report)
    except OSError:
        warnings.append("headquarters.json not written")
    return warnings


def detail(scores: Any, lines: cards_read.Lines, from_checkout: bool) -> dict[str, Any]:
    return cards_read.detail(scores, lines, lambda p: read(p, from_checkout))


def cards_and_history(data: Path, built: str, from_checkout: bool) -> tuple[Any, list[str]]:
    lines, warnings = cards_read.nightly_lines(today=cards_read.day(built))
    try:
        scores = cards(read(SCORES, from_checkout), built, lines)
        work.write_json(data / "cards.json", scores)
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as e:
        return None, [*warnings, f"cards.json not built: {e}"]
    try:
        work.write_json(data / "cards-detail.json", detail(scores, lines, from_checkout))
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as e:
        return scores, [*warnings, f"cards-detail.json not built: {e}"]
    return scores, warnings


def summary_json(data: Path, work_data: dict[str, Any], scores: Any) -> list[str]:
    try:
        work.write_json(
            data / "summary.json",
            summary.build(work_data, scores, work.events.now())
            | {
                "tickets_received": decisions.ticket_ids(work.events.now()),
                "answers_refused": decisions.refused_ids(work.events.now()),
            },
        )
    except (OSError, ValueError, KeyError) as e:
        return [f"summary.json not built: {e}"]
    return []


def news_json(data: Path, work_data: dict[str, Any], from_checkout: bool) -> list[str]:
    now = work.events.now()
    tags, warnings = news.fetch_tags(now)
    try:
        asked, answered = news.decision_stamps(now)
        src = news.Sources(tags=tags, work=work_data, asked=asked, answered=answered, now=now)
        work.write_json(
            data / "news.json", news.build(read(LESSONS, from_checkout), check=decisions.name_check(REPO), src=src)
        )
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as e:
        return [*warnings, f"news.json not built: {e}"]
    return warnings


PiChecks = Callable[[], dict[str, str]]


def timed_layout(steps: step_timer.Steps, data: Path, built: str, src: Path, checks: PiChecks) -> list[str]:
    with steps.step("host.pi"):
        return network_and_layout(data, built, src, checks)


def network_and_layout(data: Path, built: str, src: Path, checks: PiChecks) -> list[str]:
    warnings = []
    try:
        shutil.copyfile(src, data / "netdata.json")
    except OSError as e:
        warnings.append(f"netdata.json not copied from {src}: {e}")
    try:
        copied = data / "netdata.json"
        net = json.loads(copied.read_text(encoding="utf-8")) if copied.exists() else None
        work.write_json(data / "layout.json", layout.build(net, built, checks))
    except (OSError, ValueError) as e:
        warnings.append(f"layout.json not built: {e}")
    return warnings


def complete(tree: Path) -> bool:
    return all((tree / p).exists() for p in EXTRACTED)


def main_code() -> Path | None:
    """origin/main's build.py, extracted once per commit into CODE_CACHE (the last CODE_KEPT kept); None when git fails."""
    try:
        sha = git("rev-parse", REF).strip()
        dest = CODE_CACHE / sha
        if dest.is_dir() and not complete(dest):
            stale = CODE_CACHE / f".{sha}.stale.{os.getpid()}"
            os.rename(dest, stale)  # why: a build running from it keeps its open files; the next one extracts again
            shutil.rmtree(stale, ignore_errors=True)
        if not dest.is_dir():
            tar = git("archive", "--format=tar", sha, *EXTRACTED, binary=True)
            tmp = CODE_CACHE / f".{sha}.{os.getpid()}"
            with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                t.extractall(tmp, filter="data")
            try:
                os.rename(tmp, dest)
            except OSError:  # another build got there first
                shutil.rmtree(tmp, ignore_errors=True)
            old = sorted(
                (p for p in CODE_CACHE.iterdir() if p.is_dir() and not p.name.startswith(".")),
                key=lambda p: p.stat().st_mtime,
            )
            for p in old[:-CODE_KEPT]:
                shutil.rmtree(p, ignore_errors=True)
        return dest / "factory" / "status" / "build.py"
    except (subprocess.SubprocessError, OSError, tarfile.TarError) as e:
        print(f"status build: origin/main's code not extracted, building with this checkout's: {e}", file=sys.stderr)
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the status portal (ADR-040 amendment of 2026-11-30).")
    ap.add_argument("out", type=Path)
    ap.add_argument("--from-checkout", action="store_true", help="pages from this checkout, not origin/main")
    # why: --no-sample is its old name, which preview.py on a branch made before 2027 still passes
    ap.add_argument("--no-notice", "--no-sample", action="store_true", help="do not check for an owner notice")
    ap.add_argument(
        "--this-code", action="store_true", help="run this copy's code, not origin/main's (set by the re-run)"
    )
    args = ap.parse_args(argv)
    if not (args.from_checkout or args.this_code):
        github_verdict()
        with ThreadPoolExecutor(max_workers=1) as pool:
            # why: record the GM page's answers before the build, so the list it publishes already drops them; never fails the run
            pulled = pool.submit(decisions_feed.pull_quietly)
            fetch_if_due()
            pulled.result()
        code = main_code()
        if code and code.resolve() != Path(__file__).resolve():
            env = {**os.environ, "HART_REPO": str(REPO), FETCHED_ENV: "1"}
            if gh_gate.down():
                env[GH_DOWN_ENV] = gh_gate.down()
            rc = subprocess.run(
                [sys.executable, str(code), str(args.out.resolve()), "--this-code"]
                + (["--no-notice"] if args.no_notice else []),
                env=env,
                check=False,
            ).returncode
            if rc == 0:
                return 0
            print(
                f"status build: origin/main's code exited {rc}; building with this checkout's, without an owner notice",
                file=sys.stderr,
            )
            args.no_notice = True  # why: the failed run may have raised it already
    for w in build(args.out, args.from_checkout, not args.no_notice):
        print(f"status build: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
