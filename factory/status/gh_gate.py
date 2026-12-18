from __future__ import annotations

import os
import socket
import subprocess
from typing import Any

PROBE = ("api.github.com", 443)
PROBE_TIMEOUT = 3.0
# why: the texts gh prints when it never reached GitHub; a 4xx/5xx answer or a bad query is not an outage
OFFLINE = (
    "error connecting to",
    "i/o timeout",
    "dial tcp",
    "no such host",
    "connection refused",
    "network is unreachable",
    "tls handshake timeout",
    "connection reset",
)

# why: one verdict per process; each gh call otherwise waits out its own timeout (up to 90 s) and the build makes ~10
_state = {"down": ""}


class GitHubDown(subprocess.SubprocessError):
    pass


def down() -> str:
    return _state["down"]


def mark_down(why: str) -> None:
    _state["down"] = _state["down"] or why


def reset() -> None:
    _state["down"] = ""


def offline_text(text: str | bytes | None) -> bool:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    low = (text or "").lower()
    return any(s in low for s in OFFLINE)


def probe(
    target: tuple[str, int] = PROBE,
    timeout: float = PROBE_TIMEOUT,
    connect: Any = socket.create_connection,
) -> bool:
    # why: with a proxy set gh never connects to GitHub directly, so a direct connect proves nothing
    if any(os.environ.get(v) for v in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")):
        return True
    try:
        connect(target, timeout=timeout).close()
    except OSError as e:
        mark_down(f"{target[0]}:{target[1]} not reached in {timeout:g}s ({e})")
        return False
    return True


def run(cmd: Any, *args: Any, real: Any = None, **kw: Any) -> Any:
    # why: GitHubDown is a subprocess.SubprocessError, which every gh caller already catches
    real = real or subprocess.run
    is_gh = isinstance(cmd, (list, tuple)) and bool(cmd) and os.path.basename(str(cmd[0])) == "gh"
    if not is_gh:
        return real(cmd, *args, **kw)
    if _state["down"]:
        raise GitHubDown(f"GitHub not reached earlier in this run, gh not called: {_state['down']}")
    what = "gh " + " ".join(map(str, cmd[1:3]))
    try:
        done = real(cmd, *args, **kw)
    except subprocess.TimeoutExpired:
        mark_down(f"{what} timed out")
        raise
    except subprocess.CalledProcessError as e:
        if offline_text(e.stderr):
            mark_down(f"{what}: {str(e.stderr).strip()[:120]}")
        raise
    if getattr(done, "returncode", 0) != 0 and offline_text(getattr(done, "stderr", "")):
        mark_down(f"{what}: {str(done.stderr).strip()[:120]}")
    return done
