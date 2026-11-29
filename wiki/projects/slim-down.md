# Slim-down wave (2026-11-29)

Status: done (2026-11-29)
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

## Result

| Lane | PR | Merge |
|------|----|-------|
| S-L1 session cap of 3, S-L4 `/done` tiers | #1517 | 6a6c0e89 |
| S-L3 status folded into the Open work list; report cards monthly; master page caches finished dashboards and `make orient` names missing ones | #1519 | f883c5f0 |
| S-L2 pipeline map built from `tools/pipeline/map/` declarations; the 16,919-line JSON, its merge driver and the staleness check removed; CI picks the same checks on the last 30 PRs | #1520 | 18917d7e |
| S-L5 ADR-038, 9 finished project pages and 5 docs archived; `docs/report-cards/README.md` folded into `wiki/report-cards.md`; "Where pages live" line in `wiki/home.md` | #1521 | 4f73537e |

None of the four changed a live artifact, so nothing was deployed.

Left over after the wave, done in the follow-up PR: the archived follow-ups and loose-ends pages and the historical Digicon schematic, and `triage.py`'s defaults matched to the cap of 3 (2 other processes, 2 verifiers at once). The broken links reported in `HART_DIGICON_SYSTEM.md` and `ops/packages/` resolve in the main checkout; they only failed in a worktree without the `external/lcos-bridge` submodule and the gitignored `media/`. Still open: the stale branch `agent/claude/dr-r11-lcos-sample` edits the removed `pipeline_map.json`. Pruning the audit suite was proposed and not chosen.
