// Light or dark is one site-wide preference (js/theme.js, localStorage "hart-theme"). This test fails when
//  - a page declares data-theme-default (either quote style for class), or a theme class on <html>, and is not named in theme_pref_allow.json;
//  - a page writes "hart-theme" itself instead of calling HARTTheme.set;
//  - a pref set once is not followed by two pages, or a toggle on one is not followed by the other after a reload.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const WWW = path.join(__dirname, "..", "..");
const allow = JSON.parse(fs.readFileSync(path.join(__dirname, "theme_pref_allow.json"), "utf8"));
delete allow._comment;

function htmlFiles(dir, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) {
      if (e.name !== "node_modules" && e.name !== "scripts") htmlFiles(p, out);
    } else if (e.name.endsWith(".html")) out.push(p);
  }
  return out;
}

const bad = [];
for (const f of htmlFiles(WWW, [])) {
  const rel = "www/" + path.relative(WWW, f);
  const src = fs.readFileSync(f, "utf8");
  const tag = (/<html\b[^>]*>/i.exec(src) || [""])[0];
  const why = [];
  if (/data-theme-default/.test(tag)) why.push("data-theme-default");
  if (/\bclass\s*=\s*["'][^"']*\b(night|dark)\b/.test(tag)) why.push("theme class on <html>");
  // www/benchwork/ is a hand-made unlisted tool with its own look; it still may not write the theme key (below)
  if (why.length && !(rel in allow) && !rel.startsWith("www/benchwork/")) bad.push(rel + ": " + why.join(", "));
  if (/localStorage\.(set|remove)Item\(\s*["']hart-(admin-)?theme/.test(src) && rel !== "www/admin/admin-theme.js")
    bad.push(rel + ": writes the theme key itself");
}
// no script writes the theme key but js/theme.js
function jsFiles(dir, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) {
      if (e.name !== "node_modules" && e.name !== "scripts") jsFiles(p, out);
    } else if (e.name.endsWith(".js")) out.push(p);
  }
  return out;
}
for (const f of jsFiles(WWW, [])) {
  const rel = "www/" + path.relative(WWW, f);
  if (rel !== "www/js/theme.js" && /(set|remove)Item\(\s*["']hart-(admin-)?theme/.test(fs.readFileSync(f, "utf8")))
    bad.push(rel + ": writes the theme key itself");
}
for (const rel of Object.keys(allow)) {
  assert(fs.existsSync(path.join(WWW, "..", rel)), "allow-list names a missing page: " + rel);
}
assert.deepStrictEqual(bad, [], "pages off the one theme pref:\n" + bad.join("\n"));

// One page load: theme.js then admin-theme.js, on a shared localStorage.
function load(storage, search) {
  const attrs = {};
  const classes = new Set();
  const root = {
    getAttribute: (k) => (k in attrs ? attrs[k] : null),
    setAttribute: (k, v) => (attrs[k] = v),
    classList: { toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)), contains: (c) => classes.has(c) },
  };
  const ctx = {
    document: {
      documentElement: root,
      body: {},
      createElement: () => ({ getContext: () => ({ fillStyle: "" }) }),
    },
    location: { search: search || "" },
    localStorage: storage,
    sessionStorage: storage,
    getComputedStyle: () => ({ getPropertyValue: () => "", color: "" }),
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    addEventListener() {},
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  for (const f of ["js/theme.js", "admin/admin-theme.js"]) {
    vm.runInContext(fs.readFileSync(path.join(WWW, f), "utf8"), ctx, { filename: f });
  }
  return { ctx, attrs, classes };
}
function makeStorage() {
  const m = {};
  return {
    getItem: (k) => (k in m ? m[k] : null),
    setItem: (k, v) => (m[k] = String(v)),
    removeItem: (k) => delete m[k],
    keys: () => Object.keys(m),
  };
}

const store = makeStorage();
store.setItem("hart-theme", "dark");
const a = load(store);
const b = load(store);
assert.strictEqual(a.attrs["data-theme"], "dark");
assert.strictEqual(b.attrs["data-theme"], "dark");
assert(a.classes.has("night") && b.classes.has("night"));

a.ctx.HARTTheme.set("light");
assert.strictEqual(a.attrs["data-theme"], "light");
assert(!a.classes.has("night"));
const b2 = load(store);
assert.strictEqual(b2.attrs["data-theme"], "light", "the other page follows after reload");
assert.deepStrictEqual(store.keys(), ["hart-theme"], "one key only");

// ?theme= is a temporary override: this load follows it, the stored pref and the next load do not.
const c = load(store, "?theme=dark");
assert.strictEqual(c.attrs["data-theme"], "dark");
assert.strictEqual(store.getItem("hart-theme"), "light");
assert.strictEqual(load(store).attrs["data-theme"], "light");
console.log("one theme pref ok");
