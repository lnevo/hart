export const meta = {
  name: 'rescore',
  description: 'Rescore report card categories: measure each from origin/main, judge the areas, then one PR with scores.json and the wiki',
  whenToUse: 'The owner asks for a rescore, or a category is more than a month old (dashboard skill, report-cards.md); args.categories names the card ids',
  phases: [
    { title: 'Read', detail: 'each card\'s measures and the UX slices from wiki/report-cards.md' },
    { title: 'Measure', detail: 'the category\'s "How to measure again", by the reviewer that fits; one site-reviewer per UX slice' },
    { title: 'Write', detail: 'scores.json, wiki/report-cards.md, slippage, make ready' },
  ],
}

// args: { categories: ['project', 'code', 'data', 'ux', 'ax'], label: 'after <what changed>', date: 'YYYY-MM-DD', commit: '<SHA>' (optional, default origin/main) }
// The measurements come first and the score rests on them (report-cards.md). The measure step runs make report-cards
// for the numbers it can take from code and keeps the judgment areas for the reviewer.
// A category whose measures did not run is not measured: its score stays as it is, never guessed or carried forward (lane S-L6).

const REVIEWER = { ux: 'site-reviewer' }
// not_run is a fixed choice (lane S-L17): each entry names one listed measure by its id (m1, m2, ...), so a caveat,
// a check outside the list or a refused request has no place there and goes in held_back. Any entry still leaves the
// category not measured. A job with no measures listed takes an empty not_run only.
const ids = (measures) => measures.map((_, i) => `m${i + 1}`)
const NOT_RUN = (measures) => ({
  type: 'array',
  ...(measures.length ? {
    items: {
      type: 'object',
      properties: { measure: { type: 'string', enum: ids(measures) }, why: { type: 'string' } },
      required: ['measure', 'why'],
    },
  } : { maxItems: 0 }),
  description: 'each listed measure that did not run, by its id, with why; empty when every one ran',
})
const areasSchema = (measures) => ({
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
    not_run: NOT_RUN(measures),
    held_back: { type: 'string', description: 'everything else: what was only sampled, a caveat on a measure that ran, a check outside the list, a page that refused a request' },
  },
  required: ['commit', 'areas', 'value', 'not_run', 'held_back'],
})
const CARDS = {
  type: 'object',
  properties: {
    measures: { type: 'object', description: 'card id to its "How to measure again" bullets, as the script printed them' },
    ux: { type: 'object', description: 'slices, areas, site_wide and per_slice, as the script printed them' },
    ux_error: { type: 'string', description: 'why the UX section could not be read, as the script printed it' },
    error: { type: 'string', description: 'the script\'s message when it exited non-zero' },
  },
  required: ['measures'],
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

// A result counts only when it holds what the schema requires (lane P-L52) and every measure ran (lane S-L6): an agent
// that returned null or {}, an area with no measurement, or a measure in not_run leaves the category not measured.
const scored = (m) => !!(m && typeof m.commit === 'string' && m.commit && Array.isArray(m.areas) && m.areas.length
  && m.areas.every((a) => a && typeof a.score === 'number' && typeof a.measured === 'string' && a.measured.trim())
  && typeof m.value === 'number' && Array.isArray(m.not_run) && !m.not_run.length)
const named = (e, measures) => {
  const i = e && typeof e.measure === 'string' ? ids(measures).indexOf(e.measure) : -1
  const what = i < 0 ? JSON.stringify(e && typeof e === 'object' ? e.measure : e) : `${e.measure} (${measures[i]})`
  return `${what}${e && typeof e.why === 'string' && e.why ? `: ${e.why}` : ''}`
}
const why = (m, measures = []) => (!m ? 'the agent returned nothing'
  : Array.isArray(m.not_run) && m.not_run.length ? `did not run: ${m.not_run.map((e) => named(e, measures)).join('; ')}`
    : !Array.isArray(m.not_run) ? 'the agent did not say which measures ran' : 'the result has no score or an area with no measurement')
const wrote = (w) => !!(w && Number.isInteger(w.pr) && w.pr > 0 && Array.isArray(w.slips))
const list = (items) => items.map((s) => `- ${s}`).join('\n')
const idList = (items) => items.map((s, i) => `- m${i + 1}: ${s}`).join('\n')

phase('Read')
const cards = await agent(`Read only; change nothing. Run git fetch origin, then python3 tools/agent/report_card_measures.py --commit ${commit} and return its JSON as it printed it (measures, and ux or ux_error). If it exits non-zero, return measures {} and error with its message.`,
  { label: 'read cards', phase: 'Read', schema: CARDS })
const notMeasured = {}
const uxCard = (c) => !!(c && c.ux && Array.isArray(c.ux.slices) && c.ux.slices.length && Array.isArray(c.ux.areas) && c.ux.areas.length
  && c.ux.slices.every((s) => s && Number.isInteger(s.n) && typeof s.pages === 'string' && s.pages.trim()))
if (!cards || typeof cards.measures !== 'object' || cards.error) {
  for (const id of cats) notMeasured[id] = `wiki/report-cards.md was not read${cards && cards.error ? `: ${cards.error}` : ''}`
} else {
  if (cats.includes('ux') && !uxCard(cards)) {
    notMeasured.ux = `wiki/report-cards.md gave no UX slice page lists${cards.ux_error ? `: ${cards.ux_error}` : ''}`
  }
  // why: with no measures listed, not_run has nothing to name, so an empty not_run would pass on the agent's word alone
  for (const id of cats.filter((c) => c !== 'ux')) {
    const ms = cards.measures[id]
    if (!Array.isArray(ms) || !ms.some((x) => typeof x === 'string' && x.trim())) {
      notMeasured[id] = `wiki/report-cards.md gave no "How to measure again" measures for ${id}`
    }
  }
}

const cardMeasures = (id) => ((cards && cards.measures && cards.measures[id]) || []).filter((x) => typeof x === 'string' && x.trim())
const howTo = (measures) => (measures.length ? `The measures, from its "How to measure again", each with its id:\n${idList(measures)}\n` : '')
const RULES = 'Score each area from what you measured today, never from the last score. A measure from the list above that did not run (a tool missing, a page or host not reachable, no time) goes in not_run as {measure: its id, why}; not_run takes only those ids. Everything else goes in held_back: a limit or caveat on a measure that did run (a partial sample, a hidden element, a count from console output), a progress file not written, a check outside the list, a site that refused a request. Never score an area from a measure that did not run, and never carry a last score forward. Return the commit, each area\'s score and measurement, the category value on its scale, not_run and what was held back.'

const measurePrompt = (id, measures) => `Measure the report card category "${id}" for a rescore. Fetch origin and measure commit ${commit}; report the full SHA from the proposal's "commit" field. Follow the category's "How to measure again" in wiki/report-cards.md, and read its last table in docs/report-cards/scores.json for the areas and the earlier measurements.
${howTo(measures)}First run make report-cards COMMIT=${commit} and read the proposal file its last line names ("wrote <path>"): its measurements and proposed area scores come from code by tools/agent/report_cards_rubric.toml, and its judgment notes name the areas left to you. Start from a proposed score, and say why when you move from it. ${RULES}`

const pageList = (s) => s.pages + ((s.also || []).length ? `; and also ${s.also.join('; ')}` : '')
const slicePrompt = (s, areas, perSlice) => `Measure slice ${s.n} of the report card category "ux" (${s.name}) for a rescore, against the live site, with the UX lens. Fetch origin and report the full SHA of ${commit} as "commit".
Measure these pages and no others, the same pages as last time (wiki/report-cards.md, Website UX, How to measure again; ${s.count} pages listed, plus any the wiki added since):
${pageList(s)}
Score these ${areas.length} areas, each with one measurement on these pages: ${areas.join(', ')}. Return exactly these area names. The value is their mean.
${perSlice.length ? `The measures, each with its id:\n${idList(perSlice)}\n` : ''}${RULES}`
const sitePrompt = (area, how) => `Measure the area "${area}" of the report card category "ux" for a rescore, once for the whole live site. Fetch origin and report the full SHA of ${commit} as "commit".
From wiki/report-cards.md, Website UX, How to measure again, with its id:
${idList([how])}
Return one area named exactly "${area}" with its score and measurement; the value is its score. ${RULES}`

// The UX card is the mean of its areas, each the mean over the slices rounded to a half, with the site-wide areas
// scored once (wiki/report-cards.md, Website UX). Any slice not measured leaves the whole card not measured.
const half = (x) => Math.round(x * 2) / 2
const sameNames = (m, names) => m.areas.length === names.length && names.every((n) => m.areas.some((a) => a.area === n))
async function measureUx() {
  const siteWide = cards.ux.site_wide || {}
  const sliceAreas = cards.ux.areas.filter((a) => !(a in siteWide))
  const perSlice = (cards.ux.per_slice || []).filter((x) => typeof x === 'string' && x.trim())
  const jobs = [
    ...cards.ux.slices.map((s) => ({ key: `slice ${s.n}`, names: sliceAreas, measures: perSlice, run: () => agent(slicePrompt(s, sliceAreas, perSlice),
      { label: `measure ux slice ${s.n}`, phase: 'Measure', agentType: REVIEWER.ux, schema: areasSchema(perSlice) }) })),
    ...Object.entries(siteWide).map(([area, how]) => ({ key: area, names: [area], measures: [how], run: () => agent(sitePrompt(area, how),
      { label: `measure ux ${area}`, phase: 'Measure', agentType: REVIEWER.ux, schema: areasSchema([how]) }) })),
  ]
  const results = await parallel(jobs.map((j) => j.run))
  for (const [i, m] of results.entries()) {
    if (!scored(m)) return { why: `${jobs[i].key}: ${why(m, jobs[i].measures)}` }
    if (!sameNames(m, jobs[i].names)) return { why: `${jobs[i].key} returned areas ${m.areas.map((a) => a.area).join(', ')}, not ${jobs[i].names.join(', ')}` }
  }
  const commits = [...new Set(results.map((m) => m.commit))]
  if (commits.length > 1) return { why: `the slices measured different commits (${commits.join(', ')}); pass args.commit as a SHA` }
  const slices = results.slice(0, cards.ux.slices.length)
  const sites = results.slice(cards.ux.slices.length)
  const areas = cards.ux.areas.map((name) => {
    if (name in siteWide) return sites.flatMap((m) => m.areas).find((a) => a.area === name)
    const per = slices.map((m) => m.areas.find((a) => a.area === name))
    return {
      area: name,
      score: half(per.reduce((t, a) => t + a.score, 0) / per.length),
      measured: per.map((a, i) => `Slice ${cards.ux.slices[i].n} (${a.score}): ${a.measured}`).join(' '),
    }
  })
  const value = Math.round((areas.reduce((t, a) => t + a.score, 0) / areas.length) * 10) / 10
  const held = results.map((m, i) => (m.held_back ? `${jobs[i].key}: ${m.held_back}` : '')).filter(Boolean).join(' ')
  return { m: { commit: commits[0], areas, value, not_run: [], held_back: held } }
}

phase('Measure')
const toMeasure = cats.filter((id) => !(id in notMeasured))
const measured = await pipeline(toMeasure, async (id) => {
  if (id === 'ux') {
    const r = await measureUx()
    if (r.why) { notMeasured[id] = r.why; return null }
    return { id, ...r.m }
  }
  const measures = cardMeasures(id)
  const m = await agent(measurePrompt(id, measures), { label: `measure ${id}`, phase: 'Measure', agentType: REVIEWER[id] || 'repo-auditor', schema: areasSchema(measures) })
  if (scored(m)) return { id, ...m }
  notMeasured[id] = why(m, measures)
  return null
})

const got = measured.filter(Boolean)
const missing = cats.filter((id) => id in notMeasured)
for (const id of missing) log(`not measured: ${id} (${notMeasured[id]}); its score stays as it is`)
if (!got.length) return { written: null, missing, not_measured: notMeasured }

phase('Write')
// why: TOPIC=rescore-<date> alone reused a merged PR's branch on a second rescore that day (#1804, #1836), and the
// worktree sweep then read the old merge; the measured ids and commit make each run's branch its own, since a merged
// rescore PR moves origin/main. Argless new Date() throws in a workflow (it breaks resume), so no clock time here.
const shortSha = String(got[0].commit).replace(/[^0-9a-zA-Z]/g, '').slice(0, 7)
const topic = `rescore-${date}-${got.map((m) => m.id).join('-')}-${shortSha}`.replace(/[^\w-]/g, '-').toLowerCase()
const skipped = missing.length ? `
Not measured, so not scored: ${missing.map((id) => `${id} (${notMeasured[id]})`).join('; ')}. Leave each one's scores, table and section in docs/report-cards/scores.json and wiki/report-cards.md as they are; never add a score for it, guessed or carried forward. Name each in the PR body as not measured, with the reason.` : ''
const writePrompt = `Write this rescore into the repo and open one PR. Date ${date}, label "${label}".
For each category below, and no other: append {date, value, label} to its scores in docs/report-cards/scores.json, following .claude/skills/dashboard/report-cards.md (a same-date score adds a point only when higher), replace its table with these areas, and update its section of wiki/report-cards.md (score, date, table, what was held back). Then run python3 tools/agent/report_cards_page.py slippage and put each SLIP line, with its reason, in the category's notes. Ship with make ready TITLE="report cards: ${label}" BODY_FILE=<file> TOPIC=${topic}. Never merge.${skipped}
${JSON.stringify(got, null, 1)}
Return the PR number, the SLIP lines and what is left.`
const answer = await agent(writePrompt, { label: 'write scores', phase: 'Write', agentType: 'tool-fixer', isolation: 'worktree', schema: WRITTEN })
const written = wrote(answer) ? answer : null
if (written) log(`rescore PR #${written.pr}: make land PR=${written.pr}${written.slips.length ? `; ${written.slips.length} slip(s) to tell the owner` : ''}`)
else log('write agent returned nothing: look for the rescore PR by hand before running again')
return { written, measured: got.map((m) => ({ id: m.id, value: m.value, commit: m.commit })), missing, not_measured: notMeasured }
