# why: macOS takes about 0.15 s to start a script file it has not started before, and 4 ms for a known one. Every
# why: stand-in is a link to one launcher per process, which runs the text beside it. Not a test file: it holds no tests.

from __future__ import annotations

import atexit
import functools
import shutil
import tempfile
from pathlib import Path

LAUNCHER = """#!/bin/bash
read -r _line <"$0.src"
case $_line in
"#!/bin/sh" | "#!/bin/bash") . "$0.src" ;;
"#!"*) exec ${_line#??} "$0.src" "$@" ;;
*) echo "$0.src: no #! line" >&2; exit 126 ;;
esac
"""


@functools.cache
def launcher() -> Path:
    folder = Path(tempfile.mkdtemp(prefix="hart-stand-in-"))
    atexit.register(shutil.rmtree, folder, True)
    path = folder / "launcher"
    path.write_text(LAUNCHER, encoding="utf-8")
    path.chmod(0o555)  # why: a test that writes to a stand-in's own path fails instead of changing them all
    return path


def stand_in(path: Path, text: str) -> Path:
    if not text.startswith("#!"):
        raise ValueError(f"{path}: a stand-in starts with a #! line")
    source(path).write_text(text, encoding="utf-8")
    path.unlink(missing_ok=True)
    path.symlink_to(launcher())
    return path


def source(path: Path) -> Path:
    return path.with_name(f"{path.name}.src")
