// The session paperwork pages, www/js/crew.js, drawn from a build of data/crew.json in a stub page (run: node
// crew_pages_test.js). Every page the site has renders, a sheet shows the job's own colours bright, the public site
// hides the source buttons, and a value from the data is escaped. renderAll() is also what a refactor of crew.js is
// compared with: `node crew_pages_test.js --dump other/crew.js` prints every page it draws as JSON.
"use strict";
const assert = require("assert");
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const { draw } = require("../build_static.js");

const WWW = path.join(__dirname, "..", "..");
const CREW_JSON = JSON.parse(execFileSync("python3",
  [path.join(WWW, "..", "ops", "hart-ops", "publications", "build_crew_json.py")], { encoding: "utf8", maxBuffer: 1 << 24 }));

// The HARTCrew.page(kind, id) call of every crew page in www/, from the pages themselves.
function sitePages() {
  const out = [];
  const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).forEach((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p);
    else if (e.name.endsWith(".html")) {
      for (const m of fs.readFileSync(p, "utf8").matchAll(/HARTCrew\.page\("([\w-]+)", "([\w-]*)"\)/g)) {
        out.push({ page: path.relative(WWW, p), kind: m[1], id: m[2] });
      }
    }
  });
  walk(path.join(WWW, "crew"));
  return out.sort((a, b) => a.page.localeCompare(b.page));
}

// One page drawn by the crew.js at crewPath (scripts/build_static.js's stub page), from a fresh copy of the data.
async function render(crewPath, kind, id, opts = {}) {
  const data = JSON.parse(JSON.stringify(opts.data || CREW_JSON));
  const { ctx, links, ...page } = await draw(crewPath, kind, id, { ...opts, data, base: "../../" });
  if (opts.keep) Object.assign(opts.keep, { ctx, links }); // a test that calls HARTCrew.lib after the page is drawn
  return page;
}

// Every site page, on the local desk and on the public site.
async function renderAll(crewPath) {
  const out = {};
  for (const p of sitePages()) {
    for (const pub of [false, true]) out[p.page + (pub ? " (public)" : "")] = await render(crewPath, p.kind, p.id, { public: pub });
  }
  return out;
}

const CREW_JS = path.join(WWW, "js", "crew.js");

