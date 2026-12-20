// The GM duty board's ARRIVED merge rows carry their project, www/admin/index.html hartBoardRows (run: node admin_board_merge_stripe_test.js).
// The page function is cut out of the HTML and run with stubs; the stripe slot is board-window.js projectSlot.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const W = require(path.join(__dirname, "..", "..", "admin", "board-window.js"));
const html = fs.readFileSync(path.join(__dirname, "..", "..", "admin", "index.html"), "utf8");
const grab = name => {
  const start = html.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " is in the page");
  const end = html.indexOf("\n}\n", start);
  return html.slice(start, end + 3);
};
const ctx = {
  window: { HARTAlerts: { alertRows: () => [], graceMinutes: () => 30 } },
  HartBuildTimes: { rows: () => [] },
  hartBuildTime: x => String(x)
};
vm.createContext(ctx);
vm.runInContext(["hartClock", "hartSameDay", "hartBoardItem", "hartSpanLabel", "hartDueLabel", "hartLaneInstant", "hartBoardRows"].map(grab).join("\n"), ctx);

const built = "2026-12-19T19:00:00-05:00";
const work = {
  ok: true,
  data: {
    built,
    projects: [{ id: "headquarters", title: "Headquarters", status: "running", lanes: [{ id: "T1", status: "running", eta: "19:45", started: "2026-12-19T17:00:00-05:00" }] }],
    merged: [
      { number: 2820, title: "T1 merged", at: "2026-12-19T18:00:00-05:00", project: "headquarters" },
      { number: 2821, title: "One-off merge", at: "2026-12-19T18:10:00-05:00", project: "one-off-hq-t17" },
      { number: 2822, title: "No lane line", at: "2026-12-19T18:20:00-05:00" }
    ]
  }
};
const rows = ctx.hartBoardRows(work, null, null, Date.parse(built));
const merge = n => rows.find(r => r.id === "arrive-merge-" + n);
assert.strictEqual(merge(2820).project, "headquarters");
assert.strictEqual(merge(2821).project, "one-off-hq-t17");
assert.strictEqual(merge(2822).project, "", "no Lane line, no stripe");
const lane = rows.find(r => r.project === "headquarters" && r.type !== "merge");
assert.ok(lane, "the open lane is on the board");
assert.strictEqual(W.projectSlot(merge(2820).project), W.projectSlot(lane.project), "same project, same stripe slot");
console.log("ok");
