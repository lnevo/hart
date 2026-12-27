# Rerail: cut the factory down (2026-12-25)

Status: done (2026-12-27)
Goal: Cut the factory down to what earns its keep, in ten waves and a closing sweep, without losing a safety guard. What stays must be reliable, so agents need no chores and the owner can trust the portal.

The owner planned this section by section on 2026-12-25, approved the plan as final and gave the go for the whole order. This page is the project's state. A fresh session or a cloud agent works from this page alone. It replaces the old lanes R1 to R5 and C1; PR #3243 is now lane W0b.

The plan comes from read-only audits. Line numbers are from `main` on 2026-12-25 and will drift. A lane checks each claim it acts on before it changes anything.

## How it runs

### Roles

| Role | Does | Tells the owner |
|------|------|-----------------|
| Chief Engineer | Leads rerail: runs the order, briefs and launches lanes on a go from the Dispatcher, lands their PRs, keeps this page current. Builds nothing in the main checkout | Projects and ETAs: what landed, what runs, what is next and when. One line per milestone; at each wave's end, the before and after numbers |
| Dispatcher | The desk: decides where and when each lane runs, keeps every asset busy, keeps one short desk file, tells the lead what is free | Who is running, on what, and who is stuck. One short update on a change, and when he asks |
| Superintendent | The owner's assistant: plans with him and answers him. Launches and builds nothing; a go that means work goes to the Dispatcher as an order | Only what departs from the plan, is skipped or goes quiet. Spot-checks what landed. Does not repeat the other reports |

Each role starts with `make tab TITLE="<role>"`, ReadNotifications and `make orient`. Until wave 3 makes the portal reliable, these reports are how the owner knows. After it, the reports shrink to what the page cannot show.

### Rules for every lane

