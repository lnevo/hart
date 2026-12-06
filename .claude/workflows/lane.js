export const meta = {
  name: 'lane',
  description: 'Run project lanes: build in a worktree, review by risk, verify each finding, fix on the same PR; returns the PRs to land',
  whenToUse: 'One or more lanes of a wiki/projects page, each with a written brief (args.lanes); the coordinator runs make land on each PR it returns ready',
  phases: [
    { title: 'Build', detail: 'the named agent ships a PR with make ready' },
    { title: 'Review', detail: 'correctness review; depth set by the paths the PR touches' },
    { title: 'Verify', detail: 'finding-verifier per finding' },
    { title: 'Fix', detail: 'make sync-main PR=N, fix, make ready PR=N' },
    { title: 'Stamp', detail: 'a risky PR gets its Reviewed: line from make reviewed, with this run\'s own result' },
  ],
}

// args: { project: 'wiki/projects/<page>.md', lanes: [{ id, title, brief, agentType, pr?, files?, checkout? }] }
// checkout: an absolute folder whose Makefile has make reviewed, tried first by the stamp step (a PR built outside a lane worktree).
// A lane with `pr` skips Build and is reviewed as it stands (a PR built by hand or by an earlier run).
// Every editing agent gets isolation: 'worktree' here: a workflow agent does not take it from its agent definition.
// The workflow writes a risky PR's Reviewed: line (make reviewed, lane P-L37), so the coordinator never edits it.
// Landing stays with the coordinator: the subagent guard refuses make land to every subagent (rule make-target).

// Paths where a bug costs most (lane P-L16): the PR gets a high-effort review and a second review after fixes.
const RISKY = ['.claude/hooks/', '.claude/agents/', '.github/', 'Makefile', 'tools/agent/', 'tools/ci/', 'tools/hosts/',
  'tools/hartlib/', 'tools/schematic/', 'www/scripts/deploy', 'jmri/', 'cats/', '.claude/settings.json',
  '.claude/workflows/', 'wiki/rulings.toml']

const PR_SCHEMA = {
  type: 'object',
  properties: {
    pr: { type: 'integer' },
    head: { type: 'string' },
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
        },
        required: ['file', 'severity', 'summary', 'scenario'],
      },
    },
  },
  required: ['findings'],
}
const VERDICT = {
  type: 'object',
  properties: { verdict: { type: 'string', enum: ['CONFIRMED', 'PLAUSIBLE', 'WRONG'] }, evidence: { type: 'string' } },
  required: ['verdict', 'evidence'],
}

const project = (args && args.project) || 'the project page'
// A PR whose paths are not known (a pre-built lane without files) gets the deep review.
const risky = (files) => !(files && files.length) || files.some((f) => RISKY.some((p) => f === p || f.startsWith(p)))

// A workflow agent can start in the main checkout even with isolation: 'worktree', so each prompt names its worktree.
const WORKTREE = (topic) => `- Your worktree is .claude/worktrees/${topic}/ in the main checkout (branch agent/claude/${topic}). You may start in the main checkout, which is read-only: if that folder is missing, run make wt TOPIC=${topic} (no PROJECT) from the main checkout. Then start every command with cd <main checkout>/.claude/worktrees/${topic} && and give edits absolute paths under it. Never write in another worktree or the main checkout.
- Put nothing in front of make ready (no NAME=value, no env): the subagent guard refuses it. The attribution comes from the file the coordinator wrote. A run past 600 s: make ready BG=1 ..., then make ready-wait.`

const STANDING = (l) => `

Standing for this lane:
- The PR body starts "Lane ${l.id} of ${project}". Ship with make ready TITLE="${l.title}" BODY_FILE=<file> TOPIC=${l.id.toLowerCase()}. Never merge.
${WORKTREE(l.id.toLowerCase())}
- Do not run make note: the PR body's Lane line ties the PR to its lane on the status portal; the coordinator posts lane ETAs.
- Keep .claude/progress/${l.agentType}-${l.id.toLowerCase()}.md in your worktree current after each step.
- A guard that blocks legitimate work: name it in "left" and stop that step; never rebuild a command around a guard.
- A change to an untested script adds a test for what it changed.
- Return pr, head, every changed path (gh pr diff <pr> --name-only), a short summary, and what is left or not checked.`

const reviewPrompt = (l, r, deep) => `Review PR #${r.pr} (gh pr diff ${r.pr}) for correctness bugs only: wrong, unsafe or unbounded behaviour, a guard that fails open, data loss, wrong exit codes. Not style. Lane: ${l.title}. ${deep
  ? 'It touches process or layout code: read the changed functions whole and their callers.'
  : 'Low-risk paths: report only findings you would bet on; an empty list is the usual answer.'} Return each finding with file, line, severity (important or nit), the defect and a concrete failure scenario.`

const verifyPrompt = (r, f) => `Verify one claimed bug in PR #${r.pr} (gh pr diff ${r.pr}; gh pr view ${r.pr}). Claim: ${f.summary} (${f.file}:${f.line || '?'}). Failure scenario: ${f.scenario}. Read the code at the PR's head and answer CONFIRMED, PLAUSIBLE or WRONG with file:line evidence.`

const fixPrompt = (l, r, real) => `You continue lane ${l.id} on PR #${r.pr}.
${WORKTREE(`${l.id.toLowerCase()}-fix`)}
In your worktree run make sync-main PR=${r.pr} first (it merges the PR's branch), then fix these verified findings, each with a test, and ship with make ready PR=${r.pr} TITLE="${l.title}" BODY_FILE=<file> (the body goes under an Update heading). Never merge.
${real.map((x, i) => `${i + 1}. ${x.f.summary} (${x.f.file}:${x.f.line || '?'}). Verifier ${x.v.verdict}: ${x.v.evidence}`).join('\n')}
Return pr, head, every changed path, a short summary and what is left.`