async function main() {
  const pages = sitePages();
  assert.ok(pages.length >= 20, "found only " + pages.length + " crew pages");

  // Every page renders without a load error.
  const all = await renderAll(CREW_JS);
  for (const [page, r] of Object.entries(all)) {
    assert.deepStrictEqual(r.errors, [], page);
    assert.ok(r.wrote["crew-root"] && !r.wrote["crew-root"].startsWith("LOAD ERROR"), page + " drew nothing");
  }

  // A sheet: its title, and its own colours bright with the rest dimmed (or every colour when the job has them all).
  const job = CREW_JSON.jobs.find((j) => j.colors && j.colors.length && j.colors.length < CREW_JSON.colors.length);
  const sheet = await render(CREW_JS, "sheet", job.id);
  assert.strictEqual(sheet.title, job.code + " " + job.name + " — HART");
  const mine = (sheet.wrote["crew-root"].match(/class="is-mine"/g) || []).length;
  const other = (sheet.wrote["crew-root"].match(/class="is-other"/g) || []).length;
  assert.deepStrictEqual([mine, mine + other], [job.colors.length, CREW_JSON.colors.length]);

  // The source buttons are for the local desk only.
  const tt = CREW_JSON.timetable;
  assert.ok(tt.source, "TT-23 has a source file");
  assert.match((await render(CREW_JS, "tt23", "")).wrote["crew-root"], /Source pptx/);
  assert.doesNotMatch((await render(CREW_JS, "tt23", "", { public: true })).wrote["crew-root"], /Source pptx/);

  // The archive map page says it is the archive and links to the current map.
  const arch = await render(CREW_JS, "map-archive", CREW_JSON.maps[0].id);
  assert.match(arch.title, /^Archive: /);
  assert.strictEqual(arch.crumbs.length, 3);

  // A value from the data is escaped.
  const data = JSON.parse(JSON.stringify(CREW_JSON));
  data.timetable.note = '<b>"x"</b> & y';
  assert.match((await render(CREW_JS, "tt23", "", { data })).wrote["crew-root"], /&lt;b&gt;&quot;x&quot;&lt;\/b&gt; &amp; y/);

  // The static copy has no control that needs a script, and its step boxes are disabled.
  for (const p of sitePages()) {
    const r = await render(CREW_JS, p.kind, p.id, { public: true, still: true });
    assert.deepStrictEqual(r.errors, [], p.page);
    assert.doesNotMatch(r.wrote["crew-root"], /<button|data-zoom|Tap /, p.page);
    for (const box of r.wrote["crew-root"].match(/<input[^>]*>/g) || []) assert.match(box, / disabled>$/, p.page);
  }

  // The ten map pages carry the lede the script writes.
  for (const p of sitePages().filter((x) => x.kind.startsWith("map") && !x.kind.startsWith("maps"))) {
    const lede = /id="page-lede">([^<]*)</.exec(fs.readFileSync(path.join(WWW, p.page), "utf8"));
    assert.strictEqual(lede[1].replace(/&amp;/g, "&"), (await render(CREW_JS, p.kind, p.id)).wrote["page-lede"], p.page);
  }

  // A chip keeps its ink when a colour is missing or is not hex, and the operators cards' chips follow the same rule.
  const inks = {};
  await render(CREW_JS, "colors", "", { keep: inks });
  const inkOf = (c) => /--chip-ink:([^"]*)"/.exec(inks.ctx.HARTCrew.chip(c))[1];
  assert.deepStrictEqual([{ hex: "#FF0000" }, { ink: "#fff" }, { hex: "red", ink: "#fff" }, { hex: 5, ink: "#fff" }].map(inkOf),
    ["", "#fff", "#fff", "#fff"]);
  const cards = fs.readFileSync(path.join(WWW, "operators", "cards", "index.html"), "utf8");
  const pairs = [...cards.matchAll(/--chip:(#[0-9A-Fa-f]{3,6});--chip-ink:(#[0-9A-Fa-f]{3,6})/g)];
  assert.ok(pairs.length, "no chips on the operators cards");
  for (const [, hex, ink] of pairs) assert.strictEqual(inkOf({ hex, ink }), ink, hex);

  // An unknown job or map is the page's load error, naming it.
  const lost = await render(CREW_JS, "sheet", "no-such-job");
  assert.strictEqual(lost.wrote["crew-root"], "LOAD ERROR: No job no-such-job");
  assert.deepStrictEqual(lost.errors, ["No job no-such-job"]);

  // crew.json that does not load: the load error links the schematic PDF, which opens without it.
  const failed = {};
  const gone = await render(CREW_JS, "sheet", job.id, { fail: true, keep: failed });
  assert.strictEqual(gone.wrote["crew-root"], "LOAD ERROR: data/crew.json 404");
  assert.ok(failed.links.includes("crew/maps/schematic/system-schematic.pdf"), failed.links.join(", "));

  // The step ticks: kept per job, and a browser with no storage (it throws) starts clear and keeps drawing.
  const kept = {};
  await render(CREW_JS, "sheet", job.id, { keep: kept });
  const lib = kept.ctx.HARTCrew.lib;
  lib.writeTicks(job, [true, false, true]);
  assert.deepStrictEqual(Array.from(lib.readTicks(job)), [true, false, true]);
  const noStore = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  const closed = {};
  const blocked = await render(CREW_JS, "sheet", job.id, { keep: closed, localStorage: noStore });
  assert.deepStrictEqual(blocked.errors, []);
  assert.match(blocked.wrote["crew-root"], /data-step="0"/);
  assert.deepStrictEqual(Array.from(closed.ctx.HARTCrew.lib.readTicks(job)), []);
  closed.ctx.HARTCrew.lib.writeTicks(job, [true]); // does not throw

  // The map viewer's zoom: 1 to 6, about the stage centre when no point is given, and back to fit on reset.
  assert.deepStrictEqual([lib.clampScale(0.2), lib.clampScale(2.5), lib.clampScale(10)], [1, 2.5, 6]);
  const stage = { scrollLeft: 0, scrollTop: 0, getBoundingClientRect: () => ({ width: 400, height: 300, left: 0, top: 0 }) };
  const img = { style: { width: "100%" } };
  Object.defineProperty(img, "offsetWidth", { get: () => (parseFloat(img.style.width) / 100) * 400 });
  Object.defineProperty(img, "offsetHeight", { get: () => (parseFloat(img.style.width) / 100) * 300 });
  const zoom = lib.stageZoom(stage, img);
  zoom.set(2);
  assert.deepStrictEqual([zoom.scale(), img.style.width, stage.scrollLeft, stage.scrollTop], [2, "200%", 200, 150]);
  zoom.set(100, 0, 0);
  assert.deepStrictEqual([zoom.scale(), stage.scrollLeft, stage.scrollTop], [6, 600, 450]);
  zoom.reset();
  assert.deepStrictEqual([zoom.scale(), img.style.width, stage.scrollLeft, stage.scrollTop], [1, "100%", 0, 0]);

  console.log("crew pages: " + Object.keys(all).length + " renders OK");
}

if (require.main === module) {
  const i = process.argv.indexOf("--dump");
  if (i !== -1) renderAll(path.resolve(process.argv[i + 1])).then((o) => console.log(JSON.stringify(o, null, 1)));
  else main().catch((e) => { console.error(e); process.exit(1); });
}

module.exports = { render, renderAll, sitePages };
