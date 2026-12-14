export const meta = {
  name: 'rescore',
  description: 'Rescore report card categories by script: report_cards_v2.py record scores each card from origin/main, then one PR with scores.json and the wiki',
  whenToUse: 'The owner asks for a rescore, or a category is more than a month old (dashboard skill, report-cards.md); args.categories names the card ids',
  phases: [
    { title: 'Measure', detail: 'UX only: make ux-measure, run by a site-reviewer that copies the file it wrote and scores nothing' },
    { title: 'Write', detail: 'report_cards_v2.py record for every card, report_cards_page.py check, the wiki, slippage, make ready' },
  ],
}

// args: { categories: ['project', 'code', 'data', 'ux', 'ax'], label: 'after <what changed>', date: 'YYYY-MM-DD', commit: '<SHA>' (optional, default origin/main),
//   onMac: true (optional: make ux-measure LOCAL=1, the run stays on this Mac), lane: 'Lane <id> of wiki/projects/<page>.md' (optional: the PR body's first line) }
// R65 (owner D1214-b7ea): no agent judgement is a metric. Every score point comes from report_cards_v2.py record, which
// measures and scores each card by factory/agent/report_cards_v2.toml with no agent. Agents here run measures and copy
// what the scripts print; a finding of theirs goes in the notes, never into a value, an area or a table. A card that
// is not measured in full (a measure that did not run, or a UX run with a page unmeasured) gets no point: its score stays
// as it is, never guessed or carried forward (lane S-L6). A hand adjustment is report_cards_v2.py adjust, a one-off the
// owner decides, never part of a rescore.

const CARD_IDS = ['project', 'code', 'data', 'ux', 'ax']
// not_run is a fixed choice (lane S-L17): its one entry names the measure by its id, so a caveat goes in held_back
const NOT_RUN = {
  type: 'array',
  items: {
    type: 'object',
    properties: { measure: { type: 'string', enum: ['m1'] }, why: { type: 'string' } },
    required: ['measure', 'why'],
  },
  description: 'm1 with why when the measure did not run; empty when it ran',
}
// why: the UX script's "errors" names each page it could not measure; the script agent copies it, so an empty not_run
// with pages unmeasured is caught in code and not on the agent's word; "unreached" is the same for link targets
const ERRORS = { type: 'object', additionalProperties: { type: 'string' }, description: 'the script\'s "errors" exactly as printed: each page not measured, with why; {} when every page was measured' }
// why: record scores UX from this file (--ux-file); the newest file in the cache can be an older run (lane F2)
const UX_PATH = { type: 'string', description: 'the path the script\'s last line names ("wrote <path>"), a file in this Mac\'s ~/.cache/hart/ux-measure' }
// why: the folder follows HART_UX_CACHE (www/scripts/ux_page.py), so only the name is checked; record refuses a missing file
const UX_FILE = /^\/\S*\/ux[2-6]?-([0-9a-f]{12})-[0-9a-f]{10}\.json$/
const UNREACHED = { type: 'array', items: { type: 'string' }, description: 'the script\'s "unreached" exactly as printed: each link target not reached after its retry; [] when every one was reached' }
const UX_RUN = {
  type: 'object',
  properties: {
    commit: { type: 'string', description: 'the result file\'s "commit" field, the full SHA measured' },
    path: UX_PATH,
    errors: ERRORS,
    unreached: UNREACHED,
    not_run: NOT_RUN,
    held_back: { type: 'string', description: 'notes only: what the numbers miss; never a score' },
  },
  required: ['commit', 'path', 'errors', 'unreached', 'not_run', 'held_back'],
}
const WRITTEN = {
  type: 'object',
  properties: {
    pr: { type: 'integer' },
    points: { type: 'array', items: { type: 'string' }, description: 'the result file\'s "points" exactly as record wrote them' },
    slips: { type: 'array', items: { type: 'string' }, description: 'each SLIP line from the slippage run' },
    left: { type: 'string' },
  },
  required: ['pr', 'points', 'slips', 'left'],
}

const cats = (args && args.categories) || []
if (!cats.length) throw new Error('rescore needs args.categories (card ids from docs/report-cards/scores.json)')
const unknown = cats.filter((c) => !CARD_IDS.includes(c))
if (unknown.length) throw new Error(`rescore args.categories takes ${CARD_IDS.join(', ')} only, not ${unknown.join(', ')}`)
if (!/^\d{4}-\d{2}-\d{2}$/.test(args.date || '')) throw new Error('rescore needs args.date as YYYY-MM-DD')
const date = args.date
const label = args.label ? String(args.label) : 'rescore'
// why: the label goes into TITLE="report cards: <label>" and the write prompt's prose; a quote, $ or newline breaks both
if (!/^[\w .,:/()+-]+$/.test(label)) throw new Error('rescore args.label takes letters, digits, spaces and . , : / ( ) + - only')

