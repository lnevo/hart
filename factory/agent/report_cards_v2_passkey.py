"""Passkey sign-in security measures: wiki/projects/process-followups.md F23, ADR-045."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

SITE = "https://www.hartrailroad.com"
AUTH = "https://auth.hartrailroad.com"
GUARDED = ("/status/", "/remote/admin/", "/sessions/admin/")
TIMEOUT = 15

# why: a Fetch returns (status, Location header, body) and raises OSError when there is no answer, so tests fake it
Fetch = Callable[[str], tuple[int, str, str]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object, **_kw: object) -> None:
        return None


def fetch(url: str) -> tuple[int, str, str]:
    if not url.startswith((SITE + "/", AUTH + "/")):
        raise OSError(f"not a public hostname of this site: {url[:60]}")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, method="GET"), timeout=TIMEOUT) as r:  # noqa: S310
            return r.status, r.headers.get("Location", ""), r.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get("Location", ""), err.read(200_000).decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError) as err:
        raise OSError(str(err)) from err


def hands_over(location: str) -> bool:
    # why: the same test as the portal deploy guard (www/scripts/deploy_hartrailroad.sh --portal)
    return location.startswith(f"{SITE}/oauth2/start?")


def authorize_ok(location: str) -> bool:
    if not location.startswith(f"{AUTH}/authorize?"):
        return False
    query = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)
    return (
        bool(query.get("client_id"))
        and bool(query.get("code_challenge"))
        and query.get("code_challenge_method") == ["S256"]
    )


def check_guarded_pages(get: Fetch) -> tuple[bool, str]:
    for path in GUARDED:
        code, where, _ = get(SITE + path)
        if code != 302 or not hands_over(where):
            return False, f"{path} answered {code}, not a hand-over to the login"
    return True, ""


def check_authorize(get: Fetch) -> tuple[bool, str]:
    code, where, _ = get(SITE + GUARDED[0])
    if code != 302 or not hands_over(where):
        return False, "no hand-over to start from"
    code, where, _ = get(where)
    if code != 302 or not authorize_ok(where):
        return False, f"/oauth2/start answered {code}, not an authorize hand-over with client_id and S256 PKCE"
    return True, ""


def check_discovery(get: Fetch) -> tuple[bool, str]:
    code, _, body = get(f"{AUTH}/.well-known/openid-configuration")
    if code != 200:
        return False, f"the discovery document answered {code}"
    try:
        doc = json.loads(body)
    except ValueError:
        return False, "the discovery document is not JSON"
    if not isinstance(doc, dict) or doc.get("issuer") != AUTH:
        return False, "the issuer is not the auth host"
    if "S256" not in (doc.get("code_challenge_methods_supported") or []):
        return False, "S256 is not among the code challenge methods"
    return True, ""


def check_device_login(get: Fetch) -> tuple[bool, str]:
    code, where, _ = get(f"{SITE}/device-login/")
    if code != 302 or urllib.parse.urlparse(where).path != "/status/":
        return False, f"/device-login/ answered {code}, not a redirect to /status/"
    code, _, _ = get(f"{SITE}/device-login/device.php")
    if code == 200:
        return False, "/device-login/device.php answered 200"
    return True, ""


def check_whoami(get: Fetch) -> tuple[bool, str]:
    code, _, body = get(f"{SITE}/sessions/api.php?a=whoami")
    try:
        doc = json.loads(body) if code == 200 else None
    except ValueError:
        doc = None
    if code != 200 or not isinstance(doc, dict) or doc.get("admin") is not False:
        return False, f"whoami answered {code} without admin:false"
    return True, ""


HTTP_CHECKS: tuple[tuple[str, Callable[[Fetch], tuple[bool, str]]], ...] = (
    ("guarded_pages_hand_over", check_guarded_pages),
    ("authorize_uses_pkce", check_authorize),
    ("discovery_lists_s256", check_discovery),
    ("device_login_closed", check_device_login),
    ("whoami_not_admin", check_whoami),
)


def http_checks(get: Fetch = fetch) -> dict[str, float]:
    failed: list[str] = []
    unmeasured: list[str] = []
    for name, check in HTTP_CHECKS:
        try:
            ok, why = check(get)
        except OSError as err:
            unmeasured.append(f"{name} ({str(err)[-120:]})")
            continue
        if not ok:
            failed.append(f"{name}: {why}")
    if failed:
        print(f"passkey_checks_failed: failed: {'; '.join(failed)}", file=sys.stderr)
    if unmeasured:
        print(f"passkey_checks_failed: could not measure: {'; '.join(unmeasured)}", file=sys.stderr)
        return {}
    return {"passkey_checks_failed": len(failed)}


# why: a key with one of these names in the crew-call config would hold a credential or a way past the login
CONFIG = "ops/crew-call/config.json"
CONFIG_KEYS = re.compile(r"admin_auth|secret", re.IGNORECASE)
# why: git grep -E on macOS uses the system POSIX regex, which has no \b; the class edges work on both
HEX = r"(^|[^0-9a-f])[0-9a-f]{64}([^0-9a-f]|$)"
HEX_SECRET = rf"(secret.{{0,40}}{HEX}|{HEX}.{{0,40}}secret)"
FASTCGI = r"fastcgi_param[[:space:]]+[A-Za-z0-9_]*_SECRET"
PROXY_SECRET = r"cookie[_-]secret|client[_-]secret"


def config_keys(node: object) -> list[str]:
    if isinstance(node, dict):
        return [k for k in node if CONFIG_KEYS.search(str(k))] + [k for v in node.values() for k in config_keys(v)]
    if isinstance(node, list):
        return [k for v in node for k in config_keys(v)]
    return []


def grep_hits(root: Path, pattern: str, *paths: str) -> list[str] | None:
    done = subprocess.run(
        ["git", "grep", "-I", "-l", "-i", "-E", "-e", pattern, "--", *paths],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode not in (0, 1):
        return None
    return done.stdout.split()


def repo_checks(root: Path) -> dict[str, float]:
    failed: list[str] = []
    try:
        bad = config_keys(json.loads((root / CONFIG).read_text(encoding="utf-8")))
    except (OSError, ValueError) as err:
        print(f"passkey_repo_checks_failed: could not measure: {CONFIG}: {err}", file=sys.stderr)
        return {}
    if bad:
        failed.append(f"{CONFIG} has the keys {', '.join(sorted(bad))}")
    for name, pattern, paths in (
        ("secret_hex_in_tracked_files", HEX_SECRET, ()),
        ("fastcgi_secret_param", FASTCGI, ()),
        ("proxy_secret_in_www_or_ops", PROXY_SECRET, ("www", "ops")),
    ):
        hits = grep_hits(root, pattern, *paths)
        if hits is None:
            print(f"passkey_repo_checks_failed: could not measure: git grep for {name} did not run", file=sys.stderr)
            return {}
        if hits:
            failed.append(f"{name}: {', '.join(hits[:3])}")
    if failed:
        print(f"passkey_repo_checks_failed: failed: {'; '.join(failed)}", file=sys.stderr)
    return {"passkey_repo_checks_failed": len(failed)}
