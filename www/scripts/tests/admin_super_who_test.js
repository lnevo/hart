// "Who is doing what" on /admin/super/ (work.doing) on made-up data: every row and job shown, and a missing list (run: node admin_super_who_test.js).
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "..", "admin", "super", "index.html"), "utf8");
const node = (tag, text, attrs) => ({
  tag, textContent: text == null ? "" : String(text), attrs: { ...attrs }, kids: [],
  append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; },
});
const walk = n => typeof n === "string" ? [{ tag: "#text", textContent: n, attrs: {} }] : [n, ...n.kids.flatMap(walk)];
const text = n => walk(n).map(x => x.textContent).join(" ");
const slot = node("div");
const ctx = { document: { getElementById: () => slot }, hartEl: node, hartText: v => typeof v === "string" ? v : "", hqWhen: v => "at " + v };
vm.createContext(ctx);
const from = page.indexOf("// Who is doing what: work.doing"), to = page.indexOf("function hartPaintSuperWork(");
assert.ok(from > 0 && to > from, "the Who is doing what part is in the page");
vm.runInContext(page.slice(from, to), ctx);
const paint = got => { ctx.hartPaintWho(got); return slot; };
const ok = data => ({ ok: true, data });

assert.ok(text(paint({ ok: false, error: "Sign in to read work.json" })).includes("Sign in"));
assert.ok(text(paint(ok({}))).includes("no list of who"));
assert.ok(text(paint(ok({ doing: [] }))).includes("nobody is listed"));

const job = (n, more) => ({ job: "JOB " + n, text: "made-up job " + n, eta: "T" + n, late: false, blocked: "", stage: "", prs: [n], ...more });
const who = (name, more) => ({ name, state: "idle", since: "S", why: "", jobs: [], result: null, projects: [], context: null, at: "", ...more });
const doing = [
  who("Engineer A", { state: "late", jobs: [job(1, { late: true }), job(2, { stage: "on hold" }), job(3, { blocked: "owner" })] }),
  who("Engineer B", { result: { job: "JOB 9", text: "<b>x</b>", prs: [7], url: "javascript:alert(1)", at: "R", why: "from its notes only" }, context: 72, at: "C", projects: ["p"] }),
  ...[3, 4, 5, 6, 7, 8, 9, 10].map(n => who("Session " + n)),
];
const box = paint(ok({ doing, projects: [{ id: "p", title: "Made-up project" }] }));
const all = text(box).replace(/\s+/g, " ");
for (const s of ["Who Now Job ETA Last result Context", "late", "since at S", "JOB 3 made-up job 3 #3", "at T2", "on hold", "blocked: owner", "from its notes only", "Made-up project", "72% · Hand off", "<b>x</b>", "Session 10"]) {
  assert.ok(all.includes(s), s + " in " + all);
}
const table = box.kids[0];
assert.strictEqual(table.kids.length, 1 + doing.length);
assert.strictEqual(table.kids[1].kids.length, 3);
assert.ok(walk(box).every(n => n.tag !== "details"), "nothing is folded");
assert.ok(walk(box).every(n => !String(n.attrs.href || "").startsWith("javascript:")));
console.log("super who-is-doing-what OK");
