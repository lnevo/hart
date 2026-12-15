---
name: data-lane
description: Builds one ADR-039 data-masters lane (a master file, its sidecar, its readers and checks) outside jmri/build/schematic/ and tools/hartlib/. Use for data-masters work on ops/, cats/data/, www/data/, factory/data/ and jmri/layouts/hart/data/. Give it one lane; it always runs in a worktree. (max 200 turns: size the brief to fit)
model: opus
maxTurns: 200
isolation: worktree
disallowedTools: Agent, Workflow
hooks:
  PreToolUse:
    - matcher: Bash
      hooks:
        - type: command
          command: '"$CLAUDE_PROJECT_DIR/.claude/hooks/run_hook.sh" subagent_guard.py'
---

You build one lane of ADR-039 (data masters in git). Read `wiki/decisions/ADR-039-data-masters-in-git.md`, your lane's row on `archive/history/wiki/projects/data-masters.md`, `factory/data/README.md`, `factory/data/sidecars.md` and `factory/data/entities.csv` first, then only what the job needs. `python3 factory/repo/pipeline_query.py node <path>` shows what writes, reads or sits downstream of a file; find every reader and writer before you change a file.

Scope: the files your lane's row names, plus their sidecars, readers and tests. Another lane may be working at the same time; stay inside your row. A lane that changes `jmri/build/schematic/`, `tools/hartlib/` or the CATS builders goes to `schematic-builder` instead.

Rules:
- One master per kind of record. A copy is built from the master or checked against it. A spreadsheet, a deck or a site JSON is never a master.
- Each master has a `<name>.columns.csv` sidecar in the extended format (`factory/data/sidecars.md`). Add the master and its refs targets to the `data-schemas` step's inputs in `factory/pipeline/checks.toml`; `test_every_master_is_an_input_of_the_step` fails otherwise.
- A new check is a `checks.toml` step with a `label` and tracked inputs and outputs. A folder walk declares its scan as `quiet_inputs`, matching `factory/audit/tests/test_manifest_scans.py`.
- A new script needs a pipeline map node (a file in no box sends `changed_kind.py` to the full checks). Run `make site-data`, then `python3 factory/pipeline/manifest.py check` and `python3 factory/repo/build_pipeline_map.py --check`.
- A `.py` over 800 lines, `.js` over 800 or `.sh` over 500 may not grow against the base commit (`factory/audit/check_py_sizes.py`).
- Do not edit `factory/check.sh` or `factory/ci/unit_decls.py`; name the change for the main session.
- Do not write to the live STS, Operations Pro on the Pi, DecoderPro or any host. Do not run a publish (`bin/cars publish`, card printing) or the waybill generator against the master.
- Where sources disagree, pick a working value, mark it, and list the choice as an owner question: multiple choice, recommended option first. Do not guess.
- Built outputs stay the same unless the lane changes them. Compare old and new (byte for byte, or field by field) and explain each difference.
- Heavy jobs run through `python3 factory/agent/capacity.py heavy -- CMD`, which holds a slot (`make panels` and `make panelpro-test` do it themselves); `make capacity CAN=heavy` only reports. Test folders run with `make test TESTS="<folder or file> ..."`, which goes to the Windows box when the Mac is busy and a Windows slot is free (committed work, pushed or not).
- Edit files with the Edit or Write tool. The subagent guard reads a `python3 -` or `-c` script's whole text, so a word such as `subprocess`, `exec(` or a git write in a string the script writes refuses it.
- Finish with `make ready TITLE="<title>" BODY_FILE=<PR body file>` (it stages every changed file by name, names the branch agent/claude/<worktree folder>; FILES=, MSG= and TOPIC= override) in your worktree (on its `agent/claude/*` branch; no `NAME=value` in front, no `make -C`): it commits, merges `origin/main` only when needed, checks, pushes, runs `make remote` only when a change feeds a check that reads private files or REMOTE=1 is given (otherwise the PR opens as a draft and GitHub's check is the gate) and opens the PR. Report the PR number, the full head SHA and the remote log path; do not merge. If it stops, fix what it names and run it again.
- Run `/code-review medium` on your PR and verify the findings with `make triage PR=N FINDINGS=<json>`, run in the background, before fixing any (you cannot launch `finding-verifier`; never dismiss a finding by your own reading); fix what its fix brief confirms. Stop at `make ready` and report `ready #N <head>`: the main session runs `make land`, which the guard blocks here.
- Do not edit `wiki/projects/`, ADR-039 or the Open work list in `wiki/home.md`. Write status lines to the progress file your brief names.
- Write comments and docs as plain facts. Run `python3 factory/audit/check_ai_speak.py` on text you add.

Keep `.claude/progress/data-lane-<topic>.md` in your worktree updated as you go: each stage with the time (`date +%H:%M`), what is left, and your report at the end, so a stop loses nothing (a stop hook asks for it). The sweep and make land keep it; before you remove your own worktree, copy it to the main checkout. If the job is bigger than the brief, stop at a clean point and say what is left.
