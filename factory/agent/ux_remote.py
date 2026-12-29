#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import re
import subprocess
import sys
import zlib
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCRIPT = "factory/agent/ux_remote.py"
MEASURE = "www/scripts/ux_measure.py"
# why: the folder ux_measure.py keeps its results in (CACHE in www/scripts/ux_page.py)
CACHE = Path(os.environ.get("HART_UX_CACHE") or Path.home() / ".cache" / "hart" / "ux-measure")
MARK = "ux_remote: result "
# why: ux_measure ends "not cached: ..." when it declines to cache a run; exit 0 there is not a lost result
NOT_CACHED = "ux_remote: not cached"
# why: the name comes from the box; only ux_measure's own cache names are written on the Mac
NAME = re.compile(r"ux(?:dark-|[2-6]?-)[0-9a-f]{12}-[0-9a-f]{10}\.json")
USAGE = (
    "Arguments after -- go to ux_measure.py. With --base, or --local, it runs on the Mac. Otherwise it goes through "
    "`capacity.py heavy --remote-ok`'s choice: a quiet Mac runs it here; a busy Mac, a free Windows slot and a "
    "checkout with no uncommitted or untracked files runs it on the box (win_run.sh) and writes the result JSON into "
    "the Mac's cache under the box's file name; else it runs on the Mac. The last line names the file. Exit: "
    "ux_measure.py's code, or 1 when the box run gave no result and did not end 'not cached'."
)


def has_base(args: Sequence[str]) -> bool:
    return any(a == "--base" or a.startswith("--base=") for a in args)


def run_measure(args: Sequence[str], python: str = sys.executable) -> int:
    return subprocess.run([python, MEASURE, *args], cwd=ROOT).returncode


def last_line(lines: Sequence[str]) -> str:
    return next((line for line in reversed(lines) if line.strip()), "")


def wrote_path(lines: Sequence[str]) -> Path | None:
    last = last_line(lines)
    return Path(last[len("wrote ") :].strip()) if last.startswith("wrote ") else None


def result_line(path: Path) -> str:
    packed = base64.b64encode(gzip.compress(path.read_bytes())).decode("ascii")
    return f"{MARK}{path.name} {packed}"


def run_here(args: Sequence[str], python: str = sys.executable) -> int:
    lines: list[str] = []
    with subprocess.Popen([python, MEASURE, *args], cwd=ROOT, stdout=subprocess.PIPE, text=True) as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
            lines.append(line.rstrip("\n"))
    code = proc.returncode
    path = wrote_path(lines)
    if path is not None and path.is_file():
        print(result_line(path), flush=True)
    elif last_line(lines).startswith("not cached"):
        print(NOT_CACHED, flush=True)
    return code


def save_result(line: str, cache: Path) -> Path:
    name, _, packed = line[len(MARK) :].partition(" ")
    if not NAME.fullmatch(name):
        raise ValueError(f"not a ux_measure result name: {name!r}")
    data = gzip.decompress(base64.b64decode(packed.strip(), validate=True))
    json.loads(data)
    cache.mkdir(parents=True, exist_ok=True)
    tmp = cache / f"{name}.tmp"
    tmp.write_bytes(data)
    out = cache / name
    tmp.replace(out)
    return out


def fetch_run(say: Callable[[str], None], cache: Path) -> Callable[[list[str]], int]:
    def run(argv: list[str]) -> int:
        result = ""
        with subprocess.Popen(argv, stdout=subprocess.PIPE, text=True) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                if line.startswith(MARK) or line.rstrip("\n") == NOT_CACHED:
                    result = line.rstrip("\n")
                elif line.startswith("wrote "):
                    # why: the box's path does not exist on the Mac; only the copy's "wrote" line names a file here
                    print(f"ux_remote: on the box, {line}", end="", flush=True)
                else:
                    print(line, end="", flush=True)
        return finish(proc.returncode, result, say, cache)

    return run


def finish(code: int, result: str, say: Callable[[str], None], cache: Path) -> int:
    if code == capacity.EXIT_BOX_DOWN:
        return code
    if result == NOT_CACHED:
        say("ux_remote: the Windows run cached no result (ux_measure: not cached); nothing copied")
        return code
    if not result:
        if code == 0:
            say("ux_remote: the Windows run exited 0 but sent no result; nothing copied")
            return 1
        say(f"ux_remote: the Windows run failed (exit {code}); no result copied")
        return code
    try:
        path = save_result(result, cache)
    # why: a cut line ends the gzip stream early (EOFError); a corrupt body fails in zlib (zlib.error)
    except (ValueError, OSError, EOFError, zlib.error) as err:
        say(f"ux_remote: the Windows result could not be written: {err}")
        return 1
    if code != 0:
        say(f"ux_remote: the Windows run exited {code}")
    print(f"wrote {path}", flush=True)
    return code


def slot_command(args: Sequence[str]) -> list[str]:
    # why: python3 by name, so on the box its own .venv Python runs it
    return ["python3", SCRIPT, "--here", "--", *args]


def route(
    args: Sequence[str],
    local: bool,
    say: Callable[[str], None],
    probes: capacity.HeavyProbes = capacity.HeavyProbes(),
    run: Callable[[list[str]], int] | None = None,
    on_mac: Callable[[Sequence[str]], int] = run_measure,
    cache: Path = CACHE,
) -> int:
    # why: a run on the Mac takes no heavy slot, as before this wrapper; only the choice of box is new
    if local or has_base(args):
        return on_mac(args)
    return capacity.run_heavy_or_remote(
        slot_command(args), say, probes, run=run or fetch_run(say, cache), local=lambda _cmd: on_mac(args)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="make ux-measure: on the Mac, or on the Windows box when the Mac is full, the result copied back.",
        epilog=USAGE,
    )
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--local", action="store_true", help="never send it to the Windows box")
    where.add_argument("--here", action="store_true", help="run now and print the result line (what the box runs)")
    parser.add_argument("measure_args", nargs=argparse.REMAINDER, metavar="-- ARGS")
    opts = parser.parse_args(argv)
    args = opts.measure_args[1:] if opts.measure_args[:1] == ["--"] else opts.measure_args
    if opts.here:
        return run_here(args)

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    return route(args, opts.local, say)


if __name__ == "__main__":
    sys.exit(main())
