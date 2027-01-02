"use strict";

/* ==========================================================================
   BAND 2: WHERE THE TIME GOES
   ========================================================================== */
/* The one definition of the merge stage's time, said once wherever it shows. */
const LANDING_IS = "This is the typical time from the PR being opened to merged, by GitHub's clock. It includes waiting for a review, for another change and for you.";
const landingIs = () => LANDING_IS;
/* "the last 7 days", "all recorded runs": the timeframe as a sentence names it. */
const inWords = () => (state.range === "all" ? "" : "the ") + BT.RANGE_WORDS[state.range];
const landingRuns = (n, last) => last === 1 ? "the newest full change" : `typical of ${last ? "the newest " : ""}${n} ${n === 1 ? "change" : "changes"}${last ? "" : ", " + BT.RANGE_WORDS[state.range]}`;
/* The eleven stations from the first edit to live (owner, 2026-12-21). A series the feed does not have yet is "not timed". The
   ids on the right are the feed series made from the step-timings rows of U-build-logging (review, deploy, golden-warm). */
const STATION_SERIES = {
  review: "review-time", golden: "golden-warm", codeql: "ci-codeql",
  deploySite: "deploy-site", deployPi: "deploy-pi", deployWin: "deploy-windows", deployBoth: "deploy-pi-win"
};
/* A figure counts over the runs the stages table counts: its newest few, or its window. */
function periodFigure(per, id, kind) {
  if (!per.last) return BT.span(id, per.from, per.to, kind);
  const s = BT.series(id);
  return BT.spread(BT.newestOf((s ? s.points : []).filter(p => typeof p[1] === "number" && (!kind || p[2] === kind)), per.last).map(p => p[1]));
}
/* GitHub's checks on the PR in Cold with no cold run in range: says so, and gives the last cold run before the range from the feed (never a made-up number).
   Returns "" when the cache is not cold or the series has no earlier cold point. */
function coldGap(to) {
  if (traceState.cache !== "cold") return "";
  const s = BT.series("ci-pr-full-cold");
  const edge = to == null ? Infinity : to;
  const last = s ? s.points.filter(p => Date.parse(p[0]) < edge).sort((a, b) => a[0].localeCompare(b[0])).pop() : null;
  return last ? `no run with no cache; the last was ${mss(last[1])} on ${dayLabel(Date.parse(last[0]))} ${hhmm(Date.parse(last[0]))} UTC` : "no run with no cache";
}
/* No new review times are recorded (rerail W3b), so the name of the stage says up to which day its figure counts. */
const reviewName = () => {
  const s = BT.series(STATION_SERIES.review), last = s ? Math.max(...s.points.map(p => Date.parse(p[0]))) : -Infinity;
  return "Review" + (last > 0 ? " (recorded to " + dayLabel(last) + ")" : "");
};
/* Every successful PR check run as [time, seconds], full and documents path alike, for the days and periods with no finer
   record. With the waiting left out, each run is less its wait for a GitHub computer where that was recorded ("waited"). */
