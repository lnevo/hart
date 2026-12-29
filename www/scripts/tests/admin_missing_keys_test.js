// The /admin/ pages with work.json and headquarters.json from before the W3c keys, with them, and with wrong types (run: node admin_missing_keys_test.js).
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
vm.runInContext(["hartUpNextRows", "hqHeadquarters", "hqAge", "hqApiInfo"].map(one).join(""), ctx);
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

// Lane state and who: the state word wins over the status; a value that is not text shows nothing.
assert.strictEqual(ctx.hartState({ state: "waiting on you", status: "queued" }), "waiting on you");
assert.strictEqual(ctx.hartState({ state: { a: 1 }, status: 5 }), "");
assert.deepStrictEqual([{ who: "Codex" }, { who: { a: 1 } }, { who: 5 }].map(ctx.hartWho), ["Codex", "", ""]);
assert.deepStrictEqual([ctx.hartBlockDays({ block_days: 14 }), ctx.hartBlockDays({ block_days: {} })], [14, 7]);
const tomorrow = "2026-12-28T09:00:00";
assert.strictEqual(ctx.hartStartText({ start_at: tomorrow }, now), "starts 28 Dec 09:00");
assert.strictEqual(ctx.hartStartText({ start_at: "2026-12-27T10:00:00" }, now), "started 10:00");
assert.strictEqual(ctx.hartStartText({ start_text: "start not known" }, now), "start not known");
assert.strictEqual(ctx.hartStartText({ start_text: { a: 1 } }, now), "");
const rowsNow = ctx.hartUpNextRows([{ project: "p", lane: "a", state: { a: 1 }, start_at: tomorrow }, { project: "p", lane: "b", state: "queued" }], now,
  [{ id: "p", lanes: [{ id: "b", state: "waiting on you" }] }]);
assert.deepStrictEqual(rowsNow.map(r => r.mark), ["starts 28 Dec 09:00", "no ETA · waiting on you"]);
vm.runInContext(grab(home, "hartDueLabel"), ctx);
assert.strictEqual(ctx.hartDueLabel("09:00", Date.parse(tomorrow), now), "DUE 28 DEC 09:00");

// A lane already late keeps the project's late mark although due_at, the latest lane, is tomorrow.
const late = { due_at: tomorrow, lanes: [{ status: "running", eta_at: "2026-12-27T11:15:00" }, { status: "running", eta_at: tomorrow }] };
assert.strictEqual(ctx.hartProjectDue(late, now, "Overdue"), "11:15 · Overdue");

// The pools: the home painter paints the four rows and no other.
const rows = [];
Object.assign(ctx, { hqPoolRow: (hq, key) => rows.push(key), hqSet() {}, hqFlag() {}, hqBackupAge: () => null });
vm.runInContext(grab(home, "hqPaintHome"), ctx);
ctx.hqPaintHome({ ok: true, data: { pools: [{ name: "Mac", state: "ok" }] } });
assert.deepStrictEqual(rows, ["claude", "grok", "codex", "api"]);
assert.ok(!boxes["pl-state"]);

// Hook counts: the heading and each rule's count.
ctx.hartPaintBlocks({ blocks: [], block_days: 14, block_counts: [{ rule: "made-up rule", count: 3 }] }, slot);
assert.ok(/By rule, last 14 days.*made-up rule.*3/.test(all(slot)));
ctx.hartPaintBlocks({ blocks: [], block_days: {}, block_counts: [{ rule: "r", count: 1 }] }, slot);
assert.ok(all(slot).includes("By rule, last 7 days"));

// Lanes by project: merged lanes show only when the "Done and merged" box is checked; a late lane's row says so.
const made = [];
const node = tag => ({ tag, attrs: {}, on: {}, dataset: {}, kids: [], setAttribute(k, v) { this.attrs[k] = v; },
  addEventListener(k, f) { this.on[k] = f; }, append(...k) { this.kids.push(...k); }, prepend() {}, insertBefore() {}, replaceChildren() {} });
const win = {};
vm.runInNewContext(admin("filters.js"), { window: win, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, head: node("head"), createElement: t => { const n = node(t); made.push(n); return n; } } });
let cells = [];
const bar = win.HartFilters.mount(node("div"), "super-lanes", () => ctx.hqPaintLanes());
Object.assign(ctx, { window: win, hqLanesFilter: bar, hqLaneBar: () => "", hqLaneScale: () => "", hqNote: t => t,
  hqTable: (heads, rows) => { cells = rows; return el("table"); }, hqLanesTable: el("div"),
  hqLanes: { now, projects: [{ id: "p", title: "P", lanes: [{ id: "m", status: "merged" }, { id: "l", state: "running", who: { a: 1 }, eta_at: "2026-12-27T11:15:00" }] }] } });