// why: a SHA in args.commit pins the UX run and the record to one commit, and the record checks it is the worktree's HEAD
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

const notMeasured = {}
const notes = {}

// The UX card's areas come from one script with fixed rules (lane U-L0 of wiki/projects/ux-eight.md); from ux-5 on
// it scores Facts sourced and Value to readers from the facts register too (project ux-facts), so no content pass runs.
// The agent runs it and copies what it printed; record scores the card from the file (--ux-file), never the agent.
const UX_SCRIPT = `make ux-measure COMMIT=${commit} JSON=1${local ? ' LOCAL=1' : ''}`
const UX_WHERE = local ? 'LOCAL=1 keeps the run on this Mac even when it is busy; run the command exactly as written.'
  : 'make ux-measure itself sends the run to the Windows box when the Mac is busy and writes the result into this Mac\'s cache.'
const scriptPrompt = `Run the measure for the report card category "ux" for a rescore, against the live site. Fetch origin first.
Run ${UX_SCRIPT} in the main checkout (headless Chrome). Never run it through make remote or ssh: the result stays on the Windows box and the record reads an older run. ${UX_WHERE} It scores the slices' pages listed in wiki/report-cards.md (Website UX, How to measure again) by fixed rules and prints JSON, then "wrote <path>" as its last line.
Return that path as path, after ls shows the file is there (a line starting "ux_remote: on the box" names the box's copy, not this one). Return its "commit" as commit, its "errors" as errors and its "unreached" as unreached, copied exactly. You score nothing: report_cards_v2.py record scores the card from the file (R65).
If the script exits non-zero, or its last line is not "wrote <path>" (it says "not cached", or the copy from the Windows box failed), put m1 in not_run with the message.
held_back takes notes only, never a score: the script's contrast_incomplete counts (axe could not decide them), anything you saw on the pages that no rule measures, and the path it wrote.
The measure, with its id:
- m1: ${UX_SCRIPT}`

const uxWhy = (m) => {
  if (!m || typeof m !== 'object') return 'the agent returned nothing'
  if (!Array.isArray(m.not_run)) return 'the agent did not say whether the measure ran'
  if (m.not_run.length) return `did not run: ${m.not_run.map((e) => `${e && e.measure} (${UX_SCRIPT})${e && e.why ? `: ${e.why}` : ''}`).join('; ')}`
  const errs = m.errors
  if (!errs || typeof errs !== 'object' || Array.isArray(errs)) return 'the agent did not return the script\'s "errors"'
  if (Object.keys(errs).length) return `not measured: ${Object.entries(errs).map(([p, e]) => `${p} (${e})`).join('; ')}`
  // why: a link target not reached (a timeout or a reset) is not a broken link; a score taken with one is not a measure
  if (!Array.isArray(m.unreached)) return 'the agent did not return the script\'s "unreached"'
  if (m.unreached.length) return `links not reached: ${m.unreached.join(', ')}`
  if (typeof m.path !== 'string' || !UX_FILE.test(m.path)) return `no result file in this Mac's ux-measure cache (path ${JSON.stringify(m.path)}); the record needs the run it scores`
  if (typeof m.commit !== 'string' || !m.commit) return 'the agent did not return the measured commit'
  // why: ux_measure names its file by the measured commit's first 12 characters; another commit's file is an older run
  const fileCommit = UX_FILE.exec(m.path)[1]
  if (!m.commit.startsWith(fileCommit)) return `${m.path} is a run of ${fileCommit}, not of the measured commit ${m.commit}`
  return ''
}

let ux = null
if (cats.includes('ux')) {
  phase('Measure')
  const m = await agent(scriptPrompt, { label: 'measure ux script', phase: 'Measure', agentType: 'site-reviewer', schema: UX_RUN })
  const gap = uxWhy(m)
  if (gap) notMeasured.ux = `script: ${gap}`
  else {
    ux = m
    if (typeof m.held_back === 'string' && m.held_back.trim()) notes.ux = m.held_back.trim()
  }
}

const toRecord = cats.filter((id) => !(id in notMeasured))
for (const id of Object.keys(notMeasured)) log(`not measured: ${id} (${notMeasured[id]}); its score stays as it is`)
if (!toRecord.length) return { written: null, recorded: [], missing: Object.keys(notMeasured), not_measured: notMeasured }

