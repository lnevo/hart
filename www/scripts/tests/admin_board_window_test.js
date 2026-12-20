// The duty board's age window options, www/admin/board-window.js (run: node admin_board_window_test.js).
const assert = require("assert");
const path = require("path");
const W = require(path.join(__dirname, "..", "..", "admin", "board-window.js"));

const MIN = 60000;
const now = new Date(2026, 11, 18, 15, 0, 0).getTime();
const past = mins => ({ pastAt: now - mins * MIN });
const labels = o => o.map(x => x.label);

// No past-dated rows: only All, counting every row.
assert.deepStrictEqual(labels(W.windows([{}, {}], now)), ["Last 24 h (2)"]);

// A due row and past rows 5, 10 and 50 minutes old: 15 min and 30 min show the same three rows, so the smaller is dropped;
// 1 h, 2 h, 4 h and Today all show the same four as All, so only All is left of them.
let o = W.windows([{}, past(5), past(10), past(50)], now);
assert.deepStrictEqual(labels(o), ["Last 30 min (3)", "Last 24 h (4)"]);

// Every window that changes the set is offered, with the number of rows it shows.
o = W.windows([past(10), past(20), past(45), past(100), past(200), past(300)], now);
assert.deepStrictEqual(labels(o), ["Last 15 min (1)", "Last 30 min (2)", "Last 1 h (3)", "Last 2 h (4)", "Last 4 h (5)", "Last 24 h (6)"]);

// Today is offered when it reaches back past 4 h and shows rows 4 h does not (it is 15:00, so Today is 15 h).
o = W.windows([past(10), past(300), past(1000)], now);
assert.deepStrictEqual(o.map(x => x.id), ["4h", "today", "all"]);
assert.deepStrictEqual(labels(o), ["Last 4 h (1)", "Today (2)", "Last 24 h (3)"]);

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

// Row text: item, dept and status, empty parts left out.
assert.strictEqual(W.rowText({ item: "Train 4 late", dept: "DISPATCH", status: "12:40" }), "Train 4 late, DISPATCH, 12:40");
assert.strictEqual(W.rowText({ item: "Clear", dept: "", status: "OK" }), "Clear, OK");

// Tooltip timing with fake timers: shows after the delay, hides at once, focus shows at once.
{
  let now = 0, id = 0, pending = {};
  const log = [];
  const tip = W.tipTimer({
    delay: 300,
    set: (fn, ms) => { pending[++id] = { fn, at: now + ms }; return id; },
    clear: t => { delete pending[t]; },
    show: k => log.push("show " + k),
    hide: () => log.push("hide")
  });
  const advance = ms => {
    now += ms;
    Object.keys(pending).filter(t => pending[t].at <= now).sort((a, b) => pending[a].at - pending[b].at).forEach(t => { const p = pending[t]; delete pending[t]; p.fn(); });
  };
  tip.hover("a"); advance(299);
  assert.deepStrictEqual(log, []);
  advance(1);
  assert.deepStrictEqual(log, ["show a"]);
  tip.hover(null);
  assert.deepStrictEqual(log, ["show a", "hide"]);
  tip.hover("a"); advance(100); tip.hover(null); advance(1000);
  assert.deepStrictEqual(log, ["show a", "hide"], "leaving before the delay shows nothing");
  tip.hover("a"); advance(200); tip.hover("b"); advance(200);
  assert.deepStrictEqual(log, ["show a", "hide"], "a new row restarts the wait");
  advance(100);
  assert.deepStrictEqual(log.slice(2), ["show b"]);
  tip.hide();
  log.length = 0;
  tip.hover("e"); advance(100); tip.hover("e"); advance(100); tip.hover("e"); advance(99);
  assert.deepStrictEqual(log, [], "repeat hovers do not restart the wait");
  advance(1);
  assert.deepStrictEqual(log, ["show e"], "shown 300 ms after the first hover");
  tip.hide(); log.length = 0;
  tip.hide();
  assert.deepStrictEqual(log, [], "hide is idempotent");
  tip.focus("r"); log.length = 0;
  tip.refresh();
  assert.deepStrictEqual(log, ["show r"], "refresh draws the shown row again");
  tip.hide(); log.length = 0;
  tip.refresh();
  assert.deepStrictEqual(log, [], "refresh with nothing shown does nothing");
  tip.focus("c");
  assert.deepStrictEqual(log, ["show c"], "focus shows with no wait");
  tip.blur();
  assert.strictEqual(tip.shown(), null);
  tip.hover("d"); advance(100); tip.hide(); advance(1000);
  assert.strictEqual(tip.shown(), null, "a swap hides a waiting tip");
}

// Tooltip placement: below the row, above when there is no room, inside the view.
const view = { w: 1000, h: 600 };
assert.deepStrictEqual(W.tipPlace({ left: 100, top: 100, bottom: 130 }, { w: 200, h: 40 }, view), { left: 100, top: 134 });
assert.deepStrictEqual(W.tipPlace({ left: 100, top: 560, bottom: 590 }, { w: 200, h: 40 }, view), { left: 100, top: 516 });
assert.deepStrictEqual(W.tipPlace({ left: 900, top: 100, bottom: 130 }, { w: 300, h: 40 }, view), { left: 692, top: 134 });

// A show that draws nothing (empty row) leaves nothing shown.
{
  const t = W.tipTimer({ delay: 0, set: fn => { fn(); return 1; }, clear: () => {}, show: () => false, hide: () => {} });
  t.hover("x");
  assert.strictEqual(t.shown(), null);
  t.focus("x");
  assert.strictEqual(t.shown(), null);
}

// Default window: Last 4 h, unless a choice was saved under age version 2; an older saved "all" counts once as the default.
assert.strictEqual(W.startAge("", ""), "4h");
assert.strictEqual(W.startAge("all", ""), "4h");
assert.strictEqual(W.startAge("1h", ""), "1h", "only a saved all is reset");
assert.strictEqual(W.startAge("all", "2"), "all");
assert.strictEqual(W.startAge("1h", "2"), "1h");
assert.strictEqual(W.startAge("", "2"), "4h");
{
  // The 4 h default picks the nearest offered window at or above it
  assert.strictEqual(W.pick("4h", W.windows([past(10), past(300)], now)), "4h");
  assert.strictEqual(W.pick("4h", W.windows([past(10), past(20)], now)), "all");
}

// The All window stops at 24 h: a row 30 h old is hidden, a row with no pastAt stays, one 23 h old stays.
{
  const rows = [past(30 * 60), past(23 * 60), {}, past(10)];
  const o = W.windows(rows, now);
  assert.strictEqual(o[o.length - 1].id, "all");
  assert.strictEqual(o[o.length - 1].count, 3);
  assert.strictEqual(W.visible(rows, "all", o, now).length, 3);
}

// Two loads with a saved "all" and no version: 4h both times, because the first load writes the result back.
{
  const store = { age: "all" };
  const load = () => {
    const a = W.startAge(store.age || "", store.ageV || "");
    if (store.ageV !== "2") { store.age = a; store.ageV = "2"; }
    return a;
  };
  assert.strictEqual(load(), "4h");
  assert.strictEqual(load(), "4h");
}
