#!/usr/bin/env hart-python
"""Build the status portal (ADR-040 amendment of 2026-11-30) into one folder, ready for `deploy_hartrailroad.sh --portal` to copy to status/.

  OUT/index.html, work/, net/, shared/   the pages, from origin/main's factory/status/site/ (--from-checkout: this checkout)
  OUT/data/work.json                     factory/status/work.py: projects, lanes, PRs, deploys, host load
  OUT/data/cards.json                    docs/report-cards/scores.json on origin/main, with the letter-grade cutoffs; cards-detail.json: cards_detail.py
  OUT/data/netdata.json                  the network project's file, as it wrote it ($HART_NETDATA, default below)
  OUT/data/shelf.json                    factory/status/shelf.json
  OUT/data/layout.json                   factory/status/layout.py: the panel lamps (LCOS link, track power), read from JMRI
  OUT/data/history.json                  factory/status/history.py: the earlier claude.ai wave dashboards, from their saved copies

The network data holds LAN addresses and device names: it is never committed here, only copied into OUT.
origin/main is fetched when `git ls-remote` shows a commit this checkout lacks; a failed fetch builds from the last one.
The data code runs from origin/main too, like the pages: CODE_PATHS at origin/main's commit are extracted to
CODE_CACHE/<sha> (again when one is missing there) and this script runs again from there (HART_REPO names this
checkout for git), so the pages and the data are never from two commits; cron's main checkout is not pulled (2026-12-02).

Usage: python3 factory/status/build.py OUT [--from-checkout] [--no-sample]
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
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from datetime import datetime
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
import cards_detail
import decisions
import decisions_feed
import gh_gate
import git_batch
import git_cmd
import headquarters
import history
import merge_local
import news
import report_cards_cadence
import report_cards_page
import step_timer
import summary
import work

NETDATA = Path(os.environ.get("HART_NETDATA") or Path.home() / "dev" / "net" / "out" / "netdata.json")
FETCH_TIMEOUT = 20  # why: a fetch that hangs must not take the cron's whole minute
FETCHED_ENV = "HART_STATUS_FETCHED"  # why: set for the re-run from origin/main's code, which then does not fetch again
GH_DOWN_ENV = "HART_STATUS_GH_DOWN"  # why: the outer run's GitHub verdict, so the re-run does not probe again
SITE = "factory/status/site"
SHELF = "factory/status/shelf.json"
LESSONS = "wiki/lessons.md"
SCORES = "docs/report-cards/scores.json"
DAILY = Path(os.environ.get("HART_CARDS_DAILY") or Path.home() / ".cache" / "hart" / "report-cards")
# why: lanes needs hartlib and orient_pages; report_cards_v2.py (cards_detail.py) needs factory/audit and the hooks
CODE_PATHS = ("factory/status", "factory/agent", "factory/repo", "tools/hartlib/src", "factory/audit", ".claude/hooks")
# why: the site files report_cards_v2.py imports: ux_measure.py and what it imports (published by site, domains.toml)
SITE_CODE = (
    "www/scripts/ux_measure.py",
    "www/scripts/ux_page.py",
    "www/scripts/ux_page_cache.py",
    "www/scripts/ux_cdp.py",
    "www/scripts/ux_pages.py",
    "www/scripts/ux_strict.py",
    "www/scripts/ux_timing.py",
    "www/scripts/ux_contrast.py",
    "www/scripts/ux_dark.py",
)
EXTRACTED = (*CODE_PATHS, *SITE_CODE)
CODE_CACHE = Path.home() / ".cache" / "hart" / "status-code"
CODE_KEPT = 3
DETAIL_KEPT = Path.home() / ".cache" / "hart" / "cards-detail"
# why: make status-preview builds from main with branches merged
REF = os.environ.get("HART_STATUS_REF") or "origin/main"
PORTAL_STAMP = (
    Path.home() / ".cache" / "hart" / "status" / "last-build.json"
)  # why: owner_notify.PORTAL_STAMP; a test holds them equal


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


def pages(out: Path, from_checkout: bool) -> None:
    if from_checkout:
        shutil.copytree(REPO / SITE, out, dirs_exist_ok=True)
        return
    tar = git("archive", "--format=tar", f"{REF}:{SITE}", binary=True)
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(out, filter="data")


def read(path: str, from_checkout: bool) -> str:
    return (REPO / path).read_text(encoding="utf-8") if from_checkout else git_batch.shared(REPO, REF).read(path)


def cards(
    scores_text: str,
    built: str,
    daily: Path = DAILY,
    read_scores: Callable[[Path], tuple[str, datetime]] = report_cards_cadence.origin_scores,
) -> dict[str, Any]:
    """scores.json as is, with `grades` (report_cards_page.py's cutoffs), the build time and the last `daily` v2 run."""
    data = json.loads(scores_text)
    data["grades"] = {
        "letters": list(report_cards_page.LETTERS),
        "cutoffs": {str(k): v for k, v in report_cards_page.CUTOFFS.items()},
    }
    data["built"] = built
    data["daily"] = report_cards_cadence.current_daily(daily, read_scores, REPO)
    for cat in data.get("categories", []):
        cat["current"] = summary.card_now(cat, data["daily"])
    return data


def write(dest: Path, obj: Any) -> None:
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, dest)


