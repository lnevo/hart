# why: make ready's golden check (factory/pipeline/snapshot_golden.py), run beside the unit tests: it builds in a clone of its own

from __future__ import annotations

import contextlib
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(p / "tools/hartlib/src") for p in HERE.parents if (p / "tools/hartlib/src").is_dir()][:1]
sys.path[:0] = [str(HERE), str(HERE / "agent")]
import ship_rows  # noqa: E402
from ship_base import PY, ShipError, clean_env, say  # noqa: E402

CHECK = "factory/pipeline/snapshot_golden.py"
BUILD_LIMIT = 900


class Golden:
    def __init__(self, repo: Path, base: str, folder: Path) -> None:
        self.repo, self.base = repo, base
        self.out, self.report = folder / "out.txt", folder / "report.txt"
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        if self.proc or not (self.repo / CHECK).is_file():
            return
        argv = [PY, str(HERE / "ship_golden.py"), self.base, str(self.report)]
        with self.out.open("wb") as out:  # why: kept apart and printed whole, so it does not mix with the unit tests'
            self.proc = subprocess.Popen(
                argv,
                cwd=self.repo,
                env=clean_env(),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,  # why: stop() ends the whole group, builds included
            )

    def said(self) -> None:
        if text := self.out.read_text(encoding="utf-8", errors="replace").strip():
            say(text)

    def diffs(self) -> list[str]:
        self.start()
        if not self.proc:
            return []
        code = self.proc.wait()
        self.said()
        if code:
            raise ShipError(f"golden check: failed ({code}), so nothing was pushed; its output is above")
        return self.report.read_text(encoding="utf-8").splitlines() if self.report.is_file() else []

    def stop(self) -> None:
        if not self.proc or self.proc.returncode is not None:
            return
        if self.proc.poll():
            self.said()
        elif self.proc.returncode is None:
            import golden_warm  # noqa: PLC0415

            if left := golden_warm.kill_group(self.proc):
                say(f"warning: golden check ended{left}")


@contextlib.contextmanager
def beside(repo: Path, base: str) -> Iterator[Golden]:
    with tempfile.TemporaryDirectory(prefix="hart-ready-golden-") as folder:
        golden = Golden(repo, base, Path(folder))
        try:
            yield golden
        finally:
            golden.stop()


def main(base: str, report: str) -> int:
    import capacity  # noqa: PLC0415

    argv = [PY, CHECK, "--base", base, "--report", report]
    try:
        with ship_rows.sub("golden"):  # why: the limit is the check's own; the wait for a slot comes before it
            code = capacity.run_heavy(argv, say, pool="golden", cwd=Path.cwd(), env=clean_env(), timeout=BUILD_LIMIT)
            if code:
                raise ShipError(f"golden check: a build failed ({code})")
    except (ShipError, OSError, subprocess.TimeoutExpired) as exc:
        say(str(exc) if isinstance(exc, ShipError) else f"golden check did not finish: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