function prRuns() {
  const queue = new Map(((BT.series("ci-pr-queue-wait") || { points: [] }).points).map(p => [p[0], p[1]]));
  return ["ci-pr-full", "ci-pr-docs", "ci-pr-unsplit"].flatMap(id => (BT.series(id) || { points: [] }).points).map(p => {
    const waited = queue.get(p[0]);
    return [p[0], state.waits ? p[1] : Math.max(0, p[1] - (waited || 0)), !state.waits && waited == null];
  });
}
/* A period from before runs recorded their cache use has no warm or cold run: all of its runs, or null. */
function unmarkedRuns(from, to) {
  if (BT.span("ci-pr-full-warm", from, to) || BT.span("ci-pr-full-cold", from, to)) return null;
  const pts = prRuns().filter(p => { const t = Date.parse(p[0]); return t >= from && t <= to; });
  const x = BT.spread(pts.map(p => p[1]));
  return x && x.n >= BT.MIN_N ? Object.assign(x, { unmarked: true, waited: pts.some(p => p[2]) }) : null;
}
/* [name, description, x (a span or null), basis note] rows for a station's table; null x is "not timed". */
const srow = (name, desc, x) => [name, desc, x ? x.median : null, x && x.n > 1 ? x.low : null, x && x.n > 1 ? x.high : null, x ? x.n : null, "m", "one run", !x];
function stationDefs(per) {
  const since = (id, kind) => periodFigure(per, id, kind);
  const work = state.waits ? null : since(modeSeries("ci-pr-work"));
  const marked = work || since(modeSeries("ci-pr-full")), all = marked || per.last ? null : unmarkedRuns(per.from, per.to);
  const prFull = marked || all, shard = since("ci-pr-slowest-shard"), guards = since("ci-guards"), queue = since("ci-pr-queue-wait");
  const codeql = since(STATION_SERIES.codeql), main = since("ci-main"), mainAll = since("ci-main-all"), mainReused = since("ci-main-reused");
  const review = since(STATION_SERIES.review), goldenWarm = since(STATION_SERIES.golden, "built"), goldenHit = since(STATION_SERIES.golden, "hit");
  const site = since(STATION_SERIES.deploySite), pi = since(STATION_SERIES.deployPi), win = since(STATION_SERIES.deployWin), both = since(STATION_SERIES.deployBoth);
  const mainNote = BT.mainStopped() ? "Some runs after #2935 do not say whether they ran the checks, and are left out." : mainReused ? "After a merge, GitHub runs the checks again only when the change has not already passed them. The last row is the runs that skipped them." : "";
  const when = " · " + inWords(), reviewed = reviewName();
  return [
    { id: "static", mp: "Mac", name: "Quick file checks", what: "Short checks that the files agree with each other. An agent runs them on the Mac while making a change" + when, rows: [] },
    { id: "panels", mp: "Mac", name: "Build the panels", what: "Draws the schematic and the CATS dispatcher desks, and writes the signals and the JMRI tables, all from the plan. An agent runs it on the Mac when a change touches the panels, and the built files go in with the change", rows: [] },
    { id: "tests", mp: "Mac", name: "Run the tests", what: "Tests an agent runs on the Mac while working on a change. The tests that run as part of sending it are counted there" + when, rows: [srow("Whole run", "Start to finish, every test in it passed.", since("hand-tests"))] },
    { id: "checks", mp: "Mac", name: "Checks before sending", what: "A few short checks the Mac runs before sending a change. GitHub runs the rest", rows: [] },
    { id: "unit", mp: "Mac", name: "Tests and build comparison", what: "Runs the tests the change touches. Builds what the change affects, such as the website or the wiring deck, and compares it with the same thing built from main", rows: [] },
    { id: "push", mp: "Mac", name: "Commit, push and open the PR", what: "Saves the change, brings in the latest main, sends it to GitHub and opens the PR" + when, rows: [
      srow("Push", "Sending the change to GitHub.", null), srow("Open the PR", "", null)] },
    { id: "github", mp: "GitHub", name: "GitHub's checks on the PR", what: "GitHub's checks on a change to the code. GitHub does not have the photos, so it does not build the full website" + when, rows: [
      srow("All the checks", all ? "Every check run: the cache use was not recorded." + (all.waited ? " Includes waiting." : "") : state.waits ? "Start to finish." : work ? "Working time, waiting left out." : "Start to finish, " + HAS_WAITS + ".", prFull), srow("Rule checks", "Whether the change keeps the standing rules.", guards),
      srow("Repo checks", "Whether the panels, tables, data and site still match their sources. Before 30 Dec, the slowest of three groups.", shard),
      srow("Security scan (CodeQL)", "Runs alongside the other parts.", codeql), srow("Waiting for a GitHub computer", "Before the first part starts.", queue)] },
    { id: "review", mp: "GitHub", name: reviewed,what: "From the PR being opened to the order to merge it" + when, rows: [srow("Review", "Time between the PR being opened and the order to merge it.", review)] },
    { id: "land", mp: "GitHub", name: "PR opened to merged", what: "From the PR being opened to merged, by GitHub's clock", rows: [] },
    { id: "main", mp: "GitHub", name: "GitHub's checks on main", what: "After a merge GitHub checks main, unless the change already passed the same checks" + when, note: mainNote, rows: [srow("Every merge", "Whether the checks ran again or not.", mainAll), srow("Ran the checks", "Start to finish" + (state.waits ? "." : ", " + HAS_WAITS + "."), main), srow("Already passed, so skipped", "Only saves work for next time.", mainReused)] },
    { id: "golden", mp: "Mac", name: "Build main's comparison copies", what: "After a merge the Mac builds the website and documents from the new main and keeps them, so the next change has something to be compared with straight away" + when, rows: [srow("Built", "Start to finish.", goldenWarm), srow("Already built", "Only the check that it is there.", goldenHit)] },
    { id: "deploy", mp: "Mac", name: "Build and upload the website", what: "Builds the website from main, checks its links and uploads it. Updates of the layout's Pi and Windows computers are timed here too" + when, rows: [
      srow("Website", "Start to finish.", site), srow("Pi", "Start to finish.", pi), srow("Windows", "Start to finish.", win), srow("Pi and Windows together", "One update to both.", both)] }
  ];
}


