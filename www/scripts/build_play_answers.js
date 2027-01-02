#!/usr/bin/env node
/* Writes the data of play/answers.html, the answer key for Extra East: HART Railroad, from the island shifts in www/play/runs.js
   and the road runs in www/play/road.js, passenger.js, pcy.js and pir.js (with the shared road-engine.js and warrant.js).
   Each run's build() runs DRAWS times, each time with its own seeded random stream and a stand-in for the game's
   helpers, so every branch a draw can take is seen. Each run lists
   every question it can ask; words a draw changes (a time, a count) show as [varies]. Questions asked from inside an
   after() or info callback are not seen; none are today. A road run lists the questions that depend on the path
   through H.key(question), which the game ignores.
   A run with a `warrants` list (the PIR run) gets a Warrants block: each warrant it can give, a box to a line.
   The page is www/astro/src/pages/play/answers.astro. `--check` exits 1 when the data is out of date. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const PLAY = path.join(__dirname, "..", "play");
const RUNS = path.join(PLAY, "runs.js");
const EXAM = path.join(PLAY, "..", "exam");
/* The road runs' scripts, in load order: the Standard Code signals, the shared engine and track warrant form, then the runs. */
const ROAD = [path.join(EXAM, "signals.js"), path.join(PLAY, "road-engine.js"), path.join(PLAY, "..", "js", "track-warrant.js"), path.join(PLAY, "warrant.js"), path.join(PLAY, "road.js"), path.join(PLAY, "passenger.js"), path.join(PLAY, "pcy.js"), path.join(PLAY, "pir.js")];
const OUT = path.join(PLAY, "..", "astro", "src", "data", "play-answers.json");
const TUMBLR = "https://www.tumblr.com/pittsburghohiovalleyrailroad/";
/* The section and source names, and the labels, the game shows (js/game-engine.js). */
const ENGINE = require(path.join(PLAY, "..", "js", "game-engine.js"));
const SEC = ENGINE.SECTIONS;
const srcLabel = (s) => ENGINE.srcLabel(s, ENGINE.PLAY_DOTLESS);
const { esc } = ENGINE;
/* The start screen's groups: the heading and its line, in the order the key lists them. */
const GROUPS = { island: ["On the island", "Pittsburgh & Ohio Valley · 1979 to 1990"], chartiers: ["Up the Chartiers", "Chartiers Valley · 1949 to 1997"] };
const DRAWS = 400; // runs per shift; enough to see every branch of today's draws

/* Strip tags until none are left, so a nested <scr<script>ipt> goes too. */
const stripTags = (h) => { let s = String(h), p; do { p = s; s = s.replace(/<[^>]*>/g, ""); } while (s !== p); return s; };
const text = (h) => stripTags(h).replace(/&nbsp;/g, " ").replace(/&amp;/g, "&");

function seeded(n) {
  let a = n >>> 0;
  return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

/* One body for all the draws: where they differ word by word, the word shows as [varies]. */
function merge(bodies) {
  if (bodies.length === 1) return bodies[0];
  const split = bodies.map((b) => b.split(" "));
  if (split.some((w) => w.length !== split[0].length)) return bodies[0];
  return split[0].map((w, i) => (split.every((x) => x[i] === w) ? w : "[varies]")).join(" ");
}

/* The shifts in the order the game lists them, with every question each can ask. */
function groupOf(id, def) {
  const g = def.group || "island";
  if (!GROUPS[g]) throw new Error(`run ${id} has group "${g}", which is not in GROUPS`);
  return g;
}

function extract(src) {
  const sandbox = vm.createContext({ window: {} });
  vm.runInContext(src, sandbox, { filename: RUNS });
  for (const f of ROAD) vm.runInContext(fs.readFileSync(f, "utf8"), sandbox, { filename: f });
  const runs = sandbox.window.NevilleRuns;
  const shifts = [];
  for (const [id, def] of Object.entries(runs)) {
    const byKey = new Map(); // title|right -> the question, with every body a draw gave it
    const idSeed = [...id].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619), 2166136261);
    for (let d = 0; d < DRAWS; d++) {
      const R = seeded(idSeed + d * 7919);
      const S = { pace: 1, parAdd: 0, clock: 0, jobs: [] };
      const ask = (o) => { const key = o.title + "|" + o.right; const q = byKey.get(key); if (q) q.bodies.add(o.body); else byKey.set(key, Object.assign({}, o, { bodies: new Set([o.body]) })); return null; };
      const H = {
        ask, key: (o) => { ask(o); },
        info: () => null, mv: () => null, wait: () => null, done: () => null,
        front: () => {}, scene: () => null, next: () => {}, renderStatus: () => {}, finish: () => {}, $: () => null, srcHtml: () => "", shuffle: (a) => a,
        rnd: (a, b) => a + Math.floor(R() * (b - a + 1)), pick: (a) => a[Math.floor(R() * a.length)],
        fmt: (m) => String(m), esc, log: () => {}, addTime: () => 0, get S() { return S; }, get R() { return R; },
      };
      def.build(H);
    }
    const qs = [...byKey.values()].map((q) => Object.assign(q, { body: merge([...q.bodies]) }));
    shifts.push({ id, def, qs, group: groupOf(id, def), say: sandbox.window.RoadEngine && sandbox.window.RoadEngine.twc ? sandbox.window.RoadEngine.twc.SAY : null });
  }
  return shifts;
}

