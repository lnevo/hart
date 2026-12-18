#!/usr/bin/env hart-python
from __future__ import annotations

import json
import sys
from typing import Any

# why: prints a tty's iTerm2 screen as [char, faint] cells for clear_session; needs the Python API, never types


def cells(line: Any, width: int) -> list[list[Any]]:
    out: list[list[Any]] = []
    for x in range(width):
        # why: past the written cells string_at raises IndexError and style_at gives None; both mean a blank cell
        try:
            got = line.string_at(x)
        except IndexError:
            got = ""
        style = line.style_at(x)
        out.append([got or " ", bool(style is not None and style.faint)])
    return out


async def read_screen(connection: Any, tty: str) -> list[list[list[Any]]]:
    import iterm2  # why: only present where the Python API is installed

    app = await iterm2.async_get_app(connection)
    for window in app.terminal_windows:
        for tab in window.tabs:
            for session in tab.sessions:
                if await session.async_get_variable("tty") != tty:
                    continue
                screen = await session.async_get_screen_contents()
                # why: line strings drop trailing blanks and wide characters take two cells
                width = 2 * max((len(screen.line(i).string) for i in range(screen.number_of_lines)), default=1)
                return [cells(screen.line(i), width) for i in range(screen.number_of_lines)]
    raise LookupError(f"no iTerm2 session has tty {tty}")


def main(argv: list[str]) -> int:
    try:
        import iterm2

        result: list[list[list[Any]]] = []

        async def run(connection: Any) -> None:
            result.extend(await read_screen(connection, argv[1]))

        iterm2.run_until_complete(run, retry=False)
        print(json.dumps(result))
        return 0
    except (
        ImportError,
        LookupError,
        OSError,
        AttributeError,
        RuntimeError,
        TypeError,
        IndexError,
        ValueError,
    ) as err:  # why: no style data
        print(f"{type(err).__name__}: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
