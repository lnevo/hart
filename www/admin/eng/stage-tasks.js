"use strict";

/* ==========================================================================
   INSIDE THE PICKED STAGE
   The second table: the tasks of the stage picked in the stages table, over the same runs.
   ========================================================================== */
const STEP_COLORS = ["#146377", "#aa5628", "#59733a", "#75578d", "#287f80", "#a3314a", "#355593", "#957219", "#474449"];
/* A length of time on a zoomed axis: seconds, or minutes and seconds from two minutes up. */
const zs = v => (v == null ? "" : v >= 120 ? mss(v) : (Math.round(v * 10) / 10) + " s");
const niceStep = span => [1, 2, 5, 10, 20, 30, 60, 120, 300, 600].find(x => span / x <= 6) || 600;
const stampOf = t => t.slice(8, 10) + " " + ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][Number(t.slice(5, 7)) - 1] + " " + t.slice(11, 16);

/* The names the scripts use for the stages. */
const REAL = { static: "make static", panels: "make panels", tests: "make test", checks: "make ready, checks step", unit: "make ready, tests step (the golden check)", push: "make ready: commit, merge, push and pr steps", wait: "make ready, slot and load waits", github: "GitHub PR checks", review: "review or lane", main: "main CI", golden: "golden warm", deploy: "deploy" };
/* Inside the merge stage: the middle landing's parts, one after another, then main's run, which is not counted. A part
   the feed has no time for is "missing", never 0. */
function landingZoom() {
  const per = pickedPeriod(), last = per.last, x = BT.landing(null, last, [per.from, per.to]);
  if (!x) return { rows: [], note: last ? "No changes merged yet." : "No changes merged in " + (per.current ? inWords() : "this time") + ".", total: null };
  const rows = x.parts.map(p => {
    const skipped = p.optional && p.secs === 0;
    return { name: p.name + (skipped ? " · did not run" : ""), key: "landing-" + p.key, text: p.what, l: p.secs, note: "missing" };
  });
  rows.push({ name: "GitHub's checks on main" + (x.mainTag === "reused" ? ", already passed" : "") + " · not counted", key: "landing-main", text: "The checks GitHub runs after this merge. They start at the merge and are not in the time.", l: x.main, note: "missing" });
  const gone = x.parts.filter(p => p.secs == null).length;
  const note = `${landingIs()} These are the parts of one change, #${x.pr}, ${last === 1 ? "the newest full one" : "the one in the middle"}, so they add up to its time.${gone ? ` ${gone} ${gone === 1 ? "part is" : "parts are"} missing, so the parts add up to less than that.` : ""}`;
  return { rows, note, total: x.median, what: per.current || last ? landingRuns(x.n, last) : `typical of ${x.n} ${x.n === 1 ? "change" : "changes"}, ${per.info.replace("runs from ", "")}` };
}
function zoomHead(limit, step, label) {
  const ticks = Array.from({ length: Math.round(limit / step) + 1 }, (_, i) => i * step);
  return `<div class="ec-row ec-head" role="row"><span class="ec-c" role="columnheader">Where</span><span class="ec-c" role="columnheader">${label}</span><span class="ec-c ec-num" role="columnheader">Starts</span><span class="ec-c ec-num" role="columnheader">Time</span><div class="ec-track" role="columnheader">${ticks.map(t => `<span class="ec-axis" style="left:${(100 * t / limit).toFixed(2)}%">${zs(t)}</span>`).join("")}</div></div>`;
}
/* A station's runs as strings: one row a run, one thin line a step from the run's start, a dot at its end. The steps share a clock
   from zero, so overlapping steps sit in short lanes of their own. */