def write_stamp(github: bool, now: datetime, path: Path = PORTAL_STAMP) -> None:
    # why: the stamp `owner_notify.py check` reads twice an hour apart to raise portal-stale
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"built": now.isoformat(timespec="seconds"), "github": github}), encoding="utf-8")
    os.replace(tmp, path)


def portal_notice(work_json: Path) -> list[str]:
    try:
        data = json.loads(work_json.read_text(encoding="utf-8"))
        write_stamp(data.get("github") is True, work.events.now())
        return []
    # why: the stamp is a side job; the portal still builds
    except (Exception, SystemExit) as e:
        return [f"owner notice not checked: {e}"]


def build(out: Path, from_checkout: bool = False, sample: bool = True, netdata: Path | None = None) -> list[str]:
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
    # why: the Pi reads are waits; they run beside the rest of the build and are joined at the end
    pool = ThreadPoolExecutor(max_workers=1)
    layout_job = pool.submit(timed_layout, steps, data, built, netdata or NETDATA)
    with steps.step("pages"):
        pages(out, from_checkout)
    with steps.step("work"):
        work.main([str(data / "work.json")] + ([] if sample else ["--no-sample"]))
    if sample:  # why: only cron's minute build samples; a scratch or preview build raises no owner notice
        with steps.step("owner_notice"):
            warnings += portal_notice(data / "work.json")
    with steps.step("cards"):
        scores, warnings_cards = cards_and_history(data, built, from_checkout)
    warnings += warnings_cards
    with steps.step("summary"):
        warnings += summary_json(data, scores)
    with steps.step("shelf"):
        warnings += shelf_json(data, from_checkout)
    with steps.step("news"):
        warnings += news_json(data, from_checkout)
    with steps.step("headquarters"):
        warnings += headquarters_json(data, from_checkout)
    with steps.step("layout.wait"):
        warnings += layout_job.result()
    pool.shutdown()
    git_batch.close_all()
    steps.total()
    return warnings


def headquarters_json(data: Path, from_checkout: bool) -> list[str]:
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
    try:
        write(data / "headquarters.json", report)
    except OSError:
        warnings.append("headquarters.json not written")
    return warnings


def detail(scores: Any, from_checkout: bool) -> dict[str, Any]:
    # why: the inputs are committed files, so one origin/main sha gives one answer; a rebuild at the same sha reuses it
    ref = "checkout" if from_checkout else git("rev-parse", REF).strip()
    kept = None if from_checkout else cards_detail.cached(DETAIL_KEPT / f"{ref}.json", ref)
    if kept is None:
        kept = cards_detail.build(scores, ref, lambda p: read(p, from_checkout))
        if not from_checkout:
            DETAIL_KEPT.mkdir(parents=True, exist_ok=True)
            write(DETAIL_KEPT / f"{ref}.json", kept)
            for old in sorted(DETAIL_KEPT.glob("*.json"), key=lambda f: f.stat().st_mtime)[:-CODE_KEPT]:
                old.unlink(missing_ok=True)
    return kept