vm.runInContext(sup.slice(sup.indexOf("function hqCap(")).split("\n")[0] + "\n" + grab(sup, "hqLaneWords") + grab(sup, "hqPaintLanes"), ctx);
ctx.hqPaintLanes();
assert.strictEqual(JSON.stringify(cells.map(c => [c[1], c[3], c[7]])), JSON.stringify([["l", "Running", "11:15 · late by 45 min"]]));
const box = made.find(n => n.attrs.type === "checkbox");
box.checked = true;
box.on.change();
assert.strictEqual(cells.map(c => c[1]).sort().join(), "l,m");

// The start text shows in an Up next row's small line, and a lane's start in the Lanes by project "Started" column.
const dom = () => ({ kids: [], textContent: "", append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; }, setAttribute() {} });
ctx.hartEl = (tag, text) => Object.assign(dom(), { textContent: text == null ? "" : String(text) });
Object.assign(ctx.document, { createElement: dom });
boxes["upnext-rows"] = dom();
Object.assign(ctx, { hartUpFilter: { projects() {}, count() {}, choice: () => ({ project: "all", state: "all", sort: "eta" }) },
  hartNextState: { now, running: [], work: { up_next: [{ lane: "a", start_at: tomorrow }] } } });
vm.runInContext(grab(sup, "hartPaintUpNext"), ctx);
ctx.hartPaintUpNext();
assert.ok(all(boxes["upnext-rows"]).includes("starts 28 Dec 09:00"), all(boxes["upnext-rows"]));
ctx.hqLanes = { now, projects: [{ id: "p", lanes: [{ id: "s", status: "running", started: "2026-12-27T08:30:00" }] }] };
ctx.hqPaintLanes();
assert.strictEqual(cells[0][6], "08:30");

// The status project pages: a state that is not text shows nothing, and an ETA on another day names it.
const status = path.join(__dirname, "..", "..", "..", "factory", "status", "site", "work", "projects.js");
const site = { window: null, Portal: { esc: v => String(v == null ? "" : v), short: d => "day " + d.slice(8, 10), hm: t => String(t || "").slice(11, 16), ms: Date.parse, when: String, out: () => "" } };
site.window = site;
vm.runInNewContext(fs.readFileSync(status, "utf8"), site);
const drawn = [site.Work.lanesTable, site.Work.openTable].map(f => f({ lanes: [{ id: "A", status: "running", state: { a: 1 }, eta: "09:00", eta_at: tomorrow, prs: [] }] }, "2026-12-27T12:00:00"));
drawn.forEach(html => assert.ok(html.includes(">day 28 09:00<") && !html.includes("[object"), html));
// an eta_at that is not text shows no time
[site.Work.lanesTable, site.Work.openTable].forEach(f => {
  const html = f({ lanes: [{ id: "A", status: "running", eta: "09:23", eta_at: 5, prs: [] }] }, "2026-12-27T12:00:00");
  assert.ok(!html.includes("09:23") && !html.includes("day "), html);
});
// The wire's "Highest context" line names the highest reading of the last 2 h, with the count over 70 beside it.
Object.assign(ctx, { hartPaintRunning() {}, hartPaintDeploys() {} });
vm.runInContext(["hartPaintWork", "hartPaintContext"].map(n => grab(home, n)).join(""), ctx);
const wire = sessions => {
  Object.assign(boxes["wire-handoff"] || {}, { textContent: "", kids: [] });
  ctx.hartPaintWork({ ok: true, data: { built: "2026-12-27T12:00:00Z", projects: [], ...(sessions === undefined ? {} : { sessions }) } }, now);
  return all(boxes["wire-handoff"]).trim();
};
const at = "2026-12-27T11:00:00Z";
assert.strictEqual(wire([{ name: "A", context: 46, at }, { name: "B", context: 70, at }]), "B · 70% ↗ none over 70% · last 2 h");
assert.strictEqual(wire([{ name: "A", context: 71, at }, { name: "B", context: 94, at }]), "B · 94% ↗ 2 over 70% · last 2 h");
assert.strictEqual(wire([{ name: "Old", context: 81, at: "2026-12-27T04:57:00Z" }, { context: 12, at }]), "untitled · 12% ↗ none over 70% · last 2 h");
assert.strictEqual(wire([{ context: null }, {}, { context: "95" }, null, { context: NaN }]), "no current reading ↗");
assert.strictEqual(wire(undefined), "Missing sessions");
assert.strictEqual(wire({ context: 90 }), "Missing sessions");
assert.strictEqual(boxes["handoff-running"].textContent, "0 hand-offs due");

console.log("admin_missing_keys_test: ok");