/* The trace panel: one period's typical journey (each step at the period's median, one after another), on one clock from the
   first check. An earlier period also draws Current as a thin overlay on the same clock. Nothing is made up: a step without
   data is a row that adds no time, and the total is marked partial. */
/* "23 Dec": a time as the pages print a day (UTC). */
const dayLabel = ms => { const d = new Date(ms); return d.getUTCDate() + " " + ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][d.getUTCMonth()]; };
const hhmm = ms => { const d = new Date(ms); return String(d.getUTCHours()).padStart(2, "0") + ":" + String(d.getUTCMinutes()).padStart(2, "0"); };
const mss = s => { const r = Math.round(s); return Math.floor(r / 60) + ":" + String(r % 60).padStart(2, "0"); };
const sgnMss = d => (d < 0 ? "−" : "+") + mss(Math.abs(d));

/* The periods of the process, newest first: the changes that cut the times, at the minute each merged (BT.MARKS). */
/* station is the picked stage; null picks the longest one for the computers. */
const traceState = { pick: "p0", station: null, shown: "checks", hist: false, cache: "warm", allTasks: false, openJobs: new Set() };
/* Cold or warm (selector, Warm by default): the series of a stage that the log splits by cache state. The other stages have one
   series and no cold or warm record, so they read the same in both. */
const modeSeries = id => id === "panels-warm" ? "panels-" + traceState.cache : id === "ci-pr-full" || id === "ci-pr-work" ? id + "-" + traceState.cache : id;
/* The stages that are waiting from end to end, or (land) a span holding the checks and the waiting around them. */
const WAIT_STOPS = ["wait", "review", "land"];
/* One whole change in the milestones from before the feed recorded whole changes (24 Dec). Measured once, 2026-12-31, the way
   www/scripts/build_times_whole.py does it, from the Mac's log, git's merges and GitHub's check runs: the middle change's own total and
   each group's middle time, in seconds. n of merged changes could be joined up; lacks is what was not logged then. */
