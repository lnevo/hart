// The top-row measures of www/admin/build-times.js: the median of the runs in the timeframe, its n and best run, the window before, the arrow (run: node admin_build_times_measures_test.js).
const assert = require("assert");
const path = require("path");

const NOW = Date.parse("2027-01-10T12:00:00Z");
const ago = d => new Date(NOW - d * 86400000).toISOString().replace(".000", "");
// Waits and a station's steps: 5 slow ones before the 7-day window, 6 fast ones inside it.
const early = [1, 2, 3, 4, 5].map(h => [ago(12 + h / 24), 100]);
const late = [6, 5, 4, 3, 2, 1].map(h => [ago(2 + h / 24), 20]);
// PR runs: the week before the window and the window. Full runs carry a slowest-shard point at the same time.
const fullBefore = [5, 4, 3, 2, 1].map(h => [ago(9 + h / 24), 400]);
const docsBefore = [2, 1].map(h => [ago(8 + h / 24), 120]);
const oldRuns = [[ago(21), 999], [ago(20), 999]];                             // before the first shard point: not split
const fullNow = [1, 2, 3, 4, 5, 6].map(d => [ago(d), 100 * d]);               // 100..600, median 350
const hourAgo = d => new Date(NOW - d * 86400000 - 3600000).toISOString().replace(".000", "");
const docsNow = [[hourAgo(1), 90], [hourAgo(2), 100], [hourAgo(3), 110]];
const feed = {
  built: ago(0),
  events: [],
  station_steps: { unit: { golden: early.concat(late) } },
  series: [
    { id: "waits", source: "local log", points: early.map(p => [p[0], 50, "land"]).concat(late.map(p => [p[0], 5, "land"]), late.map(p => [p[0], 900, "golden"])) },
    { id: "ci-pr", source: "CI", points: oldRuns.concat(fullBefore, docsBefore, fullNow, docsNow).sort((a, b) => a[0] < b[0] ? -1 : 1) },
    { id: "ci-pr-slowest-shard", source: "CI", points: fullBefore.concat(fullNow).map(p => [p[0], 200]) },
    { id: "ci-pr-queue-wait", source: "CI", points: [1, 2].map(d => [ago(d), 20]) },
    { id: "ci-main", source: "CI", // after #2935 a main point counts only when tagged "ran"
      points: [[ago(9), 380, "ran"], [ago(8), 380, "ran"], [ago(1), 280, "ran"], [ago(2), 300, "ran"], [ago(3), 260, "ran"], [ago(4), 50, "reused"]] },
    { id: "ready-total", source: "local log", points: [[ago(1), 600], [ago(2), 700], [ago(3), 800]] },
    { id: "ready-tests", source: "local log", points: [[ago(1), 100], [ago(2), 200, 5, 1], [ago(3), 300]] },
    { id: "ready-checks", source: "local log", points: [[ago(1), 60]] },
    // Five changes in the last 7 days, three passed first try; the week before none of five did.
    { id: "ready-attempts", source: "local log", points: [
      [ago(1), 60, "ok", 11, 1], [ago(2), 60, "ok", 12, 1], [ago(3), 60, "ok", 13, 1], [ago(3), 60, "failed", null, null],
      [ago(4), 60, "ok", 14, 2], [ago(5), 60, "ok", 15, 3], [ago(5), 60, "ok", 15, 4],
      [ago(8), 60, "ok", 1, 2], [ago(9), 60, "ok", 2, 2], [ago(9), 60, "ok", 3, 2], [ago(10), 60, "ok", 4, 3], [ago(11), 60, "ok", 5, 2]
    ] },
    { id: "ready-golden-build", source: "local log", points: [
      [ago(1), 90, "built"], [ago(2), null, "hit"], [ago(3), 110, "built"], [ago(4), null, "hit"], [ago(5), null, "hit"]
    ] },
    { id: "ci-pr-runs", source: "CI", points: [
      [ago(9), 100, "failure"], [ago(2), 100, "success"], [ago(1), 100, "failure"]
    ] }
  ]
};
global.window = {};
global.document = { readyState: "complete" };
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;

