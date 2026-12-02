# Repo tools

Rules for CPython code under `tools/`, on top of the root [`AGENTS.md`](../AGENTS.md). Schematic and panel code also follows [`tools/schematic/AGENTS.md`](schematic/AGENTS.md).

- CPython tools import `hartlib` ([`tools/hartlib/README.md`](hartlib/README.md)); Jython scripts inside JMRI never do.
- Habits the 2026-11-26 review found, to avoid (`tools/audit/check_habits.py` ratchets some of them):
  - copying a helper instead of reusing it;
  - `str(exc) from None` (chain `from exc`);
  - `sys.exit` in library code;
  - dates or edit history in comments (decisions go in `wiki/`);
  - tests that search source instead of running it;
  - bare dicts or tuples for records (dataclass, TypedDict, NamedTuple, `Literal`);
  - annotations mypy would reject;
  - `exec` or `globals()` parts instead of real modules.
- Process budget (`tools/audit/check_process_budget.py`, rulings in [`docs/pipeline-map/checks-and-remote.md`](../docs/pipeline-map/checks-and-remote.md)): a new hook, named agent, check (a `tools/pipeline/checks.toml` step) or ADR retires or merges one of the same kind in the same PR; skill and agent description words stay under a fixed cap and process Python lines under one that falls 10 percent each quarter, both in `tools/audit/process_budget.json`. A skill only one folder needs goes in that folder's `.claude/skills/`.
