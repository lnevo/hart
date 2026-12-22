"""Deploy gate decisions as bash functions with table cases (inputs -> verdict); docs/hosts/DEPLOY.md, ruling R1."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests", "tools/hosts/deploy")
    import small_tree
    from ci_pass import NOT_BLOCKING
    from git_env import git_env


class GateFunctionCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tree = small_tree.get()
        small_tree.check_unchanged(self, self.tree)
        self.env = dict(git_env(), HOME=str(self.tmp), HART_ENV_FILE=str(self.tmp / "none"), HART_EVENTS_DIR="off")

    def call(self, snippet: str, **env: str) -> subprocess.CompletedProcess:
        deploy = self.tree / "tools/hosts/deploy"
        script = f'source "{deploy}/common.sh"; source "{deploy}/gate_ci.sh"\n{snippet}'
        return subprocess.run(
            ["bash", "-c", script],
            cwd=self.tree,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=60,
        )


class CiAnswer(NamedTuple):
    pi: int
    win: int
    dry: int
    rc: int
    out: str


class CiQuestions(GateFunctionCase):
    COMMIT = "c" * 40

    def ask(self, function: str, a: CiAnswer) -> tuple[subprocess.CompletedProcess, list[str]]:
        log = self.tmp / "py.log"
        log.unlink(missing_ok=True)
        stub = self.tmp / "py"
        stub.write_text(f'#!/bin/bash\necho "$*" >>"{log}"\nprintf "%s" "$OUT"\nexit "$RC"\n', encoding="utf-8")
        stub.chmod(0o755)
        snippet = (
            f'PY="{stub}"; DO_PI={a.pi}; DO_WIN={a.win}; DRY_RUN={a.dry}; DEPLOY_COMMIT={self.COMMIT}\n'
            f'rc=0; {function} || rc=$?; echo "rc=$rc"'
        )
        done = self.call(snippet, OUT=a.out, RC=str(a.rc))
        asked = log.read_text().splitlines() if log.exists() else []
        return done, asked

    def test_only_exit_4_stops_and_a_real_host_deploy_waits(self) -> None:
        red = "STOP: main is red: the push run ended failure"
        unread = "exited {rc} without its verdict (see any error above); " + NOT_BLOCKING
        wait, once = "ci_wait.py", "ci_pass.py --main-red"
        # why: D1222-9584, a real deploy to either host waits for main's run; a dry run asks once
        cases = [
            (CiAnswer(1, 1, 0, 4, red), 1, wait, [], red),
            (CiAnswer(0, 1, 0, 4, red), 1, wait, [], red),
            (CiAnswer(1, 0, 0, 4, red), 1, wait, [], red),
            (CiAnswer(1, 1, 1, 4, red), 1, once, [], red),
            (CiAnswer(1, 1, 0, 0, "main red check: passed"), 0, wait, ["main red check: passed"], ""),
            (CiAnswer(1, 1, 1, 0, "main red check: passed"), 0, once, ["main red check: passed"], ""),
            (CiAnswer(1, 0, 0, 1, ""), 0, wait, [f"main red check: {wait} " + unread.format(rc=1)], ""),
            (CiAnswer(0, 1, 0, 0, ""), 0, wait, [f"main red check: {wait} " + unread.format(rc=0)], ""),
            (CiAnswer(0, 1, 1, 1, "half"), 0, once, ["half", f"main red check: {once} " + unread.format(rc=1)], ""),
        ]
        for answer, rc, check, lines, err in cases:
            with self.subTest(answer=answer):
                done, asked = self.ask("main_not_red", answer)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual([*lines, f"rc={rc}"], done.stdout.splitlines())
                self.assertEqual(err, done.stderr.strip())
                self.assertEqual(1, len(asked), asked)
                self.assertTrue(asked[0].endswith(f"/{check} --commit {self.COMMIT}"), asked)

    def test_only_a_real_host_deploy_asks_whether_ci_covers_g3_and_g4(self) -> None:
        skip = "skipped G4: CI full pass for cccccccccccc"
        no_ask = "ran G4: a dry run, a staging run or the Mac alone does not ask CI"
        cases = [
            (CiAnswer(0, 0, 0, 0, skip), 1, no_ask, False),
            (CiAnswer(1, 1, 1, 0, skip), 1, no_ask, False),
            (CiAnswer(0, 1, 1, 0, skip), 1, no_ask, False),
            (CiAnswer(1, 1, 0, 0, skip), 0, skip, True),
            (CiAnswer(0, 1, 0, 0, skip), 0, skip, True),
            (CiAnswer(1, 0, 0, 1, "ran G4: no CI pass for x"), 1, "ran G4: no CI pass for x", True),
            (CiAnswer(1, 1, 0, 1, ""), 1, "ran G4: the CI pass check said no and gave no reason (exit 1)", True),
            (CiAnswer(1, 1, 0, 3, ""), 1, "ran G4: the CI pass check said no and gave no reason (exit 3)", True),
            (CiAnswer(1, 1, 0, 7, ""), 1, "ran G4: the CI pass check failed (exit 7)", True),
            (CiAnswer(1, 1, 0, 7, "half"), 1, "ran G4: the CI pass check failed (exit 7): half", True),
        ]
        for answer, rc, line, asks in cases:
            with self.subTest(answer=answer):
                done, asked = self.ask("g4_covered_by_ci", answer)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual([line, f"rc={rc}"], done.stdout.splitlines())
                want = [f"/ci_pass.py --commit {self.COMMIT}"] if asks else []
                self.assertEqual(want, [a[a.rindex("/") :] for a in asked])


class OnMain(GateFunctionCase):
    def commit_tree(self, *parent: str) -> str:
        env = dict(git_env(), GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        args = ["-p", parent[0]] if parent else []
        return subprocess.run(
            ["git", "-C", str(self.tree), "commit-tree", "HEAD^{tree}", *args, "-m", "a main HEAD is not on"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def test_only_origin_main_itself_ships_unless_overridden_or_a_redeploy(self) -> None:
        head = small_tree.git(self.tree, "rev-parse", "HEAD")
        off_main = self.commit_tree()
        newer = self.commit_tree("HEAD")
        cases = [
            (head, {}, 0, ""),
            (off_main, {}, 1, f"STOP: {head[:12]} (main) is not on origin/main."),
            (off_main, {}, 1, "or HART_ALLOW_UNMERGED=1 to deploy it anyway"),
            (newer, {}, 1, f"is behind origin/main {newer[:12]}"),
            (newer, {}, 1, "roll back on purpose with tools/hosts/redeploy_commit.sh"),
            ("refs/remotes/nowhere/main", {}, 1, f"STOP: no refs/remotes/nowhere/main here to check {head[:12]}"),
            (off_main, {"HART_ALLOW_UNMERGED": "1"}, 0, f"HART_ALLOW_UNMERGED=1: deploying {head[:12]} (main)"),
            (off_main, {"HART_REDEPLOY_FROM": "0" * 40}, 0, ""),
        ]
        for ref, extra, rc, text in cases:
            with self.subTest(ref=ref, extra=extra, text=text):
                done = self.call("DEPLOY_BRANCH=main; check_on_main", HART_MAIN_REF=ref, **extra)
                self.assertEqual(rc, done.returncode, done.stderr)
                self.assertEqual("", done.stdout)
                if text:
                    self.assertIn(text, done.stderr)
                else:
                    self.assertEqual("", done.stderr)


class Unpulled(NamedTuple):
    words: str
    discard: str = "0"
    no_autopull: str = "1"
    redeploy: str = ""
    detached: str = "0"


class PiUnpulled(GateFunctionCase):
    OPS = (
        "STOP: the Pi's Operations Pro files changed since the last deploy or pull. Run make ops-pull and commit first."
    )
    STORE = "STOP: the Pi's tables.xml changed since the last deploy (a PanelPro Store). Run make tables-pull-pi"
    ROSTER = "STOP: the Pi's DecoderPro roster changed since the last deploy"
    ANYWAY = "HART_DISCARD_PI_CHANGES=1 replaces them anyway."
    FAILED = "STOP: could not check the Pi for unpulled changes. HART_DISCARD_PI_CHANGES=1 deploys without the check."

    def check(self, u: Unpulled) -> subprocess.CompletedProcess:
        # why: WORDS=fail is the check that could not run (ssh's 255); pi_stop's PanelPro restart is end to end
        snippet = (
            'pi_unpulled_words() { echo asked >>"$HOME/asked"; [[ "$WORDS" != fail ]] || return 255; printf "%b" "$WORDS"; }\n'
            'pi_stop() { printf "%s" "$1" >&2; exit 1; }\n'
            'autopull_pi_changes() { printf "autopull %s\\n" "$1" | tr "\\n" " "; exit 1; }\n'
            "check_pi_unpulled; echo passed"
        )
        return self.call(
            snippet,
            WORDS=u.words,
            HART_DISCARD_PI_CHANGES=u.discard,
            HART_NO_AUTOPULL=u.no_autopull,
            HART_REDEPLOY_FROM=u.redeploy,
            HART_AUTOPULL_DETACHED=u.detached,
        )

    def test_each_change_is_named_and_the_gate_pulls_only_into_an_attached_checkout(self) -> None:
        cases = [
            (Unpulled(""), "passed", (), (self.OPS,)),
            (Unpulled("fail"), "", (self.FAILED,), (self.ANYWAY,)),
            (Unpulled("ops"), "", (self.OPS, self.ANYWAY), (self.STORE, self.ROSTER)),
            (Unpulled("tables"), "", (self.STORE, self.ANYWAY), (self.OPS, self.ROSTER)),
            (Unpulled("roster"), "", (self.ROSTER, self.ANYWAY), (self.OPS, self.STORE)),
            (Unpulled("ops\\ntables"), "", (self.OPS, self.STORE, self.ANYWAY), (self.ROSTER,)),
            (Unpulled("ops\\ntables", no_autopull="0"), "autopull ops tables", (), (self.OPS,)),
            (Unpulled("ops\\ntables", no_autopull="0", redeploy="0123abc"), "", (self.OPS, self.STORE), ()),
            (Unpulled("ops", no_autopull="0", detached="1"), "", (self.OPS,), ()),
        ]
        for u, out, holds, lacks in cases:
            with self.subTest(inputs=u):
                done = self.check(u)
                self.assertEqual(0 if out == "passed" else 1, done.returncode, done.stderr)
                self.assertEqual(out, done.stdout.strip())
                for text in holds:
                    self.assertIn(text, done.stderr)
                for text in lacks:
                    self.assertNotIn(text, done.stderr)
                (self.tmp / "asked").unlink()

    def test_a_pi_that_does_not_answer_stops_with_nothing_pulled(self) -> None:
        # why: R1; the real pi_unpulled_words runs, only its ssh to the Pi fails as an unreachable Pi does (255)
        snippet = (
            'ssh_pi() { echo "ssh $*" >>"$HOME/asked"; cat >/dev/null; return 255; }\n'
            'pi_stop() { printf "%s" "$1" >&2; exit 1; }\n'
            'autopull_pi_changes() { echo "autopull $1"; exit 1; }\n'
            "check_pi_unpulled; echo passed"
        )
        done = self.call(snippet, HART_NO_AUTOPULL="0", HART_AUTOPULL_DETACHED="0")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertEqual(self.FAILED, done.stderr.strip())
        self.assertNotIn("autopull", done.stdout)
        self.assertNotIn("passed", done.stdout)
        self.assertIn("ssh bash -s -- '", (self.tmp / "asked").read_text(), "the real check did not ask the Pi")

    def test_discarding_skips_the_question(self) -> None:
        for words in ("ops\\ntables\\nroster", "fail"):
            with self.subTest(words=words):
                done = self.check(Unpulled(words, discard="1", no_autopull="0"))
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual("passed", done.stdout.strip())
                self.assertFalse((self.tmp / "asked").exists(), "the Pi was asked although its changes are discarded")


if __name__ == "__main__":
    unittest.main()
