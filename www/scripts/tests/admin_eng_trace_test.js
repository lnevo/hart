// The Speed page trace, www/admin/eng/index.html (run: node admin_eng_trace_test.js).
// mergedToLive stops at the period's end; the "Takes longest" list leaves out the rows that are not steps before the merge.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const html = fs.readFileSync(path.join(__dirname, "..", "..", "admin", "eng", "index.html"), "utf8");
const grab = name => {
  const start = html.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " is in the page");
  return html.slice(start, html.indexOf("\n}\n", start) + 3);
};
const day = 86400000, t0 = Date.parse("2026-12-01T00:00:00Z");
const pts = [[new Date(t0).toISOString(), 100], [new Date(t0 + day).toISOString(), 100]];
const ctx = {
  Date, Math,
  BT: { landMerges: () => [{ pr: 1, at: t0 - 600000 }, { pr: 2, at: t0 + day - 600000 }], series: id => id === "land-total" ? { points: [[new Date(t0 - 600000).toISOString(), 1], [new Date(t0 + day - 600000).toISOString(), 1]] } : id === "deploy-site" ? { points: pts } : null }
};
vm.createContext(ctx);
vm.runInContext(grab("mergedToLive"), ctx);
const site = (from, to) => ctx.mergedToLive(from, to)[0];
assert.strictEqual(site(t0 - day, t0 + day / 2).n, 1, "a closed period leaves out the later deploy");
assert.strictEqual(site(t0 - day, Infinity).n, 2, "the current period counts both");
assert.ok(/const timed = rows\.filter\([^\n]*!r\.side && !r\.out && r\.step !== "land"\)/.test(html), "Takes longest skips side, out and landing rows");
assert.ok(/side: !!s\.side, out: !!s\.out/.test(html), "period rows carry out");
assert.ok(/gh\.x\.n < 20 \|\| \(wx && gh\.x\.n < wx\.n \/ 10\)/.test(html), "few cold runs note");
const named = html.match(/const reviewName = \(\) => \{[\s\S]*?\n\};/)[0], days = html.match(/const dayLabel = [^\n]*/)[0];
const review = points => vm.runInNewContext(`const STATION_SERIES = { review: "r" };\n${days}\n${named}\nreviewName()`, { Date, Math, BT: { series: () => points && { points } } });
assert.strictEqual(review([["2026-12-23T01:55:25Z", 80], ["2026-12-21T23:39:32Z", 68]]), "Waiting for review (to 23 Dec)", "the figure says up to which day it counts");
assert.strictEqual(review(null), "Waiting for review", "no series, no day");
assert.strictEqual((html.match(/reviewName\(\)/g) || []).length, 2, "the stop list and the chart row both use it");
console.log("ok");