def cards_and_history(data: Path, built: str, from_checkout: bool) -> tuple[Any, list[str]]:
    scores = None
    try:
        scores_text = read(SCORES, from_checkout)
        write(data / "cards.json", cards(scores_text, built))
        scores = json.loads(scores_text)
        write(data / "history.json", history.build(scores))
    except (subprocess.SubprocessError, OSError, ValueError) as e:
        return scores, [f"cards.json or history.json not built: {e}"]
    try:
        write(data / "cards-detail.json", detail(scores, from_checkout))
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as e:
        return scores, [f"cards-detail.json not built: {e}"]
    return scores, []


def summary_json(data: Path, scores: Any) -> list[str]:
    try:
        work_data = json.loads((data / "work.json").read_text(encoding="utf-8"))
        write(
            data / "summary.json",
            summary.build(work_data, scores, work.events.now(), report_cards_cadence.current_daily(DAILY, repo=REPO))
            | {
                "tickets_received": decisions.ticket_ids(work.events.now()),
                "answers_refused": decisions.refused_ids(work.events.now()),
            },
        )
    except (OSError, ValueError, KeyError) as e:
        return [f"summary.json not built: {e}"]
    return []


def shelf_json(data: Path, from_checkout: bool) -> list[str]:
    try:
        write(data / "shelf.json", json.loads(read(SHELF, from_checkout)))
    except (subprocess.SubprocessError, OSError, ValueError) as e:
        return [f"shelf.json not built: {e}"]
    return []


def news_json(data: Path, from_checkout: bool) -> list[str]:
    now = work.events.now()
    tags, warnings = news.fetch_tags(now)
    try:
        work_data = json.loads((data / "work.json").read_text(encoding="utf-8"))
        asked, answered = news.decision_stamps(now)
        src = news.Sources(tags=tags, work=work_data, asked=asked, answered=answered, now=now)
        write(data / "news.json", news.build(read(LESSONS, from_checkout), check=decisions.name_check(REPO), src=src))
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as e:
        return [*warnings, f"news.json not built: {e}"]
    return warnings


def timed_layout(steps: step_timer.Steps, data: Path, built: str, src: Path) -> list[str]:
    with steps.step("host.pi"):
        return network_and_layout(data, built, src)


def network_and_layout(data: Path, built: str, src: Path) -> list[str]:
    warnings = []
    try:
        shutil.copyfile(src, data / "netdata.json")
    except OSError as e:
        warnings.append(f"netdata.json not copied from {src}: {e}")
    try:
        copied = data / "netdata.json"
        net = json.loads(copied.read_text(encoding="utf-8")) if copied.exists() else None
        write(data / "layout.json", layout.build(net, built))
    except (OSError, ValueError) as e:
        warnings.append(f"layout.json not built: {e}")
    return warnings


def complete(tree: Path) -> bool:
    return all((tree / p).is_dir() for p in CODE_PATHS) and all((tree / p).is_file() for p in SITE_CODE)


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
    ap.add_argument("--from-checkout", action="store_true", help="pages and shelf from this checkout, not origin/main")
    ap.add_argument("--no-sample", action="store_true", help="do not take and log a host-load sample")
    ap.add_argument(
        "--this-code", action="store_true", help="run this copy's code, not origin/main's (set by the re-run)"
    )
    args = ap.parse_args(argv)
    if not (args.from_checkout or args.this_code):
        github_verdict()
        fetch_if_due()
        # why: record the GM page's answers before the build, so the list it publishes already drops them; never fails the run
        decisions_feed.pull_quietly()
        code = main_code()
        if code and code.resolve() != Path(__file__).resolve():
            env = {**os.environ, "HART_REPO": str(REPO), FETCHED_ENV: "1"}
            if gh_gate.down():
                env[GH_DOWN_ENV] = gh_gate.down()
            rc = subprocess.run(
                [sys.executable, str(code), str(args.out.resolve()), "--this-code"]
                + (["--no-sample"] if args.no_sample else []),
                env=env,
                check=False,
            ).returncode
            if rc == 0:
                return 0
            print(
                f"status build: origin/main's code exited {rc}; building with this checkout's, without a sample",
                file=sys.stderr,
            )
            args.no_sample = True  # the failed run may have logged this minute's sample already
    for w in build(args.out, args.from_checkout, not args.no_sample):
        print(f"status build: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
