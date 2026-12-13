export const meta = {
  name: 'rescore',
  description: 'Rescore report card categories: measure each from origin/main, judge the areas, then one PR with scores.json and the wiki',
  whenToUse: 'The owner asks for a rescore, or a category is more than a month old (dashboard skill, report-cards.md); args.categories names the card ids',
  phases: [
    { title: 'Read', detail: 'each card\'s measures and the UX slices from wiki/report-cards.md' },
    { title: 'Measure', detail: 'the category\'s "How to measure again", by the reviewer that fits; UX by make ux-measure plus a judged Content area; ax by a repo-auditor that reads memory and the three largest skills' },
    { title: 'Write', detail: 'scores.json, wiki/report-cards.md, slippage, make ready' },
  ],
}

// args: { categories: ['project', 'code', 'data', 'ux', 'ax'], label: 'after <what changed>', date: 'YYYY-MM-DD', commit: '<SHA>' (optional, default origin/main),
//   onMac: true (optional: make ux-measure LOCAL=1, the run stays on this Mac), lane: 'Lane <id> of wiki/projects/<page>.md' (optional: the PR body's first line) }
// The measurements come first and the score rests on them (report-cards.md). The measure step runs
// report_cards_v2.py measure for the numbers it can take from code and scores the other areas from the card's measures.
// A category whose measures did not run is not measured: its score stays as it is, never guessed or carried forward (lane S-L6).

