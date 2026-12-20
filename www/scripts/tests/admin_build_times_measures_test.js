// The top-row measures of www/admin/build-times.js: p90, the prior window, "not enough" (run: node admin_build_times_measures_test.js).
const assert = require("assert");
const path = require("path");

const NOW = Date.parse("2026-12-19T12:00:00Z");
const ago = d => new Date(NOW - d * 86400000).toISOString().replace(".000", "");
const wall = [1, 2, 3, 4, 5, 6].map((d, i) => [ago(d), 100 * (i + 1)])           // 100..600 in the last 7 days
  .concat([8, 9, 10, 11, 12].map(d => [ago(d), 100]));                              // 100 s the 7 days before
const feed = {
  built: ago(0),
  events: [],
  series: [
    { id: "ci-pr-wall", source: "CI", points: wall },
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
    { id: "land-time", source: "local log", points: [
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

  // Time to land counts landed changes only; 3 samples is not enough.
  assert.strictEqual(m.land.now.n, 3);
  assert.strictEqual(m.land.enough, false);
  assert.strictEqual(m.land.trend, "");

  // First-try rate: per change, the lowest attempt that reached pr ok. 3 of 5 now, 0 of 5 before.
  assert.strictEqual(m.first.enough, true);
  assert.strictEqual(m.first.now.n, 5);
  assert.strictEqual(m.first.now.rate, 0.6);
  assert.strictEqual(m.first.before.rate, 0);
  assert.strictEqual(m.first.trend, "up");

  // PR checks: p90 up from 100 to 600, with the slowest shard (5 samples) and queue wait (2 samples).
  assert.strictEqual(m.checks.enough, true);
  assert.strictEqual(m.checks.trend, "up");
  assert.strictEqual(m.checks.shard.median, 200);
  assert.strictEqual(m.checks.queue.n, 2);

  // Golden build rate: 2 of 5 built, and the seconds of those that did; no gates the week before, so no arrow.
  assert.strictEqual(m.golden.now.rate, 0.4);
  assert.strictEqual(m.golden.now.secs.median, 100);
  assert.strictEqual(m.golden.before, null);
  assert.strictEqual(m.golden.trend, "");

  // The outcomes the card dropped: stopped lands by cause.
  const o = BT.outcomes(NOW);
  assert.strictEqual(o.stopped, 1);
  assert.deepStrictEqual(o.causes, { conflict: 1 });
  assert.strictEqual(o.lands, 4);
  // tile(): the text both pages draw. Not enough says so; an enough measure carries the headline, the caveat and the arrow.
  const t = {};
  BT.measures(NOW).forEach(x => { t[x.id] = BT.tile(x); });
  assert.strictEqual(t.land.main, "not enough");
  assert.deepStrictEqual(t.land.lines, ["n=3 in 7 days; needs 5"]);
  assert.strictEqual(t.land.trend, "");
  assert.strictEqual(t.first.main, "60 %");
  assert.ok(t.first.lines.some(l => l.indexOf("abandoned ones are not recorded yet") >= 0));
  assert.strictEqual(t.first.trend, "▲ up vs 7 days before (was 0 %)");
  assert.strictEqual(t.checks.main, "6 min");
  assert.ok(t.checks.lines.some(l => l.indexOf("queue wait not recorded") >= 0 || l.indexOf("queue wait median") >= 0));
  assert.strictEqual(t.golden.main, "40 % built");
  assert.strictEqual(BT.wall(45), "45 s");
  assert.strictEqual(BT.wall(300), "5 min");

  // line(): the headquarters rows. Not enough says so; an enough measure reads "median · p90" with the arrow on the median.
  const ln = {};
  BT.measures(NOW).forEach(x => { ln[x.id] = BT.line(x); });
  assert.deepStrictEqual(ln.land, { label: "Time to land", value: "not enough", arrow: "" });
  assert.deepStrictEqual(ln.first, { label: "First-try pass rate", value: "60 %", arrow: "▲" });
  assert.deepStrictEqual(ln.checks, { label: "PR checks", value: "6 min · p90 10 min", arrow: "▲" });
  assert.strictEqual(ln.golden.value, "40 % built");

  // recorded(): series with a point in the range against those with none (the one "Not recorded yet" line).
  const r = BT.recorded(["ci-pr-wall", "panels-cold", "static-warm"], "30d", NOW);
  assert.deepStrictEqual(r.have, ["ci-pr-wall"]);
  assert.deepStrictEqual(r.missing, ["panels-cold", "static-warm"]);
  console.log("ok");
});
