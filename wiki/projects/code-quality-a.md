# Code quality to A (2026-12-08)

Status: active
Claimed: worktree-agent-a2bea48da9e150d6e, /Users/lnevo/hart/.claude/worktrees/agent-a2bea48da9e150d6e, since 2026-12-08 02:26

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

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| CQ-L0 | Leave `vendor/` folders out of the grade scope (`check_py_sizes.in_scope`); `report_cards.py files` for the lanes; this page | hart-24 | | |
| CQ-L1 | `tools/schematic/**`: arguments, complexity, habits | schematic-builder (Opus) | | |
| CQ-L2 | `tools/hartlib/src/**` except the G6 files: complexity in `devices.py`, `track_names.py` and the rest | schematic-builder (Fable) | | |
| CQ-L2b | `railroad_facts.py`, `wiring.py`, `hand_lists.py`, after G6 (data-phase2) lands | schematic-builder (Fable) | | waits on G6 |
| CQ-L3 | `tools/agent/**` except the AX lanes' files; `.claude/hooks/**` after AX-L1 lands | process-engineer (Opus) | | |
| CQ-L4 | `jmri/layouts/hart/scripts/speedmatch/**`, `analyze.py` first | tool-fixer (Fable) | | |
| CQ-L5 | `tools/{ops,status,wiring,audit,pipeline,hosts,promo}/**` except data-phase2's files | tool-fixer (Opus) | | |
| CQ-L6 | Rescore the code card, with a hand grade of a sample of the changed files | rescore workflow | | |

## Files each lane leaves alone

Open work elsewhere owns these until it lands:
- data-phase2 (hart-0a): `tools/pipeline/map/ops.toml`, `tools/audit/tests/test_check_data.py`, `tools/ops/check_data.py`, `tools/ops/check_json.py`, `tools/audit/check_hand_tables.py`, `tools/wiring/freeze_wiring.py`, `tools/wiring/write_inventory.py`, `tools/hartlib/src/hartlib/layer_files.py`, `railroad_facts.py`, `wiring.py`, `hand_lists.py`, `tools/schematic/device_map_nodes.py`, `device_map_inputs.py`, `build_device_map.py`, `tools/hosts/gitignored_data_status.py`.
- ax-uplift (hart-77): `tools/agent/land.py` and the helpers only it calls, `agent_outcomes.py`, `friction.py`, `worktrees.py`, `worktree_batch.py`, `.claude/hooks/**`, `.claude/skills/{coordinate,dashboard,deploy}/**`, `.claude/workflows/rescore.js`.
- Every lane: `Makefile`, `tools/pipeline/checks.toml`, `tools/check.sh`, `wiki/home.md`.
