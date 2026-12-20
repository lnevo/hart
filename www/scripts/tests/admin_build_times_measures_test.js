// The top-row measures of www/admin/build-times.js: the average of the latest 5 since the clean start, its n, the 5 before, the arrow (run: node admin_build_times_measures_test.js).
const assert = require("assert");
const path = require("path");

const NOW = Date.parse("2027-01-10T12:00:00Z");
const ago = d => new Date(NOW - d * 86400000).toISOString().replace(".000", "");
const wall = [1, 2, 3, 4, 5, 6].map((d, i) => [ago(d), 100 * (i + 1)])           // 100..600 in the last 7 days
  .concat([8, 9, 10, 11, 12].map(d => [ago(d), 100]));                              // 100 s the 7 days before
const feed = {
  built: ago(0),
  events: [],
  series: [
    { id: "ci-pr-wall", source: "CI", points: wall.concat([["2026-12-19T10:00:00Z", 99999], ["2026-12-20T10:00:00Z", 60], ["2026-12-21T10:00:00Z", 80]]) },
    { id: "ci-pr-slowest-shard", source: "CI", points: [1, 2, 3, 4, 5].map(d => [ago(d), 200]) },
    { id: "ci-pr-queue-wait", source: "CI", points: [1, 2].map(d => [ago(d), 20]) },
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
      ["2026-12-19T10:00:00Z", 100, "failure"], ["2026-12-20T10:00:00Z", 100, "success"], ["2026-12-21T10:00:00Z", 100, "failure"]
    ] },
    { id: "land-time", source: "local log", points: [
      // Before CLEAN_START (2026-12-20T07:13:16Z): must not count anywhere.
      ["2026-12-19T10:00:00Z", 9000, "ok", 1, ""], ["2026-12-19T11:00:00Z", 100, "failed", 2, "conflict"],
      ["2026-12-20T10:00:00Z", 300, "ok", 3, ""], ["2026-12-21T10:00:00Z", 500, "failed", 4, "ci-red"],
      [ago(1), 600, "ok", 11, ""], [ago(2), 1200, "ok", 12, ""], [ago(3), null, "failed", 13, "conflict"], [ago(4), 1800, "ok", 14, ""]
    ] }
  ]
};
global.window = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;