const REVIEWER = { ux: 'site-reviewer' }
// why: a code point written by hand into scores.json had no v2 provenance (#2425 closed); the card is the grader's number
// alone (R57), so its measure is report_cards_v2.py's card, not the prose of wiki/report-cards.md, the measure agent
// copies it, and the write step records the point with report_cards_v2.py record, as for ux
const RECORDED = {
  code: {
    measures: ['python3 factory/agent/report_cards_v2.py measure: the "code" card of the file its last line names'],
    rule: 'For "code" the score is the v2 file\'s "code" card exactly (R57): return its value and its area "Line-weighted grade" with the same score, never moved; the area\'s measurement names the grade point and the graded, A-range and C and D file counts.',
  },
}
const recordedCard = (id) => Object.hasOwn(RECORDED, id)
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
// why: the UX script's "errors" names each page it could not measure; the script agent copies it, so an empty not_run
// with pages unmeasured is caught in code and not on the agent's word; "unreached" is the same for link targets
const ERRORS = { type: 'object', additionalProperties: { type: 'string' }, description: 'the script\'s "errors" exactly as printed: each page not measured, with why; {} when every page was measured' }
// why: record scores UX from this file (--ux-file); the newest file in the cache can be an older run (lane F2)
const UX_PATH = { type: 'string', description: 'the path the script\'s last line names ("wrote <path>"), a file in this Mac\'s ~/.cache/hart/ux-measure' }
// why: the folder follows HART_UX_CACHE (www/scripts/ux_page.py), so only the name is checked; record refuses a missing file
const UX_FILE = /^\/\S*\/ux[2-6]?-([0-9a-f]{12})-[0-9a-f]{10}\.json$/
const UNREACHED = { type: 'array', items: { type: 'string' }, description: 'the script\'s "unreached" exactly as printed: each link target not reached after its retry; [] when every one was reached' }
// why: under a rubric that judges Value to readers (ux-4 and earlier), the content reviewer's answers to the
// checklist's [[question]] entries become the question rows of factory/agent/ux_content_answers.csv (lane UC-L4);
// from ux-5 on the ux-measure run scores both content areas from the facts register and no reviewer answers
const QUESTIONS = {
  type: 'array',
  items: {
    type: 'object',
    properties: { id: { type: 'string' }, answer: { type: 'string', enum: ['yes', 'partly', 'no'] }, why: { type: 'string' } },
    required: ['id', 'answer', 'why'],
  },
  description: 'one row per [[question]] of the checklist, by its id: yes, partly or no, against its page as it reads live',
}
const areasSchema = (measures, script = false, questions = false) => ({
  type: 'object',
  properties: {
    ...(script ? { errors: ERRORS, unreached: UNREACHED, path: UX_PATH } : {}),
    ...(questions ? { questions: QUESTIONS } : {}),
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
  required: ['commit', 'areas', 'value', 'not_run', 'held_back', ...(script ? ['errors', 'unreached', 'path'] : []), ...(questions ? ['questions'] : [])],
})
const UX_CHECKLIST = 'factory/agent/ux_content.toml'
const CARDS = {
  type: 'object',
  properties: {
    measures: { type: 'object', description: 'card id to its "How to measure again" bullets, as the script printed them' },
    ux: { type: 'object', description: 'slices, areas, site_wide, per_slice, questions and scripted, as the script printed them' },
    ux_error: { type: 'string', description: 'why the UX section could not be read, as the script printed it' },
    error: { type: 'string', description: 'the script\'s message when it exited non-zero' },
    ax: {
      type: 'object',
      properties: {
        memory_dir: { type: 'string', description: 'the absolute path of the project\'s auto-memory folder' },
        memory_files: { type: 'array', items: { type: 'string' }, description: 'the file names in it, as ls prints them' },
        skills: { type: 'array', items: { type: 'string' }, description: 'the three largest SKILL.md folder names by wc -w at the commit, largest first' },
      },
      required: ['memory_dir', 'memory_files', 'skills'],
    },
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
const label = args.label ? String(args.label) : 'rescore'
// why: the label goes into TITLE="report cards: <label>" and the write prompt's prose; a quote, $ or newline breaks both
if (!/^[\w .,:/()+-]+$/.test(label)) throw new Error('rescore args.label takes letters, digits, spaces and . , : / ( ) + - only')

// why: the measure agents run at once; a SHA in args.commit pins them to one commit, and each measure file is named by its commit
const commit = args.commit || 'origin/main'
if (!/^[\w./-]+$/.test(commit)) throw new Error('rescore args.commit must be a commit SHA or ref')
// why: the ux-facts rescore (UF-R) ran on Windows while the Mac was busy and its lead forced LOCAL=1 in a copy of this script
if (![undefined, true, false, 1, 0, '1', '0'].includes(args.onMac)) throw new Error('rescore args.onMac must be true or false (1 or 0)')
const local = args.onMac === true || args.onMac === 1 || args.onMac === '1'
// why: make ready stops a PR that looks like project work unless its body starts with the project's Lane line
const lane = args.lane === undefined ? '' : String(args.lane).trim()
if (lane && !/^Lane [\w.-]+ of wiki\/projects\/[\w.-]+\.md$/.test(lane)) throw new Error('rescore args.lane must read "Lane <id> of wiki/projects/<page>.md"')
// why: the label goes into shell commands the write agent runs; single quotes keep it one word
const shq = (s) => `'${String(s).replace(/'/g, `'\\''`)}'`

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

// why: a second agent lists what the ax auditor must read, so its reads are checked against a list it did not write
const AX_FACTS = ` Also return ax: memory_dir, the absolute path ~/.claude/projects/<the main checkout's absolute path (the first line of git worktree list) with each / and . as ->/memory expanded; memory_files, the names ls -A prints there; skills, the folder names of the three largest .claude/skills/*/SKILL.md by wc -w at ${commit} (git show ${commit}:<path> | wc -w), largest first.`
phase('Read')
const cards = await agent(`Read only; change nothing. Run git fetch origin, then python3 factory/agent/report_card_measures.py --commit ${commit} and return its JSON as it printed it (measures, and ux or ux_error). If it exits non-zero, return measures {} and error with its message.${cats.includes('ax') ? AX_FACTS : ''}`,
  { label: 'read cards', phase: 'Read', schema: CARDS })
const notMeasured = {}
const names = (xs) => Array.isArray(xs) && xs.every((x) => typeof x === 'string' && x.trim())
const axFacts = (f) => !!(f && typeof f.memory_dir === 'string' && f.memory_dir.startsWith('/') && names(f.memory_files)
  && f.memory_files.length && names(f.skills) && f.skills.length === 3)
const uxCard = (c) => !!(c && c.ux && Array.isArray(c.ux.slices) && c.ux.slices.length && Array.isArray(c.ux.areas) && c.ux.areas.length
  && c.ux.slices.every((s) => s && Number.isInteger(s.n) && typeof s.pages === 'string' && s.pages.trim()))
if (!cards || typeof cards.measures !== 'object' || cards.error) {
  for (const id of cats) notMeasured[id] = `wiki/report-cards.md was not read${cards && cards.error ? `: ${cards.error}` : ''}`
} else {
  if (cats.includes('ux') && !uxCard(cards)) {
    notMeasured.ux = `wiki/report-cards.md gave no UX slice page lists${cards.ux_error ? `: ${cards.ux_error}` : ''}`
  } else if (cats.includes('ux') && !(names(cards.ux.questions) && cards.ux.questions.length && new Set(cards.ux.questions).size === cards.ux.questions.length)) {
    notMeasured.ux = `the read step did not list the [[question]] ids of ${UX_CHECKLIST}, each once`
  }
  // why: with no measures listed, not_run has nothing to name, so an empty not_run would pass on the agent's word alone
  if (cats.includes('ax') && !axFacts(cards.ax)) notMeasured.ax = 'the read step did not list the memory files and the three largest skills'
  for (const id of cats.filter((c) => c !== 'ux' && !recordedCard(c) && !(c in notMeasured))) {
    const ms = cards.measures[id]
    if (!Array.isArray(ms) || !ms.some((x) => typeof x === 'string' && x.trim())) {
      notMeasured[id] = `wiki/report-cards.md gave no "How to measure again" measures for ${id}`
    }
  }
}

const cardMeasures = (id) => (recordedCard(id) ? RECORDED[id].measures : (cards && cards.measures && cards.measures[id]) || []).filter((x) => typeof x === 'string' && x.trim())
const howTo = (measures) => (measures.length ? `The measures, from its "How to measure again", each with its id:\n${idList(measures)}\n` : '')
const RULES = 'Score each area from what you measured today, never from the last score. A measure from the list above that did not run (a tool missing, a page or host not reachable, no time) goes in not_run as {measure: its id, why}; not_run takes only those ids. Everything else goes in held_back: a limit or caveat on a measure that did run (a partial sample, a hidden element, a count from console output), a progress file not written, a check outside the list, a site that refused a request. Never score an area from a measure that did not run, and never carry a last score forward. Return the commit, each area\'s score and measurement, the category value on its scale, not_run and what was held back.'

// why: the v1 proposal (make report-cards) is gone (lane S1-Fc); report_cards_v2.py measure is the one scripted measure
const V2_RUN = `First, in a checkout of ${commit}, run python3 factory/agent/report_cards_v2.py measure and read the file its last line names ("wrote <path>; provenance ...").`
const V2 = `${V2_RUN.slice(0, -1)}: its cards give area scores from code by factory/agent/report_cards_v2.toml. Start from those scores where an area matches, say why when you move from one, and score the other areas from the measures above.`
// why: a recorded card is the v2 card exactly, so its prompt neither sends the agent to the wiki's prose nor lets it move a score
const measurePrompt = (id, measures) => (recordedCard(id)
  ? `Measure the report card category "${id}" for a rescore. Fetch origin and measure commit ${commit}; report the full SHA from the measure file's "commit" field. Read its last table in docs/report-cards/scores.json for the earlier measurements.
The measure, from report_cards_v2.py, with its id:
${idList(measures)}
${V2_RUN} ${RECORDED[id].rule} ${RULES}`
  : `Measure the report card category "${id}" for a rescore. Fetch origin and measure commit ${commit}; report the full SHA from the measure file's "commit" field. Follow the category's "How to measure again" in wiki/report-cards.md, and read its last table in docs/report-cards/scores.json for the areas and the earlier measurements.
${howTo(measures)}${V2} ${RULES}`)

// Agent experience is measured by a repo-auditor of its own, never by the session that ran the work or this rescore
// (lane AX-L5 of wiki/projects/ax-uplift.md): on 2026-12-07 the rescoring session measured itself and judged memory and
// skills from word counts only. The auditor returns what it read, and code refuses the card when a read is missing.
const AX_AREAS = ['Instructions', 'Skills and agents', 'Memory', 'Session start', 'Shipping and merging', 'Housekeeping']
const VERDICTS = ['helps', 'misleads', 'stale', 'noise']
const READ = (key) => ({
  type: 'object',
  properties: {
    [key]: { type: 'string' },
    ...(key === 'skill' ? { words: { type: 'integer', description: 'wc -w of its SKILL.md at the commit' } } : {}),
    verdict: { type: 'string', enum: VERDICTS },
    example: { type: 'string', description: 'a line or step from it, quoted or named, and what it does for a fresh session' },
  },
  required: [key, ...(key === 'skill' ? ['words'] : []), 'verdict', 'example'],
})
const AX_READS = {
  memory: {
    type: 'object',
    properties: {
      files: { type: 'integer', description: 'the count of files in the memory folder, MEMORY.md included' },
      read: { type: 'array', items: READ('file'), description: 'one entry per file in the folder' },
    },
    required: ['files', 'read'],
  },
  skills: { type: 'array', minItems: 3, maxItems: 3, items: READ('skill'), description: 'the three largest SKILL.md files' },
  guard_split: {
    type: 'object',
    properties: { real: { type: 'integer' }, false: { type: 'integer' }, unsorted: { type: 'integer' }, test: { type: 'integer' } },
    required: ['real', 'false', 'unsorted', 'test'],
    description: 'the guard blocks of python3 factory/agent/agent_outcomes.py --json: real, false, unknown (unsorted) and test',
  },
}
const axSchema = (measures) => {
  const s = areasSchema(measures)
  return { ...s, properties: { ...s.properties, ...AX_READS }, required: [...s.required, ...Object.keys(AX_READS)] }
}
const text = (x) => typeof x === 'string' && !!x.trim()
const count = (x) => Number.isInteger(x) && x >= 0
const readOk = (r, key) => !!(r && text(r[key]) && VERDICTS.includes(r.verdict) && text(r.example))
const distinct = (rows, key) => new Set(rows.map((r) => r[key].trim())).size === rows.length
// why: the score alone cannot show the reads were done; each read must be there, one per file or skill, with an example
const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x))
const axMissing = (m, facts) => {
  const mem = m.memory
  if (!mem || !Number.isInteger(mem.files) || mem.files < 1 || !Array.isArray(mem.read)) return 'no memory reads'
  if (!mem.read.every((r) => readOk(r, 'file')) || !distinct(mem.read, 'file')) return 'a memory read with no file, verdict or example'
  if (mem.read.length !== mem.files) return `${mem.read.length} memory files read of ${mem.files}`
  const files = mem.read.map((r) => r.file.trim().split('/').pop())
  if (!same(files, facts.memory_files)) return `memory files read (${files.join(', ')}) are not the folder's (${facts.memory_files.join(', ')})`
  const sk = m.skills
  if (!Array.isArray(sk) || sk.length !== 3) return 'not three skill reads'
  if (!sk.every((r) => readOk(r, 'skill') && Number.isInteger(r.words) && r.words > 0) || !distinct(sk, 'skill')) {
    return 'a skill read with no skill, words, verdict or example'
  }
  const skills = sk.map((r) => r.skill.trim())
  if (!same(skills, facts.skills)) return `skills read (${skills.join(', ')}) are not the three largest (${facts.skills.join(', ')})`
  const g = m.guard_split
  if (!g || !count(g.real) || !count(g.false) || !count(g.unsorted) || !count(g.test)) return 'no guard-block real, false, unsorted and test counts'
  if (!sameNames(m, AX_AREAS)) return `areas ${m.areas.map((a) => a.area).join(', ')}, not ${AX_AREAS.join(', ')}`
  return ''
}
const axPrompt = (measures, facts) => `Measure the report card category "ax" (Agent experience) for a rescore. You are a separate auditor: the session that did the work and runs this rescore does not measure it, so take no number from its briefs, PR bodies or progress notes, and run every measure yourself. Fetch origin and measure commit ${commit}; report the full SHA from the measure file's "commit" field.
The six areas, each scored 0 to 10, named exactly: ${AX_AREAS.join(', ')}. The Outcomes row is not an area.
The last measurements: the ax table in docs/report-cards/scores.json and the dated tables of the Agent experience section of wiki/report-cards.md at that commit. Compare with them; never copy a score.
${howTo(measures)}${V2}
Return these reads too; without them the card is not measured:
- memory: read every file of the project's auto-memory folder ${facts.memory_dir} with the Read tool, MEMORY.md first and then each file it points to, as a fresh session would: ${facts.memory_files.join(', ')}. files is the count of files there; read has one {file, verdict, example} per file, file as its name: helps, misleads (says what the repo or a ruling contradicts), stale (no longer true) or noise (nothing a session needs). Memory holds private facts (hosts, addresses, logins, member numbers): the example says what the file does for a session in your own words and never quotes or names such a fact.
- skills: the three largest .claude/skills/*/SKILL.md by wc -w at the commit, ${facts.skills.join(', ')}, each read whole as a fresh session would, as {skill, words, verdict, example}: a step it makes clear, or where it misleads or spends words on nothing.
- guard_split: real, false, unsorted (its "unknown") and test from "blocks" in the output of python3 factory/agent/agent_outcomes.py --json. If it has no blocks, the measure that lists them did not run.
Score Memory from the memory reads and Skills and agents from the skill reads as well as the counts, and name an example from the skill reads in the Skills and agents measurement; the Memory measurement gives the verdict counts and names files only by name. ${RULES}`

// The eight measurable UX areas come from one script with fixed rules (lane U-L0 of wiki/projects/ux-eight.md); the
// agent that runs it copies its scores and adds held_back notes only. Facts sourced and Value to readers, the v2
// rubric's two content areas (lane UC-L4 of wiki/projects/ux-content.md), were judged in one content pass, from a
// fixed checklist of claims, conflicts and reader questions; from ux-5 on the read step lists them in cards.ux.scripted,
// not in site_wide, so the script scores them from the facts register (factory/agent/ux_facts.py) and no content
// pass runs (project ux-facts). Their scores are the card's own tables on a share, so they need not be on the half.
const UX_SCRIPT = `make ux-measure COMMIT=${commit} JSON=1${local ? ' LOCAL=1' : ''}`
const UX_WHERE = local ? 'LOCAL=1 keeps the run on this Mac even when it is busy; run the command exactly as written.'
  : 'make ux-measure itself sends the run to the Windows box when the Mac is busy and writes the result into this Mac\'s cache.'
const scriptPrompt = (areas) => `Measure the report card category "ux" for a rescore by script, against the live site. Fetch origin first.
Run ${UX_SCRIPT} in the main checkout (headless Chrome). Never run it through make remote or ssh: the result stays on the Windows box and the record reads an older run. ${UX_WHERE} It scores the slices' pages listed in wiki/report-cards.md (Website UX, How to measure again) by the fixed rules in factory/agent/ux_rubric.toml and prints JSON, then "wrote <path>" as its last line.
Return that path as path, after ls shows the file is there (a line starting "ux_remote: on the box" names the box's copy, not this one). Return its "commit" as commit, its "errors" as errors, its "unreached" as unreached, and each entry of its "areas" as {area, score, measured}, copied exactly: never change a score or a measurement, and never score an area yourself. These ${areas.length} areas: ${areas.join(', ')}. The value is their mean.
If the script exits non-zero, its last line is not "wrote <path>" (it says "not cached", or the copy from the Windows box failed), its "errors" names any page, or its "unreached" names any link, put m1 in not_run with the message: a page not measured or a link not reached leaves the card not measured.
held_back takes only what the numbers miss: the script's contrast_incomplete counts (axe could not decide them), anything you saw on the pages that no rule measures, and the path it wrote.
The measure, with its id:
${idList([UX_SCRIPT])}
${RULES}`
const contentPrompt = (areas, how, questions) => `Measure the areas ${areas.map((a) => `"${a}"`).join(' and ')} of the report card category "ux" for a rescore, in one pass over the whole live site. Fetch origin and report the full SHA of ${commit} as "commit".
From wiki/report-cards.md, Website UX, How to measure again, each with its id:
${idList(how)}
Work through the fixed checklist ${UX_CHECKLIST}: answer every conflict and every claim by its id with one of its answers and the source you used, by the scoring rule in its header, then score the areas per audience. A claim or conflict you find that is not on the list goes in held_back, named for the checklist.
Answer every [[question]] of the checklist too, by its id: yes, partly or no, as a reader of its audience would find the answer on its named page as it reads live, with why in a few words. Return them in questions, one row per question, each of these ${questions.length} ids exactly once and no other: ${questions.join(', ')}. A question left out, repeated or not on the list leaves the card not measured.
Return the areas named exactly ${areas.map((a) => `"${a}"`).join(', ')}, each with its score and measurement; the value is their mean. ${RULES}`

// The UX card is the mean of its areas: the script's eight, each already on the half, and the site-wide judged ones
// (wiki/report-cards.md, Website UX). A score off the half or outside 0 to 10 is not the script's, so the card is not
// measured; so is a run missing an area.
const onHalf = (s) => s >= 0 && s <= 10 && Number.isInteger(s * 2)
const sameNames = (m, names) => m.areas.length === names.length && names.every((n) => m.areas.some((a) => a.area === n))
const QUESTION_ANSWERS = ['yes', 'partly', 'no']
// why: Value to readers is taken over the checklist's question ids, so the answers must be exactly that set (UC-L4)
const questionsWrong = (qs, ids) => {
  if (!Array.isArray(qs) || !qs.length) return 'no answers to the checklist\'s questions'
  if (!qs.every((q) => q && typeof q.id === 'string' && QUESTION_ANSWERS.includes(q.answer))) return 'a question answer with no id or not yes, partly or no'
  const got = qs.map((q) => q.id)
  const twice = [...new Set(got.filter((id, i) => got.indexOf(id) !== i))]
  const extra = got.filter((id) => !ids.includes(id))
  const left = ids.filter((id) => !got.includes(id))
  const parts = [twice.length && `answered twice: ${twice.join(', ')}`, extra.length && `not on the checklist: ${extra.join(', ')}`,
    left.length && `not answered: ${left.join(', ')}`].filter(Boolean)
  return parts.length ? `the checklist's questions ${parts.join('; ')}` : ''
}
async function measureUx() {
  const siteWide = cards.ux.site_wide || {}
  const scriptAreas = [...new Set(cards.ux.areas)].filter((a) => !(a in siteWide))
  const judged = Object.keys(siteWide)
  const how = Object.values(siteWide)
  const jobs = [
    { key: 'script', names: scriptAreas, measures: [UX_SCRIPT], run: () => agent(scriptPrompt(scriptAreas),
      { label: 'measure ux script', phase: 'Measure', agentType: REVIEWER.ux, schema: areasSchema([UX_SCRIPT], true) }) },
    ...(judged.length ? [{ key: 'content', names: judged, measures: how, questions: true, run: () => agent(contentPrompt(judged, how, cards.ux.questions),
      { label: 'measure ux content', phase: 'Measure', agentType: REVIEWER.ux, schema: areasSchema(how, false, true) }) }] : []),
  ]
  const results = await parallel(jobs.map((j) => j.run))
  for (const [i, m] of results.entries()) {
    if (!scored(m)) return { why: `${jobs[i].key}: ${why(m, jobs[i].measures)}` }
    if (!sameNames(m, jobs[i].names)) return { why: `${jobs[i].key} returned areas ${m.areas.map((a) => a.area).join(', ')}, not ${jobs[i].names.join(', ')}` }
    const wrong = jobs[i].questions ? questionsWrong(m.questions, cards.ux.questions) : ''
    if (wrong) return { why: `${jobs[i].key}: ${wrong}` }
  }
  const errs = results[0].errors
  if (!errs || typeof errs !== 'object' || Array.isArray(errs)) return { why: 'script: the agent did not return the script\'s "errors"' }
  if (Object.keys(errs).length) return { why: `script: not measured: ${Object.entries(errs).map(([p, e]) => `${p} (${e})`).join('; ')}` }
  // why: a link target not reached (a timeout or a reset) is not a broken link; a score taken with one is not a measure
  const gone = results[0].unreached
  if (!Array.isArray(gone)) return { why: 'script: the agent did not return the script\'s "unreached"' }
  if (gone.length) return { why: `script: links not reached: ${gone.join(', ')}` }
  const uxFile = results[0].path
  if (typeof uxFile !== 'string' || !UX_FILE.test(uxFile)) return { why: `script: no result file in this Mac's ux-measure cache (path ${JSON.stringify(uxFile)}); the record needs the run it scores` }
  const scripted = Array.isArray(cards.ux.scripted) ? cards.ux.scripted : []
  const offHalf = results[0].areas.filter((a) => scripted.includes(a.area) ? !(a.score >= 0 && a.score <= 10) : !onHalf(a.score))
  if (offHalf.length) return { why: `script: ${offHalf.map((a) => `${a.area} ${a.score}`).join(', ')} is not a score the script gives` }
  const commits = [...new Set(results.map((m) => m.commit))]
  if (commits.length > 1) return { why: `the script and the judged areas measured different commits (${commits.join(', ')}); pass args.commit as a SHA` }
  // why: ux_measure names its file by the measured commit's first 12 characters; another commit's file is an older run
  const fileCommit = UX_FILE.exec(uxFile)[1]
  if (!String(commits[0]).startsWith(fileCommit)) return { why: `script: ${uxFile} is a run of ${fileCommit}, not of the measured commit ${commits[0]}` }
  const all = results.flatMap((m) => m.areas)
  const areas = [...new Set(cards.ux.areas)].map((name) => all.find((a) => a.area === name))
  const value = Math.round((areas.reduce((t, a) => t + a.score, 0) / areas.length) * 10) / 10
  const held = results.map((m, i) => (m.held_back ? `${jobs[i].key}: ${m.held_back}` : '')).filter(Boolean).join(' ')
  const asked = results.filter((m, i) => jobs[i].questions)
  const questions = asked.flatMap((m) => m.questions.map((q) => ({ id: q.id, answer: q.answer })))
  return { m: { commit: commits[0], areas, value, not_run: [], held_back: held, ux_file: uxFile, ...(asked.length ? { questions } : {}) } }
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
  if (id === 'ax') {
    const m = await agent(axPrompt(measures, cards.ax), { label: 'measure ax', phase: 'Measure', agentType: 'repo-auditor', schema: axSchema(measures) })
    const gap = scored(m) ? axMissing(m, cards.ax) : why(m, measures)
    // why: memory examples may still carry a private fact; only each file's name and verdict reach the write step
    if (!gap) return { id, ...m, memory: { files: m.memory.files, read: m.memory.read.map((r) => ({ file: r.file, verdict: r.verdict })) } }
    notMeasured[id] = gap
    return null
  }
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
// A rerun at the same commit gets the same name, so the write agent counts up (-2, -3) instead of naming it by hand
// (#1839's agent picked rescore-2026-12-07-s-l17 itself: its run was briefed TOPIC=rescore-2026-12-07, the pre-#1838 text).
const shortSha = String(got[0].commit).replace(/[^0-9a-zA-Z]/g, '').slice(0, 7)
const topic = `rescore-${date}-${got.map((m) => m.id).join('-')}-${shortSha}`.replace(/[^\w-]/g, '-').toLowerCase()
const skipped = missing.length ? `
Not measured, so not scored: ${missing.map((id) => `${id} (${notMeasured[id]})`).join('; ')}. Leave each one's scores, table and section in docs/report-cards/scores.json and wiki/report-cards.md as they are; never add a score for it, guessed or carried forward. Name each in the PR body as not measured, with the reason.` : ''
// why: ux and code points come only from report_cards_v2.py record, which writes each with its v2 provenance and table;
// one call records both, so they share one kept measures file. The ux run is named by its file (lane F2).
const recorded = got.filter((m) => m.id === 'ux' || recordedCard(m.id))
const recIds = recorded.map((m) => m.id)
const uxGot = got.find((m) => m.id === 'ux')
const RECORD = `python3 factory/agent/report_cards_v2.py record --label ${shq(label)}${recIds.map((id) => ` --card ${id}`).join('')}${uxGot ? ` --ux-file ${shq(uxGot.ux_file)}` : ''}`
const uxStep = !uxGot ? '' : ` For ux, ${uxGot.questions ? `write each of its questions into factory/agent/ux_content_answers.csv as the row id,question,<answer>,${date}, replacing the row with the same id and leaving every other row as it is, before the record below; ` : 'leave factory/agent/ux_content_answers.csv as it is (no question was judged: the script scored both content areas); '}never run make remote or make ux-measure again.`
// why: record has no commit option and measures the worktree's HEAD (report_cards_v2.py measure), so a card measured at
// another commit would get a point from code it never measured; that card is left out, never checked out by hand
const recordStep = !recIds.length ? '' : ` For ${recIds.join(' and ')}, before any other edit to scores.json, record the points by script, from the worktree. record measures the worktree's HEAD, so first run git rev-parse HEAD and compare the full SHA with each card's measured commit: ${recorded.map((m) => `${m.id} ${m.commit}`).join(', ')}. Never check out or reset to a measured commit. When every one matches, run exactly this command: ${RECORD}. A card whose measured commit is not HEAD is not recorded: drop its --card ${recIds.length > 1 ? '<id>' : recIds[0]}${uxGot ? ' (and --ux-file for ux)' : ''} from the command, run nothing when no card is left, and name each card left out, with both commits, in left. Never append, edit or type a ${recIds.join(' or ')} value or table in scores.json yourself: record writes each point (only when complete and higher) with its v2 provenance and its table, and its output gives the score for the wiki. If record exits non-zero or records no point for a card, add no point for it and say why in left.`
const laneLine = lane ? ` The PR body's first line is exactly "${lane}".` : ''
const writePrompt = `Write this rescore into the repo and open one PR. Date ${date}, label "${label}".
For each category below, and no other: ${recIds.length ? `except for ${recIds.join(' and ')}, ` : ''}append {date, value, label} to its scores in docs/report-cards/scores.json, following .claude/skills/dashboard/report-cards.md (a same-date score adds a point only when higher), and replace its table with these areas; update its section of wiki/report-cards.md (score, date, table, what was held back). For ax, its memory, skills and guard_split reads stay out of scores.json; its wiki section gets a line for each: the memory verdict counts with the files by name only, the three skills' verdicts with one example each, and the real, false, unsorted and test guard blocks.${uxStep}${recordStep} Then run python3 factory/agent/report_cards_page.py slippage and put each SLIP line, with its reason, in the category's notes. Ship with make ready TITLE="report cards: ${label}" BODY_FILE=<file> TOPIC=${topic}.${laneLine} Never merge. If make ready refuses because branch agent/claude/${topic} already exists (a rerun at the same commit), run it again with TOPIC=${topic}-2, then -3; never shorten TOPIC or name the branch by hand.${skipped}
${JSON.stringify(got, null, 1)}
Return the PR number, the SLIP lines and what is left.`
const answer = await agent(writePrompt, { label: 'write scores', phase: 'Write', agentType: 'tool-fixer', isolation: 'worktree', schema: WRITTEN })
const written = wrote(answer) ? answer : null
if (written) log(`rescore PR #${written.pr}: make land PR=${written.pr}${written.slips.length ? `; ${written.slips.length} slip(s) to tell the owner` : ''}`)
else log('write agent returned nothing: look for the rescore PR by hand before running again')
return { written, measured: got.map((m) => ({ id: m.id, value: m.value, commit: m.commit })), missing, not_measured: notMeasured }
