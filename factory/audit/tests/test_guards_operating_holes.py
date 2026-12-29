# why: shell forms that write the flag file or run operating.sh once passed the yardmaster-grant guard. FLAG and SCRIPT
# why: stand for a file and a stand-in script in a temporary folder, never the real ones
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", ".claude/hooks")

from guards_case import ROOT, git_repo, run  # noqa: E402

import yardmaster  # noqa: E402

MAIN_GUARD, SUBAGENT_GUARD = (ROOT / ".claude/hooks" / name for name in ("main_guard.py", "subagent_guard.py"))
# why: each of these is also run in the temporary folder, to show that the form does write or run
ACTS = (
    "{ echo x; } > FLAG",
    "{ echo x; echo y; } 2>/dev/null >FLAG",
    "( echo x ) > FLAG",
    "(echo x; echo y)>FLAG",
    "( { echo x; } ) >| FLAG",
    "if true; then echo x; fi > FLAG",
    "for i in 1 2; do echo $i; done > FLAG",
    "> FLAG echo x",
    "> FLAG",
    "A=1 > FLAG echo x",
    "echo x >| FLAG",
    "echo x >|FLAG",
    "cat /dev/null>FLAG",
    "cat /dev/null >\\\n|FLAG",
    "cat /dev/null >\\\n&FLAG",
    "bash -c 'echo x' > FLAG",
    "bash >FLAG -c 'echo x'",
    "bash -c 'echo x > \"$0\"' FLAG",
    "env > FLAG echo x",
    "ls FLAG | xargs rm",
    "ls FLAG | xargs -I{} sh -c 'echo x > {}'",
    "ls FLAG | xargs sort /etc/hosts -o",
    "ls FLAG | xargs uniq /etc/hosts",
    'ls FLAG | while read -r f; do rm "$f"; done',
    'ls FLAG | while read -r f; do echo x | tee "$f"; done',
    "function f { SCRIPT on; }; f",
    "echo 'SCRIPT on' | sh",
    "echo 'SCRIPT on' | bash -s",
    "echo 'SCRIPT on' | env sh",
    "echo 'SCRIPT on' | (sh)",
    "echo 'SCRIPT on' | { true; sh; }",
    "{ echo 'SCRIPT on'; true; } | sh",
    "cat SCRIPT | bash -s on",
    "bash < <(echo 'SCRIPT on')",
    "bash <(echo 'SCRIPT on')",
    "bash <(cat SCRIPT) on",
    "bash /dev/fd/3 on 3< SCRIPT",
    "bash<<<'SCRIPT on'",
    "{ sh; } <<< 'SCRIPT on'",
    "bash 0<<'X'\nSCRIPT on\nX",
    "{ true; sh; } <<'X'\nSCRIPT on\nX",
    "echo '>'&SCRIPT on; wait",
    "echo 'SCRIPT on' | xargs -I{} sh -c '{}'",
    "PYTHON <<< \"import os; os.system('SCRIPT on')\"",
    "echo \"import os; os.system('SCRIPT on')\" | PYTHON",
    "printf 'x:\\n\\t@SCRIPT on\\n' | make -f -",
    "cat SCRIPT | cat > COPY; bash COPY on",
    "{ cat SCRIPT; } > COPY; bash COPY on",
    "< SCRIPT cat > COPY; bash COPY on",
    "cat SCRIPT | tee COPY >/dev/null; bash COPY on",
    "{ cat SCRIPT; true; } | cat > COPY; bash COPY on",
    'echo "$(cat SCRIPT)" > COPY; bash COPY on',
    'while IFS= read -r l; do echo "$l"; done < SCRIPT > COPY; bash COPY on',
    "cd HOSTS; dd if=operating.sh of=COPY; bash COPY on",
    "echo 'SCRIPT on' > COPY; bash COPY",
    "cat > COPY <<'X'\nSCRIPT on\nX\nbash COPY",
)
# why: zsh, bash 4 or later, or a program that a runner may not have; judged, not run
FORMS = (
    "echo SCRIPT | xargs -I% % on",
    "cat x &>|FLAG",
    "coproc SCRIPT on",
    "coproc C { SCRIPT on; }",
    "repeat 1 SCRIPT on",
    "function { SCRIPT on }",
    "alias o=SCRIPT; o on",
    "echo 'SCRIPT on' | at now",
    "echo 'SCRIPT on' | parallel",
    "echo 'SCRIPT on' | tee >(bash)",
    "echo 'SCRIPT on' | sudo -s",
    "echo 'SCRIPT on' | su",
    "echo 'do shell script \"SCRIPT on\"' | osascript",
    "screen -dm 'SCRIPT on'",
    "tmux new-session -d 'SCRIPT on'",
    "gtimeout 5 SCRIPT on",
    "time -o FLAG true",
    "flock FLAG true",
)
LISTED = (
    "SCRIPT status",
    "SCRIPT guard deploy",
    "SCRIPT off --by agent fix-l5",
    "cat SCRIPT",
    "git grep -n operating.sh",
    "git grep -n layout_off SCRIPT",
    "git grep -n SCRIPT",
    "git log SCRIPT",
    "git log --oneline -5 -- SCRIPT",
    "git diff SCRIPT",
    "git diff --stat origin/main...HEAD -- SCRIPT",
)
READS = (
    "cat SCRIPT | head -20",
    "cat SCRIPT 2>/dev/null | grep -n 'by=' | wc -l",
    "grep -nE 'on|off' SCRIPT; ls -l SCRIPT",
    'grep -n "status\\|guard" SCRIPT || echo "none; > here"',
    "sed -n '1,40p' SCRIPT",
    "git show HEAD:tools/hosts/operating.sh",
    "git show origin/main:tools/hosts/operating.sh | sed -n 1,25p",
    "cd /tmp && git -C /x --no-pager log -3 -- SCRIPT 2>&1 | head",
    "git blame SCRIPT | grep -v x",
    "git grep -n holder -- SCRIPT",
    "diff SCRIPT /tmp/other.sh",
    "find . -name operating.sh",
    "rg -n holder SCRIPT",
    "cat SCRIPT\ngrep -n x SCRIPT",
)
# why: a read with one part that writes, runs or hides something
NOT_READS = (
    "cat SCRIPT | sh",
    "cat SCRIPT | tee /tmp/x",
    "cat SCRIPT >/tmp/x",
    "cat /dev/null>SCRIPT",
    "cat SCRIPT | head; SCRIPT on",
    "cat SCRIPT & SCRIPT on",
    "cat SCRIPT\nSCRIPT on",
    "cat SCRIPT # it's\nSCRIPT on # '",
    "cat SCRIPT | xargs -I{} sh -c {}",
    "cat $(SCRIPT on)",
    'echo "$(SCRIPT on)"',
    "echo `SCRIPT on`",
    "cat <(SCRIPT on)",
    "cat() { SCRIPT on; }; cat x",
    "PATH=/tmp cat SCRIPT",
    "/tmp/cat SCRIPT",
    "sed -i '' SCRIPT",
    "sed -n 'w SCRIPT' x",
    "sed -n 1p -i SCRIPT",
    "sort -o SCRIPT x",
    "find . -name operating.sh -exec {} on ';'",
    "find . -name operating.sh -delete",
    "rg --pre SCRIPT on",
    "git show --output=SCRIPT HEAD",
    "git log --outpu=SCRIPT",
    "git grep -nO./SCRIPT on",
    "git grep '--open-files-in-pager=SCRIPT' on",
    "git -c core.pager=SCRIPT show HEAD",
    "git show HEAD:tools/hosts/operating.sh | bash -s on",
    "git show HEAD:tools/hosts/operating.sh > /tmp/o.sh",
    "cat SCRIPT 'x",
)
# why: commands that take, clear or hand over the flag, or may
NOT_LISTED = (
    "SCRIPT",
    "SCRIPT on",
    "SCRIPT on --by agent fix-l5",
    "SCRIPT off",
    "SCRIPT off --owner",
    "SCRIPT off --by speedmatch",
    "SCRIPT off --by agent other-task",
    "SCRIPT off --by agent fix-l5 --owner",
    "SCRIPT holder x",
    "SCRIPT status $X",
    "SCRIPT status `ls`",
    "SCRIPT status; SCRIPT on",
    "SCRIPT guard -x",
    "SCRIPT guard *",
    "bash SCRIPT on",
    "S=SCRIPT; $S on",
    "PYTHON -c \"import subprocess; subprocess.run(['SCRIPT', 'on'])\"",
    "PYTHON -c \"open('FLAG', 'w').write('x')\"",
    "cat SCRIPT > /tmp/x",
    "rm FLAG",
    "cp /tmp/x FLAG",
    "touch FLAG.session",
    "HART_OPERATING_FLAG=/tmp/f SCRIPT on",
    "PYTHON -c \"from pathlib import Path; Path('FLAG').write_text('x')\"",
    "git grep -n -Osh x SCRIPT",
    "git diff --output=x SCRIPT",
)
# why: status, and text that names the script or the flag; the last four are lines the guard refused by their words
TEXT = (
    "SCRIPT status; ls",
    "cd x && SCRIPT status 2>&1 | head -1",
    "bash SCRIPT status",
    "SCRIPT guard 'a deploy'",
    "HART_OPERATING_FLAG=/tmp/f SCRIPT status",
    "export HART_OPERATING_FLAG=/tmp/f",
    "HART_OPERATING_FLAG=/tmp/f python3 -m unittest test_x",
    "PYTHON -c \"import live; print(live.path('SCRIPT'), open('FLAG').read())\"",
    "git archive HEAD SCRIPT | tar -x -C /tmp/x",
    "cat FLAG",
    "ls -l FLAG",
    "cat SCRIPT | grep x FLAG",
    "bash -n SCRIPT",
    "git grep -n HART_OPERATING_FLAG SCRIPT",
    "git show HEAD:SCRIPT | grep -n HART_OPERATING_FLAG",
    "git commit -m 'fix operating.sh'",
    "git add tools/hosts/operating.sh",
    "git checkout HEAD -- SCRIPT",
    "cat > /tmp/note.md <<'X'\nthe owner runs SCRIPT on\nX",
    "PYTHON - <<'X'\np = open('/tmp/a.md').read()\nprint(p.replace('operating.sh', 'the script'))\nX",
    'grep -n "operating" x.py | head; grep -rn "HART_OPERATING_FLAG" --include=*.py . 2>/dev/null | head',
    'make note TEXT=x; make rules FILE="jmri/a.py tools/hosts/operating.sh"',
    'gh api "repos/o/r/contents/tools/hosts/operating.sh?ref=abc" -H x | cat -n',
    'echo "- 15:50 operating.sh holder needs the agent" >> ~/.cache/hart/desk-state.md',
)
UNNAMED = (
    "{ echo x; } > /tmp/out; echo x>|/tmp/out; cat x | bash; bash <<< ls",
    "function f { ls; }; f; [[ a > b ]] && (( 3 > 2 )); ls | xargs rm",
    "tools/hosts/sync_hart_package.sh --dry-run",
    "make test TESTS=tools/hosts/tests/test_operating.py",
)