const PAST_WHOLE = {
  trimmed: { secs: 619, n: 132, merged: 165, groups: { making: { secs: 126, n: 18 }, send: { secs: 100 }, github: { secs: 221 }, after: { secs: 265 } },
    lacks: "Tests run while working on a change and website updates were not recorded before 22 Dec" },
  drawing: { secs: 1051, n: 31, merged: 44, groups: { send: { secs: 525 }, github: { secs: 229 }, after: { secs: 281 } },
    lacks: "Tests run while working on a change and website updates were not recorded then" },
  setup: { secs: 1082, n: 142, merged: 150, groups: { send: { secs: 371 }, github: { secs: 300 }, after: { secs: 333 } },
    lacks: "File checks, tests run while working on a change, main's comparison copies and website updates were not recorded then" },
  slowest: { secs: 1807, n: 56, merged: 482, groups: { send: { secs: 860 }, github: { secs: 346 }, after: { secs: 425 } },
    lacks: "The Mac's log starts on 13 Dec. File checks, panel builds, tests run while working on a change, main's comparison copies and website updates were not recorded then" }
};
/* A period's whole change: its own record, or the one measured for an earlier milestone; null with too few changes. */
function wholeOf(per) {
  if (per.past) return per.past;
  const x = BT.whole([per.from, per.to], per.last);
  return x && (per.last || x.n >= BT.MIN_N) ? x : null;
}
/* What the whole-change figure of an earlier milestone counts and leaves out. */
const pastNote = x => `The whole change is worked out from ${x.n} of the ${x.merged} changes merged then. ${x.lacks}, so the real total was higher.${x === PAST_WHOLE.setup || x === PAST_WHOLE.slowest ? " Waiting for room on the Mac was first logged on 18 Dec, so before that it is inside Sending the change." : ""}`;
function tracePeriods() {
  const M = pr => Date.parse(BT.MARKS[pr]), cut = Date.parse(BT.CHECKS_CHANGE.ts);
  const dates = (a, b) => { const x = dayLabel(a), y = dayLabel(b); return x === y ? x : x.split(" ")[1] === y.split(" ")[1] ? x.split(" ")[0] + " to " + y : x + " to " + y; };
  const P = (name, from, to, prs, when, past) => ({ name, from, to, past, info: (when || dates(from, to)) + (prs ? " · " + prs : "") });
  /* Each stage's newest runs, whatever the Time span selector says. */
  const L = (name, last) => ({ name, last, from: -Infinity, to: Infinity, info: "" });
  return [
    { name: BT.RANGE_WORDS[state.range].replace(/^./, c => c.toUpperCase()), current: true, from: BT.windowOf()[0], to: Infinity, info: "runs from " + inWords() },
    L("Newest run", 1), L("Newest 5 runs", 5), L("Newest 20 runs", 20),
    /* Still running: every run from the merge of the last change of that day's work. */
    P("Since the 30 Dec changes", M(3758), Infinity, "", "runs from 30 Dec to now"),
    P("Before the GitHub checks were trimmed", M(2941), M(3120) - 1, "", "runs from 21 to 23 Dec", PAST_WHOLE.trimmed),
    P("After the track drawing was worked out once per run", M(2887), M(2935) - 1, "", "runs from 20 to 21 Dec", PAST_WHOLE.drawing),
    P("After GitHub saved its setup and split the tests three ways", M(2626), M(2782) - 1, "", "runs from 14 to 19 Dec", PAST_WHOLE.setup),
    P("The slowest days, before the fixes", Date.parse("2026-12-11T00:00:00Z"), M(2607) - 1, "", "runs from 11 to 14 Dec", PAST_WHOLE.slowest)
  ];
}

const pickedPeriod = () => tracePeriods()[Number(traceState.pick.slice(1))];
/* What an earlier period is set against: the runs of the Time span selector. */
const currentPeriod = () => Object.assign(tracePeriods()[0], { name: "Now" });
/* A series' newest n runs, oldest first; upTo (ms) leaves out later ones. */
function newestRuns(id, n, kind, upTo) {
  const s = BT.series(modeSeries(id));
  return BT.newestOf((s ? s.points : []).filter(p => typeof p[1] === "number" && (!kind || p[2] === kind) && (upTo == null || Date.parse(p[0]) <= upTo)), n);
}
/* What a bar says about a figure of the newest runs. */
const lastWords = (x, last) => x.n === 1 ? `${last === 1 ? "newest run" : "one run recorded"}, ${stampOf(x.ts)}` : `typical of the newest ${x.n} runs${x.n < last ? ", all recorded" : ""}`;

/* The stages of a period's journey, each with where it runs, what it does, the group it opens, and the feed series its median comes from. "rest" is the make ready
   total less its checks and tests. The land stage runs from the PR opened to merged (BT.landing), so github and review run inside it. */
