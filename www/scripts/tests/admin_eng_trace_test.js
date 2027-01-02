// The Speed page trace, the scripts in www/admin/eng/ (run: node admin_eng_trace_test.js).
// mergedToLive stops at the period's end; the "Takes longest" list leaves out the rows that are not steps before the merge.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
// the page's scripts, joined in the order it loads them
const dir = path.join(__dirname, "..", "..", "admin", "eng");
const html = "run-defs state answers periods trace stage-tasks details timeline compare start".split(" ").map(n => fs.readFileSync(path.join(dir, n + ".js"), "utf8")).join("\n");
const grab = name => {
  const start = html.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " is in the page");
  return html.slice(start, html.indexOf("\n}\n", start) + 3);
};
const day = 86400000, t0 = Date.parse("2026-12-01T00:00:00Z");
const pts = [[new Date(t0).toISOString(), 100], [new Date(t0 + day).toISOString(), 100]];
const ctx = {
  Date, Math,
  BT: { landMerges: () => [{ pr: 1, at: t0 - 600000 }, { pr: 2, at: t0 + day - 600000 }], series: id => id === "land-total" ? { points: [[new Date(t0 - 600000).toISOString(), 1], [new Date(t0 + day - 600000).toISOString(), 1]] } : id === "deploy-site" ? { points: pts } : null }
};
vm.createContext(ctx);
vm.runInContext(grab("mergedToLive"), ctx);
const site = (from, to) => ctx.mergedToLive(from, to)[0];
assert.strictEqual(site(t0 - day, t0 + day / 2).n, 1, "a closed period leaves out the later deploy");
assert.strictEqual(site(t0 - day, Infinity).n, 2, "the current period counts both");
assert.ok(/const timed = rows\.filter\([^\n]*!r\.side && !r\.out && r\.step !== "land"\)/.test(html), "Takes longest skips side, out and landing rows");
assert.ok(/side: !!s\.side, out: !!s\.out/.test(html), "period rows carry out");
assert.ok(/gh\.x\.n < 20 \|\| \(wx && gh\.x\.n < wx\.n \/ 10\)/.test(html), "few cold runs note");
const named = html.match(/const reviewName = \(\) => \{[\s\S]*?\n\};/)[0], days = html.match(/const dayLabel = [^\n]*/)[0];
const review = points => vm.runInNewContext(`const STATION_SERIES = { review: "r" };\n${days}\n${named}\nreviewName()`, { Date, Math, BT: { series: () => points && { points } } });
assert.strictEqual(review([["2026-12-23T01:55:25Z", 80], ["2026-12-21T23:39:32Z", 68]]), "Review (recorded to 23 Dec)", "the figure says up to which day it counts");
assert.strictEqual(review(null), "Review", "no series, no day");
assert.strictEqual((html.match(/reviewName\(\)/g) || []).length, 2, "the stop list and the chart row both use it");
/* The stacked chart: the parts of one day, none counted twice. */
const at = h => new Date(t0 + h * 3600000).toISOString();
const by = {
  "ready-checks": [[at(1), 30]], "ready-tests": [[at(1), 20]], "ready-total": [[at(1), 60]],
  landing: [[at(2), 400, 1, { before_push: 100, push: 5, plan: 10, group: 80, gate: 5, merge: 200 }]],
  /* The day before has no landing record: its request checks come from its check runs. */
  "ci-pr-full": [[at(-23), 90], [at(3), 999]], "ci-pr-queue-wait": [[at(-23), 4]]
};
const chart = vm.createContext({ state: { waits: true }, HAS_WAITS: "includes waiting", Date, Math, Map, Set, Array, Object, DAY_MS: day, bucketOf: t => Math.floor(t / day) * day,
  BT: { WORK_PARTS: ["plan", "group", "gate"], series: id => by[id] && { points: by[id] }, spread: v => (v.length ? { n: v.length, median: v[0] } : null) },
  buckets: id => (by[id] || []).map(p => ({ day: t0, n: 1, median: p[1] })) });
vm.runInContext(grab("prRuns"), chart);
vm.runInContext(html.match(/const STACK = [\s\S]*?\];\nconst CHECK_PARTS = [^\n]*/)[0].replace(/const /g, "var ") + "\n" + grab("stackDays"), chart);
const got = chart.stackDays(t0, t0 + day)[0];
assert.strictEqual(got.stages.github.median + got.stages.fixes.median + got.stages.waiting.median, 400, "the merge is its checks and the time around them, once each");
assert.deepStrictEqual([got.stages.fixes.median, got.stages.waiting.median], [100, 200], "earlier tries and fixes, then the wait after the checks");
const before = chart.stackDays(t0 - day, t0 + day)[0];
assert.deepStrictEqual([before.stages.github.median, before.stages.fixes, before.stages.waiting], [90, undefined, undefined], "no landing record: the day's check runs, and no merge parts");
assert.strictEqual(got.stages.github.median, 100, "the request's checks are the merge's check parts");
assert.strictEqual(got.stages.push.median, 10, "send is the Mac's whole run less its checks and comparison");
assert.strictEqual(got.stages.main, undefined, "a stage with no run is left out, not 0");
chart.state.waits = false;
const off = chart.stackDays(t0, t0 + day)[0];
assert.deepStrictEqual([off.stages.github.median, off.stages.fixes, off.stages.waiting], [95, undefined, undefined], "waiting left out: GitHub's working parts and no waiting segments");
assert.strictEqual(chart.stackDays(t0 - day, t0 + day)[0].stages.github.median, 86, "waiting left out: a check run less its wait for a GitHub computer");
console.log("ok");
