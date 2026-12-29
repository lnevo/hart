// "Who is doing what" on /admin/ (work.doing) on made-up data: the states, rows past the count, and a missing list (run: node admin_who_doing_test.js).
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const admin = name => fs.readFileSync(path.join(__dirname, "..", "..", "admin", name), "utf8");
const home = admin("index.html");
const node = (tag, text, attrs) => ({
  tag, textContent: text == null ? "" : String(text), attrs: { ...attrs }, kids: [], open: false,
  setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; },
  append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; },
  querySelectorAll(sel) { assert.strictEqual(sel, "details[open]"); return walk(this).filter(n => n.tag === "details" && n.open); },
});
const walk = n => [n, ...n.kids.flatMap(walk)];
const text = n => walk(n).map(x => x.textContent).join(" ");
const rows = node("div");
const ctx = { document: { getElementById: () => rows } };
vm.createContext(ctx);
vm.runInContext(admin("admin-wire.js"), ctx);
ctx.hartEl = node;
const from = home.indexOf("// Running today:"), to = home.indexOf("function hartPaintWork(");
assert.ok(from > 0 && to > from, "the Running today part is in the page");
vm.runInContext(home.slice(from, to) + ["hartAges"].map(n => home.slice(home.indexOf("function " + n + "("), home.indexOf("\n}\n", home.indexOf("function " + n + "(")) + 3)).join(""), ctx);

const now = Date.parse("2026-12-29T12:00:00Z");
const paint = work => { ctx.hartPaintRunning(work, now); return rows.kids[0]; };

assert.ok(text(paint({})).includes("work.json has no list of who is doing what"));
assert.ok(text(paint({ doing: { a: 1 } })).includes("no list of who"));
assert.ok(text(paint({ doing: [] })).includes("nobody is listed"));

const job = (n, more) => ({ job: "JOB " + n, text: "made-up job " + n, eta: "2026-12-29T13:00:00Z", late: false, blocked: "", stage: "", prs: [n], ...more });
const who = (name, more) => ({ name, state: "idle", since: "2026-12-29T11:00:00Z", why: "", jobs: [], result: null, projects: [], context: null, at: "", ...more });
const doing = [
  who("Engineer A", { state: "late", jobs: [job(1, { late: true }), job(2, { stage: "on hold" }), job(3, { stage: "checks running", blocked: "owner" })] }),
  who("Engineer B", { result: { job: "JOB 9", text: "<b>x</b>", prs: [7], url: "javascript:alert(1)", at: "2026-12-29T10:00:00Z", why: "from its notes only" }, context: 72, at: "2026-12-29T11:30:00Z", projects: ["p"] }),
  ...[3, 4, 5, 6, 7, 8].map(n => who("Session " + n)),
];
const work = { doing, projects: [{ id: "p", title: "Made-up project" }] };
let box = paint(work);
const all = text(box);
for (const s of ["late since", "JOB 1 · made-up job 1 · #1", "on hold", "checks running", "blocked: owner", "idle since", "from its notes only", "Made-up project · context 72% · 30m", "<b>x</b>", "Engineer B", "Session 8"]) {
  assert.ok(all.includes(s), s + " in " + all);
}
// the made-up result's url is not GitHub's, so only the page's own links are made
assert.deepStrictEqual([...new Set(walk(box).map(n => n.attrs.href).filter(Boolean))], ["/admin/super/#sessions"]);
// six rows and two jobs stand open; the rest are folded under a count, none dropped
assert.strictEqual(box.kids.filter(n => n.attrs.class === "who").length, 6);
const folds = walk(box).filter(n => n.tag === "details");
assert.deepStrictEqual(folds.map(d => d.kids[0].textContent), ["+1 more jobs", "+2 more"]);
// what was open stays open after the minute's repaint
folds[1].open = true;
box = paint(work);
assert.deepStrictEqual(walk(box).filter(n => n.tag === "details").map(d => d.open), [false, true]);
console.log("admin who-is-doing-what OK");
