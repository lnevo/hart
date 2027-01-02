// Status and bar rules for www/js/achievements.js (run: node achievements_status_test.js).
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const A = require(path.join(__dirname, "..", "..", "js", "achievements.js"));

const N = (o) => Object.assign({ done: 0, ready: 0, part: 0, todo: 0, ask: 0 }, o);
const S = (o) => A.statusOf(N(o), Object.values(N(o)).reduce((a, b) => a + b, 0));

assert.strictEqual(S({}), "");
assert.strictEqual(S({ done: 3 }), "done");
assert.strictEqual(S({ done: 10, ready: 1 }), "ready");          // MRE Electrical today
assert.strictEqual(S({ ready: 1 }), "ready");
assert.strictEqual(S({ done: 6, todo: 4 }), "part");
assert.strictEqual(S({ ready: 1, todo: 1 }), "part");            // review finding: was "todo"
assert.strictEqual(S({ ready: 1, ask: 2 }), "part");
assert.strictEqual(S({ done: 1, ready: 1, todo: 1 }), "part");
assert.strictEqual(S({ part: 1, todo: 2 }), "part");
assert.strictEqual(S({ ask: 2 }), "ask");
assert.strictEqual(S({ todo: 2, ask: 1 }), "todo");

assert.strictEqual(A.barPct("10 of 11 done", N({}), 0).toFixed(1), "90.9");
assert.strictEqual(A.barPct("about 22 of 42 points", N({}), 0).toFixed(1), "52.4");
assert.strictEqual(A.barPct("1 of 0", N({ done: 1 }), 2), 50);   // no divide by zero
assert.strictEqual(A.barPct("", N({ done: 3, ready: 1 }), 4), 100);
assert.strictEqual(A.barPct("not logged", N({ ready: 1 }), 1), 100);
assert.strictEqual(A.barPct("—", N({ ask: 1 }), 1), 0);
assert.strictEqual(A.barPct("7 of 5", N({}), 0), 100);

assert.strictEqual(A.bestStatus(["part", "todo", "todo"]), "part"); // Prototype Models row today
assert.strictEqual(A.bestStatus(["part", "done", "todo"]), "done");
assert.strictEqual(A.bestStatus(["todo", "ready"]), "ready");
assert.strictEqual(A.bestStatus(["", ""]), "");

// The "path to seven" marks readers without JavaScript see must agree with the checklists the script fills them from.
const html = fs.readFileSync(path.join(__dirname, "..", "..", "astro/src/pages/ap/index.astro"), "utf8");
const certStatus = (id) => {
  const cert = html.match(new RegExp(`<details class="ap-cert" id="${id}"[^>]*>(.*?)</details>`, "s"));
  assert.ok(cert, `no checklist ${id}`);
  const lists = [...cert[1].matchAll(/<ul class="ap-list">(.*?)<\/ul>/gs)].map((m) => m[1]).join("");
  const counts = N({});
  for (const [, mark] of lists.matchAll(/class="ap-mark (\w+)"/g)) counts[mark] += 1;
  return S(counts);
};
const rows = [...html.matchAll(/class="ap-mark (\w+)" data-ap-path="([^"]+)"/g)];
assert.ok(rows.length, "no path table rows");
for (const [, shown, ids] of rows) assert.strictEqual(shown, A.bestStatus(ids.split(" ").map(certStatus)), ids);

console.log("achievements status: ok");
