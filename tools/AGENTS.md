# Repo tools

Rules for CPython code under `tools/`, on top of the root [`AGENTS.md`](../AGENTS.md). Schematic and panel code also follows [`jmri/build/schematic/AGENTS.md`](../jmri/build/schematic/AGENTS.md). How-to and background: [`docs/agent/folder-rules-background.md`](../docs/agent/folder-rules-background.md).

- In a subagent, edit files with the Edit or Write tool, not a `python3 -` or `-c` script. Git in a worktree: [`wiki/AGENTS_GIT.md`](../wiki/AGENTS_GIT.md), "Claude subagents".
- A scheduled or repeated job records how long each of its steps took in the step-timings log (`factory/pipeline/step_timings.sh` or `factory/agent/run_progress.py`); a new job ships with it and goes in `factory/ci/job_timings.toml`, whose unprofiled list only shrinks.
- `gh pr view` on an open PR prints a "gh event listen" hint on stderr, and `gh` has no setting to turn it off. It never reaches a pipe that reads stdout (jq). To read a call by eye, add `2>/dev/null` to that call only; a script keeps stderr, so real errors show.
- Heavy checks run off dev with `make remote`; test folders with `make test TESTS="<folder or file>"`.
- CPython tools import `hartlib`; Jython scripts inside JMRI never do. The repo is not installed: find the root with `hartlib.root.REPO_ROOT` and other folders with `hartlib.root.use("factory/audit")`, never `Path(__file__).parents[N]` or `sys.path.insert`. `hartlib` and the packages `hartlayout` (jmri/lib) and `hartops` (ops/lib) are never installed in a virtual environment: every script loads the copy next to it (`check:hartlib-not-installed`).
- `check_habits.py` ratchets comments; `# why:` marks one that gives a reason the code cannot show. A change adds no comment lines to Python and grows no docstring: the why goes in a test, an ADR or the commit.
- Avoid: copied helpers, `from None`, `sys.exit` in library code, dates in comments, tests that search source, bare dicts for records, `exec` or `globals()` parts. The background page lists the habits.
- Fix the cause, not the symptom: a check that fails stays failing until the code or data it checks is right; never loosen a check or add an exclusion to make it pass unless the brief says so.
- A file over its line limit may not grow against the base commit; new files go under it (`python3 factory/audit/check_py_sizes.py`). A new script gets a box in `factory/pipeline/map/<lane>.toml` (`make site-data`, then `python3 factory/repo/build_pipeline_map.py --check`).

## Shared skills plugin

`external/model-railroad-skills` is public; do not edit the submodule here.
- Its skills stay generic: JMRI, stock MQTT, CATS and STS behaviour. No railroad detail, no LCOS or bridge methods, no owner hosts or setup.
- Confirm every rule in the vendor source before it is published. Lessons from this railroad alone stay in this repo's wiki.
- Its MCP servers are read-only except Operations Pro, which may write.
- Scan for railroad and personal names before any publish.
