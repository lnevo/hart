// BT.prJourneys: first try to merged counts from the PR's first make ready, failed tries and waits included (run: node admin_build_times_journey_test.js).
const assert = require("assert");
const path = require("path");

const feed = {
  built: "2026-12-22T12:00:00Z",
  events: [],
  series: [
    // PR 10: first try fails at 10:00 (no PR on it), passes 10:27 after a 5-minute wait (net 60 s), merges 10:47.
    // PR 11: one try, started 11:00, merged 11:10. PR 12: older rows, no first value: left out and counted.
    { id: "ready-attempts", source: "local log", points: [
      ["2026-12-22T10:02:00Z", 120, "failed", null, null, null],
      ["2026-12-22T10:27:00Z", 60, "ok", 10, 2, "2026-12-22T10:00:00Z"],
      ["2026-12-22T11:05:00Z", 300, "ok", 11, 1, "2026-12-22T11:00:00Z"],
      ["2026-12-22T11:55:00Z", 50, "ok", 12, 1],
      ["2026-12-22T19:55:00Z", 50, "ok", 13, 1, "2026-12-22T19:50:00Z"]
    ] },
    { id: "land-total", source: "local log", points: [
      ["2026-12-22T10:47:00Z", 60, 10], ["2026-12-22T11:10:00Z", 60, 11], ["2026-12-22T12:00:00Z", 60, 12],
      // PR 13: land ended 20:10 after 300 s of post-merge (merge 20:05); two land-total points for it (same end, other seconds).
      ["2026-12-22T20:10:00Z", 584, 13], ["2026-12-22T20:10:00Z", 1218, 13]
    ] },
    { id: "land-post-merge", source: "local log", points: [["2026-12-22T20:10:00Z", 300, 13]] }
  ]
};
global.window = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;

BT.ready.then(() => {
  const j = BT.prJourneys(-Infinity, Infinity);
  assert.deepStrictEqual(j.rows.map(r => [r.pr, r.secs, r.tries]), [[10, 47 * 60, null], [11, 10 * 60, null], [13, 15 * 60, 1]]);
  assert.strictEqual(j.skipped, 1);
  // Tries before the 12-22 18:36Z change counted pushes, so PRs 10 and 11 carry none; PR 13 is one row, merged 20:05.
  assert.strictEqual(BT.landMerges().filter(m => m.pr === 13).length, 1);
  assert.strictEqual(BT.landMerges().find(m => m.pr === 13).at, Date.parse("2026-12-22T20:05:00Z"));
  // A window keeps the merges inside it only.
  assert.strictEqual(BT.prJourneys(Date.parse("2026-12-22T11:00:00Z"), Infinity).rows.length, 2);
  console.log("ok");
});
