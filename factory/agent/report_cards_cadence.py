"""The v2 report cards' cadence, Strategy step 6 of wiki/projects/kpi-v2.md: a daily run and a monthly hand check."""

from __future__ import annotations

import csv
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import report_cards_ratchet as ratchet

Run = Callable[..., subprocess.CompletedProcess[str]]

CACHE = Path.home() / ".cache/hart/report-cards"
PENDING = "daily-pr.json"  # why: the PR the daily run opened and has not yet handed to make land
RETRY_S = 3 * 3600  # why: a failed daily run is tried again after 3 hours, not every minute of the cron
HAND_EVERY_DAYS = 31
# why: the owner set the first hand check for the end of December; with none logged it is due from then
HAND_FIRST_DUE = date(2026, 12, 31)
HAND_FILES = 10
HAND_LOG = "docs/report-cards/hand-checks.csv"
HAND_COLUMNS = ("date", "commit", "files", "agreed", "rubric_change")


def due(stamp: Path, today: date, now: float) -> bool:
    try:
        got = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if got.get("date") != today.isoformat():
        return True
    return not got.get("ok") and now - float(got.get("at", 0)) >= RETRY_S


def take_lock(lock: Path) -> bool:
    try:
        lock.mkdir(parents=True)
    except FileExistsError:
        try:
            pid = int((lock / "pid").read_text(encoding="utf-8"))
            os.kill(pid, 0)
            return False
        except PermissionError:
            return False
        except (OSError, ValueError):
            shutil.rmtree(lock, ignore_errors=True)
            return take_lock(lock)
    (lock / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
    return True


def daily(out: Path, run: Callable[[], Mapping[str, Any]], today: date | None = None) -> str:
    today = today or date.today()
    stamp, lock = out / "daily.stamp", out / "daily.lock"
    out.mkdir(parents=True, exist_ok=True)
    if not due(stamp, today, time.time()):
        return "daily: not due"
    if not take_lock(lock):
        return "daily: a run is still going"
    ok = False
    try:
        rec = run()
        summary = {
            "at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "commit": rec["provenance"]["commit"],
            "provenance": rec["provenance"],
            "cards": {
                card: {"value": c["value"], "letter": c["letter"], "incomplete": c["incomplete"]}
                for card, c in rec["cards"].items()
            },
            "points": rec.get("points", []),
            "drops": rec.get("drops", []),
            "pr": rec.get("pr"),
        }
        tmp = out / "daily.json.tmp"
        tmp.write_text(json.dumps(summary, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, out / "daily.json")
        ok = True
        shipped = f"; PR #{summary['pr']} ({', '.join(summary['points'])})" if summary["pr"] else ""
        return f"daily: measured {summary['commit']}{shipped}"
    finally:
        stamp.write_text(json.dumps({"date": today.isoformat(), "ok": ok, "at": time.time()}), encoding="utf-8")
        shutil.rmtree(lock, ignore_errors=True)


def daily_cards(out: Path) -> dict[str, Any] | None:
    try:
        got = json.loads((out / "daily.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and isinstance(got.get("cards"), dict) else None


def off_main(repo: Path, commit: str, run: Run = subprocess.run) -> str | None:
    # why: R62 counts only a run of the current origin/main; a worktree's own commits and an older main commit
    # why: (a stale tree) do not count. The measures read the working tree, so uncommitted or untracked files
    # why: make it not a run of main either. Returns why the run is off main, or None; a git failure is a reason.
    def git(*args: str) -> str | None:
        try:
            done = run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return (done.stdout or "").strip() if done.returncode == 0 else None

    if not commit:
        return "the record names no commit"
    status = git("status", "--porcelain", "--untracked-files=all")
    if status is None:
        return f"git status failed in {repo}"
    if status:
        return f"the tree at {commit} has uncommitted or untracked changes"
    if git("fetch", "--quiet", "origin", "main") is None:
        return "git fetch origin main failed"
    tip = git("rev-parse", "--verify", "origin/main^{commit}")
    if not tip or tip != git("rev-parse", "--verify", f"{commit}^{{commit}}"):
        return f"{commit} is not on origin/main"
    return None


def refresh(out: Path, rec: Mapping[str, Any], off: str | None, now: datetime | None = None) -> str:
    # why: R62: a same-day record updates daily.json for the cards it measured in full, so orient and the portal follow it
    # why: a partial card (a measure missing) or a run off origin/main (off_main's reason) changes nothing;
    # why: other cards keep their entries
    commit = str((rec.get("provenance") or {}).get("commit", ""))
    if off:
        return f"daily cache: not refreshed, {off} (R62 counts full runs on main only)"
    cards = rec.get("cards") or {}
    full = {
        c: v
        for c, v in cards.items()
        if isinstance(v, dict) and isinstance(v.get("value"), (int, float)) and not v.get("incomplete")
    }
    if not full:
        return "daily cache: not refreshed, no card was measured in full"
    at = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    path = out / "daily.json"
    try:
        got = daily_cards(out)
        if got is None and path.exists():
            raise ValueError(f"{path} is not a daily run's JSON")
        got = got or {"at": at, "commit": commit, "cards": {}, "drops": [], "points": [], "pr": None}
        for card, c in full.items():
            got["cards"][card] = {
                "value": c["value"],
                "letter": c.get("letter"),
                "incomplete": [],
                "at": at,
                "commit": commit,
            }
        kept = [d for d in got.get("drops") or [] if not (isinstance(d, dict) and d.get("card") in full)]
        new = [{**d, "at": at} for d in rec.get("drops") or [] if isinstance(d, dict) and d.get("card") in full]
        got["drops"] = kept + new
        out.mkdir(parents=True, exist_ok=True)
        tmp = out / "daily.json.refresh.tmp"
        tmp.write_text(json.dumps(got, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return f"daily cache: not refreshed, {path} could not be read or written ({type(exc).__name__}: {exc})"
    return f"daily cache: refreshed {', '.join(sorted(full))} from {commit}"


SCORES = "docs/report-cards/scores.json"


def origin_scores(repo: Path) -> tuple[str, datetime]:
    # why: the scores file on origin/main and the time of the commit that last changed it
    ref = f"origin/main:{SCORES}"
    text = subprocess.run(["git", "show", ref], cwd=repo, capture_output=True, text=True, check=True).stdout
    when = subprocess.run(
        # why: ":(top)" reads the path from the repo root; the default repo is factory/agent, where a bare path matched nothing
        ["git", "log", "-1", "--format=%cI", "origin/main", "--", f":(top){SCORES}"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if not when:
        raise ValueError(f"git log names no commit of {SCORES} on origin/main")
    return text, datetime.fromisoformat(when)


def stored_point(text: str, card: str) -> float | None:
    # why: the newest stored point of a card; None when it has none
    for cat in json.loads(text)["categories"]:
        if cat.get("id") == card:
            values = [s["value"] for s in cat.get("scores") or [] if isinstance(s.get("value"), (int, float))]
            return float(values[-1]) if values else None
    return None


def current_daily(
    out: Path = CACHE,
    read_scores: Callable[[Path], tuple[str, datetime]] = origin_scores,
    repo: Path | None = None,
) -> dict[str, Any] | None:
    # why: the daily run's measured values stand until scores.json on origin/main changes after it (a rescore, a
    # why: rebaseline); then the stored points are newer, so the cards are left out and the portal shows those.
    # why: if scores.json cannot be read, the cached run stands, as it did before.
    got = daily_cards(out)
    if got is None:
        return None
    # why: a card a same-day record refreshed carries its own 'at' (R62) and is judged by it; the others by the run's
    try:
        whens = {}
        for card, c in got["cards"].items():
            cached = datetime.fromisoformat(str((c.get("at") if isinstance(c, dict) else None) or got["at"]))
            whens[card] = cached.astimezone() if cached.tzinfo is None else cached
        _, changed = read_scores(repo or Path(__file__).parent)
    except (KeyError, ValueError, TypeError, OSError, subprocess.CalledProcessError):
        return got
    kept = {card: c for card, c in got["cards"].items() if changed <= whens[card]}
    if len(kept) < len(got["cards"]):
        return {**got, "cards": kept, "superseded": changed.isoformat(timespec="seconds")}
    return got


def drop_lines(
    out: Path = CACHE,
    read_scores: Callable[[Path], tuple[str, datetime]] = origin_scores,
    repo: Path | None = None,
) -> list[str]:
    # why: the cache is written once a day. When scores.json changed after it (a rebaseline or a new point), a drop
    # why: a drop stays while the stored point is above the cached 'value' (ratchet.decide); it is dropped only when the stored point is at or below 'value'. The others get the cache time.
    # why: if scores.json cannot be read, the warnings stay and one line says why.
    got = daily_cards(out) or {}
    drops = [d for d in got.get("drops") or [] if isinstance(d, dict)]
    if not drops:
        return []
    # why: a drop a same-day record wrote (refresh) carries its own 'at'; the others take the daily run's
    try:
        text, changed = read_scores(repo or Path(__file__).parent)
        whens = []
        for d in drops:
            cached = datetime.fromisoformat(str(d.get("at") or got["at"]))
            whens.append(cached.astimezone() if cached.tzinfo is None else cached)
        points = {d["card"]: stored_point(text, d["card"]) for d, when in zip(drops, whens) if changed > when}
    except (KeyError, ValueError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        note = f"Report cards: could not check the cached drops against {SCORES} on origin/main ({type(exc).__name__})"
        return [ratchet.drop_line(d) for d in drops] + [note]
    lines = []
    for d, cached in zip(drops, whens):
        stale = changed > cached
        now = points.get(d["card"])
        if stale and now is not None and isinstance(d.get("value"), (int, float)) and now <= d["value"]:
            continue
        mark = f" (cached {cached:%H:%M}, scores changed since)" if stale else ""
        lines.append(ratchet.drop_line(d) + mark)
    return lines


class ShipError(RuntimeError):
    pass


GH_HELPER_KEY = "credential.https://github.com.helper"


def gh_git_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    # why: under cron osxkeychain finds no login keychain and git push over https fails; gh reads its own token
    env = dict(os.environ if base is None else base)
    gh = shutil.which("gh", path=env.get("PATH"))
    if gh is None:
        return env
    n = int(env.get("GIT_CONFIG_COUNT") or 0)
    env[f"GIT_CONFIG_KEY_{n}"] = GH_HELPER_KEY
    env[f"GIT_CONFIG_VALUE_{n}"] = f"!{shlex.quote(gh)} auth git-credential"
    env["GIT_CONFIG_COUNT"] = str(n + 1)
    return env


def sh(cmd: Sequence[str], cwd: Path, run: Run) -> str:
    done = run(list(cmd), cwd=cwd, capture_output=True, text=True, check=False, env=gh_git_env())
    if done.returncode != 0:
        tail = (done.stderr or done.stdout or "").strip()[-600:]
        raise ShipError(f"{' '.join(cmd[:3])} in {cwd} exited {done.returncode}: {tail}")
    return done.stdout or ""


def ship_body(rec: Mapping[str, Any]) -> str:
    return (
        "Recorded by the daily report-card run (report_cards_cadence.measure_and_ship) from origin/main at "
        f"{rec['provenance']['commit']}: {', '.join(rec['points'])}.\n\n"
        "A card gets a point when it improves, or when a drop is accepted in docs/report-cards/drops.csv "
        "(factory/agent/report_cards_ratchet.py). The kept measures let `report_cards_page.py check` recompute each one.\n"
    )


def land_pending(main: Path, out: Path, run: Run) -> dict[str, Any] | None:
    # why: a retry after make land failed lands the PR it opened, never a second PR with the same points
    try:
        pending = json.loads((out / PENDING).read_text(encoding="utf-8"))
        pr = int(pending["pr"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    state = sh(["gh", "pr", "view", str(pr), "--json", "state", "--jq", ".state"], main, run).strip()
    if state == "OPEN":
        sh(["make", "land", f"PR={pr}"], main, run)
    (out / PENDING).unlink()
    return {**pending.get("rec", {}), "pr": pr} if state == "OPEN" else None


def measure_and_ship(main: Path, out: Path, flags: Sequence[str], run: Run = subprocess.run) -> dict[str, Any]:
    # why: the points the ratchet adds ship unattended, measured on a fresh worktree of origin/main (report-card-ratchet)
    landed = land_pending(main, out, run)
    if landed is not None:
        return landed
    topic = f"cards-daily-{datetime.now():%Y%m%d-%H%M%S}"
    sh([sys.executable, "factory/agent/worktrees.py", "new", topic, "--what", "daily report-card points"], main, run)
    tree, result, pr = main / ".claude" / "worktrees" / topic, out / "daily-record.json", None
    try:
        record = [
            sys.executable,
            "factory/agent/report_cards_v2.py",
            "record",
            "--label",
            "daily run",
            "--result",
            str(result),
        ]
        sh([*record, *flags], tree, run)
        rec = json.loads(result.read_text(encoding="utf-8"))
        if rec["points"]:
            body = tree / "cards-daily-body.md"
            body.write_text(ship_body(rec), encoding="utf-8")
            title = f"Report cards: daily points ({', '.join(rec['points'])})"
            said = sh(["make", "ready", f"TITLE={title}", f"BODY_FILE={body}"], tree, run)
            found = re.search(r"^PR #(\d+)", said, re.M)
            if not found:
                raise ShipError(f"make ready printed no PR number: {said.strip()[-300:]}")
            pr = int(found.group(1))
            (out / PENDING).write_text(json.dumps({"pr": pr, "rec": rec}), encoding="utf-8")
            sh(["make", "land", f"PR={pr}"], tree, run)
            (out / PENDING).unlink()
            rec["pr"] = pr
        return rec
    finally:
        if pr is None:  # why: with no PR the worktree holds nothing to keep; with one, the sweep removes it once landed
            run(
                ["git", "worktree", "remove", "--force", str(tree)],
                cwd=main,
                capture_output=True,
                text=True,
                check=False,
            )
            run(["git", "branch", "-D", f"agent/claude/{topic}"], cwd=main, capture_output=True, text=True, check=False)


def hand_sample(grades: Mapping[str, float], seed: str, n: int = HAND_FILES) -> list[tuple[str, float]]:
    paths = sorted(grades)
    picked = random.Random(seed).sample(paths, min(n, len(paths)))
    return sorted(((p, grades[p]) for p in picked), key=lambda x: (x[1], x[0]))


def last_hand_check(root: Path) -> date | None:
    try:
        rows = list(csv.DictReader((root / HAND_LOG).open(encoding="utf-8")))
    except OSError:
        return None
    days = [date.fromisoformat(r["date"]) for r in rows if r.get("date")]
    return max(days) if days else None


def hand_check_line(root: Path, today: date | None = None) -> str | None:
    today = today or date.today()
    last = last_hand_check(root)
    if last is None and today < HAND_FIRST_DUE:
        return None
    if last is not None and (today - last).days < HAND_EVERY_DAYS:
        return None
    when = "never" if last is None else last.isoformat()
    return (
        f"Report cards: the monthly hand check is due (last {when}): "
        "python3 factory/agent/report_cards_v2.py handcheck, then a row in " + HAND_LOG
    )