function historyRuns(station) {
  const feed = BT.feed();
  const sets = feed && feed.station_steps ? feed.station_steps[station] : null;
  if (station === "panels") {
    const pts = ["panels-warm", "panels-cold"].flatMap(id => { const s = BT.series(id); return s ? s.points.map(p => [p[0], p[1], id.slice(7)]) : []; }).sort((a, b) => b[0].localeCompare(a[0])).slice(0, 14);
    const words = c => c === "cold" ? "no cache" : "cache used";
    return { runs: pts.map(([t, n, c]) => ({ t, total: n, tag: words(c), lines: [{ name: "make panels, " + words(c) + (c === "cold" && t >= COLD_CACHE_OFF_FROM && t < COLD_CACHE_OFF_TO ? " (switched off)" : ""), v: n, color: c === "cold" ? 1 : 0 }] })), keys: ["make panels, cache used", "make panels, no cache"] };
  }
  if (!sets) return { runs: [], keys: [] };
  const from = station === "checks" ? CC_MS : Date.parse(BT.MARKS[2902]), pts = [];
  Object.keys(sets).forEach(k => sets[k].forEach(p => { if (Date.parse(p[0]) >= from) pts.push([p[0], k, p[1]]); }));
  pts.sort((a, b) => a[0].localeCompare(b[0]));
  const groups = [];
  pts.forEach(p => { const g = groups[groups.length - 1]; if (g && Date.parse(p[0]) - Date.parse(g.t) <= 120000 && !g.has[p[1]]) { g.lines.push({ name: p[1], v: p[2] }); g.has[p[1]] = 1; g.t = p[0]; } else groups.push({ t: p[0], lines: [{ name: p[1], v: p[2] }], has: { [p[1]]: 1 } }); });
  const top = Object.entries(pts.reduce((m, p) => (m[p[1]] = (m[p[1]] || 0) + p[2], m), {})).sort((a, b) => b[1] - a[1]).slice(0, 8).map(x => x[0]);
  const runs = groups.slice(-14).reverse().map(g => ({ t: g.t, total: Math.max(0, ...g.lines.map(l => l.v)), lines: g.lines.filter(l => top.indexOf(l.name) >= 0).map(l => Object.assign(l, { color: top.indexOf(l.name) })) }));
  return { runs, keys: top };
}
function historyChart(station, def) {
  const h = historyRuns(station);
  if (!h.runs.length) return { html: '<p class="trace-key" style="padding:10px 18px">No runs with task times are recorded for this stage.</p>', step: "20%", span: 1, h };
  const span = Math.max(1, ...h.runs.map(r => r.total)), step = niceStep(span), limit = Math.ceil(span / step) * step;
  const pct = s => (100 * s / limit).toFixed(2) + "%";
  let html = zoomHead(limit, step, "Run (UTC)").replace(">Time<", ">Longest<").replace(">Starts<", "><");
  h.runs.forEach(r => {
    const lanes = r.lines.length;
    const H = Math.max(34, 14 + lanes * 9);
    html += `<div class="ec-row hist" role="row" style="min-height:${H}px"><span class="ec-c ec-mp" role="cell">${esc(def.mp)}</span><b class="ec-c ec-name" role="cell">${stampOf(r.t)}${r.tag ? " · " + esc(r.tag) : ""}</b><span class="ec-c ec-num" role="cell"></span><span class="ec-c ec-num" role="cell">${zs(r.total)}</span><div class="ec-track" role="cell">${r.lines.map((l, j) => {
      const top = `calc(50% + ${(j - (lanes - 1) / 2) * 9}px)`, col = STEP_COLORS[(l.color || 0) % 9];
      return `<i class="ec-str" style="top:${top};left:0;width:${pct(l.v)};background:${col}" title="${esc(l.name)}: ${zs(l.v)}"></i><i class="ec-dot" style="top:${top};left:${pct(l.v)};background:${col}"></i>`;
    }).join("")}</div></div>`;
  });
  return { html, step: pct(step), span, h };
}
/* The second table's rows for a stage, [what, description, seconds, low, high, n, kind, range note, not timed], and the lines
   under it. No rows: the note says why in one line. */
