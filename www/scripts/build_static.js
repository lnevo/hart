#!/usr/bin/env node
// Runs the browser's own page scripts in a stub page: the build's no-JavaScript copy (portal_nojs_shared.py) and
// tests/crew_pages_test.js. Stdin is {"root": built tree, "pages": [paths], "md": path, "roster": path}; stdout is,
// by path, {"html": {id: innerHTML}, "text": {id: textContent}, "errors": [...]}. "md" is a Markdown file drawn by
// js/md-view.js, "roster" the device list drawn by js/roster.js.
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

// A stub element: it keeps what a script writes (innerHTML, textContent, inserted crumbs) and finds no children.
function stubEl(id) {
  return {
    id, innerHTML: "", textContent: "", inserted: [], hidden: false,
    insertAdjacentHTML(_where, html) { this.inserted.push(html); },
    hasAttribute() { return false; },
    parentNode: {},
    querySelectorAll() { return []; },
    querySelector() { return null; },
    addEventListener() {},
  };
}

// A page holding the elements in ids, with nav.js loaded: its context, what scripts wrote, and the handlers waiting
// for DOMContentLoaded. opts: base, public, still (the static copy), localStorage, loadJson(rel).
function stubPage(ids, opts) {
  const els = {};
  for (const name of ids) els[name] = stubEl(name);
  const crumb = stubEl("crumb");
  const errors = [];
  const links = [];
  const ready = [];
  const store = new Map();
  const document = {
    title: "",
    documentElement: { classList: { add() {}, remove() {} } },
    getElementById: (n) => els[n] || null,
    getElementsByTagName: () => [],
    querySelector: (sel) => (sel === "main .page-head .crumb ol" ? crumb : null),
    querySelectorAll: () => [],
    createElement: () => stubEl(""),
    addEventListener(type, fn) { if (type === "DOMContentLoaded") ready.push(fn); },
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
  ctx.HARTStatic = !!opts.still;
  vm.createContext(ctx);
  load(path.join(JS, "nav.js"), ctx);
  Object.assign(ctx.HARTOps, {
    base: () => opts.base,
    mountChrome: async () => ({ public: !!opts.public }),
    loadJson: async (rel) => opts.loadJson(rel),
    renderError: (el, o) => {
      el.innerHTML = "LOAD ERROR: " + (o.err && o.err.message);
      links.push(...(o.links || []).map((l) => l.href));
    },
  });
  return { ctx, els, crumb, errors, links, ready };
}

// One crew page drawn by the crew.js at crewPath: what it wrote into each element, the document title, the crumbs, the
// errors, a load error's links and the page's context. opts: stubPage's, with data (crew.json) and fail.
async function draw(crewPath, kind, id, opts) {
  const page = stubPage(["crew-root", "sheet-head", "page-title", "page-pub", "page-lede"], {
    ...opts,
    loadJson: (rel) => {
      if (rel !== "data/crew.json") throw new Error(`unexpected ${rel}`);
      if (opts.fail) throw new Error("data/crew.json 404");
      return opts.data;
    },
  });
  load(crewPath, page.ctx);
  await page.ctx.HARTCrew.page(kind, id);
  const wrote = {};
  for (const [n, e] of Object.entries(page.els)) if (e.innerHTML || e.textContent) wrote[n] = e.innerHTML || e.textContent;
  const { ctx, crumb, errors, links } = page;
  return { title: ctx.document.title, crumbs: crumb.inserted, wrote, errors, links, ctx };
}

// One built page: its scripts after js/nav.js (inline ones, and js/crew.js) run and its DOMContentLoaded fired.
async function drawPage(root, rel) {
  const text = fs.readFileSync(path.join(root, rel), "utf8");
  const tags = [...text.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\b[^>]*>/gi)]
    .map(([, attrs, code]) => ({ src: (/\bsrc=["']([^"'?]+)/.exec(attrs) || [])[1], code }));
  const nav = tags.findIndex((t) => t.src && /^((\.\.\/)*|\/)js\/nav\.js$/.test(t.src));
  if (nav < 0) return { html: {}, text: {}, errors: ["no js/nav.js script"] };
  const page = stubPage([...text.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]), {
    base: tags[nav].src.slice(0, -"js/nav.js".length), public: true, still: true,
    loadJson: (file) => {
      if (!fs.existsSync(path.join(root, file))) throw new Error(`${file} is missing`);
      return JSON.parse(fs.readFileSync(path.join(root, file), "utf8"));
    },
  });
  for (const t of tags.slice(nav + 1)) {
    if (!t.src) vm.runInContext(t.code, page.ctx, { filename: rel });
    else if (t.src.endsWith("js/crew.js")) load(path.join(JS, "crew.js"), page.ctx);
  }
  page.ready.forEach((fn) => fn());
  // The stub loads with no I/O, so every promise the handlers started has settled by the next turn of the loop.
  await new Promise(setImmediate);
  const out = { html: {}, text: {}, errors: page.errors };
  for (const [n, e] of Object.entries(page.els)) {
    if (e.innerHTML) out.html[n] = e.innerHTML;
    if (e.textContent) out.text[n] = e.textContent;
  }
  return out;
}

function drawMarkdown(file) {
  const { ctx, errors } = stubPage([], { loadJson: () => null });
  load(path.join(JS, "md-view.js"), ctx);
  return { html: { md: ctx.HARTMarkdown.render(fs.readFileSync(file, "utf8"), true).html }, text: {}, errors };
}

function drawRoster(file) {
  const { ctx, errors } = stubPage([], { loadJson: () => null });
  load(path.join(JS, "roster.js"), ctx);
  const out = { html: {}, text: {}, errors };
  try {
    const view = ctx.HARTRoster.view(JSON.parse(fs.readFileSync(file, "utf8")).items || []);
    out.html["roster-body"] = view.rows;
    out.text["roster-count"] = view.count;
  } catch (e) {
    errors.push(e.message);
  }
  return out;
}

async function main() {
  const { root, pages, md, roster } = JSON.parse(fs.readFileSync(0, "utf8"));
  const out = {};
  for (const rel of pages) out[rel] = await drawPage(root, rel);
  if (md) out[md] = drawMarkdown(path.join(root, md));
  if (roster) out[roster] = drawRoster(path.join(root, roster));
  process.stdout.write(JSON.stringify(out));
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { draw };