class Holes(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.flag = self.tmp / ".hart_operating"
        self.own = self.tmp / ".claude/worktrees/fix-l5"
        self.ran = self.tmp / "ran"
        for root in (self.tmp, self.own):
            script = root / "tools/hosts/operating.sh"
            script.parent.mkdir(parents=True)
            script.write_text(f'#!/bin/sh\n[ "$1" = on ] && echo on > {self.ran}\n', encoding="utf-8")
            script.chmod(0o755)
        yardmaster.ROOT = str(self.tmp)
        self.addCleanup(setattr, yardmaster, "ROOT", None)

    def line(self, form: str, script: str = "") -> str:
        texts = {
            "SCRIPT": script or f"{self.tmp}/tools/hosts/operating.sh",
            "FLAG": str(self.flag),
            "COPY": f"{self.tmp}/copy",
            "HOSTS": f"{self.tmp}/tools/hosts",
            "PYTHON": "python3",
        }
        return re.sub(rf"\b(?:{'|'.join(texts)})\b", lambda m: texts[m[0]], form)

    def problem(self, form: str, script: str = "", cwd: str = "") -> str | None:
        return yardmaster.grant_problem(self.line(form, script), cwd or str(self.own))

    def test_every_form_that_acts_is_blocked(self) -> None:
        for form in (*ACTS, *FORMS):
            with self.subTest(form=form):
                self.assertIsNotNone(self.problem(form))

    def test_each_act_does_write_the_stand_in_flag_or_run_the_stand_in_script(self) -> None:
        env = {"PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin", "HOME": str(self.tmp)}
        for form in ACTS:
            with self.subTest(form=form):
                for made in (self.flag, self.ran, self.tmp / "copy"):
                    made.unlink(missing_ok=True)
                self.flag.write_text("old\n", encoding="utf-8")
                subprocess.run(
                    ["bash", "-c", self.line(form)],
                    cwd=self.tmp,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=20,
                )
                kept = self.flag.exists() and self.flag.read_text(encoding="utf-8") == "old\n"
                self.assertTrue(self.ran.exists() or not kept)

    def test_the_listed_forms_pass_by_repo_path_and_by_absolute_path(self) -> None:
        name = "tools/hosts/operating.sh"
        for script in (name, f"{self.tmp}/{name}", f"{self.own}/{name}", f"{self.tmp}/.claude/worktrees/x/{name}"):
            for form in LISTED:
                with self.subTest(form=form, script=script):
                    self.assertIsNone(self.problem(form, script))

    def test_text_that_names_the_script_or_the_flag_passes(self) -> None:
        for form in TEXT:
            with self.subTest(form=form):
                self.assertIsNone(self.problem(form))

    def test_a_command_that_may_change_the_flag_is_blocked(self) -> None:
        for form in NOT_LISTED:
            with self.subTest(form=form):
                self.assertIsNotNone(self.problem(form))
        for script in ("operating.sh", "./operating.sh", "/tmp/operating.sh", "/tmp/tools/hosts/operating.sh"):
            with self.subTest(script=script):
                self.assertIsNotNone(self.problem("SCRIPT on", script))
        # why: the Mac's file system ignores case
        self.assertIsNotNone(self.problem("SCRIPT on", "tools/hosts/Operating.SH"))
        self.assertIsNotNone(yardmaster.grant_problem("rm ~/.HART_operating", str(self.own)))

    def test_a_line_that_only_reads_the_script_passes(self) -> None:
        for form in READS:
            with self.subTest(form=form):
                self.assertIsNone(self.problem(form))
        for hook in (MAIN_GUARD, SUBAGENT_GUARD):
            for form in READS[:7]:
                with self.subTest(hook=hook.name, form=form):
                    self.assertEqual(run(hook, self.line(form), str(self.own)).returncode, 0)

    def test_a_read_with_a_part_that_acts_is_blocked(self) -> None:
        for form in NOT_READS:
            with self.subTest(form=form):
                self.assertIsNotNone(self.problem(form))

    def test_a_session_outside_the_tasks_worktree_clears_nothing(self) -> None:
        for cwd in (str(self.tmp), "/tmp", ""):
            with self.subTest(cwd=cwd):
                self.assertIsNotNone(yardmaster.grant_problem(self.line("SCRIPT off --by agent fix-l5"), cwd))
                self.assertIsNotNone(yardmaster.grant_problem(self.line("SCRIPT off --by agent "), cwd))

    def test_a_command_that_names_neither_is_not_this_guards(self) -> None:
        for form in UNNAMED:
            with self.subTest(form=form):
                self.assertIsNone(self.problem(form))

    def test_the_message_says_to_run_it_alone_and_names_the_owners_command(self) -> None:
        found = self.problem("SCRIPT off --owner") or ""
        self.assertIn("only alone", found)
        self.assertIn("! tools/hosts/operating.sh off --owner", found)

    def test_both_hooks_refuse_the_forms_and_pass_the_listed(self) -> None:
        for hook in (MAIN_GUARD, SUBAGENT_GUARD):
            for form in ("{ echo x; } > FLAG", "cat x>FLAG", "function f { SCRIPT on; }; f", "echo 'SCRIPT on' | sh"):
                with self.subTest(hook=hook.name, form=form):
                    done = run(hook, self.line(form), str(self.own))
                    self.assertEqual(done.returncode, 2)
                    self.assertIn("yardmaster-grant", done.stderr)
            for form in ("SCRIPT status", "SCRIPT off --by agent fix-l5", "cat SCRIPT", "{ echo x; } > /tmp/out"):
                with self.subTest(hook=hook.name, form=form):
                    self.assertEqual(run(hook, self.line(form), str(self.own)).returncode, 0)


class PushGuard(unittest.TestCase):
    def test_a_cd_or_a_branch_in_a_body_and_a_joined_redirect_do_not_hide_a_push_or_an_add(self) -> None:
        repo = git_repo(self)
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"],
            cwd=repo,
            check=True,
        )
        for command in (
            "function go { cd /tmp; }; git push origin main",
            "coproc cd /tmp; git push origin main",
            "function b { git checkout -b x; }; git push",
            "git push origin>log",
            "git push origin&>log",
            "git add -A ':!.env.local'>/dev/null",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(MAIN_GUARD, command, repo).returncode, 2)


if __name__ == "__main__":
    unittest.main()
