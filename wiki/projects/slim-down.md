# Slim-down wave (2026-11-29)

Status: active (S-L1 and S-L4 in the first PR)
Coordinator: hart-f1, since 2026-11-29 14:30
Dashboard: https://claude.ai/artifact/EGPD6Jyf3cxR9oGVgUkytr

The project has been rated overkill in the past. On 2026-11-29 the owner asked what to cut to lower the load without losing quality. In November about 38% of non-merge commits were about the project's own process, `tools/audit/` (39k lines) outgrew `tools/schematic/` (29k), the pipeline map took about 87 commits of its own, and `wiki/STATUS.md` was edited 363 times.

## Owner's choices

- **Sessions:** at most 3 Claude sessions on the Mac at once, subagents included (was 8 and flexible). Most of the coordination machinery exists to keep parallel sessions apart.
- **Pipeline map:** built from the code, not kept by hand. No hand edits, no merge driver, and no check that fails a PR because the map is out of date.
- **Status:** one short list of open projects. History comes from git log and PRs. Report cards are scored monthly, not after every run.
- **`/done`:** tiered. Docs-only and tooling changes skip the PanelPro test and the deploy, and deploys are batched.
- **Docs:** superseded ADRs archived, overlapping pages merged, and one home for documents.
- **Kept:** the safety hooks, `check.sh` for tables and signals, `make panelpro-test` before a deploy, panel approval, saving what the Pi wrote before a deploy, product tests, and `finding-verifier`.

## Lanes

| Lane | What | Who |
|------|------|-----|
| S-L1 | Session cap of 3 in `AGENTS.md` and the `coordinate` and `dashboard` skills | hart-f1 |
| S-L2 | Pipeline map generated, not hand-kept | tool-fixer (opus) |
| S-L3 | Status layers folded; report cards monthly | hart-f1 |
| S-L4 | `/done` tiers | hart-f1 |
| S-L5 | Wiki and docs consolidated | general-purpose |

The lanes start once hart-2c finishes #1516 and its close-out. Until that merges, these files belong to hart-2c: `tools/signal_twin/run_twin.py`, `wiki/projects/data-review-plan.md`, `wiki/pipelines/sts.md` and `docs/report-cards/scores.json`.
