# Pipeline follow-up (2026-11-30)

Status: active

The two items left from the [every script in the pipeline](pipeline-coverage-handoff.md) hand-off, run as a project so its lanes, timeline and merges show on the status portal (owner, 2026-11-30). Worked by the session hart-cf; every worktree starts with `make wt TOPIC=<topic> PROJECT=pipeline-followup LANE=<id>`, and ETAs and blockers go in with `make note`.

## Lanes

| Lane | What | Source |
|------|------|--------|
| PF-1 | The entry-file scan in `tools/ops/pipeline_map_coverage.py`, from the #1168 review: check each finding against today's code and fix the ones that still hold, each with a test. Findings: a comment line ending in `\` swallows the next line (important); an apostrophe in an unquoted word; only the first `PYTHONPATH` entry is read (fixed since: every entry is read); reused shell variable names; a cut-off `--help` description; a brittle `hasattr` test. | [hand-off, Follow-ups](pipeline-coverage-handoff.md) |
| PF-2 | Row E7: under load `unit-jmri` goes over the edit hook's 20 s budget, so a `tables.xml` edit reports a failure. The hook prints "not run in the edit hook (over the 20 s budget; check.sh runs it)" as its own visible line: never a silent pass, never a failure. | [hand-off, section E](pipeline-coverage-handoff.md) |

## Done when

PF-1 and PF-2 are merged with their tests, and this page is `Status: done`.
