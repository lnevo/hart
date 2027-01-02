// The PR opened to merged stage: BT.landing() and the Engineering page's own scripts, on a made-up feed (run: node admin_build_times_landing_test.js).
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ADMIN = path.join(__dirname, "..", "..", "admin");
// the page's scripts, joined in the order it loads them
const SCRIPT = "run-defs state answers periods trace stage-tasks details timeline compare start".split(" ")
  .map(n => fs.readFileSync(path.join(ADMIN, "eng", n + ".js"), "utf8")).join("\n");
const KEYS = ["before_push", "push", "plan", "schematic_warm", "wait", "group", "docs", "gate", "merge"];
const split = (secs, extra) => Object.assign(Object.fromEntries(KEYS.map((k, i) => [k, secs[i]])), extra);
const at = h => new Date(Date.now() - h * 3600000).toISOString();
const LANDINGS = [
  [at(22), 900, 1, split([100, 5, 20, 0, 30, 400, 0, 25, 320], { main: 200, main_tag: "ran" })],
  [at(20), 600, 2, split([50, 5, 20, 0, 30, 300, 0, 25, 170], { main: 100, main_tag: "reused" })],
  [at(10), 1500, 3, split([700, 5, 20, 0, 30, 400, 0, 25, 320])],
  [at(5), 2000, 4, split([1200, 5, 20, 0, 30, 400, 0, 25, 320])],
  [at(24 * 9), 9999, 5, split([9999, 0, 0, 0, 0, 0, 0, 0, 0])]
];

/* Any element: takes every write and answers every read with something harmless. */
function element() {
  const own = { innerHTML: "", textContent: "", value: "", options: [], dataset: {}, style: { setProperty() {} }, classList: { add() {}, remove() {}, toggle() {} },
    parentElement: { clientWidth: 1000 }, on: {}, addEventListener(type, fn) { own.on[type] = fn; }, setAttribute() {}, getAttribute: () => null, querySelectorAll: () => [], querySelector: () => null, prepend() {}, appendChild() {} };
  return own;
}

/* late: the feed arrives this many ms after the page's script has run; early: code run before it arrives. */
async function page(series, late, early, extra, waits = true) {
  const kept = new Map(waits ? [["hart-build-waits", "1"]] : []);
  const els = new Map();
  const byId = id => els.get(id) || els.set(id, element()).get(id);
  const feed = Object.assign({ built: at(0), events: [], series }, extra);
  const ctx = {
    console, ResizeObserver: class { observe() {} }, window: { addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }) },
    document: { getElementById: byId, querySelectorAll: () => [], querySelector: () => null, createElement: element, addEventListener() {} },
    fetch: url => new Promise(r => setTimeout(r, late && url.includes("build-times") ? late : 0)).then(() => ({ ok: true, json: () => Promise.resolve(url.includes("build-times") ? feed : {}) }))
  };
  ctx.window.window = ctx.window;
  ctx.localStorage = { getItem: k => kept.get(k) || null, setItem: (k, v) => kept.set(k, v) };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(ADMIN, "build-times.js"), "utf8"), ctx);
  vm.runInContext(SCRIPT, ctx);
  const run = code => vm.runInContext(code, ctx);
  if (early) run(early);
  const before = byId("station-strip").innerHTML + byId("trace-chart").innerHTML;
  await ctx.window.HartBuildTimes.ready;
  await new Promise(r => setTimeout(r, 20));
  return { BT: ctx.window.HartBuildTimes, run, kept, before, el: byId, html: id => byId(id).innerHTML, text: id => byId(id).textContent };
}

