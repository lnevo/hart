// The cut list of www/admin/build-times.js: each figure counts only the runs since its series' latest change (run: node admin_build_times_cuts_test.js).
const assert = require("assert");
const path = require("path");

const NOW = Date.parse("2026-12-22T12:00:00Z");
// ready-total: 5 slow runs before #3027 (03:14:48Z), 6 fast after. ready-golden has no cut: all 11 count.
const before = [1, 2, 3, 4, 5].map(h => ["2026-12-21T" + String(10 + h).padStart(2, "0") + ":00:00Z", 100]);
const after = [4, 5, 6, 7, 8, 9].map(h => ["2026-12-22T0" + h + ":00:00Z", 20]);
const feed = {
  built: "2026-12-22T12:00:00Z",
  events: [],
  station_steps: { unit: { golden: before.concat(after).map(p => [p[0], p[1]]) } },
  series: [
    { id: "ready-total", source: "local log", points: before.concat(after) },
    { id: "ready-golden", source: "local log", points: before.concat(after) },
    { id: "waits", source: "local log", points: before.map(p => [p[0], 50, "land"]).concat(after.map(p => [p[0], 5, "land"]), after.map(p => [p[0], 900, "golden"])) }
  ]
};
global.window = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;

BT.ready.then(() => {
  // The newest row of a series at a time is its cut; none before it merged; a series with no row has no cut.
  assert.strictEqual(BT.cutFor("ready-total", null, NOW).pr, 3027);
  assert.strictEqual(BT.cutFor("ready-total", null, Date.parse("2026-12-22T03:00:00Z")), null);
  assert.strictEqual(BT.cutFor("ready-golden", null, NOW), null);
  assert.strictEqual(BT.cutFor("waits", "land", NOW).pr, 2958);
  assert.strictEqual(BT.cutFor("waits", "golden", NOW), null);

  // stat(): all-range median counts only the runs since the cut, and says which change.
  const s = BT.stat("ready-total", "all", NOW);
  assert.deepStrictEqual([s.n, s.median, s.since], [6, 20, 3027]);
  assert.strictEqual(BT.stat("ready-total", "all", NOW, false).n, 11);   // false: the whole history
  assert.strictEqual(BT.stat("ready-golden", "all", NOW).n, 11);
  assert.strictEqual(BT.stat("ready-golden", "all", NOW).since, null);

  // figure(): one kind of a series; the other kinds keep their own start.
  const land = BT.figure("waits", "land", NOW);
  assert.deepStrictEqual([land.n, land.median, land.since], [6, 5, 2958]);
  assert.strictEqual(BT.figure("waits", "golden", NOW).n, 6);
  assert.strictEqual(BT.figure("waits", "golden", NOW).since, null);

  // steps(): a station's table has its own cut.
  const u = BT.steps("unit", "all", NOW)[0];
  assert.deepStrictEqual([u.n, u.median, u.since], [6, 20, 3027]);

  // The measures say which change each figure counts from, and the whole history stays reachable through span().
  const w = BT.measures(NOW).find(m => m.id === "where");
  assert.deepStrictEqual([w.total.n, w.total.median, w.total.since], [6, 20, 3027]);
  assert.strictEqual(BT.span("ready-total", -Infinity, Infinity).n, 11);
  assert.ok(BT.tile(w).lines[0].includes("since #3027"));
  console.log("ok");
});