BT.ready.then(() => {
  // PR runs are split by path; the unsplit series is never handed out, and the runs before the first shard point join no figure.
  const sp = BT.prSplit();
  assert.strictEqual(BT.series("ci-pr"), null);
  assert.strictEqual(sp.unsplit.length, 2);
  assert.strictEqual(sp.full.length, 11);
  assert.strictEqual(sp.docs.length, 5);
  assert.strictEqual(BT.series("ci-pr-full").points.length, 11);

  assert.strictEqual(BT.range(), "24h");
  BT.setRange("7d");
  const m = Object.fromEntries(BT.measures(NOW).map(x => [x.id, x]));
  assert.deepStrictEqual(Object.keys(m), ["ci", "first", "checks", "where"]);

  // GitHub checks: median of the last 7 days by path, each with its n and best run, and the 7 days before.
  assert.strictEqual(m.checks.full.n, 6);
  assert.strictEqual(m.checks.full.median, 350);
  assert.deepStrictEqual(m.checks.full.best, { secs: 100, ts: ago(1) });
  assert.strictEqual(m.checks.main.n, 3);
  assert.strictEqual(m.checks.main.median, 280);
  assert.strictEqual(m.checks.docs.n, 3);
  assert.strictEqual(m.checks.fullWas.n, 5);
  assert.strictEqual(m.checks.fullWas.median, 400);
  assert.strictEqual(m.checks.docsWas.n, 2);
  assert.strictEqual(m.checks.mainWas.n, 2);      // main in the 7 days before
  assert.strictEqual(m.checks.unsplit, 2);
  assert.strictEqual(m.checks.shard.median, 200);
  assert.strictEqual(m.checks.queue.n, 2);

  // First-try pass rate: per change, the lowest attempt that reached pr ok. In the window: 3 of 5; the window before: 0 of 5.
  assert.strictEqual(m.first.now.n, 5);
  assert.strictEqual(m.first.now.rate, 0.6);
  assert.strictEqual(m.first.before.rate, 0);
  assert.strictEqual(m.first.trend, "up");

  // Make ready on the Mac: parts with their own n, the gate built in 2 of 5.
  assert.strictEqual(m.where.total.median, 700);
  assert.strictEqual(m.where.tests.n, 3);
  assert.strictEqual(m.where.gate.built, 2);
  assert.strictEqual(m.where.gate.secs.median, 100);
  assert.strictEqual(BT.wall(45), "45 s");
  assert.strictEqual(BT.wall(300), "5 min");

  // line(): the headquarters rows.
  const ln = {};
  BT.measures(NOW).forEach(x => { ln[x.id] = BT.line(x); });
  assert.deepStrictEqual(ln.ci, { label: "CI time", value: "full path 350 s · n 6", arrow: "" });
  assert.deepStrictEqual(ln.first, { label: "First-try pass", value: "60 % · n 5", arrow: "▲" });
  assert.deepStrictEqual(ln.checks, { label: "GitHub checks", value: "full path 350 s · n 6", arrow: "" });
  assert.deepStrictEqual(ln.where, { label: "Make ready", value: "whole run 700 s · n 3", arrow: "" });

  // The timeframe is the one window: nothing in it, nothing to say.
  assert.strictEqual(BT.range(), "7d");
  const pre = BT.measures(NOW + 60 * 86400000);
  pre.forEach(x => assert.strictEqual(x.enough, false));
  assert.deepStrictEqual(BT.line(pre[0]), { label: "CI time", value: "not recorded yet", arrow: "" });

  // outcomes(): failed PR runs in the timeframe (no path tag on a failed run, so one count).
  assert.deepStrictEqual(BT.outcomes(NOW), { ciRuns: 2, ciFailed: 1 });
  BT.setRange("all");
  assert.deepStrictEqual(BT.outcomes(NOW), { ciRuns: 3, ciFailed: 2 });
  assert.strictEqual(BT.measures(NOW).find(x => x.id === "checks").fullWas, null);
  BT.setRange("7d");

  // recorded(): series with a point in the range against those with none (the one "Not recorded yet" line).
  const r = BT.recorded(["ci-main", "panels-cold", "static-warm"], "30d", NOW);
  assert.deepStrictEqual(r.have, ["ci-main"]);
  assert.deepStrictEqual(r.missing, ["panels-cold", "static-warm"]);
  const all = BT.stat("waits", "all", NOW);
  assert.strictEqual(all.n, 17);
  assert.strictEqual(BT.span("waits", -Infinity, Infinity).n, 17);

  // figure(): one kind of a series, over the timeframe. steps(): a station's table.
  BT.setRange("all");
  const land = BT.figure("waits", "land");
  assert.deepStrictEqual([land.n, land.median], [11, 5]);
  assert.strictEqual(BT.figure("waits", "golden").n, 6);
  const u = BT.steps("unit", "all", NOW)[0];
  assert.deepStrictEqual([u.n, u.median], [11, 20]);
  console.log("ok");
});
