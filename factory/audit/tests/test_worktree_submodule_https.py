from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from worktrees_case import ROOT  # noqa: E402

sys.path.insert(0, str(ROOT / "factory/agent"))
import worktree_submodule as WS  # noqa: E402


class HttpsRewriteTest(unittest.TestCase):
    def test_git_reads_the_ssh_url_as_https(self):
        env = {**os.environ, **WS.https_rewrite(os.environ)}
        done = subprocess.run(
            ["git", "ls-remote", "--get-url", "git@github.com:lnevo/crew-call.git"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        self.assertEqual(done.stdout.strip(), "https://github.com/lnevo/crew-call.git")

    def test_the_submodule_call_gets_the_rewrite_and_never_prompts(self):
        seen = []

        def fake(cmd, **kw):
            seen.append(kw.get("env"))
            return subprocess.CompletedProcess(cmd, 1, "", "fatal: stop here")

        with mock.patch.object(WS.subprocess, "run", fake):
            WS.init_submodule(Path("/nowhere"), "external/x")
        env = seen[0]
        self.assertEqual(env["GIT_CONFIG_VALUE_%d" % (int(env["GIT_CONFIG_COUNT"]) - 1)], "git@github.com:")
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_an_existing_git_config_env_is_kept(self):
        out = WS.https_rewrite({"GIT_CONFIG_COUNT": "2"})
        self.assertEqual(out["GIT_CONFIG_COUNT"], "3")
        self.assertEqual(out["GIT_CONFIG_KEY_2"], "url.https://github.com/.insteadOf")
        self.assertEqual(set(out), {"GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_2", "GIT_CONFIG_VALUE_2"})


if __name__ == "__main__":
    unittest.main()
