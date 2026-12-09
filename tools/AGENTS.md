# Repo tools

Rules for CPython code under `tools/`, on top of the root [`AGENTS.md`](../AGENTS.md). Schematic and panel code also follows [`tools/schematic/AGENTS.md`](schematic/AGENTS.md).

- A change to a script with no tests, or of about 500 lines or more, adds a test for what it changed; a feature adds tests for what it depends on. Name a bigger cleanup in the report instead of starting it.
- In a subagent, edit files with the Edit or Write tool, not a `python3 -` or `-c` script: the subagent guard reads the script's whole text, so `subprocess`, `exec(` or a git write named only in a string it writes refuses it.
- Git in your own worktree (what a subagent may run, `git restore`, the submodule) is in [`wiki/AGENTS_GIT.md`](../wiki/AGENTS_GIT.md), "Claude subagents"; a guard refusal names the command to use instead.
- Heavy checks run off the Mac with `make remote CMD="./tools/check.sh"` on a pushed branch (never for `panelpro-test`, screenshots or deploys); a local full run takes a slot from `make capacity`. Test folders run with `make test TESTS="<folder or file> ..."`: a heavy slot on the Mac, or the Windows box when the Mac is full and the branch is pushed with nothing uncommitted; one quick test file runs directly.
- CPython tools import `hartlib` ([`tools/hartlib/README.md`](hartlib/README.md)); Jython scripts inside JMRI never do.
- The repo is not installed: no root `pyproject.toml`, no `pip install -e`, no `.pth` file. Homebrew's `python3` refuses installs (PEP 668), and an editable install, a `.pth` file or a fixed `PYTHONPATH` names one checkout, so a worktree's script would import the main checkout's code. A script finds its own checkout with the standard hartlib line, then takes the root from `hartlib.root.REPO_ROOT` (never `Path(__file__).parents[N]`) and reaches another folder with `hartlib.root.use("tools/audit")` (never `sys.path.insert`). `check_habits.py` ratchets both (`root-climb`, `path-edit`).
- `check_habits.py` holds the number of comments to the base; a comment that starts `# why:` is not counted. Use it for a reason the code cannot show, such as an import order that matters, never to narrate.
- Habits the 2026-11-26 review found, to avoid (`tools/audit/check_habits.py` ratchets some of them):
  - copying a helper instead of reusing it;
  - `str(exc) from None` (chain `from exc`);
  - `sys.exit` in library code;
  - dates or edit history in comments (decisions go in `wiki/`);
  - tests that search source instead of running it;
  - bare dicts or tuples for records (dataclass, TypedDict, NamedTuple, `Literal`);
  - annotations mypy would reject;
  - `exec` or `globals()` parts instead of real modules.