function insideOf(id, per, def) {
  const row = (name, desc, x, none) => [name, desc, x ? x.median : null, x && x.n > 1 ? x.low : null, x && x.n > 1 ? x.high : null, x ? x.n : null, "m", x ? "one run" : none || "not recorded"];
  const whole = (name, rid) => row(name, "Start to finish.", periodFigure(per, runById(rid).series));
  /* The steps inside the stage, slowest first, from the log rows each step wrote (the feed's station_steps). */
  const taskRows = () => {
    const open = per.current || per.last;
    const all = BT.steps(id, open ? state.range : "all", null, open ? null : [per.from, per.to], per.last);
    const part = { unit: { "unit-tests": "The tests the change touches.", "changed-tests": "The tests the change touches.", "repeat-red": "Runs the failed tests again.", golden: "Builds the trial copies and compares them with main's." } }[id] || {};
    return { shown: (traceState.allTasks ? all : all.slice(0, 15)).map(x => row(x.id, part[x.id] || CHECK_INFO[x.id] || "", x)), total: all.length };
  };
  /* Other series of the feed that belong to this stage; a series with no run in the period is left out. */
  const more = list => list.map(([name, desc, sid, kind]) => [name, desc, periodFigure(per, sid, kind)]).filter(a => a[2]).map(a => row(...a));
  const BASE = [["Main's copies, built here", "Runs where they were not already built.", "ready-golden-build", "built"]];
  const EXTRA = {
    checks: [["Documents only: the quick checks", "All of them, for a change to documents only.", "docs-checks"]],
    unit: BASE
  };
  const GOLDEN = BT.GOLDEN_STEPS.map(([step, words]) => ["Building the " + words.replace(/^the /, ""), "Each time it was built, from the change or from main.", "golden-step-" + step]);
  const STEP_NOTE = { static: "The checks run at the same time, so their times do not add up to the whole run.", checks: "Each row under the whole run is one check.", unit: "Parts sit inside one another, so the times do not add up to the whole." };
  if (id === "static" || id === "checks" || id === "unit") {
    const inner = taskRows();
    const wholes = id === "static" ? [whole("Whole run", "static-warm")]
      : [whole(id === "unit" ? "Whole stage" : "All checks", id)];
    /* The comparison copy's build steps in build order, and the stage's other series. */
    const after = more((EXTRA[id] || []).concat(id === "unit" ? GOLDEN : []));
    const note = inner.shown.length ? STEP_NOTE[id] + (inner.shown.length < inner.total ? ` The ${inner.shown.length} slowest of ${inner.total} are listed.` : "") + (id === "static" ? " An agent runs these while making a change. They are not part of sending it." : "")
      : "No tasks inside this stage have a time for these runs.";
    return { rows: inner.shown.length || after.length ? wholes.concat(inner.shown, after) : [], note, all: inner.total > 15 ? inner.total : 0 };
  }
  if (id === "panels") {
    const steps = psteps(), measured = ((BT.feed() || {}).panel_steps || {}).measured;
    if (!steps.some(s => s[3][0] != null)) return { rows: [], note: "No tasks inside this stage have a time." };
    const ordered = state.panelSortCold ? steps.slice().sort((a, b) => (b[3][0] || 0) - (a[3][0] || 0)) : steps;
    return {
      rows: [whole("Whole run, cache used", "panels-warm"), whole("Whole run, no cache", "panels-cold")]
        .concat(ordered.map(([name, desc, kind, w]) => [name + (kind === "guard" ? " (check only)" : ""), desc, w[0], w[1], w[2], w[3], "m", w[0] == null ? "not recorded" : "one run"])
          .map((r, i, all) => state.panelSortCold ? r : Object.assign(r, { 10: all.slice(0, i).reduce((t, x) => t + (x[2] || 0), 0) }))),
      note: `Turns the plan files into everything JMRI and CATS load. Every task runs on every build, and if one fails the build stops. The tasks are timed only on runs with the cache used${measured ? ", latest " + BT.dateLabel(measured) : ""}, whatever the Cache choice above says.`,
      sort: true
    };
  }
  if (id === "land") {
    if (per.to !== Infinity) return { rows: [], note: "The parts of a merge are only recorded for the time span above, the newest runs and the runs since 30 Dec." };
    const z = landingZoom();
    return {
      rows: z.rows.map(r => [r.name, r.text, r.l, null, null, null, "m", r.note, r.l == null]),
      older: more([["Whole merge command", "Start to merged.", "land-total"], ["Checks before the queue", "Review, expected time and a broken main copy.", "land-gates"], ["Wait in the merge queue", "Behind other changes.", "land-queue"],
        ["Merged copy checked", "Checks on the change joined with main.", "land-merged-tree"], ["Asking GitHub to merge", "From its turn to the merge being set.", "land-merge"], ["Waiting for checks and merge", "Until GitHub had merged.", "land-ci"], ["After the merge", "Watching main and tidying up.", "land-post-merge"]]),
      note: z.note, lead: z.total == null ? "" : `${mss(z.total)} from PR opened to merged, waiting included, ${z.what}.`, plain: true
    };
  }
  if (id === "github" || id === "main") return jobRows(id, per, def);
  const also = id === "push" ? more([["Bringing in main", "Only when both changed the same file.", "ready-merge-main"]])
    : id === "golden" ? more(BASE.concat(GOLDEN))
    : id === "deploy" ? more([["Inside each build: making the pages", SITE_BUILDS, "site-build-pages"], ["Inside each build: photos, early step", SITE_BUILDS, "site-photo-early"],
      ["Inside each build: photos, late step", SITE_BUILDS, "site-photo-late"], ["Inside each build: search index", SITE_BUILDS, "site-search"]]) : [];
  if (id === "wait") {
    const rows = more([["All waiting in one send", "Added together.", "ready-wait"], ["Held: no room", "One hold. Holds under " + WAIT_MIN + " seconds are not recorded.", "waits", "capacity"], ["Held: Mac too busy", "One hold. Holds under " + WAIT_MIN + " seconds are not recorded.", "waits", "load"]]);
    return { rows, note: rows.length ? "" : "This stage has no tasks timed inside it. Its time is in the table above." };
  }
  if (id === "review") also.push(...more([["Rounds that check", "One round, start to end.", "review-time", "check"], ["Rounds that fix", "One round, start to end.", "review-time", "fix"], ["Rounds that apply", "One round, start to end.", "review-time", "apply"]]));
  const rows = !def ? [] : def.rows.concat(also);
  return { rows, note: rows.length ? def.note || "" : "This stage has no tasks timed inside it. Its time is in the table above." };
}

