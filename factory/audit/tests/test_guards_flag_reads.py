from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from guards_case import ROOT, load, run

HOOKS = (ROOT / ".claude/hooks/main_guard.py", ROOT / ".claude/hooks/subagent_guard.py")
VAR = "HART_OPERATING_FLAG"
SEARCH = f"git grep -h {VAR} -- tools"
# why: the block log, 2026-12-28 and 12-29: every yardmaster-grant row, as it was typed
REAL_READS = (
    'git -C /Users/lnevo/hart grep -nE "nonexistent|HART_OPERATING_FLAG|HART_GUARD_OPERATING" -- '
    "'factory/audit/tests/*.py' 'factory/ci/*.py'",
    'cd /Users/lnevo/hart; git grep -n "HART_OPERATING_FLAG\\|OPERATING_FLAG" -- factory/audit/tests factory/agent '
    '.claude/skills tools/hosts/tests | head -40; git grep -n "dry_run_pi_and_win" ; git grep -n "sys.path.insert" '
    "-- factory/audit factory/repo factory/ci tools '*.toml' | head; sed -n 1,60p factory/audit/check_mypy.py",
    "cd /Users/lnevo/hart; git log --oneline -1 37c06c6e84d3; MB=$(git merge-base main 37c06c6e84d3); echo $MB; "
    'git diff --stat $MB 37c06c6e84d3; git grep -nE "HART_OPERATING_FLAG|OPERATING_FLAG|main_guard|'
    "operating\\.(flag|sh)\" 37c06c6e84d3 -- . ':!wiki' ':!docs'",
    'git -C /Users/lnevo/hart grep -nE "HART_OPERATING_FLAG|main_guard\\.py" '
    "efd19e2d7eff0c8538758012a25b9f41e16db71a -- factory/audit/tests .claude tools/hosts/tests",
    "git show 6d7ab2221b22:.claude/hooks/main_guard.py | sed -n '300,343p;376,400p;680,791p'; git show "
    '6d7ab2221b22:tools/hosts/tests/test_deploy_gates_ship.py | grep -n "HOOK\\b\\|^from\\|^import\\|sys.path\\|'
    'stage_env\\|main_guard\\|decide"; git grep -n "HART_OPERATING_FLAG\\|main_guard.py\\|deploy_gates_ship" '
    "6d7ab2221b22 -- '*tests*' .claude/settings.json | head -60; git diff origin/main...6d7ab2221b22 --stat",
    'cd /Users/lnevo/hart; H=f3cea8585b97; git grep -nE "stdin\\.buffer|stdin\\.fileno|fd=0|open\\(0\\b" $H -- '
    '.claude factory tools/hartlib; echo ----; git grep -nE "HART_OPERATING_FLAG|HART_BLOCK_LOG|CLAUDE_CODE_REMOTE|'
    'HART_ENV_FILE|HART_REPO_ROOT" $H -- factory/audit/tests/test_guards*.py',
    'git grep -n -E "claude_busy|PS_ARGV|read_ps|HART_OPERATING_FLAG" -- factory/audit/tests factory/agent | head -40; '
    'git grep -n -E "test_makefile_quoting|test_guards_block_log|test_capacity\\b" | head -40',
)
MORE_READS = (
    f"git log --oneline -5 -S{VAR} -- tools/hosts",
    f"git log -p -S {VAR} --since=2026-12-01 | head -50",
    f"git log --grep={VAR}",
    f"git show HEAD:tools/{VAR}.md",
    f"git diff --stat origin/main -- docs/{VAR}.md 2>/dev/null",
    f"git --no-pager grep -c {VAR} 2>&1 | wc -l",
    "git grep -n '\\.hart_operating' -- tools .claude",
    f"git grep -l {VAR} | sort -u",
    f"git grep -l {VAR} || true",
    f"sed -n '/{VAR}/p' tools/hosts/operating.sh",
    f"sed -n '/{VAR}/,/^fi/p;1,5p' tools/hosts/operating.sh | head",
    "sed -n 1,3p ~/.hart_operating",
)
SMUGGLED = {
    "a redirect": (
        f"{SEARCH} > /tmp/s.sh",
        f"{SEARCH} >> /tmp/s.sh",
        f"{SEARCH}>/tmp/s.sh",
        f"{SEARCH} &> /tmp/s.sh",
        f"{SEARCH} 1<>/tmp/s.sh",
        f"{SEARCH} > >(sh)",
        "git show HEAD:x > ~/.hart_operating",
        "sed -n 1p x > ~/.hart_operating",
        f"{SEARCH}; echo on>/tmp/s.sh",
    ),
    "a sed that writes or runs": (
        "sed -i 's/a/b/' ~/.hart_operating",
        "sed -n -i 1p ~/.hart_operating",
        "sed -n 1p ~/.hart_operating -i",
        "sed -i.bak -n 1p ~/.hart_operating",
        "sed -n --in-place 1p ~/.hart_operating",
        "sed -n '1w ~/.hart_operating' x",
        "sed -n '1p;w ~/.hart_operating' x",
        f"sed -n '/{VAR}/w /tmp/s.sh' x",
        f"sed -n '/{VAR}/e' x",
        f"sed -n '1e {VAR}=/tmp/f sh x' x",
        f"sed 's/.*/{VAR}=x sh y/e' x",
        f"sed -n '/[/]{VAR}/w /tmp/s;/p' x",
        f"sed -n '1p\nw /tmp/{VAR}' x",
        f"sed -n -f /tmp/{VAR} x",
        f'sed -n "/{VAR}$X/p" x',
        "sed -n 1p $X ~/.hart_operating",
        f"{SEARCH} | sed -n '1w /tmp/s.sh'",
        f"{SEARCH} | sed e",
    ),
    "git's own ways to run or write": (
        f"git grep -O {VAR}",
        f"git grep -Osh {VAR}",
        f"git grep -nOsh {VAR}",
        f"git grep --open-files-in-pager=sh {VAR}",
        f"git grep --op=sh {VAR}",
        f"git grep {VAR} -Osh",
        f"git grep -e -- -Osh {VAR}",
        f"git grep --textconv {VAR}",
        f"git grep {{-Osh,{VAR}}}",
        f"git grep $X {VAR}",
        f"git grep $'\\x2dOsh' {VAR}",
        f"git grep '<' -Osh {VAR}",
        f"git -c core.pager=sh grep {VAR}",
        f"git --config-env=core.pager=X grep {VAR}",
        f"git -p log -S{VAR}",
        f"git --paginate log -S{VAR}",
        f"git --exec-path=/tmp/x grep {VAR}",
        f"git -C /tmp -c diff.external=sh diff -- {VAR}",
        f"git diff --ext-diff -- {VAR}",
        f"git log -p --ext-diff -S{VAR}",
        f"git show --textconv HEAD:{VAR}",
        f"git diff --output=/tmp/s.sh -- {VAR}",
        f"git diff --outp /tmp/s.sh -- {VAR}",
        "git diff --output=$HOME/.hart_operating",
        "git diff --no-index /dev/null ~/.hart_operating",
        f"git config core.pager '{VAR}=x sh'",
        f"git config diff.external sh; git diff -- {VAR}",
        f"git checkout -- {VAR}",
        "git mv x ~/.hart_operating",
        f"git {VAR}",
    ),
    "an environment prefix": (
        f"GIT_PAGER=sh git log -S{VAR}",
        f"GIT_EXTERNAL_DIFF=sh git diff -- {VAR}",
        f"env GIT_PAGER=sh git log -S{VAR}",
        f"PATH=/tmp/x git grep {VAR}",
        f"export GIT_EXTERNAL_DIFF=sh; git diff -- {VAR}",
        f"GIT_PAGER=sh; git log -S{VAR}",
        f"PAGER=sh; git log -S{VAR}",
        f"PATH=/tmp/x; git grep {VAR}",
        f"for PATH in /tmp/x; do git grep {VAR}; done",
        f"{VAR}=/tmp/f git grep x",
        f"{VAR}=/tmp/f; git grep x",
        f"export {VAR}=/tmp/f; git grep {VAR}",
        f"unset {VAR}",
        f"unset {VAR}; git grep {VAR}",
    ),
    "a chain or a pipe": (
        f"{SEARCH} | sh",
        f"{SEARCH} | head -1 | bash",
        f"{SEARCH} | xargs -I{{}} sh -c {{}}",
        f"{SEARCH} | tee /tmp/s.sh",
        f"{SEARCH} | python3 -",
        f"{SEARCH} | /tmp/head",
        f"{SEARCH} | sort -o /tmp/s.sh",
        f"{SEARCH} | sort --compress-program=sh",
        f"{SEARCH} | uniq - /tmp/s.sh",
        f"git log -1 --format='{VAR}=/tmp/f x on' | sh",
        f"{SEARCH}; tools/hosts/operating.sh on",
        f"{SEARCH} && tools/hosts/operating.sh off --owner",
        f"{SEARCH} || rm ~/.hart_operating",
        f"{SEARCH} & touch ~/.hart_operating",
        f"{SEARCH}\nrm ~/.hart_operating",
        f"head() {{ sh; }}; {SEARCH} | head",
        f"function head {{ sh; }}; {SEARCH} | head",
        f"alias head=sh; {SEARCH} | head",
        f"echo x | xargs git grep {VAR}",
    ),
    "a substitution": (
        f"git grep {VAR} $(rm ~/.hart_operating)",
        f"git grep {VAR} `tools/hosts/operating.sh on`",
        f"git grep {VAR} -- <(tools/hosts/operating.sh on)",
        f'git grep "{VAR}$(touch ~/.hart_operating)"',
        f"$({SEARCH})",
        f'eval "$({SEARCH})"',
        f'sh -c "$({SEARCH})"',
        f"X=$({SEARCH}); $X",
        f"/tmp/git grep {VAR}",
        f"$G grep {VAR}",
    ),
}


