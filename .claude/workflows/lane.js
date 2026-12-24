export const meta = {
  name: 'lane',
  description: 'Run lanes: build in a worktree, review by risk, verify each finding, fix on the same PR; returns the PRs to land. Also the way to review, verify and fix any open PR, project or not',
  whenToUse: 'Lanes of a wiki/projects page, or any open PR to review, verify and fix (a one-off PR: no project, lanes [{id: U-<pr>, pr, head, files, brief, agentType}]). Each lane has a written brief; the lead runs make highball on each PR returned ready. A lane with pr is reviewed as it stands; with apply: true its brief is work to do on that PR, applied with any verified findings, and the lane is ready only if the head moved. With checkOnly: true the brief is a review or check: no apply round when no finding is verified, and the lane is ready as "reviewed, no change needed". A pr lane whose branch (headRefName, or the lane\'s branch field) is not agent/claude/* is review only: findings come back, nothing is applied',
  phases: [
    { title: 'Build', detail: 'the named agent ships a PR with make ready' },
    { title: 'Review', detail: 'correctness review; depth set by the paths the PR touches and the lane\'s review field' },
    { title: 'Verify', detail: 'finding-verifier per finding' },
    { title: 'Fix', detail: 'make sync-main PR=N, fix (and apply the brief on an apply lane), make ready PR=N' },
  ],
}

// args: { project: 'wiki/projects/<page>.md', lanes: [{ id, title, brief, agentType, pr?, head?, files?, apply?, checkOnly?, branch?, domain?, rules?, review?, risky?, rounds? }] }
// A lane's review depth (lane F34): `review: 'high'` gives the high review whatever the paths; `review: 'low'` gives
// the low review only when the PR touches no RISKY path (on a RISKY path it is high all the same). Any other value of
// `review` is taken as high. `risky: true|false` sets the depth as before (so `risky: false` still lowers a RISKY path
// that is not a guard); `review: 'high'` wins over `risky: false`.
// A PR that touches a GUARDS path always gets the high review, whatever review or risky says. With neither field the
// paths decide (RISKY), and a PR whose paths are not known gets the high review.
// With no project the lanes are one-off work: the project is unowned (the status page's Unowned group, make note
// PROJECT=unowned), each PR body starts "Lane <id> of unowned" and a lane's id is U-<pr number>.
// A lane with `pr` skips Build and is reviewed as it stands (a PR built by hand or by an earlier run).
// A lane with `pr` and `apply: true` is a fix round whose brief is work to do (lane data-phase3, PRs #1930-#1932: the
// brief's owner decisions were never applied when every finding was dropped). After review and verify, the Fix phase
// always runs: one agent gets the brief and the verified findings, runs make sync-main PR=N and ships with make ready
// PR=N. The PR's head must move from the head the run started from (`head`, or read from GitHub when not given), or
// the lane returns ready: false with a `left` that says the brief's work was not applied; a moved head gets the
// second review. Without `apply` a `pr` lane's brief is not work: the lane is a plain review, as before.
// A `pr` lane that returns ready with the head it started from carries unchanged: true and says so in `left`.
// `checkOnly: true` on a `pr` lane (lane X2 of wiki/projects/ax-friction.md): the brief asks for a review or a check,
// not for something to build. U-2948 (#2948, 2026-12-20) ran with apply: true and a review-and-fix brief; the review
// verified no finding, and an apply agent plus a read agent (about 160k tokens) still ran, pushed nothing, and the lane
// stopped "head did not move". A checkOnly lane is a plain review whose fix round runs only on verified findings (and
// must move the head, as any fix round); with none it is ready, unchanged, and says "Reviewed, no change needed".
// checkOnly wins over apply: true. The field is explicit: a brief's prose never makes a lane checkOnly. Ready here is
// the lane's verdict; GitHub's check on the head still gates make highball.
// The fix route (lane X2): make sync-main PR=N and make ready PR=N work only on agent/claude/* branches. On #2948
// (branch agent/cloud/*) the apply agent merged by hand, could not push, and the lane ended not ready. Before a fix or
// apply round on a `pr` lane the workflow takes the PR's branch from the lane's `branch` field, the review's result or
// a read from GitHub; a branch that is not agent/claude/*, or one that cannot be read, gets no fix or apply agent: the
// lane stops "review only" (or "branch could not be read") with its verified findings in `open`, for the PR's own
// author. A lane the workflow built is on agent/claude/<id> already, unless its PR was found on GitHub by its body's
// Lane line after the build agent returned nothing: that PR, and any lane with a branch from a source, is checked too.
// A plain fix round (verified findings, no `apply`) must move the head too (lane F35: P-5C's fix commits stayed
// unpushed and the lane read as fixed). A start head that is not a SHA is read from GitHub before the fix agent runs.
// A lane given only `pr` has no title: prompts use laneTitle (title, what or the brief's first sentence), and the fix
// round passes MSG= and no TITLE= (make ready PR=N keeps the PR's title; TITLE= there is only the commit message).
// Every editing agent gets isolation: 'worktree' here: a workflow agent does not take it from its agent definition.
// Landing stays with the lead (R81): the main guard refuses make highball, make land, land.py and gh pr merge to every subagent,
// named or unnamed (rule subagent-land), and the subagent guard refuses make highball and make land to named agents (make-target).
// Review-round limit (lane L8 of wiki/projects/factory-features.md): a review/fix loop on one PR ran 4+ rounds, each
// finding new issues. `rounds` on a lane is the review rounds the PR already had (the lead counts one per lane run
// that fixed, as the lane's earlier results show). This run's review is round rounds+1 and its second review is
// round rounds+2. A round 3 (ROUND_LIMIT) with findings to fix returns ready: false, stop 'round limit: owner
// decides', and `ask` holds the question for the lead. A workflow script cannot ask the owner: the lead asks it with
// make ask (the repo's owner-question path, which the session puts to the owner with AskUserQuestion), recommended first.

