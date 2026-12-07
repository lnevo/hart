export const meta = {
  name: 'rescore',
  description: 'Rescore report card categories: measure each from origin/main, judge the areas, then one PR with scores.json and the wiki',
  whenToUse: 'The owner asks for a rescore, or a category is more than a month old (dashboard skill, report-cards.md); args.categories names the card ids',
  phases: [
    { title: 'Measure', detail: 'the category\'s "How to measure again", by the reviewer that fits' },
    { title: 'Write', detail: 'scores.json, wiki/report-cards.md, slippage, make ready' },
  ],
}

// args: { categories: ['project', 'code', 'data', 'ux', 'ax'], label: 'after <what changed>', date: 'YYYY-MM-DD', commit: '<SHA>' (optional, default origin/main) }
// The measurements come first and the score rests on them (report-cards.md). The measure step runs make report-cards
// for the numbers it can take from code and keeps the judgment areas for the reviewer.

const REVIEWER = { ux: 'site-reviewer' }
const AREAS = {
  type: 'object',
  properties: {
    commit: { type: 'string', description: 'the origin/main commit measured' },
    areas: {
      type: 'array',
      items: {
        type: 'object',
        properties: { area: { type: 'string' }, score: { type: 'number' }, measured: { type: 'string' } },
        required: ['area', 'score', 'measured'],
      },
    },
    value: { type: 'number', description: 'the category score on its scale' },
    held_back: { type: 'string', description: 'what was not measured or only sampled' },
  },
  required: ['commit', 'areas', 'value', 'held_back'],
}
const WRITTEN = {
  type: 'object',
  properties: {
    pr: { type: 'integer' },
    slips: { type: 'array', items: { type: 'string' }, description: 'each SLIP line from the slippage run' },
    left: { type: 'string' },
  },
  required: ['pr', 'slips', 'left'],
}

const cats = (args && args.categories) || []
if (!cats.length) throw new Error('rescore needs args.categories (card ids from docs/report-cards/scores.json)')
if (!/^\d{4}-\d{2}-\d{2}$/.test(args.date || '')) throw new Error('rescore needs args.date as YYYY-MM-DD')
const date = args.date
const label = args.label || 'rescore'

// why: the measure agents run at once; a SHA in args.commit pins them to one commit, and each proposal file is named by its commit
const commit = args.commit || 'origin/main'
if (!/^[\w./-]+$/.test(commit)) throw new Error('rescore args.commit must be a commit SHA or ref')

const measurePrompt = (id) => `Measure the report card category "${id}" for a rescore. Fetch origin and measure commit ${commit}; report the full SHA from the proposal's "commit" field. Follow the category's "How to measure again" in wiki/report-cards.md, and read its last table in docs/report-cards/scores.json for the areas and the earlier measurements. ${
  `First run make report-cards COMMIT=${commit} and read the proposal file its last line names ("wrote <path>"): its measurements and proposed area scores come from code by tools/agent/report_cards_rubric.toml, and its judgment notes name the areas left to you. Start from a proposed score, and say why when you move from it. `
}Score each area from what you measured today, never from the last score. Return the commit, each area's score and measurement, the category value on its scale, and what was held back.`

// A result counts only when it holds what the schema requires (lane P-L52): an agent that returned null or {} is
// not measured, and a write agent with no PR number wrote nothing.
const scored = (m) => !!(m && typeof m.commit === 'string' && Array.isArray(m.areas) && m.areas.length && typeof m.value === 'number')
const wrote = (w) => !!(w && Number.isInteger(w.pr) && w.pr > 0 && Array.isArray(w.slips))

const measured = await pipeline(cats, (id) =>
  agent(measurePrompt(id), { label: `measure ${id}`, phase: 'Measure', agentType: REVIEWER[id] || 'repo-auditor', schema: AREAS })
    .then((m) => (scored(m) ? { id, ...m } : null)))

const got = measured.filter(Boolean)
const missing = cats.filter((id) => !got.some((m) => m.id === id))
if (missing.length) log(`not measured: ${missing.join(', ')}`)
if (!got.length) return { written: null, missing }

phase('Write')
const writePrompt = `Write this rescore into the repo and open one PR. Date ${date}, label "${label}".
For each category below: append {date, value, label} to its scores in docs/report-cards/scores.json, following .claude/skills/dashboard/report-cards.md (a same-date score adds a point only when higher), replace its table with these areas, and update its section of wiki/report-cards.md (score, date, table, what was held back). Then run python3 tools/agent/report_cards_page.py slippage and put each SLIP line, with its reason, in the category's notes. Ship with make ready TITLE="report cards: ${label}" BODY_FILE=<file> TOPIC=rescore-${date}. Never merge.
${JSON.stringify(got, null, 1)}
Return the PR number, the SLIP lines and what is left.`
const answer = await agent(writePrompt, { label: 'write scores', phase: 'Write', agentType: 'tool-fixer', isolation: 'worktree', schema: WRITTEN })
const written = wrote(answer) ? answer : null
if (written) log(`rescore PR #${written.pr}: make land PR=${written.pr}${written.slips.length ? `; ${written.slips.length} slip(s) to tell the owner` : ''}`)
else log('write agent returned nothing: look for the rescore PR by hand before running again')
return { written, measured: got.map((m) => ({ id: m.id, value: m.value, commit: m.commit })), missing }
