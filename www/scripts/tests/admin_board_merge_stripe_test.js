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
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "..", "admin", "admin-wire.js"), "utf8"), ctx);
vm.runInContext(["hartClock", "hartSameDay", "hartBoardItem", "hartBoardId", "hartSpanLabel", "hartDueLabel", "hartBoardRows"].map(grab).join("\n"), ctx);

const built = "2026-12-19T19:00:00";
const work = {
  ok: true,
  data: {
    built,
    projects: [{ id: "headquarters", title: "Headquarters", status: "running", lanes: [{ id: "T1", status: "running", eta: "19:45", started: "2026-12-19T17:00:00" }] }],
    merged: [
      { number: 2820, title: "T1 merged", at: "2026-12-19T18:00:00", project: "headquarters" },
      { number: 2821, title: "One-off merge", at: "2026-12-19T18:10:00", project: "one-off-hq-t17" },
      { number: 2822, title: "No lane line", at: "2026-12-19T18:20:00" }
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
// A late lane stays on the board with who is on it; data without `who` shows the project alone, as before.
const lateWork = who => ({ ok: true, data: { built, projects: [{ id: "p", title: "Proj", status: "running", lanes: [{ id: "T1", status: "running", eta_at: "2026-12-19T18:48:00", who }] }] } });
const lateRow = who => ctx.hartBoardRows(lateWork(who), null, null, Date.parse(built)).find(r => r.type === "late");
assert.deepStrictEqual([lateRow("Codex").item, lateRow("Codex").value], ["PROJ · T1 · CODEX", "LATE BY 12 MIN"]);
assert.deepStrictEqual([lateRow(undefined).item, lateRow(undefined).value], ["PROJ", "LATE BY 12 MIN"]);
// A lane with no ETA that started on another day names the day, and a hyphen in its id does not break.
const early = { ok: true, data: { built, projects: [{ id: "p", title: "Proj", status: "running", lanes: [{ id: "A-2", status: "running", started: "2026-12-18T14:00:00", who: "Codex" }] }] } };
const startedRow = ctx.hartBoardRows(early, null, null, Date.parse(built)).find(r => r.type === "started");
assert.deepStrictEqual([startedRow.item, startedRow.value], ["PROJ · A\u20112 · CODEX", "STARTED 18 DEC 14:00"]);
console.log("ok");