(async () => {
  const p = await page([{ id: "landing", source: "CI", points: LANDINGS }]);
  const x = p.BT.landing();
  /* Four in the last 7 days, which the page opens with; the lower of the two middle ones, and its own parts add up to it. */
  assert.deepStrictEqual([x.n, x.median, x.pr], [4, 900, 1]);
  assert.strictEqual(x.parts.reduce((t, q) => t + q.secs, 0), 900);
  p.run('selectStage("land")');
  assert.ok(p.text("insp-sub").includes("15:00") && p.text("insp-sub").includes("typical of 4 changes, last 7 days"));
  assert.ok(p.html("insp-body").includes("It includes waiting for a review"));
  ["Last send and GitHub's checks", "Merged to live (updates, last 7 days)"].forEach(w => assert.ok(p.html("trace-head").includes(w), w));
  const chart = p.html("insp-body");
  ["Earlier tries and fixes", "Waiting for a GitHub computer", "Repo checks", "Merge after checks passed", "Light checks (documents only) · did not run", "not counted"].forEach(w => assert.ok(chart.includes(w), w));

  /* A missing part and a missing main run say so and carry no 0. */
  const holed = split([50, 5, 20, 0, 30, 300, 0, 25, 170]);
  delete holed.gate;
  const h = await page([{ id: "landing", source: "CI", points: [[at(1), 600, 7, holed]] }]);
  assert.strictEqual(h.BT.landing().parts.find(q => q.key === "gate").secs, null);
  const rows = h.run("landingZoom().rows");
  const gate = rows.find(r => r.key === "landing-gate"), main = rows.find(r => r.key === "landing-main");
  assert.deepStrictEqual([gate.l, gate.note, main.l, main.note], [null, "missing", null, "missing"]);
  assert.ok(h.run("landingZoom().note").includes("1 part is missing"));

  /* An older feed with no landing series still draws the page, and the frozen land rows are not read. */
  const old = await page([{ id: "land-merged-tree", source: "local log", points: [[at(1), 77, "ran"]] }, { id: "ready-checks", source: "local log", points: [[at(1), 14]] }]);
  assert.strictEqual(old.BT.landing(), null);
  assert.ok(old.html("instruments").includes("PR opened to merged") && old.html("instruments").includes("not recorded in this time span"));
  assert.ok(old.html("trace-chart").includes("no runs recorded"));
  assert.ok(old.html("trace-chart").includes("PR opened to merged"));
  assert.ok(!old.html("trace-chart").includes("1:17"));
  old.run('selectStage("land")');
  assert.ok(old.html("insp-body").includes("No changes merged"));

  /* A feed that arrives after the chart was drawn: the chart is drawn again with its figures. */
  const slow = await page([{ id: "landing", source: "CI", points: LANDINGS }], 5, "renderTrace()");
  assert.ok(slow.before.includes("PR opened to merged") && !slow.before.includes("15:00"), "no early draw to redraw");
  assert.ok(slow.html("instruments").includes("15 min 0 s") && slow.html("trace-chart").includes("15:00"), "chart not drawn again");

  /* A new time span keeps the picked stop and draws its tasks again. */
  slow.run('selectStage("land")');
  slow.el("insp-body").innerHTML = "old rows";
  slow.el("range-select").on.change({ target: { value: "24h" } });
  assert.ok(slow.text("insp-sub").includes("last 24 hours") && slow.html("insp-body").includes("Earlier tries and fixes"), "second table keeps old rows");

  /* The page opens with the longest stop for the computers picked; a stop with nothing inside says so. */
  const two = await page([{ id: "ready-checks", source: "local log", points: [[at(1), 14], [at(2), 14], [at(3), 14], [at(4), 14], [at(5), 14]] },
    { id: "ready-tests", source: "local log", points: [[at(1), 90], [at(2), 90], [at(3), 90], [at(4), 90], [at(5), 90]] }]);
  assert.ok(two.text("insp-title").includes("Tests and build comparison"));
  assert.ok(two.html("trace-chart").includes('data-step="unit" tabindex="0" aria-selected="true"'));
  two.run('selectStage("wait")');
  assert.ok(two.html("insp-body").includes("This stage has no tasks timed inside it."));
  /* The GitHub stops: a row a job with its tasks, the tests' files under them. */
  const pts = v => [[at(1), v], [at(2), v]];
  const gh = await page([{ id: "ci-pr-slowest-shard", source: "CI", points: pts(50) }, { id: "ci-guards", source: "CI", points: pts(20) }, { id: "ci-shard-1", source: "CI", points: pts(70) }], 0, "", {
    ci_steps: { per_run: [{ id: 1, t: at(1), s: { "checks | ./factory/check.sh": 30, "guards | actions/checkout": 6 } }] },
    test_shards: { format: 2, run: 7, t: at(1), what: {}, about: {}, shards: [{ shard: 1, wall_s: 57, check_s: 27, jobs: [["public-text", 11]], files: [["public-text", "test_words", 1, 2, [["T.test_a", 2]], 0]] }] }
  });
  ["github", "main"].forEach(stop => {
    gh.run(`selectStage("${stop}")`);
    const t = gh.html("insp-body");
    assert.ok(!t.includes("before 30 Dec)"), stop + ": the old test groups are gone");
    ["Choosing the checks", "Repo checks", "Rule checks", "Run the checks and tests", "Fetch the code", "public-text", "test_words", 'aria-expanded="false"'].forEach(w => assert.ok(t.includes(w), stop + ": " + w));
  });
  /* A job counts the runs its tasks do, and the milestone leaves out the runs before it. */
  const T = ["2026-12-30T05:00:00Z", "2026-12-31T03:00:00Z"];
  const mile = await page([{ id: "ci-pr-slowest-shard", source: "CI", points: [["2026-12-29T05:00:00Z", 400], [T[0], 130], [T[1], 50]] }], 0, "", {
    ci_steps: { per_run: T.map((t, i) => ({ id: i, t, s: { "checks | ./factory/check.sh": 90 - 60 * i }, j: { checks: 130 - 80 * i } })) } });
  const jobTime = name => { mile.run(`state.range = "all"; BT.setRange("all"); var per = tracePeriods().find(p => p.name.startsWith("${name}"))`); return mile.run('(() => { const r = jobRows("github", per, { rows: [], note: "" }).rows.find(x => x[0] === "Repo checks"); return [r[2], r[5]]; })()'); };
  assert.deepStrictEqual(Array.from(jobTime("Since the 30 Dec")), [50, 1]);
  assert.strictEqual(jobTime("All recorded")[1], 2);
  /* Newest first, and only under Which runs: the time span of the page does not offer it. */
  const starts = mile.run("tracePeriods().filter(p => !p.current && !p.last).map(p => p.from)");
  assert.deepStrictEqual(Array.from(starts), Array.from(starts).sort((a, b) => b - a));
  assert.ok(!mile.BT.RANGES.some(r => r[0].startsWith("since")));
  const day = await page([{ id: "landing", source: "CI", points: [["2026-12-29T05:00:00Z", 900, 1, split([0, 0, 0, 0, 0, 0, 0, 0, 900])], [T[1], 300, 2, split([0, 0, 0, 0, 0, 0, 0, 0, 300])]] }]);
  day.run('traceState.pick = "p" + tracePeriods().findIndex(p => p.name.startsWith("Since the 30 Dec")); renderTrace(); selectStage("land")');
  assert.strictEqual(day.run("landingZoom().total"), 300);
  assert.ok(day.html("trace-period").includes("Since the 30 Dec changes (30 Dec to now)<"));
  /* Waiting left out (the page's default): working time only, no waiting stop, segment or row. */
  const WHOLE = [6, 5, 4, 3, 2, 1].map((n, i) => [at(n), 300, n, { send: 100, tries: 1, github: 150, main: 40, site: 10, live: 400 }]);
  Object.assign(WHOLE[0][3], { panels: 600 }); WHOLE[0][1] = 900;
  Object.assign(WHOLE[1][3], { static: 20 }); WHOLE[1][1] = 320;
  const work = [{ id: "landing", source: "CI", points: LANDINGS },
    { id: "ci-time", source: "CI", points: [1, 2, 3, 4].map(n => [at(n), 999, "full", "warm", 100, 555, n, null, "full"]) },
    { id: "change-whole", source: "CI and local log", points: WHOLE },
    { id: "ready-checks", source: "local log", points: [1, 2, 3, 4, 5].map(n => [at(n), 14]) },
    { id: "ci-main", source: "CI", points: [1, 2, 3, 4, 5].map(n => [at(n), 90, "ran"]) }];
  const off = await page(work, 0, "", {}, false);
  /* The middle change's own total, never the sum of the groups' middle times; the making group counts only the changes that ran it. */
  const all = off.BT.whole([Date.now() - 86400000, Infinity]);
  assert.deepStrictEqual([all.secs, all.n, all.panels.secs, all.panels.n, all.without.secs, all.live.secs], [300, 6, 900, 1, 300, 400]);
  assert.deepStrictEqual(["making", "send", "github", "after"].map(g => [all.groups[g].secs, all.groups[g].n]), [[20, 2], [100, 6], [150, 6], [50, 6]]);
  assert.deepStrictEqual([off.BT.whole([0, Infinity], 1).secs, off.BT.whole([0, 1])], [300, null]);
  const cards = off.html("instruments");
  assert.ok(cards.includes("Computer working time for one change") && cards.includes("5 min 0 s") && cards.includes("Too few changes with a panel build") && !cards.includes("waiting included") && !cards.includes("Merged to website live"));
  assert.strictEqual(off.text("waits-said"), "Waiting is left out, so these are the times the computers spend working.");
  const stops = off.html("trace-chart");
  ["<b>0:20</b> in the 2 of 6 changes that ran these", "<b>1:40</b> in one change, every try", "<b>5:00</b> typical of 6 changes", 'data-step="tests"'].forEach(w => assert.ok(stops.includes(w), w));
  assert.ok(off.html("timeline-key").includes("Whole change, typical that day") && off.html("timeline-svg").includes("<polyline"));
  ['data-step="wait"', 'data-step="review"', 'data-step="land"'].forEach(w => assert.ok(!stops.includes(w), w));
  assert.ok(stops.includes("includes waiting"), "the checks after merging are marked");
  assert.ok(!off.html("timeline-key").includes("Before the merge: waiting") && off.html("timeline-key").includes("GitHub's checks on main (includes waiting)"));
  /* An earlier milestone shows its own measured whole change, what it leaves out, and now beside it. */
  off.run('traceState.pick = "p" + tracePeriods().findIndex(p => p.name.startsWith("The slowest days")); renderTrace()');
  assert.ok(off.el("trace-chart").innerHTML.includes("<b>30:07</b> typical of 56 changes, now 5:00"));
  assert.ok(off.html("trace-head").includes("<b>30:07</b>") && off.html("trace-head").includes("56 of the 482 changes merged then"));
  assert.ok(off.html("trace-period").includes("(11 to 14 Dec) · 30 min 7 s a change"));
  off.run('traceState.pick = "p0"; renderTrace()');
  /* Ticked: everything shows again, and the choice is kept. */
  off.el("waits-check").on.change({ target: { checked: true } });
  assert.strictEqual(off.kept.get("hart-build-waits"), "1");
  assert.ok(off.html("instruments").includes("waiting included: 6 min 40 s") && off.html("instruments").includes("PR opened to merged") && off.html("trace-chart").includes('data-step="land"') && off.html("timeline-key").includes("Before the merge: waiting"));
  console.log("ok");
})().catch(e => { console.error(e); process.exit(1); });
