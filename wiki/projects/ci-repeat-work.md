# CI repeat work

Status: proposed (2026-12-14: waits for the owner's go; a freeze exception, owner D1214-e17c: serious repeated work in CI takes priority when found)
Lead: hart-6e, since 2026-12-14 09:10
Goal: Take out work that `make ready` and GitHub's `check` do twice or from scratch on every PR. Every test that guards behaviour stays.

## Done when

- A code PR's `make ready` takes about 5–15 minutes, down from 21–45 (median 34) over the 8 runs measured on 2026-12-14.
- The pipeline-map test takes a few seconds in normal runs; its drawing tests run only when the map page's own code changes (D1214-0878).
- Measured on 5 code PRs after the last lane lands, against the numbers below.

## Where the time went (measured 2026-12-14)

| Part | Time per code PR | Cause |
|------|------------------|-------|
| Full `check.sh` on Windows in `make ready` | 16–20 min | GitHub's `check` runs the same full suite again before merge |
| Golden compare | 9–12.5 min | Main's build is cached per main commit, so nearly every PR builds it from scratch; the PR's own build reused no steps |
| Pipeline-map test | 285 s in CI, 559–585 s on Windows | Rebuilds the real graph and starts a `node` run per layout and hover check |
| CI's slowest shard | 357 s median | `factory/ci/shard_weights.tsv` lists pipeline-map at 49 s and unit-portal at 39 s (measured 285 and 130) |
| report-cards in CI | 16–20 s warm, 140–165 s cold | Its cache is saved only by passing PR runs |
| Package installs in CI | 10–13 s per job | Installed fresh every run |

## Lanes

| Id | What | State |
|----|------|-------|
| A | `make ready` leaves the full suite to GitHub's `check`; the private-file gate and `REMOTE=1` still run it on Windows (D1214-b34d A) | building |
| G1 | Golden compare: main's build starts from the nearest cached main build and rebuilds only changed steps | waits |
| G2 | Golden compare: the PR's build reused nothing. A likely cause, seen in one log: "panels: built, factory/agent/report_cards_gate.py is no step's input", so a changed file that no step reads makes the whole build run | waits |
| PM | Pipeline-map test: cheap graph checks in every run; drawing tests only when the map's code changes (D1214-0878) | waits |
| SW | Refresh the shard weights from measured times | waits |
| G3 | One golden cache for the Mac and Windows, or warm both after each merge | waits |
| CI | Cache CI's package installs; let the push to main save the report-cards cache | waits |
| DS | Deploy tests: about 65 tests each rebuild the same deploy package (about 3.8 s each); build it once per run or cache it by tree hash (100–120 CI job-seconds) | waits |
| SR | Small repeats: the roster test's clone per test (~20 s), portal photo builds (~12), the deploy-script template repo (~10), and ux_fragments' 0.5 s settle (~5) | waits |
| D | (Go unless the advisor finds a reason not to, D1214-636a.) Checks run more than once per PR: the static checks twice in the Windows run (gone with A); guards in make ready, again in make land on the merge, and again in GitHub's `guards` job; the report-cards gate in make ready and again in CI; a full CI rerun after each `update-branch` in make land | waits |
| E | (Go unless the advisor finds a reason not to, D1214-636a.) Merge main into a branch only on a conflict or once at land, and collect review fixes into one push; see [Lane E](#lane-e) | waits |

## Lane E

The cycle: from 12-12 to 12-14, 135 PRs had 300 PR runs of `check` (2.2 each, up to 7), all full. Each fix round and each merge of main into the branch reruns everything: make ready merges main whenever it moved (a new merge base, so the golden base is rebuilt too), and make land's `update-branch` starts one more full run. Proposal: merge main only on a conflict or once at land, and collect review fixes into one push

## For the 12-24 review

- B (D1214-b34d): on a PR, GitHub runs the changed tests plus a core set (guards, mypy, imports, boundaries), with the full suite on main, weekly and nightly. The cost: a test the selector misses turns main red after the merge.
- Per-domain CI: after B. The deploy-script and portal profile (2026-12-14) found their fixes save about 9% of CI, so per-domain CI is worth as much as before; the deploy tests are the first candidate. Portal tests read data outside www/ (JMRI, CATS, the pipeline map, deploy code), so running them only when www/ changes is not safe. The aim is no complete map that must be kept up to date: B uses the existing changed-tests selector, no new map.
- Lean factory measures waste in the code (unreached files, helper copies, path edits), not in the cycle; nothing measured `make ready` time or runs per PR. A proposal: time from `make ready` to merge and runs per PR, both from `gh run list` and the ready logs.
- Scripted /clear (parked, D1214-325a), researched 2026-12-14. A proof of concept that the owner triggers is being built (lane U-clear-poc, D1214-a2b3). It clears only an idle session that has confirmed itself and has every task closed. If its tests go well it may go live before the review. The only way is typing into the terminal; every example found uses tmux (vnx-orchestration, the GGPrompts `/wipe` gist, `clear-claude`), none iTerm2. Reuse: the status line's context share, a decision at Stop while idle, a fixed-form handover loaded by a SessionStart hook. Avoid: fixed sleeps, keys sent into an open permission or question prompt, stale handovers, guessing the tab, clearing while subagents or shells run.