// Paths where a bug costs most (lane P-L16): the PR gets a high-effort review and a second review after fixes.
// factory/ci/risky_paths.csv holds the same set with a reason per path (test_land_review.py checks they agree).
// Lane F34 added the files a check reads its rules from, where a wrong edit weakens the check without failing it:
//   factory/pipeline/map/                 domains.toml (who owns which path, what each domain publishes, free_reads) and
//                                         the lane files whose write edges check_boundaries' writer-owns rule reads; a
//                                         dropped edge hides a crossing, and no check finds a missing edge
//   factory/pipeline/domains.py           reads domains.toml for check_boundaries and the map graph check
//   factory/audit/boundaries_baseline.csv the crossings check_boundaries accepts; a row added there silences one
//   factory/audit/boundary_writes.py      check_boundaries' writer-owns rule (not under the check_ prefix)
//   factory/audit/ux_changed.py           the ux rules make ready runs on changed pages; a loosened rule lets a worse page through
//   factory/pipeline/checks.toml          the steps factory/check.sh and CI run; a step taken out is a check gone
//   factory/check.sh                      the check every PR and make ready runs
const RISKY = ['.claude/hooks/', '.claude/agents/', '.github/', 'Makefile', 'factory/mk/', 'factory/agent/', 'factory/ci/', 'tools/hosts/',
  'tools/hartlib/', 'jmri/build/schematic/', 'www/scripts/deploy', 'jmri/', 'cats/', '.claude/settings.json',
  '.claude/workflows/', 'wiki/rulings.toml', 'factory/audit/check_', 'factory/status/', 'factory/pipeline/map/',
  'factory/pipeline/domains.py', 'factory/audit/boundaries_baseline.csv', 'factory/audit/boundary_writes.py', 'factory/audit/ux_changed.py',
  'factory/pipeline/checks.toml', 'factory/check.sh']
// The guards (tools/AGENTS.md, .claude/hooks/ and factory/ci/guards.sh): a PR that touches one gets the high review,
// whatever the lane's review or risky field says.
const GUARDS = ['.claude/hooks/', 'factory/ci/guards.sh']

const ROUND_LIMIT = 3
const LIMIT_STOP = 'round limit: owner decides'
const LIMIT_ASK = {
  q: 'Review round limit reached on this PR: what now?',
  options: 'Accept the residual findings and land|Simplify the change|Keep going with another round',
}

const PR_SCHEMA = {
  type: 'object',
  properties: {
    pr: { type: 'integer' },
    head: { type: 'string', description: 'the full 40-character headRefOid (gh pr view N --json headRefOid)' },
    branch: { type: 'string', description: 'the PR\'s headRefName (gh pr view N --json headRefName)' },
    files: { type: 'array', items: { type: 'string' }, description: 'every path the PR changes (gh pr diff N --name-only)' },
    summary: { type: 'string' },
    left: { type: 'string', description: 'what is left, skipped or not checked; guard blocks named here' },
  },
  required: ['pr', 'head', 'files', 'summary', 'left'],
}
const FINDINGS = {
  type: 'object',
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          file: { type: 'string' }, line: { type: 'integer' },
          severity: { type: 'string', enum: ['important', 'nit'] },
          summary: { type: 'string' }, scenario: { type: 'string' },
          input: { type: 'string' }, checked: { type: 'string' },
          quote: { type: 'string', description: 'the line at file:line, copied from the file at the PR head' },
          intent: { type: 'string', description: 'where you looked for stated intent or a later lane, and that none covers it' },
        },
        required: ['file', 'line', 'quote', 'severity', 'summary', 'scenario', 'input', 'checked', 'intent'],
      },
    },
    head: { type: 'string', pattern: '^([0-9a-f]{40})?$', description: 'the full 40-character headRefOid of the PR you read (gh pr view N --json headRefOid), or "" when you could not read it' },
    branch: { type: 'string', description: 'the PR\'s headRefName (gh pr view N --json headRefName), or "" when you could not read it' },
  },
  required: ['findings', 'head'],
}
// A build agent hands back the findings of any review it ran itself (lane F43): on F1c (#2400), F3 (#2412) and F1b
// (#2417) the builder ran /code-review and make triage, triage waited at its cap of 8 Claude processes, the findings
// stayed in the build's `left`, and the lane's own reviewer returned {findings: []}, so the lane read "0 finding(s)".
// The workflow verifies these findings in its Verify phase with the lane's own.
const BUILD_SCHEMA = {
  ...PR_SCHEMA,
  properties: {
    ...PR_SCHEMA.properties,
    review_findings: {
      type: 'array', items: { type: 'object', properties: FINDINGS.properties.findings.items.properties, required: ['file', 'summary', 'severity'] },
      description: 'each finding of a review you ran yourself (/code-review), verified or not; an empty list when you ran none',
    },
  },
}
const VERDICT = {
  type: 'object',
  properties: { verdict: { type: 'string', enum: ['CONFIRMED', 'PLAUSIBLE', 'WRONG'] }, evidence: { type: 'string' } },
  required: ['verdict', 'evidence'],
}

// Lane ETAs (lane P-L42, rule R56): each agent posts its lane's ETA as minutes from now (make note ETA=+Nm resolves
// them; a workflow script has no clock). Why these numbers: a build plus one review round took about 35 minutes in
// the process-reset lanes, and GitHub's `check` about 15 more before make highball can merge.
const REVIEW_ROUND_MIN = 35
const CHECK_MIN = 15

// Model per task (lane P-L19): the low review of a low-risk PR runs on sonnet, because the explicit SMALL model wins
// over the Opus default (CLAUDE_CODE_SUBAGENT_MODEL); the high review, the second review and every build and fix take
// their agent file's model or that Opus default. finding-verifier is sonnet in its agent file; on a risky PR its
// verdict decides whether a bug on a guard or layout path is fixed or dropped, so there it runs on opus.
const SMALL = 'sonnet'
const LARGE = 'opus'

