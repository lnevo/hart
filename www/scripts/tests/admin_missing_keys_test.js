// The /admin/ pages with work.json and headquarters.json from before the W3c keys (run: node admin_missing_keys_test.js).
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
const el = (tag, text) => ({ textContent: text == null ? "" : String(text), kids: [], append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; } });
const all = n => [n.textContent, ...n.kids.map(all)].join(" ");
const boxes = {};
const ctx = { document: { getElementById: id => boxes[id] || (boxes[id] = el("div")) }, HQ_NR: "not recorded" };
vm.createContext(ctx);
vm.runInContext(admin("admin-wire.js"), ctx);
ctx.hartEl = el;
ctx.hartEmpty = () => el("p");
const home = admin("index.html"), sup = admin("super/index.html");
// hqHeadquarters and hqAge sit in the page between one-line functions; a function ends at its brace or its own line's end.
const one = name => {
  const line = home.slice(home.indexOf("function " + name + "(")).split("\n")[0];
  return line.endsWith("}") ? line + "\n" : grab(home, name);
};
vm.runInContext(["hartUpNextRows", "hqHeadquarters", "hqAge", "hqPaintPools"].map(one).join(""), ctx);
vm.runInContext(["hartOverdue", "hartSoonest", "hartProjectDue", "hartBlockRow", "hartOptString", "hartPaintBlocks"].map(n => grab(sup, n)).join(""), ctx);

// work.json: the state word, the ETA, the project's ETA and the Hook blocks box are what they were.
const now = Date.parse("2026-12-27T12:00:00");
assert.strictEqual(ctx.hartState({ status: "queued" }), "queued");
const up = ctx.hartUpNextRows([{ lane: "a", state: "running", eta: "14:00", eta_at: "2026-12-27T14:00:00" }, { lane: "b", state: "queued", eta: "" }], now);
assert.deepStrictEqual(up.map(r => r.mark), ["14:00 · running", "no ETA · queued"]);
const project = { lanes: [{ status: "running", eta_at: "2026-12-27T14:00:00" }] };
assert.strictEqual(ctx.hartProjectDue(project, now, "Overdue"), "14:00");
assert.strictEqual(ctx.hartProjectDue({ ...project, due_at: "2026-12-28T09:00:00", unscheduled: 2 }, now, "Overdue"), "28 Dec 09:00 · 2 with no ETA");
const slot = el("div");
ctx.hartPaintBlocks({ blocks: [] }, slot);
assert.ok(!all(slot).includes("By rule"));

// headquarters.json: no pool row.
ctx.hqPaintPools({ ok: true, data: {} });
assert.strictEqual(boxes["pl-state"].kids.length, 0);
ctx.hqPaintPools({ ok: true, data: { pools: [{ name: "Mac", state: "blocked", why: "a heavy job", age_min: 3 }] } });
assert.ok(all(boxes["pl-state"]).includes("Mac · a heavy job · read 3 minutes ago"));
assert.ok(!all(boxes["pl-state"]).includes("undefined"));
console.log("admin_missing_keys_test: ok");