phase('Write')
// why: TOPIC=rescore-<date> alone reused a merged PR's branch on a second rescore that day (#1804, #1836); the card ids
// and the recorded commit make each run's branch its own, since a merged rescore PR moves origin/main. Argless new
// Date() throws in a workflow (it breaks resume), so no clock time here; a rerun at the same commit counts up (-2, -3).
const ids = toRecord.join('-')
const topic = `rescore-${date}-${ids}`.replace(/[^\w-]/g, '-').toLowerCase()
const RESULT = `~/.cache/hart/report-cards/${topic}-result.json`
const RECORD = `python3 factory/agent/report_cards_v2.py record --label ${shq(label)}${toRecord.map((id) => ` --card ${id}`).join('')}${ux ? ` --ux-file ${shq(ux.path)}` : ''} --result ${RESULT}`
// why: record has no commit option and measures the worktree's HEAD, so a card is recorded only when HEAD is the commit
// it was asked for (and, for ux, the commit the UX run measured); a worktree is never checked out to another commit
const wanted = toRecord.map((id) => `${id} ${id === 'ux' ? ux.commit : `the full SHA of git rev-parse ${commit}`}`)
const skipped = Object.keys(notMeasured).length ? `
Not measured, so not recorded: ${Object.keys(notMeasured).map((id) => `${id} (${notMeasured[id]})`).join('; ')}. Leave each one's scores, table and section in docs/report-cards/scores.json and wiki/report-cards.md as they are. Name each in the PR body as not measured, with the reason.` : ''
const noted = Object.keys(notes).length ? `
Notes from the measure step, for the wiki sections only (never a value, an area or a table): ${JSON.stringify(notes)}` : ''
const laneLine = lane ? ` The PR body's first line is exactly "${lane}".` : ''
const writePrompt = `Write this rescore into the repo and open one PR. Date ${date}, label "${label}", cards ${toRecord.join(', ')}.
Every score point comes from report_cards_v2.py record (R65, wiki/rulings.toml): never append, edit or type a value, area or table in docs/report-cards/scores.json yourself, never run report_cards_v2.py adjust (a hand adjustment is the owner's one-off, outside a rescore), and never turn a finding of yours into a score.
1. Run git fetch origin, then git rev-parse HEAD, and compare the full SHA of HEAD with each card's commit: ${wanted.join(', ')}. Never check out or reset to another commit. A card whose commit is not HEAD is not recorded: drop its --card ${toRecord.length > 1 ? '<id>' : toRecord[0]}${ux ? ' (and --ux-file for ux)' : ''} from the command, run nothing when no card is left, and name each card left out, with both commits, in left.
2. With the operating flag clear (the data card's drift reads the hosts), run exactly this command from the worktree: ${RECORD}. It measures HEAD, scores each card by factory/agent/report_cards_v2.toml, appends a point only for a card measured in full and higher than its last scripted point, with its v2 provenance, and rebuilds that card's area table. Return its result file's "points" as points, copied exactly. If record exits non-zero, add nothing and say why in left; a card it gave no point (incomplete, or not higher) keeps its score.
3. Run python3 factory/agent/report_cards_page.py check. It scores every v2 point again from its kept measures and rubric and fails on a point with no v2 provenance or recorded adjustment; if it fails, stop and say why in left.
4. For each card record gave a point, update its section of wiki/report-cards.md: the score and letter record printed, the date, and the area table record wrote into scores.json. For a card with no point, write what record printed for it (incomplete measures, or not higher) and leave its score as it is.
5. Run python3 factory/agent/report_cards_page.py slippage and put each SLIP line, with its reason, in the category's notes.
6. Ship with make ready TITLE="report cards: ${label}" BODY_FILE=<file> TOPIC=${topic}-<the first 7 characters of HEAD>.${laneLine} Never merge. If make ready refuses because that branch already exists (a rerun at the same commit), run it again with -2, then -3 added to TOPIC; never shorten TOPIC or name the branch by hand.${skipped}${noted}
Return the PR number, the points, the SLIP lines and what is left.`
const answer = await agent(writePrompt, { label: 'write scores', phase: 'Write', agentType: 'tool-fixer', isolation: 'worktree', schema: WRITTEN })
const written = answer && Number.isInteger(answer.pr) && answer.pr > 0 && Array.isArray(answer.slips) && Array.isArray(answer.points) ? answer : null
if (written) log(`rescore PR #${written.pr}: make land PR=${written.pr}; recorded: ${written.points.join(', ') || 'no point'}${written.slips.length ? `; ${written.slips.length} slip(s) to tell the owner` : ''}`)
else log('write agent returned nothing: look for the rescore PR by hand before running again')
return { written, recorded: written ? written.points : [], missing: Object.keys(notMeasured), not_measured: notMeasured }