const UNOWNED = 'unowned'
const project = (args && args.project) || UNOWNED
const slug = String(project).replace(/^.*\//, '').replace(/\.md$/, '')
const etaNote = (l, minutes, text, what = '') => `make note PROJECT=${slug} LANE=${l.id} ETA=+${minutes}m TEXT="${text}"${what ? ` WHAT="${what}"` : ''}`
// A lane's one line on the status portal (lane U-L12): the build's first note logs it, ahead of the page's Lanes table
// row. The title comes first because a brief's first sentence is often what to read ("Read wiki/projects/...").
// Quotes, backticks, $ and backslashes are dropped: the line goes into a shell command in double quotes.
const WHAT_CHARS = 140
const firstSentence = (t) => { const m = String(t || '').match(/^\s*(.+?[.!?])(?=\s|$)/s); return m ? m[1] : String(t || '') }
const shellText = (t) => String(t || '').replace(/[`"$\\]/g, '').replace(/\s+/g, ' ').trim()
const laneWhat = (l) => shellText(l.what || l.title || firstSentence(l.brief)).slice(0, WHAT_CHARS)
// The PR title a build ships with and the name a review prompt gives (lane F35): never the literal "undefined".
const laneTitle = (l) => shellText(l.title) || laneWhat(l) || `Lane ${l.id}`
// A lane whose brief is work to apply on its existing PR (see the header): the field is explicit, never read from prose.
// checkOnly (see the header) is explicit too, and wins over apply: true.
const checkOnly = (l) => !!(l && l.pr && l.checkOnly === true)
const applies = (l) => !!(l && l.pr && l.apply === true && !checkOnly(l))
// The branches make sync-main PR=N and make ready PR=N push to (see the header). A branch not given or not read is
// off the route: the lane fails closed to review only.
const FIX_ROUTE = 'agent/claude/'
const onRoute = (b) => typeof b === 'string' && b.startsWith(FIX_ROUTE) && b.length > FIX_ROUTE.length
// A PR whose paths are not known (a pre-built lane without files) gets the deep review.
const under = (files, prefixes) => (files || []).some((f) => prefixes.some((p) => f === p || f.startsWith(p)))
const risky = (files) => !(files && files.length) || under(files, RISKY)
// The review depth (see the header). `review: 'low'` lowers nothing on its own: with no RISKY path the paths already
// give the low review, and on a RISKY path it is high.
const deepReview = (l, files) => {
  if (under(files, GUARDS)) return true
  if (l.review !== undefined && l.review !== 'low') return true
  if (l.risky !== undefined) return !!l.risky
  return risky(files)
}

// In flight elsewhere (rule R6, lane P-L41): a workflow script cannot run commands, so the brief names the one that
// prints the list (factory/agent/inflight.py, from the same cache the edit guard reads).
const INFLIGHT = `- In flight elsewhere: before the first edit run make inflight in your worktree. It lists the files other open PRs and live worktrees change, with their owners. Leave those files alone unless this brief names them; if you change one, name its owner and say why in "left". The edit guard also warns once per file.`
// The workflow reviews and verifies (lane F43): make triage waits behind a cap of Claude processes the machine is
// usually over, so a builder that ran it handed back unverified findings. The brief's "high review" or an agent file's
// review step is the workflow's Review and Verify phases here.
const NO_REVIEW = `- Review: this workflow reviews the PR after you return and runs a finding-verifier per finding. Do not run /code-review or make triage, even when the brief or your agent file asks for a review ("high review" sets the workflow's review depth). If you ran a review anyway, return every finding it gave in review_findings, verified or not.`

// why: lane briefs carry the rulings that apply to the lane, not all of them (repo-trim R1, D1). A workflow script
// cannot run commands, so the lead pastes make rules' output as `rules`; without it the brief names the command for
// the lane's `domain` or `files`.
const shellWord = (s) => String(s).replace(/[^\w./@+-]/g, '')
const RULES = (l) => {
  const text = String(l.rules || '').trim()
  if (text) return `- Rulings for this lane (make rules; wiki/rulings.toml holds each row's enforcer and gap):\n${text}`
  const files = (l.files || []).map(shellWord).filter(Boolean)
  const how = l.domain ? `make rules DOMAIN=${shellWord(l.domain)}`
    : files.length ? `make rules FILE="${files.join(' ')}"` : 'make rules FILE="<each path you will change>"'
  return `- Rulings for this lane: before the first edit run ${how} in your worktree. It prints the active rulings that apply; follow them.`
}

// isolation: 'worktree' gives the agent a harness worktree (.claude/worktrees/wf_<run>-<n>, branch worktree-wf_<run>-<n>)
// whose isolation guard refuses commands in any other folder, and make wt there takes the agent/claude/<topic> branch
// make ready renames to (lane P-L49). An agent can still start in the main checkout, so the prompt names both cases.
// A fix agent ships with make ready PR=N, which keeps the branch and pushes to the PR's head (ready.py check_place
// keep=), so its prompt passes the PR and says that instead of the rename.
const SHIP_BRANCH = (topic, pr) => pr
  ? `make ready PR=${pr} keeps your branch as it is and pushes to PR #${pr}'s head branch; add no TOPIC=, BRANCH= or ETA=.`
  : `make ready renames the worktree-wf_ branch to agent/claude/<your worktree folder>.`
const WORKTREE = (topic, pr) => `- Your worktree is the folder you start in when it is under .claude/worktrees/ (the harness makes one such as .claude/worktrees/wf_<run>-<n> on branch worktree-wf_<run>-<n>): work in place there and do not run make wt (the harness refuses commands in any other folder, and a second worktree takes the agent/claude/${topic} branch). ${SHIP_BRANCH(topic, pr)} Only when you start in the main checkout, which is read-only, run make wt TOPIC=${topic} (no PROJECT) there, then start every command with cd <main checkout>/.claude/worktrees/${topic} && and give edits absolute paths under it. Never write in another worktree or the main checkout.
- Put nothing in front of make ready (no NAME=value, no env): the subagent guard refuses it. make ready takes the session from your environment and the other attribution lines from the file the main session wrote. make ready runs in the foreground; start it with the Bash tool's run_in_background when it may pass ten minutes (BG=1, REMOTE=1, NEW_PR=1, ETA=, BRANCH=, TOPIC= and ONEOFF= are refused).
- Do not edit wiki/projects/*.md (the edit guard refuses a subagent's edit there): put what was built in the PR body; the lead updates the lane's row when it lands the PR.
${INFLIGHT}
${NO_REVIEW}`

const STANDING = (l) => `

Standing for this lane:
- The PR body starts "Lane ${l.id} of ${project}". Ship with make ready TITLE="${laneTitle(l)}" BODY_FILE=<file>. Never merge.
${WORKTREE(l.id.toLowerCase())}
${RULES(l)}
- The note in this prompt's first line is your first command. Post no other note: the PR body's Lane line ties the PR to its lane. If the lane's ETA passed, run make note again with a new ETA=+Nm; make ready takes no ETA=.
- Keep .claude/progress/${l.agentType}-${l.id.toLowerCase()}.md in your worktree current after each step. It stays there: make orient lists it under your worktree, and the sweep copies it to the main checkout when it removes the worktree. Do not copy it yourself.
- A guard that blocks legitimate work: name it in "left" and stop that step; never rebuild a command around a guard.
- Return pr, head (the full 40-character headRefOid), every changed path (gh pr diff <pr> --name-only), a short summary, and what is left or not checked.`

// Review and verify agents run without a worktree, in the main checkout, which stays on main (main_guard.py, rule
// main-checkout): a checkout there once left it on a detached HEAD and stopped make highball and a deploy.
const READ_PR = (pr) => `Read the PR with gh pr diff ${pr} and gh pr view ${pr}; for a whole file at the PR's head, gh api "repos/{owner}/{repo}/contents/<path>?ref=<headRefOid>" -H "Accept: application/vnd.github.raw". Never check out or switch in the main checkout (git checkout <ref>, git switch, gh pr checkout): it stays on main. To run the PR's code, make wt TOPIC=review-${pr}, then gh pr checkout ${pr} in that worktree.`

// What a finding must hold (lane AX-2). Of 103 findings finding-verifier called WRONG in make triage runs from
// 2026-11-28 to 2026-12-10, 39 misread code that already handled the case, 32 described behaviour a test, comment or
// doc says is intended, 21 needed an input no caller or data file gives, 10 were style and 1 was outside the diff; so
// each finding names its input and what was read that could have prevented it.
// Round 2 (lane AX-4): of 120 WRONG verdicts in make triage runs from 2026-11-28 to 2026-12-11, 49 fell in three
// kinds: 42 behaviour a comment, test, doc or project page states as intended (18 of them after AX-2's rule), 2 work a
// later lane owns, and 5 more that cited a line not in the file at the PR's head (8 such in all; 3 are also in the 42).
// Lane reviews on 2026-12-11 (#2190, #2196, #2201, #2217) gave 7 WRONG of 22, 6 of them of the same kinds. A rule to
// leave such findings out did not stop them, so each finding now quotes its line at the head and says where it looked
// for intent. Only intent already on the base branch counts: a comment or test the PR adds is the PR's own claim.
// A one-off PR (project unowned) has no project page, so its prompts name only the PR body.
const OWNED = project !== UNOWNED
const PAGE = OWNED ? `the project page (${project}), ` : ''
const BASE_INTENT = `Only intent already on the base branch counts: an ADR, a ruling in wiki/rulings.toml, ${PAGE}or a comment or test this PR does not add or change. A comment, test or PR-body line this PR adds is evidence to weigh, never grounds on its own to leave a finding out or to call it WRONG.`
const FINDING_RULE = `A finding is a defect you can show today, in lines this PR changes or in code whose behaviour they change. Before you report one, read the callers, the tests and the comments around it, and leave it out when:
- a guard, a default or a caller already prevents the input;
- intent on the base branch says the behaviour is intended (report it only when it breaks something the repo promises elsewhere, and name where);
- it needs an input that no caller, command or data file in the repo gives ("a future caller", "if someone passes"); for a guard or a parser, any command an agent could type is a real input;
- it is style, naming, duplication, comment wording or a lint rule the repo does not turn on;${OWNED ? `
- the project page (${project}) on the base branch assigns it to a later lane or a later PR (work left missing on purpose is not a defect of this PR).` : ''}
${BASE_INTENT}
Every finding must also pass these three, or it is left out:
1. Head: read the file at the PR's head (the gh api command below), not an earlier commit's diff or the main checkout, and copy the line at file:line into quote. A deleted line is not itself a finding; a surviving caller or test the deletion breaks is, quoting that caller's line.
2. Stated intent: look for intent in the comments around the line, the tests that cover it, the PR body (gh pr view)${OWNED ? `, ${project} (its Lanes table and decisions)` : ''}, wiki/rulings.toml and the ADRs in wiki/decisions/ it touches. In intent, name where you looked, say none of the base-branch sources states the behaviour as intended, and name any comment, test or PR-body line this PR adds that claims it is.
3. Later lanes: ${OWNED ? `when the project page on the base branch gives the missing work to a later lane, leave the finding out; a later lane named only in the PR body goes in intent.` : 'a later lane named only in the PR body goes in intent; the finding stays.'}
Return each finding with file, line (a line that exists in the file at the PR's head), quote (that line, copied), severity (important or nit), summary (the defect), scenario (the wrong result), input (the concrete input and the file:line of the caller, command or data row it comes from), checked (the guards, tests and comments you read and why they do not prevent it) and intent (where you looked for stated intent and a later lane, and that none covers it).`

// The head a review read is its proof that it ran (lane LE-10): an empty findings list with no head is "none returned".
const REVIEW_HEAD = 'Return head: the full 40-character headRefOid of the PR you read. With no finding, findings is an empty list and head is still required; when you could not read the PR, return head "" so the lane stops instead of reading 0 findings. Return branch: the PR\'s headRefName (gh pr view N --json headRefName), "" when you could not read it.'

// Each step moves the lane's ETA itself (lane U-L13): review start, each fix round, the CI wait and the land, so a
// hand note is left for a real blocker.
const reviewPrompt = (l, r, deep, again = false) => `First run ${etaNote(l, REVIEW_ROUND_MIN + CHECK_MIN, 'review started')}.
Review PR #${r.pr} for correctness bugs only: wrong, unsafe or unbounded behaviour, a guard that fails open, data loss, wrong exit codes. Not style. Lane: ${laneTitle(l)}. ${deep
  ? 'It touches process or layout code: read the changed functions whole and their callers.'
  : 'Low-risk paths: report only findings you would bet on; an empty list is the usual answer.'}
${FINDING_RULE}
${READ_PR(r.pr)}
${REVIEW_HEAD}
${applies(l) && !again
  ? `Last, move the lane's ETA on: run ${etaNote(l, REVIEW_ROUND_MIN + CHECK_MIN, 'review done, apply round next')} (the lane's brief is applied next, with or without findings).`
  : `Last, move the lane's ETA on: with a finding to fix, run ${etaNote(l, REVIEW_ROUND_MIN + CHECK_MIN, 'review done, fix round next')}; with none, run ${etaNote(l, CHECK_MIN, 'review done, waits on check')}.`}`

// A reviewer's text that ends in a full stop would read ".." with the one the prompt adds.
const bare = (s) => String(s || 'not given').replace(/[.\s]+$/, '') || 'not given'
const verifyPrompt = (r, f) => `Verify one claimed bug in PR #${r.pr}. ${READ_PR(r.pr)} Claim: ${f.summary} (${f.file}:${f.line || '?'}). Failure scenario: ${bare(f.scenario)}. Input: ${bare(f.input)}. The reviewer checked: ${bare(f.checked)}. Quoted at the head: ${bare(f.quote)}. Stated intent the reviewer looked for: ${bare(f.intent)}. Read the code at the PR's head and answer CONFIRMED, PLAUSIBLE or WRONG with file:line evidence. A quote that is not in the file at the head (ignoring whitespace and a truncated end) is WRONG. ${BASE_INTENT} Behaviour that base-branch intent states (unless it breaks a promise made elsewhere)${OWNED ? ', and work the project page on the base branch gives a later lane,' : ''} is WRONG.`

const findingList = (real) => real.map((x, i) => `${i + 1}. ${x.f.summary} (${x.f.file}:${x.f.line || '?'}). Verifier ${x.v.verdict}: ${x.v.evidence}`).join('\n')
// An apply lane's agent gets the brief first, then the verified findings (none is a normal case: the brief is the job).
const applyBody = (l, real) => `The lane's brief, work to do on this PR:
${l.brief}

${real.length ? `Verified findings to fix as well, each with a test:\n${findingList(real)}` : 'No verified finding remains: the brief is the whole job.'}
The PR's head must move: when nothing is pushed, the lane stops with the brief's work not applied. Say in "left" any part of the brief you did not do.`
const fixPrompt = (l, r, real, deep, apply, fixEta = (deep ? REVIEW_ROUND_MIN : 0) + CHECK_MIN) => `You continue lane ${l.id} on PR #${r.pr}.
First run ${etaNote(l, REVIEW_ROUND_MIN + fixEta, apply ? `apply round: the brief and ${real.length} finding(s)` : `fix round: ${real.length} finding(s)`)}.
${WORKTREE(`${l.id.toLowerCase()}-fix`, r.pr)}
${RULES({ ...l, files: l.files || r.files })}
In your worktree run make sync-main PR=${r.pr} first (it merges the PR's branch), then ${apply ? 'apply the brief below and fix the verified findings listed with it' : 'fix these verified findings, each with a test'}, and ship with make ready PR=${r.pr} MSG="${l.id} fix: <one line on what this round changed>" BODY_FILE=<file> (the PR keeps its title, so add no TITLE=; MSG= is the commit message, with no double quote, backtick, $ or backslash; the body goes under an Update heading; the first note above already set the lane's ETA to the end of ${deep ? 'the second review and ' : ''}GitHub's check). Never merge.
The round is done only when make ready PR=${r.pr} has pushed: gh pr view ${r.pr} --json headRefOid shows a head other than ${r.head || 'the one you started from'}. A commit left in your worktree is not a fix, and a head that did not move stops the lane. When make ready stops, fix what it names and run it again; when you cannot, say what stopped it in "left".
${apply ? applyBody(l, real) : findingList(real)}${checkOnly(l) ? `
The lane's brief, a review or check given for context (it adds no work beyond these findings):
${l.brief}` : ''}
Return pr, head (the full 40-character headRefOid), every changed path, a short summary and what is left.`

// An editing agent can finish its work and still return no result (lane P-L36: P-L16, P-L28 and others). A short
// read-only agent then reads the PR from GitHub, so the lane goes on instead of stopping.
const shipped = (r) => !!(r && r.pr && r.head)
const READ_ONLY = 'Read only: run gh pr list and gh pr view, change nothing.'
const findPrPrompt = (l) => `Lane ${l.id}'s build agent ended without returning its result. Find the lane's open PR. ${READ_ONLY}
Try gh pr list --state open --search '"Lane ${l.id} of" in:body' --json number,headRefName,headRefOid,body, then gh pr list --state open --head agent/claude/${l.id.toLowerCase()} --json number,headRefOid,body.
Take a PR only if its body's first line starts "Lane ${l.id} of" (a longer id such as ${l.id}0 is another lane) or its branch is agent/claude/${l.id.toLowerCase()}.
Return pr, head (the full headRefOid), branch (its headRefName), every changed path (gh pr diff <pr> --name-only), the summary from its body and left. No such PR: return pr 0 and head "".`
const headPrompt = (l, pr) => `Lane ${l.id}'s fix agent on PR #${pr} ended without returning its result. ${READ_ONLY}
Run gh pr view ${pr} --json number,headRefOid,state,body and gh pr diff ${pr} --name-only. Return pr ${pr}, head (the full headRefOid), every changed path, a short summary of the last Update in its body, and left.`
const startHeadPrompt = (l, pr = l.pr) => `Lane ${l.id} ${applies(l) ? 'applies its brief' : 'fixes verified findings'} on PR #${pr}; the workflow needs the PR's head before any change. ${READ_ONLY}
Run gh pr view ${pr} --json number,headRefOid,headRefName,state and gh pr diff ${pr} --name-only. Return pr ${pr}, head (the full headRefOid), branch (the headRefName), every changed path, a one-line summary and left.`
const readPr = (prompt, label) => agent(prompt, { label, phase: 'Build', schema: PR_SCHEMA })

// The launch note comes first, ahead of the brief (lane HK-L5): it records the project and lane with the harness
// worktree's folder (make note logs worktree=), so the portal and the reconciler never take the worktree for an
// unowned lane. A build agent once read the brief first and posted no note, and its worktree showed as U-wf_<run>-<n>.
const launchNote = (l) => `Before anything else, in the folder you start in, run ${etaNote(l, REVIEW_ROUND_MIN + CHECK_MIN, 'build started', laneWhat(l))} (the lane's ETA and description on the status portal; it ties this worktree to project ${slug}, lane ${l.id}). When you start in the main checkout, run it in your new worktree once make wt made it.

`
const build = async (l) => {
  const r = await agent(launchNote(l) + l.brief + STANDING(l), { label: `build ${l.id}`, phase: 'Build', agentType: l.agentType, isolation: 'worktree', schema: BUILD_SCHEMA })
  if (shipped(r)) return r
  const found = await readPr(findPrPrompt(l), `find PR ${l.id}`)
  // why: a PR found by its body's Lane line may be on any branch, so it gets the fix-route check (lane X2).
  return shipped(found) ? { ...found, found: true, left: `build agent returned no result; PR read from GitHub. ${found.left || ''}`.trim() } : null
}

// Two heads are the same commit when one is a prefix of the other (an agent can return a short SHA), case ignored.
// A head that is not a SHA of 7 or more hex digits cannot be compared, so it counts as the same: the lane stops.
const sha = (h) => String(h || '').trim().toLowerCase()
const sameHead = (a, b) => {
  const [x, y] = [sha(a), sha(b)]
  if (!/^[0-9a-f]{7,40}$/.test(x) || !/^[0-9a-f]{7,40}$/.test(y)) return true
  return x.startsWith(y) || y.startsWith(x)
}
const isSha = (h) => /^[0-9a-f]{7,40}$/.test(sha(h))

// A lane built before this run. An apply lane needs the head it starts from, to see whether the apply round moved it:
// a head not given (or not a SHA) is read from GitHub, and one that cannot be read stops the lane before any change.
const prebuilt = async (l) => {
  const r = { pr: l.pr, head: l.head || '', files: l.files || [], summary: 'built before this run', left: l.left || '' }
  if (!applies(l) || isSha(r.head)) return r
  const got = await readPr(startHeadPrompt(l), `head PR ${l.id}`)
  return shipped(got) && got.pr === l.pr && isSha(got.head) ? { ...r, head: got.head, branch: got.branch } : { ...r, nohead: true }
}

// A review counts only with a findings list (lane P-L52): a review agent that returned null, {} or findings that are
// not a list once read as zero findings and let PR #1802 through as ready. Like a missing verdict, it stops the lane.
const reviewed = (rev) => !!(rev && Array.isArray(rev.findings) && rev.findings.every((f) => f && typeof f === 'object'))
// A lane review's result, told apart by whether the review produced its output, never by its count (lane LE-10): H-A
// (#2483) came back as an empty findings list from a review that had not run and read as 0 findings. An empty list
// counts as a review that found nothing only with the head the reviewer read (REVIEW_HEAD); with no SHA there, or no
// findings list at all, the review is "none returned" and the lane stops. A list with findings is output by itself.
// The head must be the full 40-character SHA, and the PR's own head when the lane knows it.
const fullSha = (h) => /^[0-9a-f]{40}$/.test(sha(h))
const noReview = (rev, head) => {
  if (!reviewed(rev)) return 'none returned (no findings list)'
  if (rev.findings.length) return ''
  if (!fullSha(rev.head)) return 'none returned (an empty findings list without the head it read, so the review may not have run)'
  if (isSha(head) && !sameHead(rev.head, head)) return `none returned (an empty findings list for head ${sha(rev.head)}, not the PR's head ${sha(head)})`
  return ''
}

// The fix agent's PR: its own result, or the head read from GitHub when it returned nothing. A head that did not move
// means no fix reached the PR. A head that moved may be another pusher or a partial fix, so `fromGithub` sends the PR
// to a second review that checks each verified finding, on every lane (deep or not).
// The agent's own result must also show a head that moved, on an apply lane and a plain fix round alike (lane F35): a
// result with the start head (or a head that is not a SHA) means the brief's work or the fixes never reached the PR.
const fixed = async (s, r2) => {
  if (shipped(r2) && r2.pr !== s.r.pr) return { stop: `fix agent did not update PR #${s.r.pr}` }
  if (shipped(r2) && sameHead(r2.head, s.r.head)) return { stop: `${applies(s.l) ? 'apply' : 'fix'} agent's result shows PR #${s.r.pr}'s head did not move` }
  if (shipped(r2)) return { r: r2 }
  const got = await readPr(headPrompt(s.l, s.r.pr), `read PR ${s.l.id}`)
  if (!shipped(got) || got.pr !== s.r.pr) return { stop: `fix agent returned nothing and PR #${s.r.pr} could not be read` }
  if (sameHead(got.head, s.r.head)) return { stop: `fix agent returned nothing and PR #${s.r.pr}'s head did not move` }
  return { fromGithub: true, r: { ...got, left: `fix agent returned no result; head read from GitHub. ${got.left || ''}`.trim() } }
}
// The findings the second review must see fixed when the fix agent's own result is missing.
const checkFixed = (real) => ` The fix agent returned no result, so the new head may be another push or a partial fix. Check that each of these verified findings is fixed at the PR's head; report each one that is not as an important finding:
${real.map((x, i) => `${i + 1}. ${x.f.summary} (${x.f.file}:${x.f.line || '?'})`).join('\n')}`
const checkApplied = ' This round also applied the lane\'s brief, which no review has seen: review those changes as closely as the rest.'

// The lane's result. `left` on an apply lane that stopped before its head moved starts with the brief not applied; a
// pr lane that is ready with the head it started from says nothing was pushed, so the lead sees no change.
const notApplied = (s) => applies(s.l) && !s.applied ? `The brief's work was not applied to PR #${s.l.pr} (${s.stop}).` : ''
// The Reviewed: line gives finding-verifier's verdict counts beside what was fixed: a PLAUSIBLE nit is verified but
// not fixed, and "N fixed" alone read it as a finding the verifier rejected (agent_outcomes counts confirmed plus
// plausible, as it does for a make triage line).
const verdictCounts = (v = {}) => `${v.CONFIRMED || 0} confirmed, ${v.PLAUSIBLE || 0} plausible, ${v.WRONG || 0} wrong by finding-verifier`
// The count is what the review reported (lane F43), so a low review's nits, which are not verified, never read as 0.
const nitsOut = (s) => s.reported > s.findings.length ? `, ${s.reported - s.findings.length} nits not verified (low review)` : ''
// A start head that is not a SHA (a pr lane given no head is not read from GitHub) proves nothing, so it is not unchanged.
const sameAsStart = (s) => !!s.l.pr && isSha(s.start) && isSha(s.r.head) && sameHead(s.r.head, s.start)
// Every finding sent to Verify must hold a verdict before the lane is ready (lane F43); a gap stops it here too.
const unjudged = (s) => s.findings.length - Object.values(s.verdicts || {}).reduce((a, b) => a + b, 0)
const laneResult = (s) => {
  if (!s.stop && unjudged(s)) s = { ...s, stop: `review incomplete: ${unjudged(s)} finding(s) not verified`, open: s.findings }
  if (s.stop) {
    const left = [notApplied(s), (s.r && s.r.left) || ''].filter(Boolean).join(' ')
    const ask = s.stop === LIMIT_STOP ? LIMIT_ASK : undefined
    return { lane: s.l.id, pr: s.r && s.r.pr, ready: false, stop: s.stop, open: s.open || [], left, ...(ask ? { ask } : {}) }
  }
  const unchanged = sameAsStart(s)
  const said = unchanged ? `Head ${s.r.head} is the head this run started from: nothing was pushed to PR #${s.r.pr} in this run.` : ''
  // A checkOnly lane with nothing to fix is a finished review, not a stop (lane X2).
  const noChange = checkOnly(s.l) && !(s.real || []).length
  return {
    lane: s.l.id, pr: s.r.pr, head: s.r.head, ready: true, unchanged, review: s.deep ? 'high' : 'low',
    findings: s.reported, fixed: (s.real || []).length, dropped: s.dropped || 0,
    ...(noChange ? { noChange: true } : {}),
    left: [noChange ? 'Reviewed, no change needed.' : '', said, s.r.left || ''].filter(Boolean).join(' '),
    reviewed: `Reviewed: ${s.deep ? 'high' : 'low'} review in the lane workflow, ${s.reported} finding(s): ${verdictCounts(s.verdicts)}${nitsOut(s)}, ${(s.real || []).length} fixed after finding-verifier${s.applied ? ', brief applied' : ''}${noChange ? ', no change needed' : ''}`,
  }
}

const results = await pipeline(
  args.lanes,
  (l) => l.pr ? prebuilt(l) : laneWhat(l) ? build(l) : { undescribed: true },
  async (r, l) => {
    // A lane with no description is not built (lane U-L12), as make wt LANE= stops with no Lanes table row or WHAT=.
    if (r && r.undescribed) return { l, r: null, stop: `lane ${l.id} has no description: give it a title, what or brief in args.lanes` }
    if (!r || !r.pr) return { l, r, stop: `build returned no result and no PR found for lane ${l.id}` }
    if (applies(l) && !String(l.brief || '').trim()) return { l, r, stop: `lane ${l.id} has apply: true and no brief to apply` }
    if (r.nohead) return { l, r, stop: `PR #${r.pr}'s head could not be read, so a move could not be checked` }
    const deep = deepReview(l, r.files)
    const rev = await agent(reviewPrompt(l, r, deep), {
      label: `review ${l.id}`, phase: 'Review', schema: FINDINGS, effort: deep ? 'high' : 'low', ...(deep ? {} : { model: SMALL }),
    })
    const none = noReview(rev, r.head)
    if (none) return { l, r, stop: `review: ${none}` }
    // The build agent's own findings (BUILD_SCHEMA) are verified here too; a field that is not a list stops the lane.
    const own = { findings: r.review_findings === undefined ? [] : r.review_findings }
    if (!reviewed(own)) return { l, r, stop: 'review incomplete: the build agent\'s review_findings is not a list of findings' }
    const all = [...rev.findings, ...own.findings]
    return { l, r, start: r.head, deep, reported: all.length, findings: all.filter((f) => deep || f.severity === 'important'), branches: [l.branch, r.branch, rev.branch] }
  },
  async (s) => {
    if (s.stop) return s
    const judged = await parallel(s.findings.map((f) => () =>
      agent(verifyPrompt(s.r, f), { label: `verify ${s.l.id}`, phase: 'Verify', agentType: 'finding-verifier', schema: VERDICT,
        ...(s.deep ? { model: LARGE } : {}) })
        .then((v) => ({ f, v }), () => ({ f, v: null }))))
    const lost = judged.filter((x) => !x || !x.v || !VERDICT.properties.verdict.enum.includes(x.v.verdict)).length
    if (lost) return { ...s, stop: `review incomplete: ${lost} finding(s) not verified (verifier returned nothing)`, open: s.findings }
    const real = judged.filter((x) => x.v.verdict === 'CONFIRMED' || (x.v.verdict === 'PLAUSIBLE' && x.f.severity === 'important'))
    log(`${s.l.id}: ${s.findings.length} findings, ${real.length} to fix, ${judged.length - real.length} dropped`)
    const verdicts = Object.fromEntries(VERDICT.properties.verdict.enum.map((v) => [v, judged.filter((x) => x.v.verdict === v).length]))
    return { ...s, real, dropped: judged.length - real.length, verdicts }
  },
  async (s) => {
    // An apply lane runs this round with no finding left too: the brief is the work (see the header).
    const apply = applies(s.l)
    if (s.stop || (!s.real.length && !apply)) return s
    if (s.real.length && (s.l.rounds || 0) + 1 >= ROUND_LIMIT) return { ...s, stop: LIMIT_STOP, open: s.real }
    // The head the round starts from, so a move can be checked (lane F35); one that cannot be read stops the lane.
    // A pr lane also needs its branch for the fix route (lane X2), read in the same call when no source gave one.
    // A built lane is checked too when its PR was found on GitHub (any branch) or a source named a branch.
    const known = (s.branches || []).filter((b) => typeof b === 'string' && b.trim()).map((b) => b.trim())
    const route = !!(s.l.pr || s.r.found || known.length)
    if (!isSha(s.r.head) || (route && !known.length)) {
      const got = await readPr(startHeadPrompt(s.l, s.r.pr), `head PR ${s.l.id}`)
      const what = isSha(s.r.head) ? 'branch could not be read, so the fix route could not be checked' : 'head could not be read, so a move could not be checked'
      if (!shipped(got) || got.pr !== s.r.pr || !isSha(got.head)) return { ...s, stop: `PR #${s.r.pr}'s ${what}`, open: s.real }
      if (!isSha(s.r.head)) s = { ...s, r: { ...s.r, head: got.head } }
      if (typeof got.branch === 'string' && got.branch.trim()) known.push(got.branch.trim())
    }
    // Every branch a source gave must be on the route; none at all is off it (fails closed).
    if (route && !(known.length && known.every(onRoute))) {
      const where = known.length ? `branch ${[...new Set(known)].join(' / ')} is` : 'branch could not be read, so it is taken as'
      return { ...s, stop: `review only: PR #${s.r.pr}'s ${where} outside the Mac's fix route (make sync-main and make ready PR= take only ${FIX_ROUTE}* branches); ${s.real.length} verified finding(s) in open for the PR's own author`, open: s.real }
    }
    const out = await fixed(s, await agent(fixPrompt(s.l, s.r, s.real, s.deep || apply, apply), {
      label: `${apply ? 'apply' : 'fix'} ${s.l.id}`, phase: 'Fix', agentType: s.l.agentType, isolation: 'worktree', schema: BUILD_SCHEMA,
    }))
    if (out.stop) return { ...s, stop: out.stop }
    const r2 = out.r
    // Findings of a review the fix agent ran itself have no verifier in this round: the lane stops on them.
    const extra = r2.review_findings === undefined ? [] : r2.review_findings
    if (!Array.isArray(extra) || extra.length) {
      return { ...s, r: r2, stop: `review incomplete: ${Array.isArray(extra) ? extra.length : 'unknown'} finding(s) from the fix agent's own review not verified`, open: Array.isArray(extra) ? extra : [] }
    }
    if (!s.deep && !out.fromGithub && !apply) return { ...s, r: r2 }
    // The brief's work is unreviewed, so an apply round's second review is the high one, on any paths.
    const deep = s.deep || apply
    const again = await agent(reviewPrompt(s.l, r2, deep, true) + ' This is a second review after fixes; report only important findings.' +
      (apply ? checkApplied : '') + (out.fromGithub && s.real.length ? checkFixed(s.real) : ''), {
      label: `re-review ${s.l.id}`, phase: 'Review', schema: FINDINGS, effort: 'high',
    })
    const s2 = { ...s, r: r2, deep, applied: apply }
    const none = noReview(again, r2.head)
    if (none) return { ...s2, stop: `second review: ${none}` }
    const open = again.findings.filter((f) => f.severity === 'important')
    if (open.length && (s.l.rounds || 0) + 2 >= ROUND_LIMIT) return { ...s2, stop: LIMIT_STOP, open }
    return open.length ? { ...s2, stop: `second review: ${open.length} important findings`, open } : s2
  },
  laneResult,
)
const ready = results.filter((x) => x && x.ready)
const closeHint = slug === UNOWNED ? '' : `; once the project's last lane lands and its page lists nothing left: make close-project PROJECT=${slug} in a worktree, shipped with make ready`
if (ready.length) log(`highball:${ready.map((x) => `make highball PR=${x.pr}`).join('; ')}${closeHint}`)
const same = ready.filter((x) => x.unchanged)
if (same.length) log(`unchanged in this run (head as given, nothing pushed): ${same.map((x) => `${x.lane} PR #${x.pr}`).join('; ')}`)
return results