const JOURNEY = [
  { id: "static", group: "While making the change (only when a change needs them)", sum: "making", mp: "Mac", name: "Quick file checks", does: "Checks that the files agree with each other.", series: "static-warm", out: true },
  { id: "panels", mp: "Mac", name: "Build the panels", does: "Draws the schematic and dispatcher desks, and writes the signals and JMRI tables, from the plan.", series: "panels-warm", out: true },
  { id: "tests", mp: "Mac", name: "Run the tests", does: "Tests an agent runs while working on the change, before sending it.", series: "hand-tests", out: true },
  { id: "checks", group: "Sending the change", sum: "send", mp: "Mac", name: "Checks before sending", does: "A few short checks. GitHub runs the rest.", series: "ready-checks" },
  { id: "unit", mp: "Mac", name: "Tests and build comparison", does: "Runs the tests the change touches, and builds a trial copy of the website and documents to show what changed.", series: "ready-tests" },
  { id: "push", mp: "Mac", name: "Commit, push and open the PR", does: "Saves the change, sends it to GitHub and asks to merge it.", rest: true },
  { id: "wait", mp: "Mac", name: "Waiting for room on the Mac", does: "Held until the computer has room for it.", series: "ready-wait" },
  { id: "github", group: "On GitHub", sum: "github", mp: "GitHub", name: "GitHub's checks on the PR", does: "Checks that the panels, tables and data match their sources, and the rules are kept.", series: "ci-pr-full" },
  { id: "review", mp: "GitHub", name: "Review", does: "From the PR being opened to the order to merge it.", series: "review-time" },
  { id: "land", mp: "GitHub", name: "PR opened to merged", does: "The whole time on GitHub, with its checks and all waiting.", series: "landing" },
  { id: "main", group: "After the merge (these start together)", sum: "after", mp: "GitHub", name: "GitHub's checks on main", does: "Checks main, unless the change already passed the same checks.", series: "ci-main-all", side: true },
  { id: "golden", mp: "Mac", name: "Build main's comparison copies", does: "Keeps the website and documents built from main, ready to compare the next change with.", series: "golden-warm", kind: "built", side: true },
  { id: "deploy", mp: "Mac", name: "Build and upload the website", does: "Builds the site from main, checks its links and puts it live.", series: "deploy-site", side: true }
];

/* One period's typical journey: each step at the period's median, laid one after another. A step of an earlier period or the
   timeframe with fewer than BT.MIN_N points is a "no data" row that adds no time; one of the newest runs (per.last) shows
   what it has. The landing starts where the PR opens and an earlier period has no figure for it; what starts at the
   merge starts where it ends. */
