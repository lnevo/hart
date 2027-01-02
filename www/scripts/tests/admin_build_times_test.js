// The fixed comparisons of www/admin/build-times.js (run: node admin_build_times_test.js).
const assert = require("assert");
const path = require("path");

const at = (d, h) => "2026-12-" + String(d).padStart(2, "0") + "T" + String(h).padStart(2, "0") + ":00:00Z";
// PR runs: five on 8 Dec (366 s), five on 16 Dec (240 s). The shard points mark the full path.
const before = [1, 2, 3, 4, 5].map(h => [at(8, h), 366]), after = [1, 2, 3, 4, 5].map(h => [at(16, h), 240]);
const feed = {
  built: "2026-12-21T12:00:00Z",
  events: [],
  series: [
    { id: "ci-pr", label: "PR checks", source: "CI", points: before.concat(after) },
    { id: "ci-pr-slowest-shard", label: "shard", source: "CI", points: before.concat(after).map(p => [p[0], 200]) },
    // main: one baseline push after #2935 is untagged and left out, one tagged "ran" is kept
    { id: "ci-main", label: "main", source: "CI", points: before.concat([[at(21, 15), 50], [at(21, 16), 280, "ran"]]) },
    { id: "ready-checks", label: "Local checks", source: "local log", points: [[at(20, 8), 60], [at(21, 8), 60], [at(21, 20), 14]] },
    { id: "golden-step-site", label: "site", source: "local log", points: [[at(24, 9), 150, "mac"], [at(24, 10), 170, "mac"]] }
  ]
};
global.window = {};
global.document = { readyState: "complete" };
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;

BT.ready.then(() => {
  // The unsplit PR series is never handed out; the path series is read.
  assert.strictEqual(BT.series("ci-pr"), null);
  assert.strictEqual(BT.series("ci-pr-full").points.length, 10);

  // Main stops at #2935 unless a push is tagged "ran".
  assert.strictEqual(BT.mainStopped(), true);
  assert.strictEqual(BT.series("ci-main").points.length, 6);
  assert.strictEqual(BT.series("ci-main-all").points.length, 6);

  BT.setRange("7d");
  const all = BT.comparisons(Date.parse("2026-12-22T00:00:00Z"));
  assert.deepStrictEqual(all.map(c => c.id), ["base-now", "peak-now", "2607", "2782", "2958", "2941"]);

  // Each side is one window of one population, a median with its n.
  const row = all[0].rows[0];
  assert.strictEqual(row.a.median, 366);
  assert.strictEqual(row.a.n, 5);
  assert.strictEqual(row.b.median, 240);  // the "now" side is the chosen timeframe (7 days: the 16 Dec runs)
  BT.setRange("24h");
  assert.strictEqual(BT.comparisons(Date.parse("2026-12-22T00:00:00Z"))[0].rows[0].b, null);
  BT.setRange("nonsense");
  assert.strictEqual(BT.range(), "24h");
  assert.strictEqual(BT.span("ci-pr-full", Date.parse(at(16, 0)), Date.parse(at(17, 0))).median, 240);

  // The main row carries the note that it stops at #2935.
  assert.match(all[0].rows[1].note, /#2935/);
  assert.strictEqual(all[0].rows[0].note, "");

  // The #2958 comparison reads the checks step on each side of it.
  const mac = all[4].rows[0];
  assert.strictEqual(mac.a.median, 60);
  assert.strictEqual(mac.b.median, 14);

  // Lane T6a: a row per golden gate build step, in build order; a step with no point is empty, not left out.
  const gold = BT.goldenSteps("all", Date.parse("2026-12-25T00:00:00Z"));
  assert.deepStrictEqual(gold.map(g => g.step), ["publications", "site-data", "site", "wiring-deck", "lcos-signal-plan", "card-template"]);
  assert.deepStrictEqual(gold[2], { id: "golden-step-site", step: "site", label: "Building the full site", median: 160, low: 150, high: 170, n: 2 });
  assert.deepStrictEqual(gold[0], { id: "golden-step-publications", step: "publications", label: "Building the publications", median: null, low: null, high: null, n: 0 });

  // Quartiles and a wait kind.
  assert.deepStrictEqual(BT.spread([1, 2, 3, 4]), { n: 4, median: 2.5, q1: 1, q3: 3, p90: 4, low: 1, high: 4 });
  console.log("ok");
});