const STAMP = {
  type: 'object',
  properties: { pr: { type: 'integer' }, line: { type: 'string', description: "the Reviewed: line the PR's description holds now" } },
  required: ['pr', 'line'],
}

// A stopped lane gets no line; a ready one has every confirmed finding fixed, and the line still says how many are open.
const reviewedLine = (s) => `Reviewed: ${s.deep ? 'high' : 'low'} review in the lane workflow, ${s.findings.length} finding(s), ${(s.real || []).length} fixed after finding-verifier, ${(s.open || []).length} left unfixed`

const stampPrompt = (l, r, line, fixed) => `Write PR #${r.pr}'s review line with the repo's tool. Change no file, run nothing else that writes.
Run make reviewed from the first of these folders that exists and whose Makefile has a reviewed: target (grep -q '^reviewed:' Makefile): ${[l.checkout, fixed && `<main checkout>/.claude/worktrees/${l.id.toLowerCase()}-fix`, `<main checkout>/.claude/worktrees/${l.id.toLowerCase()}`, 'the main checkout'].filter(Boolean).join(', ')}.
The command, with TEXT exactly as written here:
cd <that folder> && make reviewed PR=${r.pr} TEXT='${line}'
If it refuses or fails, do not write the line any other way: return the error as line.
Return pr and line: the Reviewed: line PR #${r.pr}'s description holds now (gh pr view ${r.pr} --json body -q .body).`

const results = await pipeline(
  args.lanes,
  (l) => l.pr
    ? { pr: l.pr, head: l.head || '', files: l.files || [], summary: 'built before this run', left: l.left || '' }
    : agent(l.brief + STANDING(l), { label: `build ${l.id}`, phase: 'Build', agentType: l.agentType, isolation: 'worktree', schema: PR_SCHEMA }),
  async (r, l) => {
    if (!r || !r.pr) return { l, r, stop: 'build returned no PR' }
    const deep = l.risky === undefined ? risky(r.files) : !!l.risky
    const rev = await agent(reviewPrompt(l, r, deep), {
      label: `review ${l.id}`, phase: 'Review', schema: FINDINGS, effort: deep ? 'high' : 'low',
    })
    if (!rev) return { l, r, stop: 'review agent returned nothing' }
    const found = (rev.findings || []).filter((f) => deep || f.severity === 'important')
    return { l, r, deep, findings: found }
  },
  async (s) => {
    if (s.stop) return s
    const judged = await parallel(s.findings.map((f) => () =>
      agent(verifyPrompt(s.r, f), { label: `verify ${s.l.id}`, phase: 'Verify', agentType: 'finding-verifier', schema: VERDICT })
        .then((v) => ({ f, v }))))
    const lost = judged.filter((x) => !x || !x.v).length
    if (lost) return { ...s, stop: `${lost} finding(s) not verified (verifier returned nothing)`, open: s.findings }
    const real = judged.filter((x) => x.v.verdict === 'CONFIRMED' || (x.v.verdict === 'PLAUSIBLE' && x.f.severity === 'important'))
    log(`${s.l.id}: ${s.findings.length} findings, ${real.length} to fix, ${judged.length - real.length} dropped`)
    return { ...s, real, dropped: judged.length - real.length }
  },
  async (s) => {
    if (s.stop || !s.real.length) return s
    const r2 = await agent(fixPrompt(s.l, s.r, s.real), {
      label: `fix ${s.l.id}`, phase: 'Fix', agentType: s.l.agentType, isolation: 'worktree', schema: PR_SCHEMA,
    })
    if (!r2 || r2.pr !== s.r.pr) return { ...s, stop: `fix agent did not update PR #${s.r.pr}` }
    if (!s.deep) return { ...s, r: r2 }
    const again = await agent(reviewPrompt(s.l, r2, true) + ' This is a second review after fixes; report only important findings.', {
      label: `re-review ${s.l.id}`, phase: 'Review', schema: FINDINGS, effort: 'high',
    })
    if (!again) return { ...s, r: r2, stop: 'second review returned nothing' }
    const open = (again.findings || []).filter((f) => f.severity === 'important')
    return open.length ? { ...s, r: r2, stop: `second review: ${open.length} important findings`, open } : { ...s, r: r2 }
  },
  async (s) => {
    if (s.stop || !(s.deep || risky(s.r.files))) return s
    const line = reviewedLine(s)
    const done = await agent(stampPrompt(s.l, s.r, line, !!(s.real && s.real.length)), {
      label: `stamp ${s.l.id}`, phase: 'Stamp', agentType: s.l.agentType, schema: STAMP,
    })
    if (!done || done.pr !== s.r.pr || done.line !== line) return { ...s, stop: `Reviewed: line not written on PR #${s.r.pr}` }
    return { ...s, stamped: line }
  },
  (s) => s.stop
    ? { lane: s.l.id, pr: s.r && s.r.pr, ready: false, stop: s.stop, open: s.open || [], left: (s.r && s.r.left) || '' }
    : {
      lane: s.l.id, pr: s.r.pr, head: s.r.head, ready: true, review: s.deep ? 'high' : 'low',
      findings: s.findings.length, fixed: (s.real || []).length, dropped: s.dropped || 0, left: s.r.left,
      reviewed: reviewedLine(s), stamped: !!s.stamped,
    },
)
const ready = results.filter((x) => x && x.ready)
if (ready.length) log(`land: ${ready.map((x) => `make land PR=${x.pr}`).join('; ')}`)
return results
