# Pipeline follow-up (2026-11-30)

Status: done (2026-11-30)

The two items left from the [every script in the pipeline](pipeline-coverage-handoff.md) hand-off, run as a project so its lanes, timeline and merges show on the status portal (owner, 2026-11-30). Worked by the session hart-cf; every worktree starts with `make wt TOPIC=<topic> PROJECT=pipeline-followup LANE=<id>`, and ETAs and blockers go in with `make note`.

## Lanes

| Lane | What | Source |
|------|------|--------|
| PF-1 | The entry-file scan in `tools/ops/pipeline_map_coverage.py`, from the #1168 review: check each finding against today's code and fix the ones that still hold, each with a test. Findings: a comment line ending in `\` swallows the next line (important); an apostrophe in an unquoted word; only the first `PYTHONPATH` entry is read (fixed since: every entry is read); reused shell variable names; a cut-off `--help` description; a brittle `hasattr` test. | [hand-off, Follow-ups](pipeline-coverage-handoff.md) |
| PF-2 | Row E7: under load `unit-jmri` goes over the edit hook's 20 s budget, so a `tables.xml` edit reports a failure. The hook prints "not run in the edit hook (over the 20 s budget; check.sh runs it)" as its own visible line: never a silent pass, never a failure. | [hand-off, section E](pipeline-coverage-handoff.md) |

## Done when

PF-1 and PF-2 are merged with their tests, and this page is `Status: done`.

## Results

- PF-1: each #1168 finding checked against the code of 2026-11-30. Already fixed on main, with tests, by d4560af8e (2026-11-26): the comment ending in `\` (the shell ends it at its line; make's own text carries on, as make reads it), the apostrophe, and every `PYTHONPATH` entry read. Fixed now, with tests: a reused shell variable name holds its last assignment above the line, and one set to a host path is not read from there on, except inside an if or case and for ROOT (the first assignment used to hold for the whole file); a sourcing file gets the sourced file's values at its end; `--help` gives the docstring's whole first sentence. Kept: the `hasattr(COV, "MANIFEST")` assertion, the only guard that coverage reads no manifest of its own (the review of #1546). The scan's `--list` output on the repo is unchanged.
- PF-2: row E7 was already built on main by d4560af8e (2026-11-26): `.claude/hooks/check_after_edit.py` prints "not run in the edit hook (over the 20 s budget; check.sh runs it)" on a line of its own, on stderr and in Claude's context, never a failure; three tests in `tools/audit/tests/test_guards_after_edit.py` cover it and pass. The hand-off page's row said "Tracked only, not built"; it now says built.