/* The check.yml jobs, in the order they run: [job name in the feed, words, what it does, series of its time]. */
const JOBS = [
  ["plan", "Choosing the checks", "Worked out which checks a change needs. Part of the repo checks since 31 December 2026.", "ci-plan"],
  ["schematic-warm", "Drawing the schematic for the cache", "Draws it and keeps it when the cache is missing.", "ci-schematic-warm"],
  ["guards", "Rule checks", "Part of the repo checks since 31 December 2026. Whether the change keeps the standing rules: code style, rulings, retired names and paths, and the documents index.", "ci-guards"],
  ["checks", "Repo checks", "Whether the panels, tables, data and site still match their sources, the change keeps the standing rules, and the tests that guard the rulings pass.", null],
  ["docs-light", "Light checks (documents only)", "Runs in place of the tests for a change to documents or other light files.", "ci-docs-light"],
  ["check", "Final pass or fail", "Reported pass or fail once the others were done. Part of the repo checks since 31 December 2026.", null]
];
const STEP_WORDS = [["actions/checkout", "Fetch the code"], ["Set up job", "Start the computer"], ["actions/cache/restore", "Get the saved cache"], ["actions/upload-artifact", "Upload the results"],
  ["pip install", "Install the Python libraries"], ["./factory/check.sh", "Run the checks and tests"], ["bash factory/ci/guards.sh", "Run the rule checks"], ["set -euo pipefail", "Set up the rule checks"], ["git -c ", "Fetch the model railroad skills"]];
