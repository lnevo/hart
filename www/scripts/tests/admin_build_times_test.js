// The compare view of www/admin/build-times.js (run: node admin_build_times_test.js).
const assert = require("assert");
const path = require("path");

const MERGE = "2026-12-18T12:00:00Z";
const day = d => "2026-12-" + String(d).padStart(2, "0") + "T10:00:00Z";
const feed = {
  built: "2026-12-19T12:00:00Z",
  events: [
    { ts: MERGE, pr: 2782, label: "#2782 CI cache fix", affects: "CI" },
    { ts: "2026-12-19T00:00:00Z", pr: 9001, label: "#9001 test counts recorded", affects: "local log" }
  ],
  series: [
    // Seven runs before the change with no test counts, eight after it with counts and a load.
    { id: "ready-tests", label: "make ready tests step (changed tests, repeat-red, golden gate; Mac)", source: "local log", scope: "affected",
      points: [10, 11, 12, 13, 14, 15, 16].map(d => [day(d), 70 + d])
        .concat([[day(19), 300, 10, 1.5], [day(19), 330, 11, 2.5], [day(19), 360, 12, 3.5], [day(19), 390, 13, 4.5], [day(19), 420, 14, 5.5]]) },
    { id: "ci-pr", label: "PR checks", source: "CI",
      points: [10, 11, 12, 13, 14, 15].map(d => [day(d), 366]).concat([16, 19, 19, 19, 19, 19].map(d => [day(d), 240])) },
    // The shard points mark the full path; ci-pr itself is never read, only ci-pr-full made from it.
    { id: "ci-pr-slowest-shard", label: "shard", source: "CI",
      points: [10, 11, 12, 13, 14, 15].map(d => [day(d), 200]).concat([16, 19, 19, 19, 19, 19].map(d => [day(d), 150])) },
    { id: "ready-checks", label: "Local checks", source: "local log", points: [[day(10), 5], [day(19), 6]] }
  ]
};
global.window = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;
const row = (id, a, b) => BT.compare([id], a, b)[0];

BT.ready.then(() => {
  // A CI change cannot move a local series: before and after it are not comparable, with no change figures.
  let r = row("ready-tests", "before:2782", "after:2782");
  assert.strictEqual(r.delta, null);
  assert.strictEqual(r.pct, null);
  assert.match(r.reason, /#2782 is a CI change/);
  r = row("ready-checks", "before:2782", "after:2782");
  assert.match(r.reason, /CI change/);

  // The CI series it can affect is compared in seconds, as a change.
  assert.strictEqual(BT.series("ci-pr"), null);
  r = row("ci-pr-full", "before:2782", "after:2782");
  assert.strictEqual(r.reason, "");
  assert.strictEqual(r.delta, 240 - 366);
  assert.ok(r.pct < 0);

  // An affected-tests series is compared per test: ranges with no test counts, or fewer than MIN_N, are not comparable.
  assert.match(row("ready-tests", "before:9001", "after:9001").reason, /no test counts recorded in the first range/);
  r = row("ready-tests", "after:9001", "after:9001");
  assert.strictEqual(r.perTest, true);
  assert.strictEqual(r.b.nPerTest, 5);
  assert.strictEqual(r.b.perTest, 30);
  assert.strictEqual(r.b.load, 3.5);
  assert.strictEqual(r.delta, 0);

  // Fewer than MIN_N samples is not comparable even for an ordinary series.
  r = row("ready-checks", "before:9001", "after:9001");
  assert.match(r.reason, new RegExp("fewer than " + BT.MIN_N));
  assert.strictEqual(r.pct, null);
  console.log("ok");
});