BT.ready.then(() => {
  // stat() gains the nearest-rank p90 and the window of equal length before it.
  const s = BT.stat("ci-pr-wall", "7d", NOW);
  assert.strictEqual(s.n, 6);
  assert.strictEqual(s.median, 350);
  assert.strictEqual(s.p90, 600);
  assert.strictEqual(s.prior.n, 5);
  assert.strictEqual(s.prior.median, 100);
  assert.strictEqual(s.prior.p90, 100);
  assert.strictEqual(BT.stat("ci-pr-wall", "all", NOW).prior, null);

  const m = Object.fromEntries(BT.measures(NOW).map(x => [x.id, x]));
  assert.deepStrictEqual(Object.keys(m), ["land", "first", "checks", "golden"]);

  // Time to land counts landed changes only; 4 samples show their average with n=4 and no arrow.
  assert.strictEqual(m.land.now.n, 4);   // 3 in the last week and one on 20 Dec; the land of 19 Dec 10:00 is before the clean start
  assert.strictEqual(m.land.now.mean, 975);
  assert.strictEqual(m.land.enough, true);
  assert.strictEqual(m.land.before, null);
  assert.strictEqual(m.land.trend, "");

  // First-try pass rate: per change, the lowest attempt that reached pr ok. The latest 5 changes: 3 of 5; the 5 before: 0 of 5.
  assert.strictEqual(m.first.now.n, 5);
  assert.strictEqual(m.first.now.rate, 0.6);
  assert.strictEqual(m.first.before.rate, 0);
  assert.strictEqual(m.first.trend, "up");

  // PR checks: the average of the latest 5 (100..500 = 300 s) against 200 s before; the slowest shard (5 samples) and queue wait (2).
  assert.strictEqual(m.checks.now.n, 5);
  assert.strictEqual(m.checks.now.mean, 300);
  assert.strictEqual(m.checks.trend, "up");
  assert.strictEqual(m.checks.shard.median, 200);
  assert.strictEqual(m.checks.queue.n, 2);

  // Golden build rate: 2 of 5 built, and the seconds of those that did; nothing before them, so no arrow.
  assert.strictEqual(m.golden.now.rate, 0.4);
  assert.strictEqual(m.golden.now.secs.median, 100);
  assert.strictEqual(m.golden.before, null);
  assert.strictEqual(m.golden.trend, "");

  // The outcomes the card dropped: stopped lands by cause.
  const o = BT.outcomes(NOW);
  assert.strictEqual(o.stopped, 1);
  assert.deepStrictEqual(o.causes, { conflict: 1 });
  assert.strictEqual(o.lands, 4);
  // tile(): the text both pages draw. The headline is the average of the latest 5 with its n; the lines carry the caveat, the arrow the 5 before.
  const t = {};
  BT.measures(NOW).forEach(x => { t[x.id] = BT.tile(x); });
  assert.strictEqual(t.land.main, "16 min");
  assert.deepStrictEqual(t.land.lines, ["avg of 4 · median 15 min, p90 30 min"]);
  assert.strictEqual(t.land.trend, "");
  assert.strictEqual(t.first.main, "60 %");
  assert.ok(t.first.lines.includes("avg of 5 changes"));
  assert.ok(t.first.lines.some(l => l.indexOf("abandoned ones are not recorded yet") >= 0));
  assert.strictEqual(t.first.trend, "▲ up vs 5 before (was 0 %)");
  assert.strictEqual(t.checks.main, "5 min");
  assert.ok(t.checks.lines.some(l => l === "slowest shard avg 3 min of 5"));
  assert.ok(t.checks.lines.some(l => l === "queue wait avg 20 s of 2"));
  assert.strictEqual(t.checks.trend, "▲ up vs 5 before (was avg 3 min)");
  assert.strictEqual(t.golden.main, "40 % built");
  assert.ok(t.golden.lines.includes("avg of 5 gates"));
  assert.strictEqual(BT.wall(45), "45 s");
  assert.strictEqual(BT.wall(300), "5 min");

  // line(): the headquarters rows read "average · avg of n", with the arrow on the average, or "no data yet".
  const ln = {};
  BT.measures(NOW).forEach(x => { ln[x.id] = BT.line(x); });
  assert.deepStrictEqual(ln.land, { label: "Time to land", value: "16 min · avg of 4", arrow: "" });
  assert.deepStrictEqual(ln.first, { label: "First-try pass rate", value: "60 % · avg of 5", arrow: "▲" });
  assert.deepStrictEqual(ln.checks, { label: "PR checks", value: "5 min · avg of 5", arrow: "▲" });
  assert.strictEqual(ln.golden.value, "40 % built · avg of 5");

  // Clean start: points before BT.CLEAN_START are ignored, and a measure with none left says so.
  assert.strictEqual(BT.CLEAN_START, "2026-12-20T07:13:16Z");
  const early = Date.parse("2026-12-20T08:00:00Z");
  const pre = BT.measures(Date.parse("2026-12-20T07:00:00Z"));
  pre.forEach(x => assert.strictEqual(x.now, null));
  assert.strictEqual(BT.tile(pre[0]).main, "no data yet");
  assert.deepStrictEqual(BT.line(pre[0]), { label: "Time to land", value: "no data yet", arrow: "" });
  assert.ok(early > Date.parse(BT.CLEAN_START));
  assert.strictEqual(BT.CLEAN_LABEL, "20 Dec");
  assert.strictEqual(BT.SAMPLE, 5);

  // Points on both sides of the clean start: only the later ones count, in measures() and outcomes(), and a thin tile is flagged.
  const AFTER = Date.parse("2026-12-22T00:00:00Z");
  const c = Object.fromEntries(BT.measures(AFTER).map(x => [x.id, x]));
  assert.strictEqual(c.land.now.n, 1);                // the 9000 s land of 19 Dec 10:00 is before the clean start
  assert.strictEqual(c.land.now.mean, 300);
  assert.strictEqual(c.land.thin, true);
  assert.strictEqual(c.checks.now.n, 2);              // 99999 s before the clean start is out
  assert.strictEqual(c.checks.now.mean, 70);
  assert.strictEqual(m.checks.thin, false);
  const oc = BT.outcomes(AFTER);                      // the 7 days reach back before the clean start; the window does not
  assert.deepStrictEqual([oc.ciRuns, oc.ciFailed, oc.lands, oc.stopped], [2, 1, 2, 1]);
  assert.deepStrictEqual(oc.causes, { "ci-red": 1 });

  // recorded(): series with a point in the range against those with none (the one "Not recorded yet" line).
  const r = BT.recorded(["ci-pr-wall", "panels-cold", "static-warm"], "30d", NOW);
  assert.deepStrictEqual(r.have, ["ci-pr-wall"]);
  assert.deepStrictEqual(r.missing, ["panels-cold", "static-warm"]);
  console.log("ok");
});
