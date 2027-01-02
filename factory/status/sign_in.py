"""Whether Pocket ID answers and the private pages stay locked, asked from outside with no cookie (headquarters.json)."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

SITE = "https://www.hartrailroad.com"
ISSUER = "https://auth.hartrailroad.com"
TIMEOUT_S = 5
# why: one page of each kind the server guards by its own rule: pages, their scripts and data, the feeds, PHP
LOCKED = (
    "/admin/", "/admin/super/", "/admin/eng/", "/admin/signals/", "/admin/rules/", "/admin/ops/", "/admin/vpn/",
    "/admin/admin-shell.css", "/admin/data/rulings.json", "/admin/api/decisions.php", "/status/",
    "/admin/data/work-light.json", "/sessions/admin/", "/sessions/api.php?a=sessions",
)  # fmt: skip

Reply = tuple[int, str, bytes]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kw: Any) -> None:
        return None


def ask(url: str) -> Reply | None:
    """Status, Location and body of one signed-out GET; None when nothing answered."""
    try:
        with urllib.request.build_opener(NoRedirect).open(url, timeout=TIMEOUT_S) as got:
            return got.status, "", got.read(100_000)
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get("Location") or "", b""
    except (OSError, http.client.HTTPException):
        return None


def locked(reply: Reply) -> bool:
    code, where, _body = reply
    return code in (401, 403) or (code == 302 and where.startswith((f"{SITE}/oauth2/", "/oauth2/", f"{ISSUER}/")))


def pocket_id_up(reply: Reply | None) -> bool:
    try:
        return reply is not None and reply[0] == 200 and json.loads(reply[2])["issuer"].rstrip("/") == ISSUER
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def read(get: Callable[[str], Reply | None] = ask) -> dict[str, Any] | None:
    """None when neither host answers: the Mac is then likelier offline than both are down."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        issuer = pool.submit(get, f"{ISSUER}/.well-known/openid-configuration")
        pages = dict(zip(LOCKED, pool.map(lambda p: get(SITE + p), LOCKED), strict=True))
    if issuer.result() is None and not any(pages.values()):
        return None
    answered = {p: r for p, r in pages.items() if r is not None and r[0] < 500 and r[0] != 404}
    return {
        "up": pocket_id_up(issuer.result()),
        "locked": sum(locked(r) for r in answered.values()),
        "open": [p for p, r in answered.items() if not locked(r)],
        "unread": [p for p in LOCKED if p not in answered],
    }
