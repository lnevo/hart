from __future__ import annotations

import sys
from collections.abc import Callable, Sequence

Hint = str | Callable[[Sequence[str]], str]


def fail(message: str, code: int = 2, *, stdout: bool = False) -> int:
    print(message, file=sys.stdout if stdout else sys.stderr)
    return code


def verdict(found: Sequence[str], ok: str, *, prefix: str = "FAIL ", head: str = "", hint: Hint = "") -> int:
    if not found:
        if ok:
            print(ok)
        return 0
    if head:
        print(head)
    for line in found:
        print(f"{prefix}{line}")
    note = hint(found) if callable(hint) else hint
    if note:
        print(note)
    return 1


def run(
    find: Callable[[], Sequence[str]],
    errors: type[Exception] | tuple[type[Exception], ...],
    ok: str,
    *,
    hint: Hint = "",
) -> int:
    try:
        found = find()
    except errors as err:
        return fail(f"FAIL {err}", 1, stdout=True)
    return verdict(found, ok, hint=hint)
