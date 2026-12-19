"""make ready failure record and start refusals (wiki/projects/process-reset.md, lane ready-failures)."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/pipeline")
from ready_text import ReadyError  # noqa: E402

# why: Failures' parts and ready.run_steps' errors begin "<name> failed (<code>):"; run_every adds "<name> did not start:"
FAILED_PART = re.compile(
    r"^(?P<name>[^\n:()]{1,80}?) (?:failed \(-?\d+\):|failed on Windows \(exit -?\d+\);|did not start:)", re.M
)
WINDOWS_FAILED = re.compile(r"the checks on Windows failed \(exit -?\d+\); failed: (?P<names>[^;\n]+)")
STATIC_JOB = re.compile(r"^--- (?P<name>.+?) FAILED\b", re.M)
KEPT = 5  # why: failed logs kept per run name; older ones go, so the log folder does not fill


@dataclass(frozen=True)
class Run:
    seconds: int = 0
    kept: Path | None = None


def failed_checks(error: str) -> list[str]:
    names = [m["name"].strip() for m in FAILED_PART.finditer(error)]
    for m in WINDOWS_FAILED.finditer(error):
        names += [n.strip() for n in m["names"].split(",") if n.strip() and n.strip() != "none named"]
    return list(dict.fromkeys(names))


def static_jobs(error: str) -> list[str]:
    return list(dict.fromkeys(m["name"].strip() for m in STATIC_JOB.finditer(error)))


def keep_log(path: Path | None, stamp: str) -> Path | None:
    # why: the next run opens the same log path with "w", so a failed run's log is copied beside it first
    if path is None or not path.is_file():
        return None
    kept = path.with_name(f"{path.stem}-failed-{stamp}{path.suffix}")
    try:
        shutil.copyfile(path, kept)
        for stale in sorted(path.parent.glob(f"{path.stem}-failed-*{path.suffix}"))[:-KEPT]:
            stale.unlink(missing_ok=True)
    except OSError as exc:
        print(f"make ready: failed log not kept: {exc}", file=sys.stderr)
        return None
    return kept


def refusal_text(error: str) -> str:
    # why: a refusal before any check ran is a reason, not a check's output; its first line names it
    return "" if failed_checks(error) else (error.strip().splitlines() or [""])[0][:300]


def log_run(repo: Path, code: int, step: str, error: str, run: Run = Run()) -> None:
    # why: a record, never a reason for make ready to fail
    checks, jobs = failed_checks(error), static_jobs(error)
    text = "make ready passed" if code == 0 else f"make ready failed at {step or 'start'}"
    text += f": {'; '.join(checks)}" if checks else ""
    try:
        import events

        found = subprocess.run(
            ["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True, timeout=10
        )  # fmt: skip
        fields: dict[str, object] = {}
        if code != 0:
            fields = {
                "step": step,
                "check": "; ".join(checks),
                "static_job": "; ".join(jobs),
                "reason": refusal_text(error),
                "seconds": str(run.seconds),
                "kept_log": str(run.kept or ""),
            }
        events.append("ready", text, branch=found.stdout.strip(), exit=code, **fields)
    except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"make ready: run not logged in the event log: {exc}", file=sys.stderr)


class Refusals(ReadyError):
    def __init__(self, parts: Sequence[str]) -> None:
        self.parts = list(dict.fromkeys(parts))
        listed = "\n\n".join(f"- {p}" for p in self.parts)
        super().__init__(
            f"{len(self.parts)} refusals, nothing was done:\n\n{listed}" if len(self.parts) > 1 else self.parts[0]
        )


def collect(calls: Sequence[Callable[[], object]]) -> None:
    # why: each call runs, so one refusal does not hide the next
    problems: list[str] = []
    for call in calls:
        try:
            call()
        except ReadyError as exc:
            problems.append(str(exc))
    if problems:
        raise Refusals(problems)
