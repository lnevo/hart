from __future__ import annotations

from collections.abc import Callable, Sequence

Hint = str | Callable[[Sequence[str]], str]


def verdict(found: Sequence[str], ok: str, hint: Hint = "") -> int:
    for line in found:
        print(f"FAIL {line}")
    if not found:
        print(ok)
        return 0
    note = hint(found) if callable(hint) else hint
    if note:
        print(note)
    return 1


def run(
    find: Callable[[], Sequence[str]], errors: type[Exception] | tuple[type[Exception], ...], ok: str, hint: Hint = ""
) -> int:
    try:
        found = find()
    except errors as err:
        print(f"FAIL {err}")
        return 1
    return verdict(found, ok, hint)
