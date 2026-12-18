"""Check out one submodule in a new worktree (factory/agent/worktrees.py new and submodules)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

# One git call in init_submodule may take this long (seconds); kept under the 120 s an agent's shell call allows.
SUBMODULE_TIMEOUT = 90


# why: .gitmodules keeps ssh URLs and an agent shell fails host key verification; https works as for origin


def https_rewrite(environ) -> dict:
    n = int(environ.get("GIT_CONFIG_COUNT") or 0)
    return {
        "GIT_CONFIG_COUNT": str(n + 1),
        f"GIT_CONFIG_KEY_{n}": "url.https://github.com/.insteadOf",
        f"GIT_CONFIG_VALUE_{n}": "git@github.com:",
    }


def init_submodule(path: Path, rel: str, main: Path | None = None) -> str:
    """Check out the submodule at rel in the worktree at path; return why it failed, or "" when it worked.

    The clone borrows objects from the main checkout's copy of the submodule when there is one, then copies them
    in and drops the link (what git clone --dissociate does), so only missing commits come over the network and
    the worktree does not depend on the main checkout afterwards. Git never prompts: no terminal, ssh in batch mode.
    """
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes",
        **https_rewrite(os.environ),
    }
    cmd = ["git", "-C", str(path), "submodule", "update", "--init", "-q"]
    if main is not None and (main / rel / ".git").exists():
        cmd += ["--reference", str(main / rel)]
    try:
        done = subprocess.run([*cmd, "--", rel], capture_output=True, text=True, timeout=SUBMODULE_TIMEOUT, env=env)
        if done.returncode != 0:
            lines = done.stderr.strip().splitlines()
            causes = [ln for ln in lines if ln.lower().startswith(("fatal:", "error:"))]
            return (causes or lines or ["git failed"])[0]
        sub = path / rel
        found = subprocess.run(
            ["git", "-C", str(sub), "rev-parse", "--absolute-git-dir"], capture_output=True, text=True, timeout=60
        )
        if found.returncode != 0:
            return f"checked out, but its git folder cannot be read: {found.stderr.strip()[:200]}"
        gitdir = Path(found.stdout.strip())
        alternates = gitdir / "objects/info/alternates"
        if alternates.exists():
            done = subprocess.run(
                ["git", "-C", str(sub), "repack", "-a", "-d", "-q"],
                capture_output=True,
                text=True,
                timeout=SUBMODULE_TIMEOUT,
            )
            if done.returncode != 0:
                return f"checked out, but copying the borrowed objects failed: {done.stderr.strip()[:200]}"
            alternates.unlink()
    except subprocess.TimeoutExpired:
        return f"timed out after {SUBMODULE_TIMEOUT} s"
    except OSError as e:
        return f"could not run git: {e}"
    return ""
