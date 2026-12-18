"""The subagent guard allows and stops the commands it promises to (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env, run  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
GUARD = load(SUBAGENT_GUARD, "hart_subagent_guard_inproc")


def problem(command: str) -> str:
    # why: the in-process verdict sees the PATH and CLAUDE_PROJECT_DIR that run() gives a started hook
    with mock_env(CLAUDE_PROJECT_DIR=str(ROOT), PATH=GIT_ONLY_PATH):
        return GUARD.problem(command, str(ROOT))


def start(command: str) -> int:
    return run(SUBAGENT_GUARD, command, str(ROOT)).returncode


class SubagentGuard(unittest.TestCase):
    def test_make_ready_is_the_one_way_to_ship(self) -> None:
        self.assertEqual(start("make ready TITLE='fix: x' BODY_FILE=/tmp/b.md"), 0)
        self.assertEqual(start("git commit -m x"), 2)
        for command in (
            'make ready FILES="a.py b.md" MSG="fix(x): git commit wording"',
            "make ready FILES=a.py MSG=m TITLE=t BODY_FILE=/tmp/body.md",
            "make ready MSG='fix: deploy-layout docs' 2>&1",
            "python3 factory/agent/ready.py --files a.py --msg 'fix: git push text'",
            "python3 ./factory/agent/ready.py --help",
            "make ready TITLE=t TOPIC=second NEW_PR=1 BODY_FILE=/tmp/b.md",
            "python3 factory/agent/ready.py --topic second --new-pr --body b",
            "make ready TITLE='fix: x' BODY_FILE=/tmp/b.md",
            "make ready TITLE='fix: x' TOPIC=x BODY_FILE=/tmp/b.md > /tmp/ready.log 2>&1",
            "make ready FILES=a.py MSG='fix: x\n\nWhy.\n\nCo-Authored-By: C <c@example.invalid>' "
            "BODY_FILE=/tmp/b.md BRANCH=agent/claude/x 2>&1 | tail -20",
            "cd /tmp/wt && make ready TITLE=t BODY_FILE=/tmp/b.md >> /tmp/r.log",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")
        for command in (
            "git commit -m x",
            "git add a.py",
            "git push -u origin HEAD",
            "gh pr create --fill",
            "gh pr merge 5",
            "gh pr merge 5 --merge --auto",
            "make deploy-layout",
            "make ready && git push origin main",
            "make ready; gh pr merge 5",
            "make ready deploy-layout",
            "make ready redeploy",
            "make -C /tmp ready",
            "make ready CMD=x",
            "make ready MAKEFLAGS=-n",
            "HART_READY_ATTRIBUTION=/tmp/x make ready",
            "env FOO=1 make ready",
            "SCHEMATIC_PLUGIN=/x make ready TITLE=t",
            "make ready ready",
            "make ready TITLE=t > /tmp/r.log && git push origin HEAD",
            "make ready < /tmp/x deploy-layout",
            "python3 factory/agent/ready.py --force",
            "make ready TITLE=t > .claude/hooks/edit_guard.py",
            "make ready TITLE=t >> ~/.zshrc",
            "make ready TITLE=t 2> x",
            "git push --force origin HEAD",
            "git push origin HEAD:main",
            "./tools/hosts/sync_hart_package.sh --pi --win",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")

    def test_make_sync_main_passes_in_its_own_forms_only(self) -> None:
        self.assertEqual(start("make sync-main"), 0)
        self.assertEqual(start("git merge origin/main"), 2)
        for command in (
            "make sync-main",
            "make sync-main CONTINUE=1",
            "make sync-main ABORT=1",
            "python3 factory/agent/sync_main.py",
            "python3 factory/agent/sync_main.py --continue",
            "python3 ./factory/agent/sync_main.py --abort",
            "make sync-main 2>&1",
            "make sync-main && make ready FILES=a.py MSG=m",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")
        for command in (
            "git merge origin/main",
            "git merge --continue",
            "git merge --abort",
            "make sync-main CONTINUE=1 ABORT=1",
            "make sync-main FOO=1",
            "make sync-main CONTINUE=yes",
            "make -C /tmp sync-main",
            "make sync-main deploy-layout",
            "make sync-main sync-main",
            "make sync-main ready",
            "GIT_DIR=/tmp/x make sync-main",
            "env A=1 make sync-main",
            "python3 factory/agent/sync_main.py --continue --abort",
            "python3 factory/agent/sync_main.py -X theirs",
            "python3 factory/agent/sync_main.py origin/x",
            "make sync-main; git push origin HEAD",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")

    def test_a_worktree_from_before_the_factory_move_runs_the_same_forms_from_tools_agent(self) -> None:
        # why: W5 moved ready.py, bgjob.py and sync_main.py to factory/agent; an older worktree runs them from tools/
        self.assertEqual(start("python3 tools/agent/sync_main.py --continue"), 0)
        self.assertEqual(start("python3 tools/agent/ready.py --force"), 2)
        for command in (
            "python3 tools/agent/ready.py --files a.py --msg m",
            "python3 tools/agent/bgjob.py start ready --title t",
            "python3 tools/agent/sync_main.py --continue",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")
        for command in (
            "python3 tools/agent/ready.py --force",
            "python3 tools/agent/bgjob.py start deploy",
            "python3 tools/agent/sync_main.py -X theirs",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")

    def test_make_ready_values_that_make_would_expand_are_blocked(self) -> None:
        self.assertEqual(start("make ready FILES=x MSG='fix: costs $5' BRANCH=agent/claude/topic"), 0)
        self.assertEqual(start("make ready FILES=x TITLE='${HOME}'"), 2)
        for command in (
            "make ready FILES=x MSG='$(shell git push --force origin HEAD:main)'",
            'make ready FILES=x MSG="$(shell ssh pi true)"',
            "make ready FILES=x TITLE='${HOME}'",
            'make ready FILES=x MSG="a" BODY="`id`"',
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in (
            "make ready FILES=x MSG='fix: costs $5' BRANCH=agent/claude/topic",
            "make ready TITLE='fix: `make land` waits' BODY_FILE=/tmp/b.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_review_fixes_on_an_open_pr_go_through_make_ready_only(self) -> None:
        # the new description and a commit message of more than one line go in files; ready.py runs gh pr edit
        self.assertEqual(start("make ready FILES=a.py MSG=m BODY_FILE=/tmp/body.md REPLACE_BODY=1"), 0)
        self.assertEqual(start("gh pr edit 7 --title x"), 2)
        for command in (
            "make ready FILES=a.py MSG_FILE=/tmp/msg.md BODY_FILE=/tmp/body.md",
            "make ready FILES=a.py MSG=m BODY_FILE=/tmp/body.md REMOTE=1",
            "make ready FILES=a.py MSG=m BODY_FILE=/tmp/body.md REPLACE_BODY=1",
            "python3 factory/agent/ready.py --files a.py --msg-file /tmp/msg.md --body-file /tmp/body.md",
            "python3 factory/agent/ready.py --files a.py --msg m --remote --replace-body",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")
        for command in (
            "gh pr edit 7 --body-file /tmp/body.md",
            "gh pr edit --body x",
            "gh pr edit 7 --title x",
            "make ready BODY_FILE=/tmp/b.md && gh pr edit 7 --body-file b.md",
            "make ready FILES=x MSG_FILE='$(shell gh pr edit 7)'",
            "make ready FILES=x TRAILERS=/tmp/t.json",
            "python3 factory/agent/ready.py --msg-file m.md --gh-args edit",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")

    def test_heredoc_code_fed_to_an_interpreter_is_read(self) -> None:
        self.assertEqual(start("python3 - <<'EOF'\nprint(open('a.txt').read())\nEOF"), 0)
        self.assertEqual(start("python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['git', 'push'])\nEOF"), 2)
        for command in (
            "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['git', 'push'])\nEOF",
            "python3 <<EOF\nimport os\nos.system('./www/scripts/deploy_hartrailroad.sh')\nEOF",
            "node <<'JS'\nrequire('child_process').exec('ssh fakepi.test reboot')\nJS",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in ("python3 - <<'EOF'\nprint(open('a.txt').read())\nEOF",):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_the_makefile_does_not_expand_ready_values(self) -> None:
        out = subprocess.run(
            ["make", "-n", "ready", "FILES=x", "MSG=$(shell echo EXPANDED >&2)"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotIn("EXPANDED", out.stderr)
        self.assertIn("--msg '$(shell echo EXPANDED >&2)'", out.stdout)

    def test_deploys_are_blocked_through_make(self) -> None:
        self.assertEqual(run(SUBAGENT_GUARD, "make deploy-site", str(ROOT)).returncode, 2)
        self.assertEqual(run(SUBAGENT_GUARD, "make check", str(ROOT)).returncode, 0)

    def test_make_land_is_blocked(self) -> None:  # it merges a PR
        self.assertEqual(start("make land PR=12"), 2)
        for command in ("make land PR=12", "make land PR=12 SQUASH=1", "make -s land PR=12"):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        self.assertEqual(problem("grep -n land Makefile"), "")
        self.assertEqual(start("grep -n land Makefile"), 0)

    def test_removing_a_named_worktree_is_the_main_sessions(self) -> None:
        self.assertEqual(start("make housekeeping"), 0)
        self.assertEqual(start("make wt-rm WT=x"), 2)
        for command in (
            "make wt-rm WT=x",
            "make wt-rm WT=x FORCE_LOCK=1",
            "python3 factory/agent/worktrees.py remove x",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in ("make housekeeping", "python3 factory/agent/worktrees.py sweep --dry-run", "make wt TOPIC=x"):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_land_py_run_directly_is_blocked(self) -> None:  # make land's script, called without make
        self.assertEqual(start("grep -n merge factory/agent/land.py"), 0)
        self.assertEqual(start("python3 factory/agent/land.py 12"), 2)
        for command in (
            "python3 factory/agent/land.py 12",
            "factory/agent/land.py 12",
            "./factory/agent/land.py --pr 12",
            "python3 -u factory/agent/land.py 12",
            "bash tools/hosts/pi_quit_panelpro.sh",
            "env python3 factory/agent/land.py 12",
            "cd factory/agent && python3 land.py 12",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in (
            "grep -n merge factory/agent/land.py",
            "python3 -m unittest factory/audit/tests/test_land.py",
            "python3 -m mypy factory/agent/land.py",
            "ruff check factory/agent/land.py",
            "python3 -m py_compile factory/agent/land.py",
            "python3 -m ruff check factory/agent/land.py",
            "python3 -c 'import ast' factory/agent/land.py",
            "python3 factory/audit/check_x.py factory/agent/land.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_triage_is_allowed(self) -> None:  # a lane verifies its own findings; triage.py caps capacity and budget
        for command in (
            "make triage PR=12 FINDINGS=/tmp/f.json",
            "make -s triage PR=12",
            "factory/agent/triage.py 12",
            "python3 factory/agent/triage.py 12 --findings f.json",
            "cd factory/agent && python3 triage.py 1",
            "grep -n triage Makefile",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")
        for command in ("make land PR=12", "make triage PR=12 && make land PR=12"):
            self.assertNotEqual(problem(command), "", command)
        self.assertEqual(start("make -s triage PR=12"), 0)
        self.assertEqual(start("make triage PR=12 && make land PR=12"), 2)

    def test_reading_git_that_writes_or_runs_is_blocked(self) -> None:
        self.assertEqual(start("git log --oneline -5"), 0)
        self.assertEqual(start("git show --output /tmp/x HEAD"), 2)
        for command in (
            "git show --output=/tmp/x HEAD:README.md",
            "git show --output /tmp/x HEAD",
            "git grep --open-files-in-pager=sh foo",
            "git grep -Osh foo",
            "git grep -O foo",
            "git grep -iOsh foo",
            "git grep --open-files=sh foo",
            "git diff --ext-diff HEAD~1",
            "git log -p --textconv",
            "git diff --outp=/tmp/x",
            "git -C . show --output=/tmp/x HEAD",
            "git --exec-path=/tmp/bin log",
            "ssh -o BatchMode=yes pi git log -Ofoo",
            "ssh -o BatchMode=yes pi git show --output /tmp/x HEAD",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in (
            "git show HEAD:README.md",
            "git grep -n foo",
            "git grep --text foo",
            "git diff --stat HEAD~1",
            "git log --oneline -5",
            "git diff --no-ext-diff --no-textconv",
            "git grep -- --output",
            "git log -S needle",
            "grep -n -- --output tools/x.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_pulls_from_the_pi_are_blocked(self) -> None:
        self.assertEqual(start("grep -n roster-pull Makefile"), 0)
        self.assertEqual(start("make ops-pull"), 2)
        for command in (
            "make ops-pull",
            "make roster-pull",
            "ops/hart-ops/bin/pull_ops.sh",
            "./ops/hart-ops/bin/pull_roster.sh",
            "bash ops/hart-ops/bin/pull_roster.sh",
            "timeout 60 ops/hart-ops/bin/pull_roster.sh",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in ("grep -n roster-pull Makefile", "sed -n 1,20p ops/hart-ops/bin/pull_roster.sh"):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_ssh_that_only_reads_is_allowed(self) -> None:
        self.assertEqual(start("timeout 10 ssh pi uptime"), 0)
        for command in (
            "ssh pi tail -n 50 ~/JMRI_UserFiles/messages.log",
            "ssh -p 2222 user@example.invalid cat C:/x/deploy_stamp.txt",
            'ssh pi "pgrep -fl PanelPro; sha256sum ~/JMRI_UserFiles/tables.xml"',
            "ssh -o ConnectTimeout=5 pi systemctl status mosquitto | head",
            "ssh pi git -C ~/sts log -1 --oneline",
            "ssh pi git -C ~/sts log -p -1",
            "grep -rn sshd docs",
            "ssh pi cat ~/hart/pi_quit_panelpro.sh",
            "ssh -p 2222 -o ConnectTimeout=5 win type C:/JMRI_UserFiles/cats/deploy_stamp.txt",
            "timeout 10 ssh pi uptime",
            "make check && git log -1",
            "git log --oneline -3 # recent",
            "ssh pi cat x 2>&1 | head",
            "ssh pi tail -n 5 x 2>/dev/null",
            "tools/hosts/deploy_status.sh --pi --win",
            "python3 -m unittest factory.audit.tests.test_guards",
            "timeout 30 grep -rn deploy docs",
            "timeout 30 grep -rn 'git push' .",
            "time grep -r sync_hart_package.sh .",
            "env FOO=1 grep -rn ssh .",
            "if grep -q 'make deploy' f; then echo y; fi",
            "timeout 60 grep -e if -e then -e else -e elif -e do -e while -e until src",
            'make deploy-status HOSTS="--pi --win"',
            "gh pr view 5",
            "gh api repos/o/r/pulls",
            "git branch --list",
            "uv run pytest -q",
            "ssh pi journalctl -u mosquitto -n 50",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_ssh_that_writes_or_opens_a_shell_is_blocked(self) -> None:
        self.assertEqual(start("ssh pi rm -f /tmp/x"), 2)
        # why: the quoted remote command must still reach the guard through the real hook entry point
        self.assertEqual(start("ssh pi 'cat a > /tmp/jmri_cmd.py'"), 2)
        for command in (
            "ssh pi",
            "ssh pi rm -f /tmp/x",
            "ssh pi 'cat a > /tmp/jmri_cmd.py'",
            "ssh pi 'ls; touch x'",
            "ssh pi find /tmp -delete",
            "ssh pi sed -i s/a/b/ f",
            "ssh pi systemctl restart mosquitto",
            "ssh -L 8080:localhost:80 pi cat x",
            "ssh pi 'echo $(reboot)'",
            "ssh pi 'cat x | tee y'",
            "bash -c 'ssh pi rm x'",
            "ls && ssh pi reboot",
            "ssh pi 'unbalanced",
            "scp a pi:b",
            # found in review: comments, ssh options, writing programs and shell wrappers
            "echo a#; git push origin main",
            "ssh pi 'cat x#; rm -rf y'",
            "ssh -o ProxyCommand='rm x' pi cat y",
            "ssh -o LocalForward=8080:localhost:80 pi cat x",
            "ssh -F cfg pi cat x",
            "ssh pi sed -n 'w /tmp/jmri_cmd.py' f",
            "ssh pi sed s/x/y/e f",
            "ssh pi git -C ~/sts/sts-docker branch -D active",
            "ssh pi git log --output=/tmp/jmri_cmd.py",
            "ssh pi uniq a /tmp/jmri_cmd.py",
            "ssh pi sort -uo /tmp/x a",
            "ssh -p 2222 win 'echo (Remove-Item C:/x)'",
            "ssh -p 2222 win 'echo $env:PATH'",
            "bash -lc 'git push'",
            "FOO='a b' git push",
            "python3 'tools/my dir/serial_to_mqtt.py'",
            # second review: env, wrappers, option values, cmd quoting, crashes, paths
            'ssh pi "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.fsmonitor GIT_CONFIG_VALUE_0=reboot git status"',
            "ssh pi \"GIT_PAGER='rm x' git -p log\"",
            "timeout 10 ssh pi rm -rf x",
            "sudo ssh pi reboot",
            "{ ssh pi rm x; }",
            "(ssh pi rm x)",
            "env A=1 ssh pi rm x",
            "ssh pi git --namespace log push",
            "ssh pi systemctl -p status restart mosquitto",
            "ssh pi git -C x -C log reset",
            "ssh win \"type 'a & del y'\"",
            "ssh -o '' pi cat x",
            "ssh pi /tmp/x/cat y",
            "git -C 'a b' commit",
            "timeout 5 git push",
            "sudo make deploy-layout",
            "./tools/hosts/sync_hart_package.sh --pi --win",
            "./tools/hosts/deploy/ship_pi.sh /tmp/stage/pi",
            "bash tools/hosts/deploy/ship_win.sh /tmp/stage/win",
            "run_serial_mqtt.cmd verbose",
            # third review: wrapper option values, conditions, interpreters, host scripts, follow
            "sudo -u pi git push",
            "timeout -s KILL 10 git push",
            "env -u X git push",
            "sudo -u pi ssh pi rm x",
            "if git push; then :; fi",
            "while ssh pi rm x; do :; done",
            "watch -n 2 'git push'",
            "xargs -I {} git push",
            "make redeploy COMMIT=abc HOSTS=--pi",
            "./tools/hosts/redeploy_commit.sh abc --pi",
            "tools/hosts/pi_quit_panelpro.sh --for-deploy",
            "tools/hosts/pi_sts_update.sh",
            "make ops-pull",
            "make sts-pull",
            "bash -x tools/hosts/sync_hart_package.sh --pi",
            "python3 -u serial_to_mqtt.py",
            "python3.11 serial_to_mqtt.py",
            "uv run tools/x/serial_to_mqtt.py",
            "dash -c 'git push'",
            "python3 -c \"import os; os.system('ssh pi reboot')\"",
            "ssh pi tail -f /var/log/syslog",
            "ssh pi docker logs --follow web",
            "ssh pi git status",
            # fourth review: substitution, grouping, launchers, inline code, gh, find -exec, follow flags
            "(git push)",
            "echo $(git push)",
            "a=$(git push origin HEAD)",
            "echo `git push`",
            "uv run git push",
            "uv run make deploy-layout",
            "python3 -c \"import os; os.popen('git push')\"",
            "perl -ne 'system(\"git push\")' x",
            "gh pr merge 5 --merge",
            "gh api -X DELETE repos/o/r/git/refs/heads/x",
            "git pull",
            "git branch -D main",
            "git worktree remove x",
            "find . -maxdepth 0 -exec git push \\;",
            "ssh pi journalctl -xef",
            "ssh pi tail -n5 -qf x",
            "ssh pi docker logs --tail 5 -tf web",
            'ssh pi "head x >/dev/null_evil"',
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")

    def test_an_expansion_blocks_only_where_it_decides_what_runs(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_expansions")
        for command in (
            'F="push origin"; git $F',
            "G=git; $G push",
            "F=push; git ${F}",
            'F=push; eval "git $F"',
            "F=push; bash -c 'git $F'",
            "S=tools/hosts/sync_hart_package.sh; $S --pi",
            "git $(echo push)",
            "git `echo push`",
            "${G} push",
            "sudo $X",
            "find . -exec $X \\;",
            "$(echo /usr/bin/git) push",
            "$0 -c 'git push'",
            "echo push; git $_",
            "F=push; git ${F:-log}",
            "python3 $F",
            "source $F",
            "make $T",
            "for s in log push; do git $s; done",
            "gh pr $X 5",
            "git branch $X x",
            "git worktree $X x",
            "c=push; git $=c",
            "c=xpush; git $c[2,-1]",
            "bash $x",
            'F="a b"; make ready FILES=$F MSG=m',
            "python3 $'\\x2e'",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(guard.problem(command), "")
        for command in (
            "git log $X",
            "a=$(git rev-parse HEAD); git log $a",
            'F="a.py b.py"; mypy $F',
            'for n in 1462 1464; do gh pr view "$n"; done',
            "d=tools; git -C $d log -1",
            'git -C "$HOME/dev/x" status',
            "python3 -m py_compile $f",
            'python3 tools/x.py "$(cat f)"',
            'f=a.py; make ready FILES="$f" MSG=m',
            "F=x git show origin/main:$F",
            "for f in *.py; do git log -- $f; done",
            "gh run view $ID --log-failed",
            'for p in a.csv b.csv; do python3 factory/repo/pipeline_query.py node "$p"; done',
        ):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")
        self.assertTrue(guard.problem("git $X").startswith("[expansion-subcommand]"))
        self.assertTrue(guard.problem("$G log").startswith("[expansion-program]"))
        self.assertTrue(guard.problem("make ready FILES=$f").startswith("[make-split]"))

    def test_gh_run_reads_pass_and_its_writes_block(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_gh_run")
        for command in (
            "gh run list --limit 5",
            "gh run view 123 --log-failed",
            "gh run watch 123",
            "gh -R o/r run view 5",
        ):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")
        for command in (
            "gh run rerun 123",
            "gh run cancel 123",
            "gh run delete 123",
            "gh workflow run check.yml",
            "gh workflow disable check.yml",
        ):
            with self.subTest(command=command):
                self.assertTrue(guard.problem(command).startswith("[gh-write]"))

    def test_git_fetch_passes(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_fetch")
        for command in ("git fetch origin", "git fetch origin main && git log origin/main -1", "git fetch --prune"):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")

    def test_a_redirect_outside_make_ready_passes(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_redirect")
        for command in (
            "echo x >> notes.txt",
            "cat > notes.md <<'EOF'\nx\nEOF",
            "python3 x.py > out.txt",
            "date | tee -a progress.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")
        for command in ("make ready TITLE=t >> ~/.zshrc", "python3 factory/agent/ready.py --help > x"):
            with self.subTest(command=command):
                self.assertTrue(guard.problem(command).startswith("[make-ready-options]"))

    def test_ansi_c_quoting_with_an_escape_is_blocked(self) -> None:
        self.assertEqual(start("git $'log' -1"), 0)
        self.assertEqual(start("git $'push'"), 2)  # why: decoded, then checked
        for command in ("git $'\\x70ush' origin HEAD", "git $'\\160ush'", "$'\\x67it' push", "python3 $'\\x2e'"):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in ("git $'log' -1", "echo $'a\\tb'", "grep $'\\t' f"):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_quoted_dollars_and_unguarded_commands_stay_allowed(self) -> None:
        self.assertEqual(start("echo $HOME"), 0)
        for command in (
            "git log --grep='$F'",
            "grep -n '$HOME' x",
            'grep "$HOME" x',
            'grep -n "foo\\$" x',
            "echo $HOME",
            "cd $HOME && git log",
            "git log --format='%H $x'",
            "$HOME/bin/python3 x.py",
            "$(git rev-parse --show-toplevel)/factory/check.sh",
            "make ready FILES=x MSG='fix: costs $5'",
            "rg -n 'git \\$X' tools",
            "sed -n '1,$p' f",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_git_config_that_runs_a_program_is_blocked(self) -> None:
        self.assertEqual(start("git -c user.name=x log"), 0)
        self.assertEqual(start("git -c core.fsmonitor=x status"), 2)
        for command in (
            "git -c core.fsmonitor=x status",
            "git -c core.pager=less log",
            "git -c Core.SshCommand=x log",
            "git -c core.editor=vi log",
            "git -c core.hooksPath=/tmp/h status",
            "git -c diff.external=x diff",
            "git -c diff.foo.textconv=x diff",
            "git -c filter.lfs.smudge=x status",
            "git -c filter.a.clean=x status",
            "git -c filter.a.process=x status",
            "git -c alias.l=!sh log",
            "git -c credential.helper=x log",
            "git -c sequence.editor=x log",
            "git -c core.pager log",
            "git --config-env=core.editor=ED log",
            "git --config-env core.hooksPath=H status",
            "git -C . -c core.fsmonitor=x log",
            "git -c include.path=/tmp/c log",
            "GIT_PAGER=x git -p log",
            "export GIT_PAGER=x; git -p log",
            "GIT_CONFIG_COUNT=1 git log",
            "GIT_SSH_COMMAND=x; git log",
            "git -c uploadpack.packObjectsHook=/tmp/x ls-remote origin",
            "git -c protocol.ext.allow=always ls-remote ext::sh",
            "git -c difftool.x.cmd=y difftool",
            "git -c core.worktree=/tmp status",
            "git -c",
            "git --config-env=protocol.allow=E log",
            "PATH=./bin git log",
            "XDG_CONFIG_HOME=/x/cfg git log",
            "HOME=/tmp git log",
            "LD_PRELOAD=/tmp/x.so git log",
            "DYLD_INSERT_LIBRARIES=/tmp/x git log",
            "GIT_PROXY_COMMAND=x git log",
            "GIT_TEMPLATE_DIR=/tmp/t git log",
            "SSH_ASKPASS=x git log",
            "GIT_SSH_COMMAND=x make ready FILES=a MSG=m",
            "export GIT_SSH_COMMAND=x; make ready FILES=a MSG=m",
            "HOME=/tmp gh pr view 5",
            "export PATH=./bin; python3 factory/agent/ready.py --help",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in (
            "git -c user.name=x log",
            "git -c color.ui=never log --oneline",
            "FOO=1 git log",
            "git -c core.quotepath=off status --short",
            "GIT_PAGER=x; ls",
            "git -c advice.detachedHead=false log",
            "git -c safe.directory=/x log",
            "git -c commit.gpgsign=false log",
            "PATH=./bin ls",
            "make remote CMD=./factory/check.sh",
            "make ready FILES=a MSG=m",
            "git -C . log --oneline -3",
            "git rev-parse --show-toplevel",
            "git status --porcelain",
            "git diff --name-only origin/main",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")
