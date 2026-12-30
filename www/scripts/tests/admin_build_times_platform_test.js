// The platform filter of www/admin/build-times.js (run: node admin_build_times_platform_test.js).
const assert = require("assert");
const path = require("path");

const at = h => "2026-12-21T" + String(h).padStart(2, "0") + ":00:00Z";
// ready-total: two Mac points, one Windows point, one with no host. panels-warm: Mac only.
const feed = {
  built: "2026-12-22T00:00:00Z",
  events: [],
  series: [
    { id: "ready-total", label: "Make ready", source: "local log", points: [[at(1), 100, "mac"], [at(2), 120, "mac"], [at(3), 300, "windows"], [at(4), 500]] },
    { id: "panels-warm", label: "Panels", source: "local log", points: [[at(1), 60, "mac"]] }
  ]
};
global.window = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(feed) });
require(path.join(__dirname, "..", "..", "admin", "build-times.js"));
const BT = global.window.HartBuildTimes;

BT.ready.then(() => {
  // Default is All: today's view, every point.
  assert.strictEqual(BT.platform(), "all");
  assert.strictEqual(BT.series("ready-total").points.length, 4);

  // One platform shows only its own points; nothing is converted or combined.
  BT.setPlatform("mac");
  assert.deepStrictEqual(BT.series("ready-total").points.map(p => p[1]), [100, 120]);
  BT.setPlatform("windows");
  assert.deepStrictEqual(BT.series("ready-total").points.map(p => p[1]), [300]);

  // A series with nothing on the platform is empty, never zero, and says so.
  assert.strictEqual(BT.series("panels-warm").points.length, 0);
  assert.strictEqual(BT.stat("panels-warm", "all"), null);
  assert.strictEqual(BT.noData(true), "no data on Windows");
  BT.setPlatform("cloud");
  assert.strictEqual(BT.series("ready-total").points.length, 0);
  assert.strictEqual(BT.noData(), "no data on Cloud");

  // An unknown choice falls back to All.
  BT.setPlatform("amiga");
  assert.strictEqual(BT.platform(), "all");
  assert.strictEqual(BT.noData(true), "not recorded in this time span");
  console.log("ok");
});