- One lane, one PR, in a worktree. The lead launches on `make capacity` and a go from the Dispatcher.
- History check first: look in git for an earlier version before building new.
- A change to a guard, a hook that refuses, the landing code, `check.yml` or `wiki/rulings.toml` takes a test and a high review with a `Reviewed:` line.
- Nothing here touches the layout, the Pi or the Windows box. Each section's MUST STAY list holds.
- No test cut waves. A test leaves only with the code it tests. Since 2026-12-27 a duplicate test may also go, with a proof for each test that another one catches the same fault (D1227-7f5a).
- Done means used: one real job went through it and it showed where the owner reads.
- Every wave records before and after in [Before and after](#before-and-after).
- A change the owner sees on the portal goes to him as a preview before it is live. No cut on the portal beyond what is decided.
- Machinery choices are the lead's. The owner gets only what he sees, uses or does by hand.
- Two lanes never hold the same file: check with `git grep` before a launch.
- Lane ids start with W, since the PR reader takes only ids that start with a letter. A PR body opens with `Lane: W1a of rerail`.

### When work stops for the owner

- Only at three things: a safety matter, a preview of a portal change, and a deletion of something he uses.
- A question goes to the decisions tray. The lane goes on with what does not depend on it, and the lead moves the next lane up.
- When the owner is away nothing waits for him: a process question the plan does not settle goes to two advisers, the advisor agent (Fable) and Neon, with the strategy in it: keep it light, no new machinery unless it removes more than it adds, no guard lost, no chores. If they agree and are sure, it is done and listed for his review; if they differ, the lighter option that loses no guard is taken and both views are listed. What is only his is held as a draft PR or a tray question. A question to Neon holds no private name, host detail or way past a guard.
- Overnight the order keeps running. What needs him waits as a draft PR or a tray question and is listed for the morning.
- Talking to him: short plain sentences, no tables, no jargon, no unasked offers, never a choice between two internals. Bring him every cut on the portal with what the tile shows today. The report cards stay. Never call them frozen or dead. Say the plan and an ETA at the start, a line per milestone, and at the end what was skipped, failed or not checked.

### Keep the work going

- The go covers the whole order. When a lane lands, the next one launches. Nobody waits for the owner between lanes.
- A blocked or failed lane never holds the others. The lead notes the blocker in its State cell and launches the next lane whose files are free.
- Heartbeat: the Dispatcher checks every 20 minutes. If no lane runs and the order is not done, it launches the next or wakes the lead. If the lead does not answer in two checks, it starts a fresh lead from this page.
- Sessions clear themselves at a milestone past 30% with a recap under 1,400 characters that names this page.
- When the Mac plan nears its limit, the cloud Engineers, the API lanes and the crew carry on, and the Dispatcher tells the Superintendent.

### Use every asset

- Mac: the lead, the desk and local lane agents, by `make capacity`.
- Windows box: heavy check and test runs (`make remote`) and the Windows Engineer session, only while no layout holder is set (R74).
- Cloud Engineers 1 to 3: lanes that need only the repo. Their briefs name repo paths only. They report on PR #2780.
- API lanes through the API launcher, within its daily budget and cap. This is code-cleaning work.
- The Codex and Grok crew (read-only): high reviews, the W4a parity check, finding checks and second opinions.
- A lane goes to the cheapest asset that can do it. A review never waits for the Mac when the crew or a cloud Engineer is free. The Dispatcher reads `make capacity` and the usage meters each hour until W9a.

### What runs beside what

Waves 0, 1 and 2 go in order. After wave 2, waves 3, 4 and 5 can run side by side: 3 holds `factory/status` and the page scripts, 4 holds the worktree and housekeeping tools, 5 holds the session tools and hooks. Waves 6 to 9 follow as slots free up. Wave 10 starts when wave 9 is done.

## Lanes

Rows are in execution order.

| Lane | What | State | PR | Agent |
|------|------|-------|----|-------|
| W0a | The final plan and its lanes on this page | Done | #3244 | docs-keeper |
| W0b | Department budgets dropped | Done | #3243 | lead |
| W1a | Back to `make land` and `land-wait`, no alias; retired stubs, old aliases and dead landing code go | Done | #3246 | process-engineer |
| W4a-fix | `ship.py`'s sweep rechecks before it removes, keeps earlier rescue refs, deletes only an unmoved branch (high review) | Done | #3248 | process-engineer |
| W1b | Landing guard narrowed to commands that land; main-checkout edit block back; block log trimmed to 30 days (high review) | Done | #3257, #3298 | process-engineer |
| W1c | Risky paths become a real gate on one short list (high review) | Done | #3255, #3268 | process-engineer |
| W1d | The PR-owner stop reminder goes; the session-start list of unlanded PRs stays | Done | #3251 | Cloud Engineer 2 |
| W1e | Every `make highball` and stale `make land` line reworded; merging.md describes what exists | Done | #3250 | Cloud Engineer 3 |
| W2a | Tiny test files batched by folder; shard weights go | Done | #3253, landed inside #3258 | Cloud Engineer 1 |
| W2b | Checks chosen by kind of change: the folder sets the base list, the declared reads add to it (high review) | Done | #3280, #3291 | Cloud Engineer 1, then 3 |
| W2b-2 | Main accepts the PR's run for the same tree, after W2b (high review) | Done | #3295 | process-engineer |
| W2c | Four test groups, after W2b; kept only if the run is about 30 s shorter | Done; stays at three groups, a fourth saves nothing | #3300 | process-engineer |
| W2d | Lint ratchet stops failing PRs; notice machinery, repeated CI steps and stale rows go | Done | #3258 | Cloud Engineer 1 |
| W2e | ai-speak leaves the general briefs; named only for a new website page | Done | #3245 | tool-fixer |
| W1f | The golden gate no longer reads the live build-times feed | Done | #3247 | process-engineer |
| W2f | `make ready` drops the named tests and the portal build; it keeps the quick text checks and what needs the private plan (high review) | Done | #3294 | process-engineer |
| W2g | The nine slowest test files run on their own, so no group waits for one of them | Done; the middle of three runs is 3 min 36 s against 4 min 34 s before, over the goal of 3 minutes | #3325 | Windows Engineer |
| W2h | The check runs on three machines, spread by a list of measured job times that one command writes (the owner's yes to the list: D1226-7431) | Done; the middle of three runs is 192 s from start to end of `check` | #3327 | Windows Engineer |
| W2i | A checkout that stands still is tried again; a fourth machine for the check, first try | Done; the first try of the fourth machine missed one limit by 1 s, so W2j tried it again | #3335 | Windows Engineer |
| W2j | Three against four machines on the same code in the same hour, six runs in turn | Done; the fourth machine is dropped for good: the middle was 171 s with four and 181 s with three, and 12 s less were asked for | #3339, #3340 (comparison drafts) | Windows Engineer |
| W3a | One record per job, written by the launch command | Done | #3274 | process-engineer |
| W3b | The portal's lanes come from the record and GitHub; the old lane machinery goes, in four steps (the first after #3257, the rest once W3a has run a day) | Done in four steps; step 4 took out the old lane code on 2026-12-27 | #3308 (replaces #3305), #3315 (replaces #3311), #3372, #3390 | Cloud Engineer 1, process-engineer, then tool-fixer |
| W3b-2b | Five small faults on the status pages that step 2's data brings out: two different lane counts, overlapping labels (on top of W3b step 2, lands with it) | Done | #3318 | site-builder |
| W3b-4a | The texts of W3b step 4 on how the status pages go live | Done | #3332 | Cloud Engineer 2 |
| W3f | One upload path for the `/status/` pages | Dropped, not needed: since 2026-12-18 (commit 2f3948b36) the minute job sends changed pages by itself; the texts that said otherwise are W3b-4a | | |
| W3h | The site deploy checks the login of the admin pages before it uploads (high review) | Done | #3334 | Cloud Engineer 2 |
| W3i | Each crew session's context shows among the sessions, one row per session, read from that session's own comment on #2780 | Done | #3370 | Cloud Engineer 2 |
| W3c | The five views show ETAs, states and who, and the portal gets a one-week count per guard rule (preview to the owner first); each number both page sets show is worked out once | Done in four parts, without a preview by the owner's decision (D1227-d0c2, D1227-b9da) | #3369, #3371, #3374, #3375 |  |
| W3g | The two page sets share their page code; nothing visible changes | Done; the seven pages look the same | #3373 | |
| W3d | Dashboard and coordinate skills cut to what is true | Done | #3288 | Windows Engineer |
| W3e | One set of portal pages, the set the owner reads; the second set goes (preview to the owner first) | Dropped as written (D1226-f233): both page sets stay; shared code goes under W10b | | site-builder |
| W4a | Parity check of the two worktree sweeps (read-only) | Done | | repo-auditor |
| W4b-0 | `ship.py`'s sweep moves a dirty merged worktree aside whole after 24 hours, and works under cron (high review; after W4a-fix) | Done; proved on a real old worktree | #3297 (replaces #3282, #3285 and #3293) | process-engineer |
| W4b-1 | `ship.py`'s sweep can report each worktree and do a dry run; nothing calls it yet (high review) | Done | #3310 (replaces #3306) | process-engineer |
| W4b-2 | The hourly job uses `ship.py`'s sweep; `worktrees.py` goes (after W4b-1 and W3b step 1; high review) | Done; its first hourly run was read and is right | #3319 (replaces #3314) | tool-fixer |
| W4c | Claims and "Up for grabs" go; the deploy lock stays | Done | #3283 | Cloud Engineer 2 |
| W4d | Hourly job split into named jobs; docs index, old notes and old rows trimmed | Done; the switch to one sweep is W4b-2 | #3275, #3292 | Windows Engineer, then Cloud Engineer 1 |
| W5a | Hand-off start and unread session records go; start block shortened | Done | #3284 | process-engineer |
| W5b | The clear command caps the file a recap names | Done | #3267 | Cloud Engineer 3 |
| W5c | One command records a chat decision; one search; questions wait in the tray | Done | #3261 | Cloud Engineer 3 |
| W5d | One short desk file, open orders only | Done; no code changed | | Dispatcher |
| W6a | Withdrawn rulings to the archive; merge driver goes; rule page built from rulings.toml (high review) | Done but for the rule page, now W6c | #3266, #3277, #3290 | Windows Engineer, then Cloud Engineer 3 |
| W6c | The rule page is built from `rulings.toml`, and the Agents page stops typing counts by hand (after W8b and #3268; preview to the owner first) | Done; the owner said yes (D1226-1ca7) and has seen it live | #3324 | site-builder, then Cloud Engineer 3 |
| W6d | A changed rule must name the owner's decision, and `check_rulings.py` looks the id up in the records (D1226-4791; high review) | Done | #3329 | Cloud Engineer 2 |
| W6b | Stale text fixed; idle features' text and done pages go | Done | #3256, #3260, #3270, #3338, #3357, #3359, #3368 | Cloud Engineers 2 and 3 |
| W7a | Engineering page shows what is inside a landing, from GitHub's clock | Done | #3265, #3287 | Cloud Engineer 2, then site-builder |
| W7b | Hand-kept timing files and the per-test log go | Done; the owner said yes (D1226-7431) | #3276, #3323 | Cloud Engineers 2 and 3 |
| W8a | Report cards scored nightly by one script | Done; the first nightly run with all five cards is 2026-12-27 | #3269, #3278, #3316 | Windows Engineer |
| W8b | The portal's report card views read the nightly results | Done | #3296 | Cloud Engineer 3 |
| W8c | Report card pages rewritten short and archived | Done | #3321 (replaces #3301) | Cloud Engineer 3 |
| W9a | `make capacity` prints one line per pool | Done; the pool lines are on the portal since W3c | #3263, #3374, #3375 | Cloud Engineer 3 |
| W9a-fix | The portal and `make capacity` read the usage files from `~/.cache/hart/usage`, outside Documents, which macOS guards | Done | #3286 | Windows Engineer |
| W9b | API hold from real spend; Grok meter fixed; Codex launch path | Done; the Grok meter runs as a login job (D1226-6bcb) | #3273, #3307 | Cloud Engineer 2, then tool-fixer |
| W10a | Each section of the factory code read for what can be simpler or used twice (read-only); every section is read again after wave 9 | Done; every section was read again on 2026-12-27, and lanes W10c-33 to W10c-38 came from it | | crew, Cloud Engineers |
| W10b | One check over all sections for code and methods they can share (read-only), including what both page sets can share | Done; W10c-11, -12, -13, -15, -21 and -33 were built from it, and the other small items are dropped | | Cloud Engineers 3 and 1 |
| W10c | Fix lanes from the checked findings of W10a and W10b, one PR per section | Done: W10c-2 to W10c-25 and W10c-27 to W10c-38; W10c-1 dropped, W10c-26 went into W10c-31 and W10c-32 | #3313 | by section |
| W10c-3 | The command guards read more ways of writing a git or Python command (high review; the owner's yes: D1226-58cc) | Done | #3337 | process-engineer |
| W10c-4 | `factory/pipeline/` loses what nothing uses; no check changes what it does | Done | #3344 | Cloud Engineer 3 |
| W10c-5 | Session and notice hooks lose what nothing uses; the bulletin board goes | Done | #3345 | Cloud Engineer 3 |
| W10c-6 | Agent and ship code loses what nothing uses (high review) | Done | #3346 | Cloud Engineer 2 |
| W10c-7 | The command guards read more command forms; some hook tidying (high review) | Done | #3348 | process-engineer |
| W10c-14 | The command guards read more launcher options | Done | #3356 | process-engineer |
| W10c-8 | The landing checks stay true until the merge | Done | #3358 | process-engineer |
| W10c-9 | Repo tools lose what nothing uses | Done | #3347 | Cloud Engineer 3 |
| W10c-10 | `factory/ci/` and `factory/audit/` lose what nothing uses | Done | #3349 | Cloud Engineer 3 |
| W10c-11 | One lock rule for worktrees (high review) | Done | #3351 | |
| W10c-12 | The ship tests share one setup | Done | #3353 | |
| W10c-13 | Three repo checks run git through one shared helper | Done | #3352 | Cloud Engineer 3 |
| W10c-15 | The tests share one module loader | Done | #3354 | |
| W10c-16 | No unlanded-PR alarm while a lane's ETA is ahead; the triage give-up text says when the process list was unreadable | Done | #3361 | Cloud Engineer 1 |
| W10c-17 | `make land` checks its Python first; a warning's words and two lock tests (high review) | Done | #3362 | Cloud Engineer 2 |
| W10c-18 | Small fixes in the repo tools | Done | #3363 | Cloud Engineer 3 |
| W10c-19 | The golden engine list names every file it uses (high review) | Done | #3364 | Cloud Engineer 1 |
| W10c-20 | The golden contract names the rulings files (high review) | Done | #3366 | Cloud Engineer 2, then tool-fixer |
| W10c-21 | The alarm for an unlanded PR stays quiet when the PR has the `hold` label | Done | #3391 | Cloud Engineer 2 |
| W10c-22 | The first half of the status portal's code loses its unused parts; the pages look the same | Done | #3380 | tool-fixer |
| W10c-23 | The CI scripts and the guard tests lose unused code and repeated helpers (high review) | Done | #3381 | tool-fixer |
| W10c-24 | When main is red, one PR at a time lands as its fix (high review) | Done | #3377 | process-engineer |
| W10c-25 | Two clear runs for one session cannot both type (high review) | Done | #3376 | tool-fixer |
| W10c-27 | The pipeline manifest loses unused names and one of its two path checks | Done | #3383 | Cloud Engineer 2 |
| W10c-28 | `factory/repo/` loses unused code and repeated tests | Done | #3382 | Cloud Engineer 2 |
| W10c-29 | Three unused parts of `factory/agent/` go | Done | #3379 | Cloud Engineer 3 |
| W10c-30 | Next up lists open lanes only; one slow pool leaves the others; unused tool options go | Done | #3384 | Cloud Engineer 1 |
| W10c-31 | Two hooks lose duplicate code; no guard changes what it does (high review) | Done | #3378 | process-engineer |
| W10c-32 | The stored after-merge steps go and the owner inbox stays (D1227-9bdb); two small fixes in the landing clean-up and the job records' list of worktrees (after W3b step 4; high review) | Done | #3392 | process-engineer |
| W10c-33 | Small helpers of `factory/agent/` that read and write files are shared | Done | #3386 | tool-fixer |
| W10c-34 | The guard tests lose copied set-up; a failed clean-up of a temporary worktree really tries again (high review) | Done | #3389 | process-engineer |
| W10c-35 | The report-card data file loses keys no page reads; the agent tests share their set-up | Done | #3388 | Cloud Engineer 1 |
| W10c-36 | The status build loses fields and keys no page reads; the pages look the same | Done | #3393 | Cloud Engineer 3 |
| W10c-37 | The lead tools lose code only tests used; a question counts as shown only when it was printed | Done | #3394 | Cloud Engineer 2 |
| W10c-38 | More tests share their set-up; no test leaves | Done | #3387 | Windows Engineer |
| W10d | What belongs in housekeeping moves into W4d's named jobs | Done in W10d-1 to W10d-4 | | tool-fixer |
| W10d-1 | Housekeeping deletes a held worktree 30 days after it was moved (high review) | Done | #3328 | process-engineer |
| W10d-2 | `make codex-review` keeps a report given as Codex's last message; `make answer-status` shows a decision recorded in chat | Done | #3330 | Cloud Engineer 2 |
| W10d-3 | Old notes go to the archive folder and are kept; Codex job folders over 30 days old are deleted (high review) | Done: the owner answered B (D1226-f870), so archived notes are kept | #3341 | Cloud Engineer 1 |
| W10d-4 | Review worktrees no longer stay behind in the Mac's temporary folder | Done; the hourly cleaning was dropped, so no owner question is left | #3343 | tool-fixer |
| W10f | Schematic tests that fail in some shuffled orders | Done | #3320 | schematic-builder |
| W10e | Close-out: no loose ends, final numbers against the expected ones | Done: the numbers, the known limits and the list for the owner are on this page | #3395 | lead |
| W10g-1 | Duplicate tests of the layout, check and CI files go, each with its proof | Done | #3397 | Windows Engineer |
| W10g-2 | Five duplicate tests of the lead tools go, each with its proof | Done | #3396 | Cloud Engineer 1 |

## What was decided

By section of the owner's review. MUST STAY items hold in every lane.

### 1. Rules for agents (W6a, W6b, W8c)

The 74 withdrawn rows leave `wiki/rulings.toml` for the archive and the merge driver goes. The bulletin board, the Cursor section and the skill size cap claim go. Done project pages move to the archive. Stale text is fixed. The report card pages stay until W8c.

MUST STAY:
- The R74 hooks (operating flag, Yardmaster grant, field command, layout command, host program, read-only ssh), `tools/hosts/operating.sh` and the deploy `gate.sh`.
- Private name and folder (R4), vendor edits (R10), push to main, force-push, admin merge (R6), the secrets checks.
- The "rulings" CI step. ADR-025's path while `factory/ci/unit_extra.csv` uses it as a trigger.

### 2. Guards (W1b)

The main-checkout edit block comes back. The landing guard is narrowed to commands that land. The portal shows a one-week count per guard rule. The block log is trimmed to 30 days.

MUST STAY:
- Every other guard with its test: kill, stage-everything, gh-write, subagent-land and nested shells included.
- `run_hook.sh` failing closed, the guard registry check, `shell_parse.py` and `shell_scan.py`, `test_guards_rules.py`, and the Windows and flag cases in `test_guards_yardmaster.py`.

### 3. Workspaces (W4a to W4c)

The switch to `factory/ship.py` is finished and the old worktree tool goes after a line-by-line parity check. Claims and "Up for grabs" go. The deploy lock stays.

MUST STAY:
- The deploy lock (`factory/agent/holds.py`), the operating flag, `private_paths.py`, `edit_guard.py`.
- `refs/rescue`, the lock and process checks that keep a live session's tree, unpushed submodule commits.
- Rulings enforcers that name `orient_overlap`, `inflight_warn` and `inflight.py`.

### 4. Shipping (W1a, W1c, W1d, W1e)

The name goes back to `make land` and `make land-wait`, with no alias. The PR-owner stop reminder goes. Risky paths become a real gate on one short list. GitHub is the gate for tests; `make ready` keeps the quick text checks and what needs the private plan. Stubs and aliases go now.

MUST STAY:
- The `gh` allowlist with no `--admin` and no `--squash`; refusal in the main checkout or a subagent worktree; credential and private-name file checks; red-main refusal.
- The site deploy lock and failed-commit guard; the subagent-land guard; worktree removal refusals.
- The golden gate and plan checks (the plan is only on the Mac); the required `check` status; host and deploy rules.

### 5. Checks (W2a to W2e)

The lint ratchet stops failing PRs (its counts may feed the nightly cards) and the notice machinery goes. ai-speak is a tool for a new website page. No more test cut waves. Tiny tests are batched by folder and hand-kept shard weights go. The rulings check is trimmed to two jobs. Checks go by kind of change. Main accepts the PR's run for the same tree. No nightly full run. Four test groups are tried after that.

MUST STAY:
- The required `check` job and its failure on skipped jobs.
- `check.sh`'s stop rules for missing panels-tables and portal steps, and its heading lines that the deploy scripts parse.
- `guards.sh`, the public-text check, the tracked-files policy and `.githooks/pre-commit`, hartlib-not-installed, action pins.
- Plan checks and the golden gate in `make ready`; the CI variable scrub that keeps tests off the Pi and the Windows box.
- Dependabot auto-merge for minor and patch only; the schematic cache permissions; `make remote` under R74.

### 6. Sessions and people (W5a to W5d)

The context gauge, a shorter start block, the clock line and the silent pick recorder stay. Hand-off start goes. 30% clears stay, and the clear command caps the file a recap names. The Superintendent plans; at launch the Dispatcher brings on a lead or uses the Chief Engineer. The decisions tray and owner tickets stay. A chat decision is recorded in one step, one search finds it, and questions wait in the tray and reach the owner in batches. One short desk file. The budget watch leaves the session watch.

MUST STAY:
- The block on subagents clearing sessions, and the clear command's refusals (busy, open shell, land job, typed input, spent marker).
- `make takeover` refusing on the main checkout; the privacy filters on decisions and questions; the feed's signing secret and private-file check; the deploy lock.

### 7. Lanes and projects (W3a to W3d)

One source for a job's state: its branch and PR. The `Lane: U-N of unowned` line and the unowned bucket go. The progress-file demand goes. Stale skill text is fixed. ETAs stay and must be reliable.

MUST STAY:
- The subagent guards; `make ready`'s checks and attribution; red-main refusal; `wt-rm` refusing an open PR or uncommitted work.
- The operating flag, `guards.json`, the main-checkout read-only rule.

### 8. Capacity and cost (W0b, W9a, W9b)

One line per pool. API limits stay. The owner gets a reminder about the balance, and nothing is gated on a typed figure. Department budgets are dropped. The Codex launch path is next, Grok after its meter is fixed, cloud by hand.

### 9. Portal (W3c, W6a, W6b)

| Stays | Goes |
|-------|------|
| The report cards tile, strip and five views | The organization chart's "Still needed" section |
| The five views the owner reads: Active projects, Next up, Gantt, Duty board, Lanes | The organization chart's "Owner decisions" section |
| The four tiles with typed-in figures, for now: Next session, Crew replies, Unsaved on Pi, Locomotive health | The unowned bucket (its work sits in a plain group "Other") |
| The Transportation page | |
| The Rule Manager page, its rule book generated from `rulings.toml` at each build | |
| Both sets of pages, `/admin/` and `/status/` (D1226-f233) | |

Every other cut on the portal is the owner's, and he has made none. A cut of one view goes to him first, with what it shows today.

### 10. Timing (W7a, W7b)

UX scoring is one of the report cards. All hand-kept timing data goes. The steps inside a landing show from GitHub's clock on the Engineering page. Test runs show as ordinary runs. The per-test log goes. Everything stays timed, so the factory cannot creep back.

### 11. Housekeeping (W4d)

The unread docs index goes and the summary check stays. Old loose notes move to the archive after 30 days and are kept (D1226-f870; #3341). Retired-path rows age out at 60 days. The hourly job is split into named jobs.

MUST STAY:
- The hourly job never touches a dirty or locked worktree and never deletes an unmerged branch; it keeps its dry run and lock file; rescue refs.
- The retired-paths, retired-keys and docs-summary CI gates; the narrow permissions of the Dependabot auto-merge job; the pip torch pin.

### 12. Report cards (W8a to W8c)

The report cards stay. Scripts only score them, in one nightly run on the Mac, with no gate. Results live outside git and the portal reads them. Data and UX continue, the code grader is read back from git, and Lean factory returns as a few plain counts.

MUST STAY:
- The old points stay as they are. A changed measure is labelled.
- A live-host measure (drift) never runs while a layout holder is set.

## Lane details

### W0b

PR #3243 merged on 2026-12-25 and `main` is green.

### W1a

- Rename `make highball` and `highball-wait` to `make land` and `land-wait` in `factory/mk/work.mk` and `factory/ship*.py`. The guards that name these goals change with them.
- Remove the stubs `land`, `land-wait`, `ready-wait`, `dependabot-batch`, the aliases `wt2`, `ready2`, `sync-main2`, `wt-rm2`, `wt-sweep2`, and `factory/ship_names.py`.
- Dead landing code: `after_land`, `at_merge` and the `landed` subcommand in `factory/agent/housekeeping.py`; `land_merged.py`; `land_job.py`.
- Dead guard names `land.py`, `takeover_ship.py`, `dependabot_batch.py` in `subagent_land.py`, `subagent_guard.py` and `guards.json`.
- The prune of `~/.cache/hart/land` moved to W4d: the review showed it could delete a file a retry was writing.

### W4a-fix

W4a found gaps in `ship.py`'s sweep, so W4b waits for this fix. It runs right after W1a.

- Check again for edits and locks just before a worktree is removed.
- Never overwrite an earlier rescue ref.
- Delete a branch only if it has not moved.

### W1b

- Commit `9299a537c` cut the rules `edit-main-checkout` and `main-checkout`; restore from it. The restore meets tools that write `www/admin/data/` in the main checkout.
- `.claude/hooks/subagent_land.py` (`LAND_WORD`) blocks read-only scripts that only mention land, merge, highball or takeover.
- The subagent-land row in `guards.json` cites no live ruling; the `(R81)` text is stale. Name a live source.

### W1c

- The list is `factory/ci/risky_paths.csv`, copied as `RISKY` in `.claude/workflows/lane.js`; `test_risky_paths_agree.py` holds them equal. Keep one copy.
- The gate covers guards, host and deploy scripts, `rulings.toml` and the landing code. Four rows name deleted files (`factory/pipeline/map/`, `domains.py`, `boundaries_baseline.csv`, `boundary_writes.py`).
- Today `factory/ship_merge.py` (`warn_unreviewed`) only warns.

### W1d

- `factory/agent/pr_owner.py` (`record`, `stop_lines`), `.claude/hooks/pr_owner_stop.py`, its entry in `.claude/settings.json`, the same empty read in `factory/agent/clear_session.py`, and `test_pr_owner`.
- `pr_owner.landing` is still used. The reminder has been silent since commit `404332eee` removed its only caller.

### W1e

- About 120 files. The skills that name `make land` include dashboard, deploy, dispatch-desk, session-lifecycle and coordinate. `/done` (`.claude/commands/done.md`) still tells an agent to merge its own PR.
- `.claude/skills/coordinate/merging.md` describes a queue and a land job that do not exist.
- Website pages with the old words (site-builder): `www/library/repository-guide.html`, `www/behind/agents.html`.

### W2a

- Each run queues 538 test jobs; 388 weigh 1 s or less. Batch the tiny ones by folder.
- Remove `factory/ci/shard_weights.tsv` and the `shard-weights` job in `.github/workflows/check.yml`; `factory/ci/shards.py` balances without them.

### W2b

Changed after the review of 2026-12-26, against the table below: only an edit of a known content file of the website or of ops gets the narrow run. Layout, a new or deleted file and an unknown type run everything.

Today any path that is not Markdown docs takes the full path, and main repeats the run when the PR skipped some tests. The design:

1. One small CSV, path prefix to kind: website (`www/**`), docs and wiki Markdown, ops data (`ops/**`), layout (`jmri/**`, `cats/**`), code (`factory/**`, `tools/**`, `.github/**`, `.claude` code, `Makefile`). A mixed change runs the union. A path in no row runs everything.
2. Each kind hands `check.sh` a `CHECK_ONLY` pattern (`check.sh` and `guards.sh` honour it). Read the lists out of `factory/pipeline/checks.toml`.
3. A small kind runs on one shard, so a website change takes one runner.
4. Main accepts the PR's run only when the merged tree is the tested tree, the base tree is the push's parent, and the run is a completed success from this repo. Otherwise main runs in full. `factory/ci/green_tree.py` writes the record; it must write one for a kinded run too.
5. One test fails when a tracked folder has no kind.

Changed on 2026-12-26 after a design check, which found that folders alone skip real checks: `www/data/crew.json` is compared by the `crew-json` step and by two ops tests, and a website change would have run neither.

- The kind sets the base list; the declared reads add to it. `unit_decls.py`, `unit_reads.csv` and `unit_extra.csv` stay. `path_gate.py` goes.
- Code runs everything wherever it sits: scripts, `tests/` folders and requirements files under `www/`, `ops/`, `jmri/` and `cats/` too. So do agent Markdown, `archive/`, `external/`, an unmatched path and a failed classification. Both sides of a rename count.
- The guards and every ruling's enforcer run for every kind, and `CHECK_ONLY` can never drop a guard.
- Two PRs. W2b chooses the checks. W2b-2 comes last: main accepts a PR's run only when tree, first-parent tree, PR, head, run, attempt, completed success and the list of what ran are all proved, and runs in full otherwise.
- The aim is a faster check. Fewer lines go than the review estimated.

What each kind must run:

| Kind | Runs |
|------|------|
| Every kind | The guards (`guards.sh --names`), public-text, the plan and gate jobs |
| Website | unit-portal, fleet-gallery, archive-catalogue, repo-guide, layout-docs, levels-page, data-schemas |
| Docs and wiki | The quick docs checks and docs unit tests (`docs_checks.sh`, `docs_unit_tests.py`) |
| Ops data | unit-hart-ops, roster-locos, loco-refs, train-symbols, crew-json, hart-trains, fleet-gallery, archive-catalogue, card-plugin-sync, data-schemas |
| Layout | The panels jobs, layout-index, layout-docs, layout-runner, wiring checks, track-lengths, speedmatch-routes, tables-browser, unit-jmri, unit-jmri-scripts, unit-schematic, unit-cats, unit-wiring, unit-anyrail, schematic-warm |
| Code | Everything |

It replaces `factory/ci/path_gate.py`. `unit_decls.py` with its three CSV files, `green_tree.py` and `docs_unit_tests.py` stay. W2b also settles code scanning alert 35 (`green_tree.py`): fixed, or shown to be false. Owner pick D1222-f722 (main runs gated PRs in full) is replaced by this plan.

### W2c

- Change the matrix in `check.yml`, the "shard i/3" text and merge-results line there, and `MAX_SHARDS` in `factory/ci/shards.py`.
- The audit expects about 24 s off a 3-minute run for under one more billed runner minute. Keep it only if the Engineering page shows about 30 s over a week.
- Group 2 took 3:15 in a full run on 2026-12-26, the other two 1:49 and 1:59. The lane first sees why; if one long job holds that group up, a fourth group does not help and is not built.
- With it, one test each: the selection's own sources (`factory/pipeline/manifest.py`, `factory/audit/test_classes.py`, `tools/hartlib/`) join `CHECK_PATHS` in `factory/ci/green_tree.py`; the private host values test leaves out 127.0.0.1 and localhost.
- **Result, 2026-12-26 (#3300): the count stays at three.** One job, `unit-guards tiny` (129 s), starts late in group 2 and ends last, at 172 s. The same job times replayed gave 172 s for three groups and 176 s for four; no run with four groups was made. Starting that job first replayed at 137 s with three groups: an idea for W10c.
- The two tests are in; `CHECK_PATHS` took the whole of `factory/pipeline/`. ADR-042 and `docs/pipeline-map/checks-and-remote.md` now say how a narrowed run counts.

### W2d

Part A (the lint and notice items; #3253 is its base):
- Lint: a rise in a lint count prints nothing and fails nothing. `factory/audit/check_ruff.py` drops the rise gate (`risen`, `held_to_base`, `held_to_head`) and `lint_ratchet.py` drops `Rise`, `rises`, `held` and `check`. Plain ruff findings, unformatted files and setup errors keep failing. `lint_ratchet.RULES`, `counts()`, `tally()`, `graded`, `lintable` and `ratchet_base.py` stay for the nightly cards (W8a).
- Notice machinery: the `notice` field of `checks.toml`, the `notices` subcommand of `manifest.py`, `is_notice` and the dead NOTICE headings go. `factory/ci/notices.sh` keeps `notice_warnings`: the mypy notice uses it. `tools/hosts/deploy/ci_pass.py` keeps accepting the `notice` word in old log folds.
- Stale, done: the dead `tools/audit` fallback in `.githooks/pre-commit`, the two pipeline-map lines in `.gitignore`, `GENERATED` in `factory/ci/changed_kind.py`.

Done in W2b: the build-times step in `check.yml`, `factory/ci/ci_wall.py` and its test are gone (`www/scripts/build_times_feed.py` stays: it feeds the admin page and is not the same number).

Decided not to build: the composite action for the repeated `check.yml` steps (1 to 3 seconds a run is not worth a new place to pin). CodeQL stays as it is: it runs on the pull request and again on the push when it merges, plus weekly.

Not stale, kept: the four risky rows and `lane.js` (W1c); the cache key `pyenv-report-cards-mypy-` (kept so no cache goes cold); `changed_kind.py --compare` (`check.yml` uses it); the R31 comments (their page, repo-trim, exists); the `check_hand_tables` mentions; the `unit_decls.py` read of `docs/pipeline-map/`, since `checks-and-remote.md` is still the only guide to the checks.

### W3a to W3c: the job record and five views

Why: no ETA has been posted since 2026-12-23, an ETA is a guess typed once, a sweep closes jobs late, and most merged PRs are "unowned". The page reads four sources that can disagree. Over the last 200 merged PRs the median job took about 10 minutes from PR open to merge.

**The record.** One per job: job id, project, lane, title, who (session or agent and model), state, queued_at, started, due, due_source (usual or agent), blocked_on (text and kind: owner, CI, review, other), PR, branch, updated. All five views read it and nothing else.

| Field | Written by |
|-------|------------|
| project, lane, title, who, branch, started | The launch command, the same one that makes the worktree (`make wt` stops ignoring them) |
| PR; review, CI, merged, closed | GitHub facts read at each portal build |
| due | The usual time for that kind and size of job, corrected at PR open; for a long job the lead gives it at launch |
| blocked_on | One agent command, or a fact: checks red, draft held, a question open |
| lost | Worked out: no session, no worktree, no PR |
| queued rows, order, expected start | The project page's lane table: row order, each starting at the previous row's due |

- A lead runs one command per job, a worker none, plus one only when stuck. No sweep, no notes, no page-table parse for state.
- The PR carries the project with no hand line: the launch records it (worktree config, or branch `agent/claude/<project>/<lane>`) and `make ready` writes it into the PR.
- A job ends itself when its PR merges or closes, or its worktree and session are gone.
- Late: due has passed and the PR is not merged. Waiting on owner: an open question with no answer.
- Project ETA: the latest due of its running lanes plus the usual time of what is queued.
- Estimate: 1,000 to 1,500 code lines against 7,100 today (not built).

**Corrected on 2026-12-26** after a history and design check:

- `factory/jobs.py` already keeps one row per job (`jobs.tsv`, written by `make ready`, `land-wait` and the site deploy), and no page reads it. W3a replaces it; there is never a second one beside it. Its locked write is worth keeping.
- One file per job. A reader skips a bad file and names it.
- The record also holds `ended`, `kind` and `size`. `queued_at` and `due_source` go unless a view needs them.
- A subagent's worktree gets its lane from the `Lane:` line in its brief, through a hook on the Agent tool, with no step by the lead. `make ready` fills it in as a fallback. For a cloud or Windows job the lead writes the row at dispatch and GitHub fills the rest.
- A dead session with an open PR is "no lander", not lost.
- `due` starts from the usual time by kind and size. Over the last 200 merges, PR open to merge took 10 minutes at the median and 31 at the 80th percentile: 5 and 13 for up to 50 lines, 19 and 53 for over 300. Build time before the PR is not recorded today, so `started` and `ended` are written from day one.

**W3b** then removes `factory/agent/work_state.py`, `reconcile.py`, `factory/status/lane_truth.py`, most of `factory/agent/lanes.py`, `eta_grace.py`, `lane_end.py`, the progress-file demand (`.claude/hooks/progress_stop.py`) and `progress_prune.py`. `.claude/workflows/lane.js` keeps its review and fix job without the `make note` lines. Three regexes read the `Lane:` line today (`work_state.py`, `proposed.py`, `ship_rows.py`); `factory/ship.py` adds the unowned line. `www/admin/alert-bell.js` and `factory/status/work.py` read the grace.

W3b step 1 (the progress-file demand) also takes what W4d left in `factory/agent/housekeeping.py`: `read_last` treats a time it cannot convert as a wrong shape, with a test; one more test for `age_prune.has_series`; the docstring no longer says that a dry run fetches. It also takes the progress notes out of the Project report card, which gets a new label. `wiki/report-cards.md` names both, so the later of this step and #3321 (for #3301) carries that edit.

Step 1 landed on 2026-12-26 (#3308): 646 code lines and 784 test lines less. Steps 2 (#3315) and 3 (#3372) landed on 2026-12-27: the portal, the lead tools and the agent tools read the job records. Step 4 removed the old code on 2026-12-27 (D1227-b842).

Step 3 fixed one more point, with a test: a lane name typed once with and once without a capital no longer keeps a job "running".

Checked on the live pages on 2026-12-27, before and after step 4: the inflated count of 2026-12-26 (288/300 for rerail) is gone. At 09:37 rerail showed 101/105, and `/status/` and `/admin/` gave the same numbers. The cause of the old count was not traced.

Before W3b removes these files, four callers must change first, or something the owner uses stops: `report_cards_project.py` runs `reconcile.py`, and without it the whole Project card has no value; `lead_takeover.py` imports `work_state`, and `make takeover` must keep working; `decisions.py` imports `lanes`; `orient.py` uses `work_state.gh_list` and `pr_json`. `run_progress.py` and `worktree_list.py` lose most of their callers in the same step.

The order from here (D1226-58e4): W3b's later steps, then W3c, which no longer waits for W3e, then W3g. W3f turned out not to be needed.

**W3c, added on 2026-12-26** (D1226-58e4, D1226-6bee), on top of #3315 and #3318:

- Its brief starts with a check: which fields each page set reads, and where either set counts for itself (file and line).
- Each number both sets show (lanes done and total per project, lanes in all, merged today) is worked out once, in the data file.
- Where the two differ, `/status/` changes to what `/admin/` uses. No view goes and no look changes; otherwise the owner gets a preview first.
- A second data source, if one is found, is told to the desk.
- The unused `hartLaneTotal` in `www/admin/signals/index.html` goes.

**W3c, what the owner sees** (preview first):
- Active projects shows each project's ETA.
- A running lane shows started, due and state (running, in review, in checks, blocked on what, late by how much, waiting on him).
- A late job stays on the Duty board marked late. The Duty board says who is on what.
- Next up is in the project page's order with an expected start.
- Lanes hides done and merged by default with one remembered checkbox; blocked is its own state; sort by ETA, project, state, start or who.
- One coding of "state" and of "ETA" in the page scripts.
- Files: `www/admin/index.html` (Duty board, Gantt, Up next; it drops a late lane from the board today), `www/admin/super/index.html`, `www/admin/filters.js` (`stateOf` folds blocked into queued), `factory/status/site/work/gantt.js` and `projects.js`, `factory/status/up_next.py` (today it sorts by a hand priority, then ETA, then name).

### W3i

Added on 2026-12-26, a wish of the owner: the Windows Engineer's context is missing among the sessions. `factory/status/engineer.py` reads one `Context:` line for one Engineer from the text of #2780, and that line is stale.

- Each crew session keeps one comment of its own on #2780. Its first line is "Context: NN% at YYYY-MM-DD HH:MM EST, <session name>", and the session updates it at each ACK and result.
- The minute job reads the comments changed in the last two hours in one call and takes only that line. Each of the four crew names gets a row; anything else is ignored.
- #2780 is public, so only comments from the owner's GitHub account count.
- A failed read leaves the rows out and does not stop the build. The old single "Engineer" row goes. No new page element.
- Tests use made-up comments. The state line in the `cloud-engineer` skill changes in the same PR, and one order gives the four sessions the new form.
- It starts after #3315 and #3318, which hold `factory/status/work.py`. The lead orders it against W3c, which needs the same file.

### W3e, W3f and W3g

- **W3e** is dropped as written (D1226-f233): both sets of pages stay. What is left of it, code that both sets can share with nothing the owner sees changing, goes under W10b. A cut of one view goes to the owner first, with what it shows today.
- **W3f**, one upload path (D1226-58e4), is not needed. The minute job already sends the `/status/` pages when they changed, after the login check and with the delete filter (commit 2f3948b36, 2026-12-18).
- **W3g**, shared page code (D1226-58e4): the theme and frame code of the seven `/admin/` pages, and the `hart*` helpers against `factory/status/site/shared/portal.js`, with the bodies compared first.
- W3g shows by a compare that the pages are the same before and after.
- The owner refused a link row between the two sets, and picking one of a view that exists twice. Neither is to be built.

### W3d

- `.claude/skills/dashboard/SKILL.md` tells leads to run `make wt PROJECT= LANE=` (ignored), says `make ready` posts an ETA, asks for a retro and names `make land`. `coordinate/handoff-notes.md` tells a lead to post ETAs by hand.
- Leave one launch command and one command when stuck. `AGENTS.md`'s `Brief:` line is true again once the unowned line is gone.

### W4a and W4b

- Old: `factory/agent/worktrees.py` and the `worktree_*.py` modules, run hourly by `factory/agent/housekeeping.py`. New: `factory/ship.py sweep` with `ship_tidy.py` and `ship_locks.py`.
- W4a (done) compared the keep and rescue rules line by line. The gaps it found are W4a-fix, which lands before W4b. The rules compared: live locks and processes, dirty trees, open PRs, unpushed submodule commits, `refs/rescue` and saved patches.
- W4b-0, on the owner's order of 2026-12-25 23:56: a merged worktree left dirty is taken care of with no alarm to him.
  - 24 hours after the merge the sweep moves the folder aside, whole, to `~/.cache/hart/held-worktrees` and prints one line. It deletes nothing, and git keeps the worktree registered and locked. Housekeeping deletes a tree there 30 days after it was moved (D1226-d89c, D1226-5a88), since W10d-1 (#3328). Someone who puts a tree back must delete the held folder by hand; else, from day 30, the step says each hour that a person must look. The rule to port is `RESCUE_AFTER` in `factory/agent/worktree_rules.py`.
  - A tree it still cannot clear (failed rescue, live process) reaches the owner by the alarm or the portal. That reader is settled before `sweep.json` goes.
  - `lsof` is found without relying on PATH, with a test under cron's PATH. Today every hourly process scan fails, since cron's PATH lacks `/usr/sbin`, so such trees are always kept. A silent `lsof` failure keeps the tree, and so does a stopped git operation.
  - Proof, done on 2026-12-26 at 05:36: `agent-a06428acbf684c681` (PR #2802) went through the new sweep. All 5,564 files, folders and links were the same before and after. It stays in the holding folder, with a note that says how to put it back.
  - Five known limits are in the text of #3297.
- W4b keeps the modules that orient, reconcile and `progress_prune.py` still import (`worktree_list.py`) until they stop. A comment in `main_guard.py` names `worktrees.py`.
- W4b is planned as two PRs: first the new sweep gets what the callers need, with nothing calling it yet; then, after W3b step 1, the callers move over and the old sweep goes.
- The lane that next changes `factory/ship_locks.py` (W4b's first PR) makes two patterns there stricter, one test each: `REFLOG` takes no tab in the name part, and `GIT_LOG` takes only a real submodule folder under `modules/`.

### W4c

- `make claim` and `unclaim` (`factory/mk/work.mk`), `factory/repo/orient_claims.py`, `orient_grabs.py`, the claim half of `factory/agent/holds.py`, and the claim steps in the coordinate and session-lifecycle skills.
- Three lines that live in those files are kept and move into orient's report: the Desk line, "main is red and no PR fixes it" and "worktree missing on disk". `holds.py` keeps its two deploy commands.

### W4d

- Split `factory/agent/housekeeping.py` into named jobs with the same behaviour (sweep, main fast-forward, pin moves, feed refresh, golden warm).
- Remove the index writer in `build_docs_index.py`; keep the `--check` step.
- Keep the dated folders in `.claude/progress/archive`; they are no longer capped at 30 days (D1226-f870; #3341). The `rescue-*.patch` files in it are saved work and are never pruned.
- Age out rows of `retired_paths.csv` at 60 days, after `check_retired_paths.py` accepts an empty list (today it fails on one).
- Keep `fix_forward.json` when the land files are pruned; prune unread `reconcile-land-*.log` and `orient-agent-*.log` files.
- Prune the per-PR files in `~/.cache/hart/land` after 30 days (4,627 files, none pruned). From the review of #3246: hold a lock with the writers in `factory/ship_merge.py` from the age check to the delete, so a retry's fresh file is never deleted; pin the folder so a swapped link cannot redirect the delete; skip a file that has already gone instead of stopping.
- Close [housekeeping-rest](housekeeping-rest.md).

### W5a

- `factory/agent/handoff.py`, `.claude/hooks/handoff_start.py`, `make handoff-send` and `handoff-status`, `test_handoff`; fix `dispatch-desk/handoff.md`.
- The usage record and `plan_tokens` in `factory/agent/session_watch.py`, `ctx_measure.py`, the recap draft writer in `context_monitor.py`.
- Prune old statusline and context-monitor files. Shorten the start block (`.claude/hooks/worktree_sweep.py`) and orient.
- The session watch keeps context and desk alerts only. Fix its help text in `factory/mk/status.mk` ("50% and 60%").
- `.claude/skills/cloud-engineer/SKILL.md`: the line about a clear at 60% by the owner goes; a session that has compacted reads the skill again before its next job. The Context line in the body of #2780 goes once `factory/status/engineer.py` no longer needs it.
- `.claude/hooks/pr_owner_stop.py` does nothing since W1d and stays only for sessions started before it. Delete it once they have all restarted.

### W5b

- `make clear-ready` also checks the size of the file a recap names and refuses over the cap. The "trial" wording on the 30% clear goes (`ladder.md`, `milestone-clear.md`).

### W5c

- One command records a decision made in chat, with no card and no second ask; one search over all decisions.
- Waiting questions live in the tray and are not printed into every session at every prompt.
- Then record the 2026-12-25 chat decisions from the planning log (on the Mac only; this page holds what they decided).

### W5d

- Finished lines leave the desk file when it is written. `session_watch.py` reads the desk holder from that file, so keep that line.

### W6a

- The 74 `[[withdrawn]]` rows of `wiki/rulings.toml` move to the archive. Keep one list of used ids, which the check needs to keep ids unique.
- Remove the merge driver: `.gitattributes`, `factory/agent/toml_entry_merge.py` and its test, its setup in `worktree_sweep.py`.
- `factory/audit/check_rulings.py` does two jobs: no rule changes or leaves without the owner's mark, and every rule names its enforcer.
- The Rule Manager page is generated from `rulings.toml` at each build. `www/behind/agents.html` types its rule and skill counts by hand today and they are wrong (site-builder).
- That last point is lane W6c. It also takes out the lines in `agents.html` on progress notes, which ended with #3308. It also corrects the sentence on the affected tests in `agents.html`.

### W6b

- `make land` wording is W1e's.
- Rule ids withdrawn and still cited as live, in 14 files (for example `jmri/build/schematic/AGENTS.md`, `www/AGENTS.md`, `docs/wiring/AGENTS.md`, `.claude/hooks/main_guard.py`).
- `wiki/decisions/README.md` lists ADR-041 and ADR-043 as Accepted; they are superseded and retired.
- `AGENTS.md` names five folders with an `AGENTS.md`; `www/`, `factory/`, `docs/wiring/` and `tools/hosts/` have one too.
- `.claude/agents/repo-auditor.md` points at the replaced ADR-007. `coordinate/brief-reference.md` points at a "Scripts" section `AGENTS.md` does not have.
- The bulletin board (done in W10c-5, #3345), the Cursor section of `wiki/AGENTS_GIT.md`, the 1,500-word skill cap claim.
- Done project pages move with `factory/repo/move_path.py`. Not the report card pages before wave 8.
- The organization chart (`www/admin/orgchart.html`, site-builder) loses "Still needed" and "Owner decisions".
- `www/library/repository-guide.html` prose: who lands, who takes requests, the check count and report card scoring (site-builder).

### W7a and W7b

- W7a: the Merge stop shows push, plan job, wait for machines, slowest test group, gate job, merge after green and main's run. Only `make ready` stays on the local stopwatch. One definition of a landing.
- W7b: remove `www/admin/data/step-descriptions.json`, `sw1-flip.json`, `change-trace.json`, the CUTS list and `www/scripts/tests/test_timing_cuts.py`, the per-test log, `test-timings.json` and `factory/agent/unit_timings.py`. The Windows and package deploys write timing rows. Dropped on 2026-12-27, never built (D1227-37c5): timing rows of the STS update and of the PanelPro stop and start, and a watch line when a median is a quarter worse.

### W8a to W8c

- First check that `make ux-measure` and the GitHub alert counts still run.
- W8a measures, those with a source: Workflow (CI fail share, minutes to green, reverts), Privacy and security (GitHub alerts, unpinned actions, private text and hosts), Data (`check_data.py`; drift left out), UX on rubric ux-6 only, CI feedback, Housekeeping. Lean factory: factory lines against railroad lines, test lines against code lines, CI minutes, landing time.
- Code grader: read `factory/agent/report_cards_code.py` and `report_cards_rubric.toml` back from `91d292562^`. Other old measure code: `report_cards_v2_measures.py` and `report_cards_v2.toml` at `933d2a565^`.
- Results outside git (for example one JSON line a night under `~/.cache/hart`) with a second copy. No tracked file, no PR.
- The owner decided on 2026-12-26 (D1226-bd60) that Shipping and merging, Subagents and Reusable seams do not come back; their source is gone.
- On the Mac since 2026-12-26, a crontab line at 04:37 runs the five cards:

  ```
  37 4 * * * cd /Users/lnevo/hart && export PATH=/Users/lnevo/.local/bin:/opt/homebrew/bin:/usr/bin:/bin && for c in project lean data code ux; do hart-python factory/agent/report_cards_nightly.py --only $c; done >> /Users/lnevo/.cache/hart/report-cards/cron.log 2>&1; cp /Users/lnevo/.cache/hart/report-cards/nightly.jsonl "/Users/lnevo/Documents/Railroad org/report-cards/nightly.jsonl"
  ```
- W8b: the report card tile, strip and views read the nightly results; `factory/status/cards_frozen.py` is replaced by that reader (used by `factory/status/build.py` and `summary.py`).
- UX has a label of its own in the nightly run (`v2-nightly`), since its older points were scored with other rules.
- `usable_card` in `factory/status/cards_read.py` refuses a line that has a score but no areas, with a test (#3395).
- W8c: rewrite [report-cards](../report-cards.md) short. ax-card-rebuild is replaced by this; archive ax-friction, report-card-ratchet and kpi-v2 (all done).

### W9a and W9b

- W9a: one line per pool (Mac, Windows, API, Codex, Grok, cloud): free, busy or blocked and why, and the age of the reading. It replaces `make usage`, `make budget-forecast` and the orient budget line; the portal's spend and pools reads the same.
- W9b: the API 24-hour hold becomes last reading minus launcher spend, with a reminder to the owner when the reading is old. The daily budget and cap stay. Fix the Grok meter's cron. Add a Codex launch path. Cloud stays by hand.
- The Grok meter (D1226-6bcb): a login job runs it at 08:43 and 20:43. The cron line went on 2026-12-26, after the 20:43 run gave a new reading by itself.
- The old failure: started as `./cursor-usage`, its Chrome ends at once under cron and launchd; started through `/usr/bin/python3`, it reads. Why is not known.
- Undo: `launchctl bootout gui/501/com.hart.cursor-usage`, then delete its plist in `~/Library/LaunchAgents`.

### W10a to W10e: the closing wave

Ordered by the owner on 2026-12-26.

- W10a, read-only, one report per section: `.claude/hooks/`; `factory/agent/` in three parts (sessions and decisions, jobs and projects, capacity and money); `factory/audit/`; `factory/ci/` with `check.sh`; `factory/pipeline/`; `factory/repo/`; `factory/status/`; the `ship` files with `factory/mk/`. It looks for code nothing runs, the same thing done twice, and a longer way where a short one exists. Each finding names the file, the line, what uses it, the lines it saves and what could break.
- W10a reads every section again after wave 9, as the code then stands. The first reads of 2026-12-26 (`factory/pipeline/`, `factory/audit/`, `factory/repo/` with `factory/mk/`, and `factory/ci/`) only prepare it. W10c fixes now start from checked first reads, on the Dispatcher's go. The later reads start with the tests that the fix rounds added: `test_ship_rescue.py`, `test_ship_land.py`, `test_ship_tidy.py` and `test_guards_land_text.py`.
- W10b, read-only, after W10a: which helpers and methods the sections can share, and where a shared one exists that a section does not use. A shared helper is proposed only when at least two callers get simpler by it. It also takes what W3e leaves: code both page sets can share with nothing the owner sees changing.
- W10c: each finding goes through `finding-verifier` first. One PR per section, no change of behavior, the MUST STAY lists hold, and a test leaves only with its code. A guard, hook or landing file takes a high review. The ids are W10c-1 and on, set when the findings are in.
- W10d, in this order:
  1. Done, and it was no test: on 2026-12-21 a subagent ran `git config` by hand in a worktree, and worktrees share the main checkout's `.git/config`. No guard was added.
  2. Done in W10d-1 (#3328): housekeeping deletes a worktree from `~/.cache/hart/held-worktrees` 30 days after it was moved there (D1226-d89c, D1226-5a88), counted by the date in the folder's name, not by file times. A test shows that a 29-day-old tree stays.
  3. Done in W10d-2 (#3330): `make answer-status` says "recorded in chat" and gives the words, where it printed "none".
- W10d: after W4d. Timed or repeated upkeep that still runs elsewhere (session start, `make` targets, the landing sweep) moves into the named jobs where that is safe. What must happen at its own moment stays, with the reason.
- For W10c, found on 2026-12-26: `make land` runs the review gate of the checkout it is started in, so an old checkout can land a PR without it (#3270 did). Done in W10c-2 (#3313): the gate runs from one fetched commit of `origin/main`. A checkout from before that keeps its old gate, so land from the main checkout.
- For W10c, found on 2026-12-26: two small fixes, in `age_prune.py` and `progress_keep.py`. They were W10c-1, which is dropped: `progress_keep.py` went in W10c-6 (#3346), and `age_prune.py` is in W10d-3 (#3341).
- For W10d, found on 2026-12-26: old notes and drafts in `.claude/progress`, old folders in `~/.cache/hart/codex-jobs` and old review worktrees in the Mac's temporary folder had no cleaner. W10d-4 (#3343) covers the worktrees; W10d-3 (#3341) the notes and job folders.
- For W10c, left by W10c-3 on 2026-12-26: points 6, 7 and 8 of its review and the known limits it lists. The detail is in the lead's private notes. Each fix takes a high review. The order (D1226-58cc):
  1. Point 8 and the known limits that touch the layout-command guard. If W10c is more than a day away, these become a small lane of their own.
  2. Point 6.
  3. The other known limits.
  4. Point 7, which is too strict and does no harm.
- For W10c, after #3318: `orient.py` on Python 3.9 still stops on `datetime.UTC` in `factory/status/` and `hartlib`.
- For W10c, found on 2026-12-26: the `plan` job and its hand-off take about 20 s of each check, two waits for a machine included.
- For W10c, found on 2026-12-26: two comments are not exact. `checks.toml` says "on every host" for a check that reads the one `Operations.xml` that is deployed, and `lane.js` names the rule `make-target` where it is `host-program`.
- W10c-4 starts before the second read of `factory/pipeline/` (the Dispatcher's go): its findings were checked one by one. The second read after wave 9 stays.
- For W10c, small, later:
  - `_by_path` in `changed_kind.py` is used by two tests only.
  - The comment at `check.yml` line 66 is stale.
  - `ARCHIVE` in `age_prune.py` has only the test as a user.
- For W10c, later, from #3348 (the Superintendent's conditions):
  - The push stop's message names the way out of limit A: run the push as its own command.
  - The private-name stop's message names limit B: an option's value that is also a local file name is read as a file. The way out is another description or file name.
- W10e: the list under [Close-out](#close-out).
- W10f (#3320, done): schematic tests that fail in some shuffled orders.

**W10a items that stay**, so nobody reads them a third time (numbers are from the lists in comments on #2780):

- Repo and `mk` list (8090927666, second look 8100581204):
  - 5, the git and worktree helpers of `job_record.py`: the shared ones raise other errors and leave out held trees; also a file of #3315 and #3318.
  - 6, in part: `cost_report.py --top` and `--log` are live options.
- Audit list (8087641479, second look 8100608120):
  - 3, the base run in `check_mypy.py`: W2d kept it on purpose.
  - 4 and 9, tests with no code behind them: a test leaves only with its code.
  - 5, `retire_yard_ladder`: part of the layout build, and it stops the build on a left-over reference.
  - 7, `has_enforcer`: W10b.
  - 8, the pinned-version lookup: the two copies give different errors, and CI reads them.
- CI list (8091019649, second look 8100728274):
  - 1, the kinds `gated` and `light` in `green_tree.py`: the file decides when `main` reuses a PR's run; only in a lane of its own with a high review.
  - 3 was cut already (W10c-4).
  - 4, `test_check_yml_trim.py`: a test leaves only with its code.
  - 5, `plan_reads.csv`: it decides which changes go to the Mac's plan checks (MUST STAY).
  - 11, the five-kind key set: it is a choice, not a copy.
  - 13, the five `unit_solo.txt` lines: a test uses them to check that the files exist.
  - 14, the two `plain()`: they differ, and one is behind the docs-only decision.

**One list for the owner at the close-out:**

- `ux_changed.py`, the early website warning in `make ready`: decided, it stays (D1227-9bdb).
- `tools/signal_twin/twin_warning.py`, which `make ready` has not run since 2026-12-24: remove it with its test (the lead's pick) or call it again from `make ready`? `docs/pipeline-map/checks-and-remote.md` and `wiki/pipelines/signal-twin.md` both say to run it by hand, so a removal changes those two pages too.
- `make cost` and `make snapshot`: no user but a hand. Keep or drop?
- Agent list part 1, items 1 and 3, and `check_ruff.py --fix` with `noqa_hold.py`: decided, they went (D1227-9bdb). The owner inbox in `owed.py` stays.
- `www/admin/orgchart.html` still gives the General Manager and Chief Dispatcher "Bulletins".
- `www/library/repository-guide.html` line 258 says GitHub runs `check.sh` on a PR; a narrow change now runs a selection. Correct the sentence?

### Known limits that stay

Every limit written in a rerail PR was read again on 2026-12-27 against the code (131 PRs; the whole list is comment 8120402985 on #2780). The ones that needed work are done: a score without areas and the public guide's `make docs-index` line (#3395), held worktrees in the job records (#3392) and the `hold` label (#3391). These stay, accepted as harmless:

- Some tests of the checks that another test may cover stay: C1, C3, C5, C6, C9 and the rest of C7 of the test list, about 100 lines.
- The check takes about 3 min 24 s (median of wave 10); the goal of 3 minutes is missed. `shard_weights.tsv` is refreshed by hand, and `shards.py stale` warns.
- `.claude/hooks/pr_owner_stop.py` does nothing. It goes when no session from before 2026-12-26 runs any more.
- `requires-python` of `hartlib` still says 3.9, but `core/files.py` needs 3.11. Everything here runs on 3.15.
- `ship.py` still takes the old word `wt2`, because a script in `tools/hosts/` calls it.
- Before a job has a PR, its ETA is a guess of 60 minutes after the start, to be set from a week of records.
- The limits of the guards, the landing and the clean-up are in the lead's private notes, not here.

## After rerail

The Transportation page becomes the front of the `/sessions` app and the VPN invite front end. It is a site job of its own, not factory work; the Dispatcher queues it. A new look goes to the owner first.

## Close-out

- Every lane row is Done or has a named new home, and every PR and branch of rerail is merged or closed.
- Every known limit written in a rerail PR is listed once, as accepted or as work with an owner.
- No worktree, bundle, scratch file or temporary job of rerail is left. A worktree that holds unsaved work is looked at first.
- The final numbers stand beside the expected ones, with a sentence on each difference.
- What was decided while the owner was away is listed for his review.
- The project pages rerail replaced are archived. This page stays here with Status done: about 20 code files name it.
- The rerail monitor page is not part of the close-out: it stays until the owner says it goes (owner, 2026-12-26).

## Before and after

Code lines, test lines, PR check time and landing time, each as before and after. A wave fills its line when it ends. Each landed PR counts on its own in every wave; its landing time starts at the first PR of the same work, also one that was closed and replaced. #3247 (1 code and 12 test lines more) is in no row. Lines count the py, sh, mk, js, yml and toml files under `factory/` and `.claude/hooks/`; test lines are those in a `tests/` folder.

| Wave | Code lines | Test lines | PR check time | Landing time |
|------|------------|------------|---------------|--------------|
| Start, 2026-12-25 (`ae9640ebf`) | 46,125 | 59,536 | about 3 minutes (median 179 s) | about 10 minutes, PR open to merge (median) |
| 0 Page and parked PR, 2026-12-25 (`c3b4fcb8a`) | 46,125 → 46,108 | 59,536 → 59,523 | about 3 minutes → #3243 took 3 min 2 s; #3244, docs only, 1 min 24 s | about 10 minutes → #3244 took 9 minutes; #3243 was parked for the kick-off, so it does not count |
| 1 Shipping, 2026-12-26 (sum of its six PRs) | 46,108 → 46,342 | 59,523 → 60,131 | about 3 minutes → 3 min 31 s (median of the six; 2 min 47 s to 4 min 4 s) | about 10 minutes → 25 minutes (median; 4 minutes to 1 h 36 min); the longest two, #3255 and #3257, had high reviews and fix rounds while open |
| 2 Checks, 2026-12-26 (sum of its nine PRs) | 46,342 → 46,462 | 60,131 → 61,171 | 3 min 31 s → 3 min 51 s (median of the nine; 3 min 11 s to 4 min 46 s) | 25 minutes → 44 minutes (median; 4 minutes to 1 h 24 min); the longest, #3327 (W2h) |
| 3 Job record and views, 2026-12-26 to 27 (sum of its fifteen PRs) | 2,072 fewer | 987 fewer | 3 min 30 s (median of the fifteen; 1 min 17 s to 9 min 31 s) | 10 minutes (median; 2 minutes to 20 h 28 min); the longest two, #3315 (W3b-2, from #3311, 20 h 28 min) and #3318 (W3b-2b, on top of it, 19 h 30 min) |
| 4 Workspaces and housekeeping, 2026-12-26 (sum of its seven PRs) | 1,715 fewer | 1,567 fewer | 4 min 8 s (median of the seven; 3 min 5 s to 5 min 25 s) | 37 minutes (median; 13 minutes to 2 h 38 min); the longest three, W4b-0, W4b-2 and W4a-fix, had high reviews and fix rounds |
| 5 Sessions and decisions, 2026-12-26 (sum of its three PRs) | 440 fewer | 194 fewer | 3 min 3 s (median of the three; 3 min 0 s to 3 min 21 s) | 8 minutes (median; 4 minutes to 32 minutes); the longest, #3284 (W5a) |
| 6 Rules and text, 2026-12-26 (sum of its twelve PRs) | 145 fewer | 55 fewer | 3 min 39 s (median of the twelve; 3 min 5 s to 6 min 3 s) | 6 minutes (median; 3 minutes to 5 h 47 min); the longest, #3359 (W6b) |
| 7 Timing, 2026-12-26 (sum of its four PRs) | 203 fewer | 254 fewer | 3 min 15 s (median of the four; 2 min 32 s to 4 min 40 s) | 1 h 2 min (median; 3 minutes to 4 h 29 min); the longest, #3287 (W7a) |
| 8 Report cards, 2026-12-26 (sum of its five PRs) | 1,551 more | 775 more | 3 min 38 s (median of the five; 1 min 52 s to 4 min 21 s) | 51 minutes (median; 4 minutes to 3 h 27 min) |
| 9 Capacity, 2026-12-26 (sum of its four PRs; #3374 and #3375 count in wave 3) | 285 more | 541 more | 3 min 10 s (median of the four; 3 min 1 s to 4 min 40 s) | 8 minutes (median; 3 minutes to 18 minutes); the longest, #3263 (W9a) |
| 10 Closing sweep, 2026-12-26 to 27 (sum of its 44 PRs) | 990 fewer | 256 more | 3 min 24 s (median of the 44; 2 min 44 s to 11 min 28 s) | 7 minutes (median; 3 minutes to 3 h 5 min); the longest, #3341 (W10d-3) |

### Expected at the end

Estimates of 2026-12-26 by the lead, by the same counting rule, from the checks of each lane and from pull requests already built. Each row is the size expected when that wave has ended. These are the first estimates; the corrected ones are in the second table.

| Wave | Code lines | Test lines | Basis |
|------|------------|------------|-------|
| 1 Shipping | about 46,200 | about 59,900 | Landed so far: -516 and -320. The review gate and the main checkout guard add most of it back |
| 2 Checks | 45,900 | 59,800 | Built: W2a and W2d, about -200. W2b replaces about as much as it adds; W2f drops the named tests |
| 3 Job record and views | 44,100 | 57,900 | W3a adds about 400 and 350; W3b removes about 2,250 of each |
| 4 Workspaces and housekeeping | 41,700 | 54,200 | The old worktree tool is 2,200 code and 3,600 test lines; claims about 600 and 650; the new safety rules add about 450 and 570 |
| 5 Sessions and decisions | 41,200 | 53,900 | W5a removes about 550 and 340 |
| 6 Rules and text | 40,900 | 53,500 | The merge driver and a smaller rulings check |
| 7 Timing | 40,700 | 53,300 | The per-test log and its reader |
| 8 Report cards | 41,700 | 53,600 | The nightly scorer, about 1,000 to 1,400 code lines in two parts, less what the reader replaces |
| 9 Capacity | 41,800 | 53,700 | Built: W9a, +10 and +82. W9b adds a little: a guess |
| 10 Closing sweep | no figure yet | no figure yet | Set when W10a and W10b have reported |

**Corrected on 2026-12-26.** The code is now 569 lines smaller than at the start; the tests are 857 lines larger. The rows that say "Counted" use the same rule; the others are estimates.

| Point | Code lines | Test lines | Basis |
|-------|------------|------------|-------|
| Main at `17a7014a5` | 47,520 | 62,987 | Counted: 1,395 and 3,451 over the start, with parts of waves 3 to 9 already in |
| Main after #3310 | 47,211 | 62,986 | Counted on 2026-12-26: W3b step 1 and W4b-1 are in |
| Main at `f7877f712` | 45,556 | 60,393 | Counted on 2026-12-26, 10:12: W4b-2 is in, so wave 4 is done |
| After W3b, and so after wave 9 | about 43,700 | about 58,100 | The rest of the old lane machinery goes, about 1,900 and 2,300. The other open lanes are small and not counted |
| Forecast for the end, 2026-12-27, 01:47 | about 42,930 | about 59,750 | Estimate by the lead, with all lanes in |
| Main at `42602878e`, 2026-12-27, 03:00 | 45,549 | 61,585 | Counted: W3b step 2 and W3b-2b are in |
| Main after #3381, 2026-12-27 | 44,704 | 61,713 | Counted: W3b step 3, W3c, W3g, W3i and W10c-22 to W10c-31 are in |
| Main after #3395, 2026-12-27 | 42,734 | 60,094 | Counted: 3,391 fewer and 558 more than at the start. W3b step 4, W10c-21, -32, -36, -37 and the code part of W10e are in |
| Main after #3397, 2026-12-27: the end | 42,734 | 59,698 | Counted: W10g-1 and W10g-2 are in, tests only. 3,391 code lines fewer and 162 test lines more than at the start |

How the end compares with the estimates:

- The forecast of 01:47 (42,930 and 59,750): the end is about 200 code lines and 50 test lines lower. The duplicate tests of W10g were not in that forecast.
- The corrected estimate (43,700 and 58,100): the code is about 970 lower, since that estimate left out the closing sweep. The tests are about 1,600 higher; they grew in the review fix rounds, and a test left only with its code or with a proof.
- The first estimate (41,800 and 53,700): the code is about 930 higher. Waves 1 and 2 ended about 560 over it, and the nightly report cards (wave 8) added about 550 more than planned. The tests are about 6,000 higher, for the reason above.

`www/` is outside the rule. Its py, sh, mk, js, yml, toml, html and css files went from 82,308 lines to 80,374 between those two counts on 2026-12-27, all of it in `www/admin/` (W3g and W3c); its tests went from 17,588 to 17,749.

W3e's cut was never in these numbers, so dropping it changes nothing.

The estimate of 2026-12-26 after wave 9 was about 43,700 code lines and 58,100 test lines, 5% and 2% under the start, before the closing sweep. That was about 1,900 and 4,400 more than the first estimate of 41,800 and 53,700. The growth is mostly the tests from the review fix rounds. A follow-up in `factory/status` after W3b could take another 1,000 code lines; it belongs to W10c. Not counted: `www/`, workflows, skills and wiki text. The lanes were planned to make what stays reliable, not to reach a size.

## Not verified

Settle each in the lane that meets it.

- That `make ux-measure` and the GitHub alert counts run today (W8a).
- A second home for the nightly card results (W8a).
- That a hook on the Agent tool gets the brief and the worktree's id together: read in the documentation, not tried (W3a).
- The live portal pages: the audits read the code, not the pages (W3c).
- Whether the owner answers from the portal tray (W5c).
- Every size and saving estimate in the reviews.
