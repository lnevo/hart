// The /admin/ pages' API pool figure and project due text (run: node admin_missing_keys_test.js).
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const admin = name => fs.readFileSync(path.join(__dirname, "..", "..", "admin", name), "utf8");
const grab = (html, name) => {
  const start = html.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " is in the page");
  return html.slice(start, html.indexOf("\n}\n", start) + 3);
};
const ctx = {};
vm.createContext(ctx);
vm.runInContext(admin("admin-wire.js"), ctx);
const home = admin("index.html"), sup = admin("super/index.html");
vm.runInContext(["hqHeadquarters", "hqApiInfo"].map(n => grab(home, n)).join(""), ctx);
vm.runInContext(["hartOverdue", "hartSoonest", "hartProjectDue"].map(n => grab(sup, n)).join(""), ctx);

// work.json: the project's ETA is the soonest lane's, or due_at with the count of lanes that have none.
const now = Date.parse("2026-12-27T12:00:00"), tomorrow = "2026-12-28T09:00:00";
const project = { lanes: [{ status: "running", eta_at: "2026-12-27T14:00:00" }] };
assert.strictEqual(ctx.hartProjectDue(project, now, "Overdue"), "14:00");
assert.strictEqual(ctx.hartProjectDue({ ...project, due_at: tomorrow, unscheduled: 2 }, now, "Overdue"), "28 Dec 09:00 · 2 with no ETA");

// headquarters.json: the API pool is used-of-grant from a balance reading taken since the 21st, and resets on the next 21st.
const api = (a, day = "2026-12-28") => ctx.hqApiInfo({ ok: true, data: { api_spend: a } }, Date.parse(day + "T12:00:00-05:00"));
const read = day => Date.parse(day + "T12:00:00-05:00") / 1000;
assert.deepStrictEqual({ ...api({ cap: 200, left: 180, read_at: read("2026-12-25"), resets_at: read("2026-12-31") }) }, { pct: 10, reset: "Jan 21" });
assert.strictEqual(api({ cap: 200, left: 250, read_at: read("2026-12-25") }).pct, 0);
assert.strictEqual(api({ cap: 200, left: 180, read_at: read("2026-12-20") }).pct, null);
assert.strictEqual(api({ cap: 200, spent: 5 }).pct, null);
assert.strictEqual(api(null).pct, null);
assert.strictEqual(api(null, "2027-01-20").reset, "Jan 21");
assert.strictEqual(api(null, "2027-01-21").reset, "Feb 21");

// A lane already late keeps the project's late mark although due_at, the latest lane, is tomorrow.
const late = { due_at: tomorrow, lanes: [{ status: "running", eta_at: "2026-12-27T11:15:00" }, { status: "running", eta_at: tomorrow }] };
assert.strictEqual(ctx.hartProjectDue(late, now, "Overdue"), "11:15 · Overdue");

console.log("admin_missing_keys_test: ok");