/* The warrants a run can give, each box as the dispatcher reads it, so a player can check a copy. */
function warrantsData(s) {
  if (!s.def.warrants) return null;
  const lines = (w) => Object.keys(w.boxes).map(Number).sort((a, b) => a - b).map((b) => `Box ${b}. ${s.say[b](w.boxes[b])}.`);
  return s.def.warrants.map((x) => ({ no: x.no, at: x.at, note: x.note || "", forms: x.forms.map((f) => ({ label: f.label || "", lines: lines(f.w) })) }));
}

/* The answer key's data: the start screen's groups, each shift and its questions. Fields set as HTML by the page
   (body, extra, why) hold the game's own markup; plain words put in them are escaped here. */
function render(shifts) {
  const total = shifts.reduce((n, s) => n + s.qs.length, 0);
  let n = 0;
  const question = (o) => {
    n++;
    const opts = [{ t: o.right, ok: true }, ...o.wrong.map((w) => ({ t: w[0], ok: false, why: w[2] }))].sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : 0)); // code-point order: the same on every host
    return {
      search: [o.title, text(o.body), o.right, ...o.wrong.map((w) => w[0]), o.why, srcLabel(o.src)].join(" ").toLowerCase(),
      meta: `${n} · ${srcLabel(o.src)} · ${SEC[o.sec] || o.sec}`,
      title: o.title,
      body: o.body,
      extra: o.extra || "",
      options: opts.map((x) => ({ t: x.t, ok: x.ok })),
      why: esc(o.why),
      wrong: opts.filter((x) => !x.ok && x.why).map((x) => ({ t: x.t, why: x.why })),
      source: { label: srcLabel(o.src), href: o.url ? (o.url.startsWith("http") ? o.url : TUMBLR + o.url) : "" },
    };
  };
  const groups = Object.keys(GROUPS).map((g) => ({
    title: GROUPS[g][0],
    span: GROUPS[g][1],
    runs: shifts.filter((s) => s.group === g).map((s) => ({
      id: s.id, code: s.def.code, name: s.def.name, dateLine: s.def.dateLine, warrants: warrantsData(s), questions: s.qs.map(question),
    })),
  }));
  return { total, groups };
}

if (require.main === module) {
  const json = JSON.stringify(render(extract(fs.readFileSync(RUNS, "utf8"))), null, 1) + "\n";
  if (process.argv.includes("--check")) {
    const cur = fs.existsSync(OUT) ? fs.readFileSync(OUT, "utf8") : "";
    if (cur !== json) { console.error(`${path.basename(OUT)} is out of date: run node www/scripts/build_play_answers.js`); process.exit(1); }
    console.log(`${path.basename(OUT)} is current`);
  } else {
    fs.writeFileSync(OUT, json);
    console.log("Wrote " + OUT);
  }
}
module.exports = { extract, render, stripTags };