/* The runs on a change whose tasks the feed holds (ci_steps.per_run, the newest 20), inside a period. */
function stepRuns(per) {
  const c = (BT.feed() || {}).ci_steps, all = (c && c.per_run) || [];
  if (per.last) return all.slice().sort((a, b) => b.t.localeCompare(a.t)).slice(0, per.last);
  return all.filter(r => { const t = Date.parse(r.t); return t >= per.from && t <= per.to; });
}
/* A job's time over those runs, so it and its tasks count the same ones; over the whole period when none is held. */
function jobFigure(per, id, job, runs) {
  const held = runs.filter(r => r.j);
  return held.length ? BT.spread(held.map(r => r.j[job]).filter(v => typeof v === "number")) : periodFigure(per, id);
}
/* A job's tasks: the times of each over the runs given, longest typical first. */
function jobSteps(job, runs) {
  const seen = new Map();
  runs.forEach(run => Object.entries(run.s).forEach(([key, t]) => {
    const [j, step] = [key.slice(0, key.indexOf(" | ")), key.slice(key.indexOf(" | ") + 3)];
    if (j !== job) return;
    if (!seen.has(step)) seen.set(step, []);
    seen.get(step).push(t);
  }));
  return [...seen].map(([step, v]) => [step, BT.spread(v)]).sort((a, b) => b[1].median - a[1].median).map(([step, x]) => {
    const words = (STEP_WORDS.find(w => step.startsWith(w[0])) || [])[1];
    return [words || step, words ? step : "", x.median, x.n > 1 ? x.low : null, x.n > 1 ? x.high : null, x.n, "m", "one run"];
  });
}
/* Every test of one run on main (the feed's test_shards): groups of checks, then files, then tests, slowest first. */
function testRun() {
  const t = (BT.feed() || {}).test_shards;
  if (!t || t.format !== 2 || !t.shards.length) return `<p class="sh-note">The list of test files is not recorded yet.</p>`;
  const slow = t.shards.reduce((a, b) => b.wall_s > a.wall_s ? b : a), one = t.shards.length === 1 ? t.shards[0] : null;
  const totals = one ? `. It took ${mss(one.wall_s)}${one.check_s == null ? "" : `, ${mss(one.check_s)} of it running the checks`}. It ran ${count(one.jobs.length, "group")} of checks holding ${count(one.files.reduce((a, f) => a + f[2], 0), "test")}, slowest first` : "";
  return `<div class="shards-box"><h4 class="job-sub">Test files and tests</h4><p class="sh-note sh-from">From the newest passing run on the main copy that ran every check: run ${esc(t.run)}, ${esc(String(t.t).replace("T", " ").replace("Z", " UTC"))}${totals}. The groups run at the same time, so their times do not add up to the run's.</p>`
    + (one ? one.jobs.map(j => jobBlock(t, one, j, 0)).join("") : t.shards.map((s, i) => `<details class="sh-shard" name="shard"><summary><span>Test group ${s.shard}${s === slow ? " · slowest" : ""}<em>${count(s.jobs.length, "set")} of checks</em></span><b>${mss(s.wall_s)}</b></summary>${s.jobs.map(j => jobBlock(t, s, j, i)).join("")}</details>`).join("")) + "</div>";
}
/* GitHub's checks on the PR and on main: the whole run, then one row a job; a job's row opens its tasks, and for the tests the files and tests. */
function jobRows(id, per, def) {
  const after = id === "main", t = (BT.feed() || {}).test_shards, newest = t && t.shards && t.shards.length ? Math.max(...t.shards.map(s => s.wall_s)) : null, runs = stepRuns(per);
  const made = (name, desc, x, none) => [name, desc, x ? x.median : null, x && x.n > 1 ? x.low : null, x && x.n > 1 ? x.high : null, x ? x.n : null, "m", x ? "one run" : none || "not recorded", !x];
  const times = {};
  JOBS.forEach(j => {
    times[j[0]] = j[0] === "checks" ? (after ? (newest == null ? null : { median: newest, n: 1 }) : jobFigure(per, "ci-pr-slowest-shard", "checks", runs)) : j[3] ? jobFigure(per, j[3], j[0], runs) : null;
  });
  const jobs = JOBS.map(([job, name, desc]) => {
    const steps = jobSteps(job, runs);
    const inner = (steps.length ? buildStepTable(steps) : `<p class="sh-note">No tasks of this job have a time.</p>`) + (job === "checks" ? testRun() : "");
    const r = made(name, desc + (after && job === "checks" ? " The time is one run, the newest on main." : ""), times[job], job === "check" ? "only its tasks are timed" : "");
    r[9] = { key: job, html: inner };
    return r;
  });
  const rows = def.rows.filter(r => !["Rule checks", "Repo checks", "Waiting for a GitHub computer"].includes(r[0]));
  const rest = def.rows.filter(r => r[0] === "Waiting for a GitHub computer");
  const lead = "Since 31 December 2026 one job chooses the checks, runs them and gives the answer. Before that these were separate jobs. Open a job to see its tasks.";
  const note = [def.note, after ? "The time of Repo checks is from main. The other jobs and all tasks are timed on PR checks." : "", runs.length ? `Jobs and their tasks are timed over the same ${runs.length} runs, the newest in this time. Very short tasks are left out.` : "The feed holds no task times for these runs."].filter(Boolean).join(" ");
  return { rows: rows.concat(jobs, state.waits ? rest : []), note, top: lead };
}

