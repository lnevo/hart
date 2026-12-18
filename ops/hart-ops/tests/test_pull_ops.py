"""pull_ops.sh copies the six Operations files as one set: a failed download leaves the checkout as it was."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "ops/hart-ops/bin/pull_ops.sh"
FILES = (
    "Operations.xml",
    "OperationsCarRoster.xml",
    "OperationsEngineRoster.xml",
    "OperationsLocationRoster.xml",
    "OperationsRouteRoster.xml",
    "OperationsTrainRoster.xml",
)


class PullOpsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        script = self.repo / "ops/hart-ops/bin/pull_ops.sh"
        script.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, script)
        loader = self.repo / "tools/env/load_env.sh"
        loader.parent.mkdir(parents=True)
        loader.write_text("HART_PI_SSH=pi.example.invalid\nHART_PI_USERFILES=/uf\n", encoding="utf-8")
        self.dest = self.repo / "jmri/layouts/hart/operations"
        self.dest.mkdir(parents=True)
        for name in FILES:
            (self.dest / name).write_text(f"repo {name}")
        for args in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "x")):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "ssh").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        self.set_scp(fail_on="")
        (self.bin / "ssh").chmod(0o755)

    def set_scp(self, fail_on: str) -> None:
        scp = self.bin / "scp"
        scp.write_text(
            '#!/bin/bash\nsrc="${@: -2:1}"\n'
            f'[[ -z "{fail_on}" || "$src" != *"{fail_on}" ]] || exit 1\n'
            'echo "pi $(basename "$src")" >"${@: -1}"\n',
            encoding="utf-8",
        )
        scp.chmod(0o755)

    def pull(self) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        return subprocess.run(
            ["bash", str(self.repo / "ops/hart-ops/bin/pull_ops.sh")], env=env, capture_output=True, text=True, timeout=60
        )

    def held(self) -> dict[str, str]:
        return {n: (self.dest / n).read_text() for n in FILES}

    def test_a_failed_download_midway_leaves_the_checkout_unchanged_and_retryable(self) -> None:
        self.set_scp(fail_on="OperationsLocationRoster.xml")
        done = self.pull()
        self.assertNotEqual(0, done.returncode)
        self.assertEqual({n: f"repo {n}" for n in FILES}, self.held())
        self.set_scp(fail_on="")
        done = self.pull()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual({n: f"pi {n}\n" for n in FILES}, self.held())


if __name__ == "__main__":
    unittest.main()
