// The duty board's age window options, www/admin/board-window.js (run: node admin_board_window_test.js).
const assert = require("assert");
const path = require("path");
const W = require(path.join(__dirname, "..", "..", "admin", "board-window.js"));

const MIN = 60000;
const now = new Date(2026, 11, 18, 15, 0, 0).getTime();
const past = mins => ({ pastAt: now - mins * MIN });
const labels = o => o.map(x => x.label);

// No past-dated rows: only All, counting every row.
assert.deepStrictEqual(labels(W.windows([{}, {}], now)), ["All (2)"]);

// A due row and past rows 5, 10 and 50 minutes old: 15 min and 30 min show the same three rows, so the smaller is dropped;
// 1 h, 2 h, 4 h and Today all show the same four as All, so only All is left of them.
let o = W.windows([{}, past(5), past(10), past(50)], now);
assert.deepStrictEqual(labels(o), ["Last 30 min (3)", "All (4)"]);

// Every window that changes the set is offered, with the number of rows it shows.
o = W.windows([past(10), past(20), past(45), past(100), past(200), past(300)], now);
assert.deepStrictEqual(labels(o), ["Last 15 min (1)", "Last 30 min (2)", "Last 1 h (3)", "Last 2 h (4)", "Last 4 h (5)", "All (6)"]);

// Today is offered when it reaches back past 4 h and shows rows 4 h does not (it is 15:00, so Today is 15 h).
o = W.windows([past(10), past(300), past(1000)], now);
assert.deepStrictEqual(o.map(x => x.id), ["4h", "today", "all"]);
assert.deepStrictEqual(labels(o), ["Last 4 h (1)", "Today (2)", "All (3)"]);

// Early in the day Today is shorter than 4 h and is left out.
o = W.windows([past(10), past(90)], new Date(2026, 11, 18, 2, 0, 0).getTime() + 0 * MIN);
assert.ok(!o.some(x => x.id === "today"));

// Rows with no pastAt (due, late, decisions, alerts) are never hidden, whatever the window.
const rows = [{ id: "due" }, past(500)];
assert.strictEqual(W.visible(rows, "30m", [{ id: "30m", ms: 30 * MIN }], now).length, 1);
assert.strictEqual(W.visible(rows, "all", [{ id: "all", ms: Infinity }], now).length, 2);

// A remembered window that is no longer offered falls back to the nearest larger one, else All.
const offered = [{ id: "30m" }, { id: "4h" }, { id: "all" }];
assert.strictEqual(W.pick("30m", offered), "30m");
assert.strictEqual(W.pick("1h", offered), "4h");
assert.strictEqual(W.pick("15m", offered), "30m");
assert.strictEqual(W.pick("today", offered), "all");
assert.strictEqual(W.pick("junk", offered), "all");
assert.strictEqual(W.pick("2h", [{ id: "all" }]), "all");
console.log("ok");

// Department key: lower case, runs of other characters become one hyphen, none gives "".
assert.strictEqual(W.deptKey("GENERAL OFFICE"), "general-office");
assert.strictEqual(W.deptKey("  Superintend "), "superintend");
assert.strictEqual(W.deptKey(""), "");
assert.strictEqual(W.deptKey(undefined), "");

// Project slot: one of "0".."6", the same for the same id, "" for none.
assert.strictEqual(W.projectSlot("headquarters"), W.projectSlot("Headquarters"));
assert.ok(/^[0-6]$/.test(W.projectSlot("test-cleanup")));
assert.strictEqual(W.projectSlot(""), "");
assert.strictEqual(W.projectSlot(null), "");

// Pop-out address: same page, query and hash replaced by board=pop.
assert.strictEqual(W.popoutUrl("https://x.test/admin/?a=1#top"), "https://x.test/admin/?board=pop");
assert.strictEqual(W.popoutUrl("/admin/"), "/admin/?board=pop");