/* plain: a table with no spread columns, for the parts of one change. */
/* A stage's tasks as one chart: a row a task on one time axis, a bar to its typical time in the task's colour and a thin
   line under it from its fastest to its slowest run, with an arrow when the slowest is off the axis. The axis ends past
   the longest typical time, so a slow run never shrinks the bars. r[10] is a task's start when the tasks run one after
   another. keys: the task names of the Each run chart in its colour order, so a task has one colour in both views. */
function buildStepTable(rows, plain, keys) {
  const span = Math.max(1, ...rows.map(r => (r[10] || 0) + (r[2] || 0))), step = niceStep(span), limit = Math.ceil(span / step) * step;
  const pct = v => (100 * Math.min(v, limit) / limit).toFixed(2) + "%";
  const ticks = Array.from({ length: Math.round(limit / step) + 1 }, (_, i) => i * step);
  const axis = `<div class="sv-axis" aria-hidden="true">${ticks.map(t => `<span style="left:${pct(t)}">${zs(t)}</span>`).join("")}</div>`;
  let h = `<div class="tbl-scroll" tabindex="0" role="region" aria-label="Tasks">${plain ? "" : `<p class="sv-scale">Every bar is on one scale, 0 to ${zs(limit)}.</p>`}<table class="ledger steps${plain ? "" : " sv"}" style="--sv-step:${pct(step)}"><thead><tr><th>Task</th>${plain ? '<th class="num">Time</th>' : `<th class="sv-plot-h"><span class="sr-only">Typical time and fastest to slowest, on a scale from 0 to ${zs(limit)}</span>${axis}</th><th class="num">Typical</th><th class="num">Fastest – slowest</th><th class="num">Runs</th>`}</tr></thead><tbody>`;
  let at = -1;
  for (const r of rows) {
    at += 1;
    const k = (keys || []).indexOf(r[0]), s0 = r[10] || 0;
    const job = r[9], open = job && traceState.openJobs.has(job.key);
    const title = `<span class="step-title">${esc(r[0])}</span>`;
    const timed = !r[8] && r[2] != null, ranged = timed && r[3] != null;
    const bars = !timed ? "" : `<i class="sv-bar" style="left:${pct(s0)};width:max(2px, ${(100 * Math.min(r[2], limit - s0) / limit).toFixed(2)}%)"></i>`
      + (ranged ? `<i class="sv-rng${s0 + r[4] > limit ? " beyond" : ""}" style="left:${pct(s0 + r[3])};width:${(100 * (Math.min(s0 + r[4], limit) - Math.min(s0 + r[3], limit)) / limit).toFixed(2)}%"></i>` : "");
    const range = !timed ? "–" : ranged ? (secs(r[3]) === secs(r[4]) ? secs(r[3]) + " every run" : secs(r[3]) + " – " + secs(r[4])) : r[7] ? esc(r[7]) : "–";
    h += `<tr${job ? ` class="job-row" data-job="${job.key}"` : ""}>
      <td>${job ? `<button type="button" class="job-btn" aria-expanded="${open}">${title}</button>` : title}<span class="step-desc">${esc(r[1])}</span></td>${plain ? `
      <td class="num sv-typ"><strong>${r[8] ? esc(r[7]) : secs(r[2])}</strong></td>` : `
      <td class="sv-plot" style="--c:${STEP_COLORS[(k >= 0 ? k : at) % 9]}"><div class="sv-track">${bars}</div></td>
      <td class="num sv-typ"><strong>${r[8] ? "not timed" : secs(r[2])}</strong></td>
      <td class="num sv-range">${range}</td>
      <td class="num sv-runs">${timed && r[5] != null ? Number(r[5]).toLocaleString("en-US") : "–"}</td>`}
    </tr>` + (job ? `<tr class="job-detail"${open ? "" : " hidden"}><td colspan="5">${job.html}</td></tr>` : "");
  }
  return h + "</tbody></table></div>";
}