class FlagReads(unittest.TestCase):
    def setUp(self) -> None:
        load(HOOKS[0], "hart_main_guard_flag_reads")
        import yardmaster  # noqa: PLC0415

        self.grant = yardmaster.grant_problem
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = os.path.realpath(tmp.name)

    def code(self, hook: Path, command: str) -> tuple[int, str]:
        done = run(hook, command, self.cwd, agent="process-engineer", agent_id="a1")
        return done.returncode, done.stderr

    def test_the_refused_reads_of_the_block_log_pass_both_guards(self) -> None:
        for command in REAL_READS:
            for hook in HOOKS:
                with self.subTest(hook=hook.name, command=command):
                    code, err = self.code(hook, command)
                    self.assertIn(code, (0, None), err)

    def test_a_read_that_names_the_flag_is_no_grant(self) -> None:
        for command in MORE_READS:
            with self.subTest(command=command):
                self.assertIsNone(self.grant(command, ""))

    def test_an_act_inside_a_line_that_looks_like_a_read_stays_blocked(self) -> None:
        for how, commands in SMUGGLED.items():
            for command in commands:
                with self.subTest(how=how, command=command):
                    self.assertIsNotNone(self.grant(command, ""))

    def test_both_guards_refuse_one_of_each_kind(self) -> None:
        for how, commands in SMUGGLED.items():
            for hook in HOOKS:
                with self.subTest(how=how, hook=hook.name):
                    code, err = self.code(hook, commands[0])
                    self.assertEqual(code, 2)
                    self.assertIn("yardmaster-grant", err)


if __name__ == "__main__":
    unittest.main()