const NO_RUNS = id => { const s = id === "review" && BT.series(STATION_SERIES.review); return s && s.points.length ? "not recorded since " + dayLabel(Math.max(...s.points.map(p => Date.parse(p[0])))) : "no runs recorded"; };
function periodRows(per) {
  let lastN = 0;
  const nOf = {};
  const med = (series, kind, upTo) => {
    if (per.last) {
      const pts = series ? newestRuns(series, per.last, kind, upTo) : [];
      const x = BT.spread(pts.map(p => p[1]));
      lastN = x ? x.n : 0;
      return x && Object.assign(x, { ts: pts[pts.length - 1][0] });
    }
    const x = series ? BT.span(modeSeries(series), per.from, per.to, kind) : null;
    lastN = x ? x.n : 0;
    return x && x.n >= BT.MIN_N ? x : null;
  };
  const got = {};
  const journey = JOURNEY.filter(s => state.waits || !WAIT_STOPS.includes(s.id));
  const total = med("ready-total");
  /* The last full run's checks and tests are the ones logged up to the end of that make ready. */
  const end = per.last === 1 && total ? Date.parse(total.ts) : null;
  journey.forEach(s => { if (s.id !== "land") { got[s.id] = med(s.series, s.kind, s.id === "checks" || s.id === "unit" ? end : null); nOf[s.id] = lastN; } });
  /* GitHub's clock on the whole run holds its waiting; the working parts replace it where the period has them. */
  let ghWaits = !state.waits;
  if (!state.waits) {
    const x = med("ci-pr-work");
    if (x) { got.github = x; nOf.github = lastN; ghWaits = false; }
  }
  if (!per.last && !got.github) {
    const x = unmarkedRuns(per.from, per.to);
    if (x) { got.github = x; nOf.github = x.n; ghWaits = x.waited; }
  }
  const landed = state.waits && per.to === Infinity ? BT.landing(null, per.last, [per.from, per.to]) : null;
  if (landed) got.land = { median: landed.median, n: landed.n, whole: true };
  /* Worked out: the make ready total's median less its checks and tests medians. */
  if (total && got.checks && got.unit) got.push = { n: total.n, median: Math.max(0, total.median - got.checks.median - got.unit.median), worked: true };
  const rows = [];
  let t = 0, opened = null, merged = null;
  journey.forEach(s => {
    if (s.id === "github") opened = t;
    /* With the waiting left out there is no merge stage, so what follows the merge starts where the checks end. */
    if (!state.waits && s.id === "main") merged = t;
    const x = got[s.id], row = { kind: x ? "" : "none", mp: s.mp, name: s.id === "review" ? reviewName() : s.name, does: s.does, group: s.group, sum: s.sum, step: s.id, cmp: s.series, x, side: !!s.side, out: !!s.out, par: !!s.side, first: s.id === "main", few: nOf[s.id] > 0 };
    if (x) {
      row.l = Math.round(x.median);
      row.note = x.unmarked ? "every check run, cache use not recorded" : x.worked ? "worked out from the others" : x.whole ? "whole span, waiting included" : s.out ? "only when a change needs it" : "";
      if (!state.waits && (s.id === "main" || (s.id === "github" && ghWaits))) row.note = (row.note ? row.note + ", " : "") + HAS_WAITS;
      /* static and panels run while the change is made; main, golden and the deploy start at the merge. */
      row.s0 = s.out ? 0 : x.whole ? opened : s.side && merged != null ? merged : t;
      if (x.whole) merged = opened + row.l;
      else if (!s.out && !s.side) t += row.l;
    } else row.note = s.id === "land" ? (per.to === Infinity ? "no changes merged in this time" : "recorded only for the time span above") : NO_RUNS(s.id);
    rows.push(row);
  });
  /* GitHub's checks on the PR, cold: its n against the warm n of the same window. Few cold runs fall at cache-key changes, so they are not like for like. */
  let fewCold = "";
  const gh = rows.find(r => r.step === "github");
  if (!per.last && traceState.cache === "cold" && gh && gh.x) {
    const wx = BT.span("ci-pr-full-warm", per.from, per.to);
    if (gh.x.n < 20 || (wx && gh.x.n < wx.n / 10)) fewCold = `${gh.name} with no cache: only ${gh.x.n} runs${wx ? ` against ${wx.n} with the cache used` : ""}. They happen when the cache is replaced, so the two are not a fair comparison.`;
  }
  return { rows, fewCold, factory: { mac: total, github: got.github }, reach: Math.max(t, ...rows.filter(r => r.x).map(r => r.s0 + r.l)), from: per.from, to: per.to, missing: rows.filter(r => !r.x).map(r => r.name) };
}

/* What an earlier period is compared with: the view of now, or null for the time span above and the newest runs. */
function comparator(periods) {
  const per = periods[Number(traceState.pick.slice(1))];
  return per.last || per.current ? null : { view: periodRows(currentPeriod()) };
}

/* An earlier period's two times. Last send and GitHub's checks: the typical make ready run (net of waits) plus the typical GitHub checks run,
   never the clock from opened to merged, which is waiting for the most part. Merged to live: per host, the deploy's end less
   the latest merge before it started. */
function mergedToLive(from, to, last) {
  const merges = BT.landMerges().map(m => m.at);
  const hosts = [["Website", ["deploy-site"]], ["Pi", ["deploy-pi", "deploy-pi-win"]], ["Windows", ["deploy-windows", "deploy-pi-win"]]];
  return hosts.map(([name, ids]) => {
    const secs = [];
    ids.forEach(id => ((BT.series(id) || { points: [] }).points).forEach(p => {
      const end = Date.parse(p[0]), began = end - p[1] * 1000;
      if (end < from || end > to) return;
      const m = merges.filter(t => t <= began).pop();
      if (m != null && began - m < 3600000) secs.push([end, (end - m) / 1000]);
    }));
    const taken = (last ? secs.sort((a, b) => a[0] - b[0]).slice(-last) : secs).map(x => x[1]).sort((a, b) => a - b);
    return { name, n: taken.length, median: taken.length ? taken[Math.floor((taken.length - 1) / 2)] : null, best: taken[0] };
  });
}
