Context: 21% at 2026-12-29 17:14 EST, Cloud Engineer 1, model claude-opus-5-6
Goal: none; JOB 125 is done.
Open jobs: none
Next step: wait for the next brief.
Latest result: JOB 125, in full below. No code, test or PR changed.
Local setup hints: worktrees /home/user/w88 and /home/user/w94 need external/model-railroad-skills at the pinned commit and /usr/bin first on PATH (rm is a shim here).

JOB 125 RESULT (Cloud Engineer 1)

Crew report, not owner approval. Read-only: no code, test or PR was changed.

## Short answer

- **Most tests kept: agents' second reads, not a CI check.** On 12-25 and 12-26, reads that called a test "the only check of a real behaviour" led to 227 landed cuts being put back, and five more cut PRs (192 tests by their titles) being closed.
- **Most PRs failed: the `habits` test-count check.** It failed 58 runs on 21 PRs between 12-12 and 12-21. It delayed trims far more than it ended them: 19 of the 21 merged, and one (#2793) was closed because of it. It has been out of CI since 12-22 (#3098).
- **Fix rounds after review findings added at least 8,057 test lines in 30 days** (232 commits, 174 PRs). My soft estimate of the real figure is 12,000 to 15,000.
- **"Guards stop every trim" is not what the record shows.** Large cuts landed when the tests left with their code or on a named owner decision: #3184 (515 fewer tests), #3203 (317), #3168 (266), #3319 (216), #3172 (182), #3101 (158).

## a. What stopped the trims

**1. Second reads of the test cut waves (most tests)**
- Landed cuts: #3215 (68), #3216 (112), #3217 (13), #3218 (28), #3228 (6) = 227 tests.
- All 227 were put back: #3219 (3), #3220 (5), #3221 (26), #3222 (10), #3223 (1), #3224 (8), #3234 (28), #3235 (75), #3236 (19), #3237 (52). These counts come from the PR text; I did not compare the test files one by one.
- Closed without landing: #3226 (39), #3227 (44), #3229 (40), #3232 (38), #3233 (31).
  - #3226 and #3229 closed on their own reads (9 of 30 and 11 of 40 rows wrong).
  - #3227, #3232 and #3233 were closed by the Superintendent because wave 1, cut by the same method, was being undone.
- The full restore went further than the findings. In JOBs 72 to 83, 179 of 659 rows (27%) were called "only guard". Rows called covered, or guarding nothing, went back too. Rows may repeat between jobs, and those reads ran no tests.
- During those reads the crew was told to count speed as a behaviour worth guarding, and to answer "unsure" when the covering code was not read. Both widened what was kept.
- Result: the `rerail.md` line "No test cut waves. A test leaves only with the code it tests", eased on 12-27 for duplicates with a proof for each test (D1227-7f5a). Under that, #3396 (5) and #3397 (32) landed.

**2. The `habits` test-count check (most PRs)**
- Failed on "test functions fell": #2436, #2439, #2481, #2539, #2565, #2574, #2577, #2595, #2647, #2658, #2660, #2690, #2703, #2710, #2726, #2728, #2759, #2793, #2849, #2934, #2959.
- Most failed runs: #2658 (8), #2703 (5), then #2439, #2565, #2710 and #2934 (4 each).
- Only 25 of the 58 failures named a line or branch no longer tested. The other 33 named only the lower count. Several of those were a missing or broken coverage record, repaired in #2262, #2423, #2445, #2457 and #2463.
- It made agents keep, restore or add tests in #2439, #2574, #2595, #2726, #2793 and #2934.
- #2726 is the clearest override of an owner choice: 4 of 7 duplicate checks the owner had approved for removal were put back to pass it. The owner later ordered them deleted (D1222-00b7, #3082).

**3. Rule lines and owner decisions**
- D1213-d3f4 (keep tests, cut only repeats of built values), D1213-06a3 (cut only tests of deleted code) and D1213-b62a. Together they dropped repo-trim's later test trims, which had listed about 4,000 tests as redundant.
- "Never cut a test file named as a ruling enforcer" (repo-trim history) kept tests by name in #3099, #3101, #3102 and #3110.
- D1222-d180: the owner kept all 32 rows of the keep list (#3126).

**4. Other reviews**
- #2715 closed after two reviews said the change stopped testing how the gates are wired. Those findings were not verified.
- #3184's fix rounds put back tests of code that stayed (172 and 111 lines).
- JOB 14 found no row that qualified for a cut.

**5. Smaller stops**
- `report-cards` failed #2439 and #2832. `factory-ceiling` failed #2903.
- Closed for low value, as duplicates or as replaced: #2518, #2903, #3116, #3118, #3494, #3503.

## b. Tests added in fix rounds, 11-29 to 12-29

| Group | Commits | PRs | Test lines added | New test files |
|---|---|---|---|---|
| Commit subject says it is a review fix (the floor) | 232 | 174 | 8,057 | 17 |
| Later commit in a PR whose text mentions findings (possible) | 1,125 | 344 | 20,279 | 37 |
| Wrongly cut tests put back (counted apart) | 15 | 12 | 2,159 | 6 |

- The floor commits also removed about 5,300 test lines, so their net is about +2,900. About 85% of the added lines are in Factory code.
- The 12,000 to 15,000 estimate comes from reading about 60 commit subjects drawn from the second group; roughly a quarter looked like fix rounds. It is a judgement, not a count.
- For scale, all work in the window added 205,102 test lines and removed 140,868, including one reformat of 31,001 lines (#1678). The table leaves #1678 out.

**Method:** every non-merge commit that reached main in the window (5,039 commits, 1,965 PRs), counting added lines in test files with git's rename detection. Commits were sorted by subject and PR text, and false matches in the first group were removed by hand.

**It cannot see:** fixes folded into a commit before the first push; fix rounds that do not say so; replacement PRs whose first commit already holds the fixes; PRs closed without merging; or whether the finding asked for the test. Moved lines can count as added.

## Where the record is thin

- The 96 main trim PRs have no review threads or review comments on GitHub. Findings survive only in PR text, commit messages and comments here.
- `make ready` refusals, guard-block logs and the full decision records are not on GitHub, so stops before a push are missing from these counts.
- I could not confirm from the repo whether the owner approved putting all 227 back (D1225-778b).

**Risk:** the 27% rests on agents reading code without running it, so it shows neither that those tests were needed nor that the rest were safe to cut.
