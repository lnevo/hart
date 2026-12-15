# Code quality to A (2026-12-08)

Status: done (2026-12-08)

Lanes run by hart-24; merge queue held by hart-0a (data-phase2 run), "ready #N" to it, "go #N" back, then `make sync-main` on the other side.

Goal: Lifts the code card from B+ (3.44 on the hand-graded series, 2026-12-07) to A- (3.7) by fixing the penalties the grader names, without gaming it. The rescore at the end includes a hand grade of a sample of the changed files.

On 2026-12-08 the owner asked for this as its own project: fix too many arguments, complexity and the path-setup habits, and stop grading vendored code ("if we change vendor code we have to support it moving forward. Ignore the vendor code").

## Baseline (2026-12-08, `1eb17a777`)

The automatic grader gives 3.499 over 169,221 lines with vendored code left out. A- on the hand series needs about 3.75 on the grader (its +0.051 bias), about 43,000 grade-point-lines.

| Penalty | Grade-point-lines lost | Average points |
|---|---|---|
| Too many arguments (PLR0913) | 29,500 | 0.175 |
| Complexity (C901, PLR0912, PLR0915) | 21,800 | 0.129 |
| Habits (`path-edit` 6.2k, `root-climb` 4.3k, `import-exit` 2.0k) | 13,100 | 0.077 |
| Over the size limit | 8,100 | 0.048 |
| Long defs, untyped, untested, swallowed errors | 12,200 | 0.072 |

## How this project works

- Each lane is one named agent in its own worktree; it ships with `make ready` and the coordinator lands its PR and updates its row here.
- Before and after each change a lane runs `python3 tools/agent/report_cards.py files <paths>`: the grade of each file at `origin/main` and in the working tree, with what still costs points. It exits 1 if a file or the set grades lower. Every file the lane changed, split or added is named.
- A fix is valid only if the code is better for a reader, not just for the grader:
  - no `noqa` or ruff config for a graded rule, no rubric or threshold change, nothing moved to parked or excluded;
  - too many arguments: group the ones that travel together into a real domain type (a frozen dataclass or NamedTuple). Never a `**kwargs`, a dict bag or `*args` that hides them;
  - complexity: split into named steps that each do one thing, with the same behaviour. Never a table of lambdas that hides the branches;
  - behaviour unchanged: existing tests pass unedited unless a test pinned a private signature, and a changed function with no test gets one;
  - no new habits (`tools/AGENTS.md`): copied helpers, dated notes, `from None`, `sys.exit` in library code, more comments than at the base.
- Each PR gets `/code-review medium`. Every finding goes through `finding-verifier` before it is fixed.
- Fable takes the lanes whose complexity sits in dense domain logic (hartlib facts and devices, speed-match analysis); Opus the mechanical ones.

## Lanes

| Lane | Work | Agent | PR | Grade of its files |
|---|---|---|---|---|
| CQ-L0 | Vendored folders out of the grade scope; `report_cards.py files` | hart-24 | #1886 | grader 3.486 → 3.499 |
| CQ-L1a | 10 `tools/schematic` files and their callers | schematic-builder (Opus) | #1892 | 2.837 → 3.609 |
| CQ-L1b | The rest of `tools/schematic` (`device_map_plant` row types and 20 more) | schematic-builder (Opus) | #1905 | 3.463 → 3.856 |
| CQ-L2 | `tools/hartlib` (`devices.py`, `track_names.py` and 12 more) | schematic-builder (Fable) | #1896 | 2.996 → 3.641 |
| CQ-L2b | `railroad_facts.py` split into four modules | schematic-builder (Fable) | #1910 | 1.95 → 3.97 |
| CQ-L2c | `wiring.py` (new `wiring_rows.py`) and `hand_lists.py`, after G6b | schematic-builder (Fable) | #1922 | 2.529 → 3.898 |
| CQ-L3 | `tools/agent` (12 files) | process-engineer (Opus) | #1895 | 3.038 → 3.812 |
| CQ-L4 | Speed-match scripts, `analyze.py` first | tool-fixer (Fable) | #1894 | 2.462 → 3.201 |
| CQ-L5a | `tools/{promo,status,ops,wiring,pipeline,hosts}` | tool-fixer (Opus) | #1891 | 2.364 → 3.617 |
| CQ-L5b | 28 more files in those folders | tool-fixer (Opus) | #1899 | 3.392 → 3.822 |
| CQ-L7 | `.claude/hooks` (guards; same decisions on 280k sample inputs) | process-engineer (Opus) | #1907 | 2.974 → 3.834 |
| CQ-L8 | `tools/agent/worktrees.py`, `land.py` | process-engineer (Opus) | #1916 | 2.004 → 3.761 |
| CQ-L9 | `docs/wiring/scripts/write_inventory.py`, `tools/ops/check_json.py` | tool-fixer (Opus) | #1915 | 2.812 → 3.845 |
| CQ-L6 | Rescore of the code card, the 12-07 method | hart-24 | #1925 | card B+ 3.44 → A- 3.714 |

## Result

The code card is A-, 3.714 on the hand series (grader 3.765 on the 534 hand-graded files, less the +0.051 bias, rechecked). On all 694 graded files the grader went from 3.499 to 3.771, and the C and D files from 32 to 7. Every output stayed byte-identical: panels, approval fingerprints, the inventory workbook, the JSON checks. Each review finding went through `finding-verifier`: 61 findings over 13 PRs, 10 fixed, the rest wrong or style only.

Left:
- The rescore used the 12-07 method (no hand grade of a sample), so the card stays an estimate.
- The margin over A- is 0.014. The costliest files left: `infer_block_lengths.py` 2.30, `sts_push.py` 2.58, `speedmatch/analyze.py` 2.58, `sml_events.py` 2.58, `build_device_map.py` 2.60.
- Near their size limit after this project: `write_inventory.py` 785 and `check_json.py` 795 of 800 lines, `shell_parse.py` 793; the next change to each must split it first.

## Files each lane leaves alone

Open work elsewhere owns these until it lands:
- data-phase2 (hart-0a): `tools/pipeline/map/ops.toml`, `tools/audit/tests/test_check_data.py`, `tools/ops/check_data.py`, `tools/ops/check_json.py`, `tools/audit/check_hand_tables.py`, `tools/schematic/freeze_wiring.py`, `docs/wiring/scripts/write_inventory.py`, `tools/hartlib/src/hartlib/layer_files.py`, `railroad_facts.py`, `wiring.py`, `hand_lists.py`, `tools/schematic/device_map_nodes.py`, `device_map_inputs.py`, `build_device_map.py`, `tools/hosts/gitignored_data_status.py`.
- ax-uplift (hart-77): `tools/agent/land.py` and the helpers only it calls, `agent_outcomes.py`, `friction.py`, `worktrees.py`, `worktree_batch.py`, `.claude/hooks/**`, `.claude/skills/{coordinate,dashboard,deploy}/**`, `.claude/workflows/rescore.js`.
- Every lane: `Makefile`, `tools/pipeline/checks.toml`, `tools/check.sh`, `wiki/home.md`.
