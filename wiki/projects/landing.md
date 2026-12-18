# Landing the unit redesign patches (2026-12-17)

Status: active (owner's go 2026-12-17 23:08; queue in LANDING-PLAN.md of the Railroad org job folder)
Lead: landing lead, since 2026-12-17 23:10
Goal: Land the freeze patches in the plan's order, each as its own PR that applies to main and passes alone. Fix review findings on the PR, each through finding-verifier.

## Landed

- Step 1: #2716, the map-draw gate.
- Step 2: #2717, safety (CS-105 light from a 20-minute cache, pinging only when the cache is over 10 minutes old; QA test writes a temp folder; broker alias check; forced drop clears the runner marker last).
- Step 3: #2718, data (headquarters.json from the minute portal build).
- Step 11: #2719, spend by department and by model for Headquarters (reader only; auto-merging).

## Open

- Step 5: #2720, deploy. An API job (deploy-fixes, Sonnet, $1.90 cap) checks and fixes 10 review findings in the landing-deploy worktree. Then re-run `make ready`, land with `make land PR=2720`.

## Remaining order

6. Guard patch (test_guards_subagent.py:463 medium on the PR).
7. Redesign patch, rebased on step 5 (test_deploy_stage.py:430 isolated env; move deploy's Mac-store test to a real ship_mac.sh run).
8. Close #2715, naming the redesign PR.
9. Cleanup list, all seven.
10. Follow-ups: the late Pi save PR (ship_pi.sh:68); drop_job.sh:64 and :73; the stale R2 mention in AGENTS.md; the CS-105 ping moved onto the Pi (needs a Pi deploy, the owner's go, ops-pull first, R1).
Step 4 (Headquarters pages) belongs to the HQ lead. Then the safety-gap lane (3.1, 3.3, 3.6 first).

## Hand-off notes

- Patches come from the freeze worktrees (`git diff HEAD --binary` there, applied in a fresh `make wt`). Freeze worktrees: freeze-deploy, freeze-safety, freeze-hq-data; the guard and redesign patches are in `~/Documents/Railroad org/jobs/api-freeze/patches` and `unit-redesign/`.
- A new worktree lacks the external/model-railroad-skills submodule; get it with `git -c protocol.file.allow=always -c submodule.external/model-railroad-skills.url=/Users/lnevo/hart/external/model-railroad-skills submodule update --init external/model-railroad-skills`.
- `make ready` for a one-off needs `ONEOFF=1`. A change that grows Factory needs a row in factory/audit/factory_ceiling.csv. A test must not name a LAN address.
- Workers go through the API (`private/api-jobs/claude-api-job`, Sonnet; Opus only for safety, guard and the final review); a job over $2 goes to hart-93.
