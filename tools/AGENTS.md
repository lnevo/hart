# Repo tools

Rules for CPython code under `tools/`, on top of the root [`AGENTS.md`](../AGENTS.md). Schematic and panel code also follows [`jmri/build/schematic/AGENTS.md`](../jmri/build/schematic/AGENTS.md). How-to and background: [`docs/agent/folder-rules-background.md`](../docs/agent/folder-rules-background.md).

- In a subagent, edit files with the Edit or Write tool, not a `python3 -` or `-c` script. Git in a worktree: [`wiki/AGENTS_GIT.md`](../wiki/AGENTS_GIT.md), "Claude subagents".
- A scheduled or repeated job records how long each of its steps took in the step-timings log (`factory/pipeline/step_timings.sh` or `factory/agent/run_progress.py`); a new job ships with it.
- `gh pr view` on an open PR prints a "gh event listen" hint on stderr, and `gh` has no setting to turn it off. It never reaches a pipe that reads stdout (jq). To read a call by eye, add `2>/dev/null` to that call only; a script keeps stderr, so real errors show.
- Heavy checks run off dev with `make remote`; test folders with `make test TESTS="<folder or file>"`. Run `make test` on more than two files in the background or with a longer time limit; the default is 120 seconds. `make ready` runs the tests of what you changed and of what imports it, so do not run them all first; run one by hand while you work on it. It misses a script that another file runs by its path: run that caller's tests yourself (`git grep -l <name>`). CI answers only whether a merge breaks main, and nothing runs the rest later.
- CPython tools import `hartlib`; Jython scripts inside JMRI never do. The repo is not installed: find the root with `hartlib.root.REPO_ROOT` and other folders with `hartlib.root.use("factory/audit")`, never `Path(__file__).parents[N]` or `sys.path.insert`. `hartlib` and the package `hartops` (ops/lib) are never installed in a virtual environment: every script loads the copy next to it (`check:hartlib-not-installed`).
- `# why:` marks a comment that gives a reason the code cannot show. A change adds no comment lines to Python and grows no docstring: the why goes in the commit or an ADR. Write a test only when it catches a fault no other layer does (CI's static checks, the golden compare in `make ready`, approval fingerprints, the guards, the lane review).
- Avoid: copied helpers, `from None`, `sys.exit` in library code, dates in comments, tests that search source, bare dicts for records, `exec` or `globals()` parts. The background page lists the habits.
- A file over its line limit may not grow against the base commit; new files go under it. The limits are 800 lines for `.py` and `.js` files and 500 for `.sh` files.

## Shared skills plugin

`external/model-railroad-skills` is public; do not edit the submodule here.
- Its skills stay generic: JMRI, stock MQTT, CATS and STS behaviour. No railroad detail, no LCOS or bridge methods, no owner hosts or setup.
- Confirm every rule in the vendor source before it is published. Lessons from this railroad alone stay in this repo's wiki.
- Its MCP servers are read-only except Operations Pro, which may write.
- Scan for railroad and personal names before any publish.