function renderInside() {
  const id = traceState.shown, per = pickedPeriod(), body = document.getElementById("insp-body");
  const def = stationDefs(per).find(d => d.id === id);
  const inner = insideOf(id, per, def);
  const runsOf = per.current ? "runs in " + inWords() : per.last === 1 ? "the newest run" : per.last ? `the newest ${per.last} runs` : per.info;
  document.getElementById("insp-title").textContent = def ? def.name : "Waiting for room on the Mac";
  document.getElementById("insp-sub").textContent = [def ? def.what.split(" · ")[0] : "", inner.lead || (inner.rows.length ? "Counts " + runsOf : ""), REAL[id] ? "Name in the scripts: " + REAL[id] : ""].filter(Boolean).map(t => t.replace(/\.$/, "")).join(". ") + ".";
  /* Each run: the newest runs of this stage, one line a task. */
  const canRuns = ["static", "panels", "checks", "unit"].includes(id) && inner.rows.length > 0;
  if (!canRuns) traceState.hist = false;
  const buttons = (canRuns ? `<button type="button" class="sort-btn" id="insp-hist" aria-pressed="${traceState.hist}">Each run</button>` : "") +
    (inner.all ? `<button type="button" class="sort-btn" id="insp-all" aria-pressed="${traceState.allTasks}">All ${inner.all} tasks</button>` : "") +
    (inner.sort && !traceState.hist ? `<button type="button" class="sort-btn" id="panelSortBtn" aria-pressed="${state.panelSortCold}">Longest first</button>` : "");
  let html = buttons ? `<div class="controls-row">${buttons}</div>` : "";
  if (traceState.hist) {
    const out = historyChart(id, def);
    html += `<div class="string-wrap" tabindex="0" role="region" aria-label="Recent runs of this stage"><div class="ec" id="insp-runs" role="table" style="--ec-step:${out.step}">${out.html}</div></div>` +
      `<ul class="ec-key">${out.h.keys.map((k, i) => `<li><i class="ec-bar" style="background:${STEP_COLORS[i % 9]}"></i>${esc(k)}</li>`).join("")}</ul><p class="trace-key">Each line runs from zero to a dot at the length of one task, newest run first. When a task starts is not recorded, so all are drawn from zero. The eight slowest tasks are drawn.</p>`;
  } else {
    html += (inner.top ? `<p class="range-note">${esc(inner.top)}</p>` : "") + (inner.rows.length ? buildStepTable(inner.rows, inner.plain, canRuns ? historyRuns(id).keys : null) : "") + (inner.older && inner.older.length ? `<h4 class="job-sub">Times of the merge command (make land)</h4>` + buildStepTable(inner.older) : "") + (inner.note ? `<p class="range-note">${esc(inner.note)}</p>` : "");
  }
  body.innerHTML = html;
  const again = (btn, flip) => {
    const el = buttons.includes(`id="${btn}"`) && document.getElementById(btn);
    if (el) el.addEventListener("click", () => { flip(); renderInside(); document.getElementById(btn).focus(); });
  };
  again("insp-hist", () => { traceState.hist = !traceState.hist; });
  again("insp-all", () => { traceState.allTasks = !traceState.allTasks; });
  again("panelSortBtn", () => { state.panelSortCold = !state.panelSortCold; });
}
