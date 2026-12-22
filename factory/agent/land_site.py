"""make land's website deploy on a green main: wiki/projects/timings.md, D1222-2def."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

SITE = "www/"
SCRIPT = "www/scripts/deploy_hartrailroad.sh"
LOCK_HELD = 3  # why: holds.py deploy-take exits 3 when another deploy holds the shared lock
TIMEOUT = 1800
GIT_TIMEOUT = 60
STATE = Path.home() / ".cache/hart/auto-deploy"
TRIGGER = "site-deploy-failed"

Run = Callable[..., "subprocess.CompletedProcess[str]"]


def run_cmd(args: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=False, **kw)  # type: ignore[call-overload]


def site_files(files: Iterable[str]) -> list[str]:
    # why: land.py's "ships: site" test; a change under tests/ publishes nothing
    return sorted(f for f in files if f.startswith(SITE) and "/tests/" not in f)


@dataclass
class SiteDeploy:
    main: Path  # why: the main checkout, which after_land fast-forwarded to origin/main
    events: ModuleType | None
    run: Run = run_cmd
    state: Path = STATE
    folder: Path | None = None  # why: the events folder; None is events.py's own

    def git(self, *args: str) -> str:
        done = self.run(["git", "-C", str(self.main), *args], timeout=GIT_TIMEOUT)
        return done.stdout.strip() if done.returncode == 0 else ""

    def failed_head(self) -> str:
        try:
            return (self.state / "failed").read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def __call__(self, number: int, merge: str, files: Iterable[str]) -> str:
        # why: the land job calls it only after main's own push run for `merge` passed (watch_main exit 0)
        if not site_files(files):
            return ""
        head = self.git("rev-parse", "HEAD")
        if head != merge or self.git("rev-parse", "origin/main") != merge:
            return f"site deploy: skipped, the main checkout is at {head[:12] or 'an unknown commit'}, not {merge[:12]}; the next green merge deploys"
        if self.failed_head() == merge:
            return f"site deploy: skipped, it already failed on {merge[:12]} (owner notice sent); not retried"
        try:
            done = self.run(["bash", str(self.main / SCRIPT)], cwd=self.main, timeout=TIMEOUT)
            code, tail = done.returncode, ((done.stderr or done.stdout or "").strip().splitlines() or [""])[-1]
        except (OSError, subprocess.SubprocessError) as e:
            code, tail = -1, f"{type(e).__name__}: {e}"
        if code == 0:
            return f"site deploy: deployed {merge[:12]} (owner decision D1222-2def)"
        if code == LOCK_HELD:
            return f"site deploy: skipped, another deploy holds the lock ({tail}); the next green merge deploys"
        return self.failed(number, merge, code, tail)

    def failed(self, number: int, merge: str, code: int, tail: str) -> str:
        text = (
            f"The website deploy after PR #{number} failed on {merge[:12]} (exit {code}: {tail[-200:]}). It is not "
            "retried on that commit: run www/scripts/deploy_hartrailroad.sh by hand once the cause is fixed."
        )
        try:
            self.state.mkdir(parents=True, exist_ok=True)
            (self.state / "failed").write_text(merge + "\n", encoding="utf-8")
            if self.events is not None:
                key = f"{TRIGGER}:{merge}"
                self.events.append("notice", text, trigger=TRIGGER, key=key, folder=self.folder, pr=number)
        except (OSError, ValueError) as e:
            return f"site deploy: FAILED (exit {code}: {tail}); notice not written: {e}"
        return f"site deploy: FAILED (exit {code}: {tail}); owner notice raised"
