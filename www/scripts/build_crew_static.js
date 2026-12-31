#!/usr/bin/env node
// Draws crew pages with js/crew.js in a stub page: the build's no-JavaScript copy (portal_nojs_crew.py) and
// tests/crew_pages_test.js. Stdin is {"data": crew.json, "pages": [{"kind", "id", "base"}]}; stdout is
// [{"root", "head"} or {"error"}], in the order asked.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const JS = path.join(__dirname, "..", "js");
const scripts = new Map();
function load(file, ctx) {
  if (!scripts.has(file)) scripts.set(file, new vm.Script(fs.readFileSync(file, "utf8"), { filename: path.basename(file) }));
  scripts.get(file).runInContext(ctx);
}

// A stub element: it keeps what crew.js writes (innerHTML, textContent, inserted crumbs) and finds no children.
function stubEl(id) {
  return {
    id, innerHTML: "", textContent: "", inserted: [], hidden: false,
    insertAdjacentHTML(_where, html) { this.inserted.push(html); },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    addEventListener() {},
  };
}

// One page drawn by the crew.js at crewPath: what it wrote into each element, the document title, the crumbs, the
// errors, a load error's links and the page's context. opts: data, base, public, fail, still (the static copy),
// localStorage.
async function draw(crewPath, kind, id, opts) {
  const els = {};
  for (const name of ["crew-root", "sheet-head", "page-title", "page-pub", "page-lede"]) els[name] = stubEl(name);
  const crumb = stubEl("crumb");
  const errors = [];
  let links = [];
  const store = new Map();
  const document = {
    title: "",
    documentElement: { classList: { add() {}, remove() {} } },
    getElementById: (n) => els[n] || null,
    getElementsByTagName: () => [],
    querySelector: (sel) => (sel === "main .page-head .crumb ol" ? crumb : null),
    querySelectorAll: () => [],
    createElement: () => stubEl(""),
    addEventListener() {},
    body: { appendChild() {} },
  };
  const ctx = {
    document, console: { error: (e) => errors.push(String((e && e.message) || e)) },
    location: { hash: "", pathname: "/", search: "" }, history: { replaceState() {} },
    localStorage: opts.localStorage || { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) },
    setTimeout, Promise, JSON, Math, Array, Number, String, Error, encodeURI, decodeURIComponent,
  };
  ctx.window = ctx;
  ctx.window.addEventListener = () => {};
  ctx.HARTCrewStatic = !!opts.still;
  vm.createContext(ctx);
  load(path.join(JS, "nav.js"), ctx);
  Object.assign(ctx.HARTOps, {
    base: () => opts.base,
    mountChrome: async () => ({ public: !!opts.public }),
    loadJson: async (rel) => {
      if (rel !== "data/crew.json") throw new Error(`unexpected ${rel}`);
      if (opts.fail) throw new Error("data/crew.json 404");
      return opts.data;
    },
    renderError: (el, o) => {
      el.innerHTML = "LOAD ERROR: " + (o.err && o.err.message);
      links = (o.links || []).map((l) => l.href);
    },
  });
  load(crewPath, ctx);
  await ctx.HARTCrew.page(kind, id);
  const wrote = {};
  for (const [n, e] of Object.entries(els)) if (e.innerHTML || e.textContent) wrote[n] = e.innerHTML || e.textContent;
  return { title: document.title, crumbs: crumb.inserted, wrote, errors, links, ctx };
}

async function main() {
  const { data, pages } = JSON.parse(fs.readFileSync(0, "utf8"));
  const out = [];
  for (const p of pages) {
    const r = await draw(path.join(JS, "crew.js"), p.kind, p.id, { data, base: p.base, public: true, still: true });
    out.push(r.errors.length ? { error: r.errors.join("; ") } : { root: r.wrote["crew-root"] || "", head: r.wrote["sheet-head"] || null });
  }
  process.stdout.write(JSON.stringify(out));
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { draw };
