from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

USAGE = "usage: jmri_cmd_stamp.py WRITER [IN [OUT]]   (IN default stdin, OUT default stdout; OUT may be IN)"
WRITER = re.compile(r"[a-z0-9][a-z0-9_.-]*")


def stamp(body: bytes, writer: str) -> bytes:
    if not WRITER.fullmatch(writer):
        raise ValueError(f"writer {writer!r} is not lower-case letters, digits, . _ -")
    return f"# hart-job writer={writer} sha256={hashlib.sha256(body).hexdigest()}\n".encode("ascii") + body


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 3:
        print(USAGE, file=sys.stderr)
        return 2
    writer, *paths = argv
    body = Path(paths[0]).read_bytes() if paths else sys.stdin.buffer.read()
    try:
        job = stamp(body, writer)
    except ValueError as e:
        print(f"jmri_cmd_stamp.py: {e}", file=sys.stderr)
        return 2
    if len(paths) == 2:
        Path(paths[1]).write_bytes(job)
    else:
        sys.stdout.buffer.write(job)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
