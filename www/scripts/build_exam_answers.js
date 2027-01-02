#!/usr/bin/env node
/* Writes the data of exam/answers.html, the answer key for the Extra East game, from the ask({...}) calls in the game's scripts
   (www/exam/run.js and the run files). The calls are read as object literals, never run: a name the game fills in at
   play time (station, train, clock time) shows as [station], [train] or […]. The reference panels come from the game's
   data module (exam/run-data.js: STATIONS, REGULARS, TIME_ORDER, SHEET_NOTES, TWC_PLAN), which run.html loads too, and
   the track warrant form (js/track-warrant.js). The page is www/astro/src/pages/exam/answers.astro. `--check` exits 1
   when the data is out of date. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
/* The section and source names, and the source labels, the game shows (js/game-engine.js). */
const ENGINE = require(path.join(__dirname, "..", "js", "game-engine.js"));

const EXAM = path.join(__dirname, "..", "exam");
/* The game's tables, the same object run.html loads before run.js. */
const DATA = require(path.join(EXAM, "run-data.js"));
/* The game's scripts in run.html's order, each with the run its questions belong to. A question in one of the event
   pools (POOLS) takes the pool's place instead. */
const RUN_FILES = { "run-tto.js": "1949 run", "run-1949.js": "1949 run", "run-modern.js": "Modern run", "run-signals.js": "Signals run", "run-yard.js": "Yard job" };
/* The game's other scripts, which hold no questions: an ask({ in one of them, or a run file in neither list, stops
   the build, so no question is left out of the key unseen. */
const NO_QUESTIONS = ["run.js", "run-data.js", "run-title.js"];
function checkRunFiles(dir = EXAM) {
  for (const file of fs.readdirSync(dir).filter(f => /^run.*\.js$/.test(f)).sort()) {
    if (file in RUN_FILES) continue;
    if (!NO_QUESTIONS.includes(file)) throw new Error(`${file}: a run file the answer key does not know; add it to RUN_FILES or NO_QUESTIONS`);
    if (fs.readFileSync(path.join(dir, file), "utf8").includes("ask({")) throw new Error(`${file} asks a question; add it to RUN_FILES`);
  }
}
/* The scripts as [{file, where, src}]. */
const readRun = () => {
  checkRunFiles();
  return Object.entries(RUN_FILES).map(([file, where]) => ({ file, where, src: fs.readFileSync(path.join(EXAM, file), "utf8") }));
};
const OUT = path.join(EXAM, "..", "astro", "src", "data", "exam-answers.json");
const TRACK_WARRANT = path.join(EXAM, "..", "js", "track-warrant.js");

/* "run-modern.js line 12": where index `at` falls in a script. */
const lineOf = (f, at) => `${f.file} line ${f.src.slice(0, at).split("\n").length}`;

/* ---------- reading the ask({...}) calls as data ---------- */
/* The tokens of script f from index i: strings and templates come cooked, comments and regex literals are skipped. With
   `until` null, src[i] is an opening bracket and the tokens run through the one that closes it; with `until` "}", they
   run up to an unmatched "}" (the end of a template's ${...}). Returns {toks, end}, end the closing bracket's index.
   A token is {t: "str"|"num"|"name"|"punct"|"tpl"|"re", v, at}; a template's is {t: "tpl", quasis, exprs, at}, exprs
   holding each ${...} as its own tokens. */
const OPEN = { "{": "}", "[": "]", "(": ")" };
const PUNCT = ["...", "===", "!==", "=>", "==", "!=", "<=", ">=", "&&", "||", "??", "?.", "++", "--", "+=", "-=", "*=", "/="];
const REGEX_AFTER = new Set(["return", "typeof", "case", "in", "of", "new", "delete", "void", "throw", "else", "do", "instanceof"]);
const NUMBER = /0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/y;
const NAME = /[A-Za-z_$][\w$]*/y;
function lex(f, i, until) {
  const src = f.src, start = i, toks = [], stack = [];
  const regexMayStart = () => {
    const p = toks[toks.length - 1];
    return !p || (p.t === "punct" && !")]}".includes(p.v) && p.v !== "++" && p.v !== "--") || (p.t === "name" && REGEX_AFTER.has(p.v));
  };
  const sticky = (re) => { re.lastIndex = i; return re.exec(src)[0]; };
  while (i < src.length) {
    const c = src[i], two = src.slice(i, i + 2);
    if (/\s/.test(c)) { i++; continue; }
    if (two === "//") { const e = src.indexOf("\n", i); i = e < 0 ? src.length : e; continue; }
    if (two === "/*") {
      const e = src.indexOf("*/", i + 2);
      if (e < 0) throw new Error(`${lineOf(f, i)}: comment not closed`);
      i = e + 2; continue;
    }
    if (c === '"' || c === "'") { const s = readString(f, i); toks.push({ t: "str", v: s.v, at: i }); i = s.end + 1; continue; }
    if (c === "`") { const s = readTemplate(f, i); toks.push({ t: "tpl", quasis: s.quasis, exprs: s.exprs, at: i }); i = s.end + 1; continue; }
    if (/\d/.test(c) || (c === "." && /\d/.test(src[i + 1]))) { const m = sticky(NUMBER); toks.push({ t: "num", v: Number(m), at: i }); i += m.length; continue; }
    if (/[A-Za-z_$]/.test(c)) { const m = sticky(NAME); toks.push({ t: "name", v: m, at: i }); i += m.length; continue; }
    if (c === "/" && regexMayStart()) { toks.push({ t: "re", at: i }); i = regexEnd(f, i); continue; }
    const p = PUNCT.find(x => src.startsWith(x, i)) || c;
    if (OPEN[p]) stack.push(OPEN[p]);
    else if ("}])".includes(p)) {
      if (!stack.length && p === until) return { toks, end: i };
      if (stack.pop() !== p) throw new Error(`${lineOf(f, i)}: unbalanced ${p}`);
    }
    toks.push({ t: "punct", v: p, at: i });
    i += p.length;
    if (until === null && !stack.length) return { toks, end: i - 1 };
  }
  throw new Error(`${lineOf(f, start)}: no closing bracket`);
}

/* A string or template's text with its escapes applied, as JavaScript reads them. */
const ESCAPES = { n: "\n", t: "\t", r: "\r", b: "\b", f: "\f", v: "\v", 0: "\0", "\n": "", "\r\n": "" };
const cook = raw => raw.replace(/\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])/g, (_, e) =>
  e[0] === "u" && e.length > 1 ? String.fromCodePoint(parseInt(e.replace(/[u{}]/g, ""), 16))
    : e[0] === "x" && e.length === 3 ? String.fromCharCode(parseInt(e.slice(1), 16))
      : e in ESCAPES ? ESCAPES[e] : e);

/* The quoted string at i: {v, end}, end the closing quote's index. */
function readString(f, i) {
  const q = f.src[i];
  for (let j = i + 1; j < f.src.length; j++) {
    const c = f.src[j];
    if (c === "\\") { j++; continue; }
    if (c === "\n") break;
    if (c === q) return { v: cook(f.src.slice(i + 1, j)), end: j };
  }
  throw new Error(`${lineOf(f, i)}: string not closed`);
}

/* The template at i: {quasis, exprs, end}, its text pieces cooked and each ${...} as tokens. */
function readTemplate(f, i) {
  const quasis = [], exprs = [];
  let from = i + 1;
  for (let j = i + 1; j < f.src.length; j++) {
    const c = f.src[j];
    if (c === "\\") { j++; continue; }
    if (c === "`") { quasis.push(cook(f.src.slice(from, j))); return { quasis, exprs, end: j }; }
    if (c === "$" && f.src[j + 1] === "{") {
      quasis.push(cook(f.src.slice(from, j)));
      const r = lex(f, j + 2, "}");
      exprs.push(r.toks);
      j = r.end;
      from = j + 1;
    }
  }
  throw new Error(`${lineOf(f, i)}: template not closed`);
}

/* The index after the regex literal at i (its flags included). */
function regexEnd(f, i) {
  let inClass = false;
  for (let j = i + 1; j < f.src.length; j++) {
    const c = f.src[j];
    if (c === "\\") { j++; continue; }
    if (c === "\n") break;
    if (c === "[") inClass = true;
    else if (c === "]") inClass = false;
    else if (c === "/" && !inClass) { j++; while (/[a-z]/.test(f.src[j] || "")) j++; return j; }
  }
  throw new Error(`${lineOf(f, i)}: regex not closed`);
}

/* A name the game fills in at play time. It prints as [name]; a property of it or a call on it is one too. */
class Slot {
  constructor(name) { this.name = name; }
  [Symbol.toPrimitive]() { return `[${this.name}]`; }
}
/* The names a question may use for real: the figures it may show under its text, and Math. */
const REAL = { semSvg: DATA.semSvg, Math };
/* Math.random is left out: a question drawn at random would make the key differ from build to build. */
const RUNS_FOR_REAL = new Set([DATA.semSvg, ...Object.getOwnPropertyNames(Math).filter(k => k !== "random").map(k => Math[k]).filter(v => typeof v === "function")]);
const LITERALS = { true: true, false: false, null: null, undefined };

/* Reads one value from tokens: strings, numbers, templates, arrays, objects, + and unary -, and names with their
   properties and calls. A name not in REAL is a Slot. Anything else (a function, an operator other than +) stops the
   build: the key shows what the game shows, so a shown field must be readable as data. */
class Reader {
  constructor(f, toks) { this.f = f; this.toks = toks; this.i = 0; }
  fail(msg) {
    const t = this.toks[Math.min(this.i, this.toks.length - 1)];
    throw new Error(t ? `${lineOf(this.f, t.at)}: ${msg}` : msg);
  }
  is(v) { const t = this.toks[this.i]; return !!t && t.t === "punct" && t.v === v; }
  take(v) { if (!this.is(v)) this.fail(`expected ${v}`); this.i++; }
  /* The whole token list as one value. */
  all() {
    if (!this.toks.length) this.fail("no value");
    const v = this.value();
    if (this.i < this.toks.length) this.fail(`cannot read ${this.describe()}`);
    return v;
  }
  describe() { const t = this.toks[this.i]; return t.t === "punct" || t.t === "name" ? `"${t.v}"` : `a ${t.t}`; }
  value() {
    let v = this.unary();
    while (this.is("+")) { this.i++; v = v + this.unary(); }
    return v;
  }
  unary() {
    if (this.is("-")) { this.i++; return -this.unary(); }
    let v = this.primary();
    for (;;) {
      if (this.is(".")) {
        this.i++;
        const t = this.toks[this.i++];
        if (!t || t.t !== "name") this.fail("expected a name after .");
        v = this.member(v, t.v);
      } else if (this.is("[")) {
        this.i++;
        const k = this.value();
        this.take("]");
        v = this.member(v, k);
      } else if (this.is("(")) {
        this.i++;
        const args = this.list(")");
        v = this.call(v, args);
      } else return v;
    }
  }
  /* Values up to `close`, comma separated, a trailing comma allowed. */
  list(close) {
    const out = [];
    while (!this.is(close)) {
      out.push(this.value());
      if (!this.is(close)) this.take(",");
    }
    this.i++;
    return out;
  }
  member(v, k) {
    if (v instanceof Slot) return new Slot(`${v.name}.${String(k)}`);
    if (v === Math && typeof Math[k] === "function") return Math[k];
    return this.fail(`cannot read .${String(k)} of a value written in the question`);
  }
  call(fn, args) {
    if (fn instanceof Slot) return `[${fn.name}(…)]`;
    if (RUNS_FOR_REAL.has(fn)) return fn(...args);
    if (fn === Math.random) return this.fail("calls Math.random, which the key does not run");
    return this.fail("calls a function the key does not run");
  }
  primary() {
    const t = this.toks[this.i++];
    if (!t) return this.fail("value missing");
    if (t.t === "str" || t.t === "num") return t.v;
    if (t.t === "tpl") return t.quasis.reduce((s, q, k) => s + q + (k < t.exprs.length ? String(new Reader(this.f, t.exprs[k]).all()) : ""), "");
    if (t.t === "name") {
      if (this.is("=>")) this.fail("a function");
      if (Object.hasOwn(LITERALS, t.v)) return LITERALS[t.v];
      if (Object.hasOwn(REAL, t.v)) return REAL[t.v];
      if (t.v in globalThis) this.fail(`uses ${t.v}, which the key does not run`);
      return new Slot(t.v);
    }
    if (t.t === "punct" && t.v === "(") {
      if (this.is(")")) this.fail("a function"); // ()=>
      const v = this.value();
      this.take(")");
      if (this.is("=>")) this.fail("a function");
      return v;
    }
    if (t.t === "punct" && t.v === "[") return this.list("]");
    if (t.t === "punct" && t.v === "{") return this.object();
    this.i--;
    return this.fail(`cannot read ${this.describe()}`);
  }
  object() {
    const o = {};
    while (!this.is("}")) {
      const k = this.toks[this.i++];
      if (!k || !["name", "str", "num"].includes(k.t)) { this.i--; this.fail("expected a property name"); }
      if (this.is(":")) { this.i++; o[k.v] = this.value(); } else if (k.t === "name") { this.i--; o[k.v] = this.primary(); } else this.fail("expected :");
      if (!this.is("}")) this.take(",");
    }
    this.i++;
    return o;
  }
}

/* The top-level properties of an object literal's tokens ("{" … "}"), as [{key, toks, at}], toks the value's tokens
   unread (a shorthand property's are its name). A getter, get body(){return …}, gives the tokens of what it returns.
   A property appears once. */
const isPunct = (t, v) => !!t && t.t === "punct" && t.v === v;
function properties(f, toks) {
  const props = [];
  const last = toks.length - 1;
  for (let i = 1; i < last;) {
    const getter = toks[i].t === "name" && toks[i].v === "get" && !!toks[i + 1] && toks[i + 1].t === "name" && isPunct(toks[i + 2], "(");
    if (getter) i++;
    const k = toks[i];
    if (!["name", "str", "num"].includes(k.t)) throw new Error(`${lineOf(f, k.at)}: cannot read a property name here (a spread or a computed key)`);
    const key = String(k.v);
    if (props.some(p => p.key === key)) throw new Error(`${lineOf(f, k.at)}: ${key} is set twice`);
    const colon = isPunct(toks[i + 1], ":");
    let j = i + 1, depth = 0;
    for (; j < last; j++) {
      const v = toks[j].t === "punct" ? toks[j].v : "";
      if (depth === 0 && v === ",") break;
      if (OPEN[v]) depth++;
      else if (v && "}])".includes(v)) depth--;
    }
    props.push({ key, toks: getter ? returned(f, toks.slice(i + 1, j)) : toks.slice(colon ? i + 2 : i, j), at: k.at });
    i = j + 1;
  }
  return props;
}
/* A getter's tokens "( ) { return … }", a ; after the value allowed: the tokens of the value it returns. */
function returned(f, toks) {
  const end = toks.length - (isPunct(toks[toks.length - 2], ";") ? 2 : 1);
  const ok = isPunct(toks[0], "(") && isPunct(toks[1], ")") && isPunct(toks[2], "{") && !!toks[3] && toks[3].t === "name" &&
    toks[3].v === "return" && isPunct(toks[toks.length - 1], "}") && end > 4;
  if (!ok) throw new Error(`${lineOf(f, toks[0].at)}: a getter that does more than return one value`);
  return toks.slice(4, end);
}
/* True when the tokens choose between values at play time: ?, &&, || (or ?? and ?.), also inside a template. */
const CHOICE = new Set(["?", "&&", "||", "??", "?."]);
const choosesAtPlayTime = toks => toks.some(t => (t.t === "punct" && CHOICE.has(t.v)) || (t.t === "tpl" && t.exprs.some(choosesAtPlayTime)));
const FRIENDLY = [
  [/\[STATIONS\.\[?\w+\]?\.n\]/g, "[station]"],
  [/\[(?:p|time|o|f)\.tr\.name\]/g, "[train]"],
  [/\[(?:shown|nums)\.join\(…\)\]/g, "[order numbers]"],
  [/\[time\.no\]/g, "[order no]"],
  [/\[esc\(…\)\]/g, "[order text]"],
  [/\[fmt\(…\)\]/g, "[time]"],
  [/NaN|\[time\.L\]/g, "[n]"],
  // Any other stub: it has a dot or a call in it, which the friendly names above do not.
  [/\[\w+(?:\.[\w\[\]]+)*(?:\(…\))?\]/g, m => (/[.(]/.test(m) ? "[…]" : m)],
];
const friendly = s => FRIENDLY.reduce((t, [re, to]) => t.replace(re, to), String(s));
const { esc, srcLabel } = ENGINE;
const text = v => (v == null ? "" : friendly(v));
const ENT = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&nbsp;": " " };
const plain = s => s.replace(/<[^>]+>/g, " ").replace(/&(?:amp|lt|gt|quot|#39|nbsp);/g, e => ENT[e]).replace(/\s+/g, " ");


/* Where in the game a question is asked: inside one of the event pools, or fixed in a scene. */
const POOLS = { ROAD_TTO: "1949 run, on the road", STN_TTO: "1949 run, at a station", ROAD_TWC: "Modern run, on the road" };
/* Each pool's script and the span of its array there; each pool is declared in exactly one script. */
function poolRanges(files) {
  return Object.keys(POOLS).map(name => {
    const decl = `const ${name}=[`;
    const hits = files.filter(f => f.src.includes(decl));
    if (hits.length !== 1) throw new Error(`pool ${name} is declared in ${hits.length} scripts, not one`);
    const f = hits[0];
    const open = f.src.indexOf(decl) + decl.length - 1;
    return { name, file: f.file, from: open, to: lex(f, open, null).end };
  });
}

/* Fields the key shows. Others (ok, okText, note, after, miss) only matter during a run. */
const SHOWN = ["sec", "src", "title", "body", "right", "wrong", "why", "extra", "ref"];

/* The ask({...}) calls in script f, as [{at, props}]: the call's index and its object's top-level properties. */
function asks(f) {
  const out = [];
  const re = /\bask\(\{/g;
  let m;
  while ((m = re.exec(f.src))) out.push({ at: m.index, props: properties(f, lex(f, m.index + 4, null).toks) });
  return out;
}

/* The shown fields of one call, read as data: {key: value}. */
function shownFields(f, call) {
  const at = lineOf(f, call.at);
  const shown = call.props.filter(p => SHOWN.includes(p.key));
  // A shown field chosen at play time would show one branch as the only answer.
  const chosen = shown.filter(p => choosesAtPlayTime(p.toks)).map(p => p.key);
  if (chosen.length) throw new Error(`${at}: ${chosen.join(", ")} chosen at play time (?, && or ||); write one ask per case, or put a situational sentence in note`);
  const o = {};
  for (const p of shown) {
    try {
      o[p.key] = new Reader(f, p.toks).all();
    } catch (e) {
      throw new Error(`${at}: cannot read question's ${p.key} (${e.message})`, { cause: e });
    }
  }
  return o;
}

/* One question as the key shows it, from the call `call` in script f. */
function question(f, call, where) {
  const at = lineOf(f, call.at);
  const o = shownFields(f, call);
  if (o.extra && /\[\w/.test(String(o.extra))) throw new Error(`${at}: the figure under the question uses play-time values the key cannot draw`);
  for (const k of ["title", "body", "right", "why"]) if (!o[k]) throw new Error(`${at}: question has no ${k}`);
  if (!Array.isArray(o.wrong) || !o.wrong.length) throw new Error(`${at}: question has no wrong answers`);
  if (o.wrong.some(w => !Array.isArray(w) || !w[0])) throw new Error(`${at}: a wrong answer is not [text, effect, why]`);
  return {
    file: f.file, line: f.src.slice(0, call.at).split("\n").length, sec: o.sec, src: text(srcLabel(String(o.src || ""))),
    extra: o.extra ? String(o.extra) : "", title: text(o.title), body: text(o.body), right: text(o.right),
    wrong: o.wrong.map(w => ({ t: text(w[0]), why: text(w[2] || "") })),
    ref: o.ref ? String(o.ref) : "", why: text(o.why), where,
  };
}

/* Every question in the scripts (readRun()'s list), in order. qs.generated counts the calls drawn at a signal, which
   the key lists from signals.js instead (generatedHtml). */
function extract(files) {
  const pools = poolRanges(files);
  const qs = [];
  let generated = 0;
  for (const f of files) {
    if (!f.where) throw new Error(`${f.file}: no run named for its questions`);
    for (const call of asks(f)) {
      if (call.props.some(p => p.key === "gen")) { generated++; continue; } // gen:"speed", "route" or "plate"
      const pool = pools.find(p => p.file === f.file && call.at > p.from && call.at < p.to);
      qs.push(question(f, call, pool ? POOLS[pool.name] : f.where));
    }
  }
  qs.generated = generated;
  return qs;
}


/* signals.js, the tables the signals runs draw from (shared with the study deck): the names the pages load as globals. */
function loadSignals() {
  const SIG = require(path.join(EXAM, "signals.js"));
  if (!SIG.ASPECTS.length || !SIG.ROUTE.length || !Object.keys(SIG.PLATES).length) throw new Error("signals.js: a table is empty");
  return SIG;
}

/* The questions the signals runs draw at each signal: every speed aspect, route indication and plate, with the
   choices the game can offer. */
function generatedData(SIG) {
  const byR = Object.fromEntries(SIG.ASPECTS.map(a => [a.r, a]));
  const card = (meta, title, body, fig, right, wrongs, why) => ({
    search: plain([title, body, right, why, meta, ...wrongs].join(" ")).toLowerCase(),
    meta, title, body: esc(body), fig,
    options: [{ t: right, ok: true }, ...wrongs.map(t => ({ t }))].sort((a, b) => a.t.localeCompare(b.t)),
    why: esc(why),
  });
  const speed = SIG.ASPECTS.map(a => card(`Speed signals · 1949 Standard Code · Rule ${a.r}`, `Rule ${a.r}`, `Arms top to bottom: ${SIG.armWords(a.arms)}. What does it indicate?`,
    SIG.sigFig(a.arms), a.ind, a.w.map(r => byR[r].ind), `Rule ${a.r}, ${a.name}: ${a.ind}.`));
  const inds = [...new Set(SIG.ROUTE.map(r => r.ind))];
  const route = SIG.ROUTE.filter((r, i, all) => all.findIndex(x => x.heads === r.heads) === i).map(r => card(`Route signals · Signals guide · chart`, r.name,
    `${SIG.lampWords(r.heads)}. What does it tell you?`, SIG.lightFig(r.heads, ""), r.ind, inds.filter(t => t !== r.ind), SIG.routeWhy(r)));
  // the plates the game draws (it never draws a signal with no plate)
  const plates = Object.entries(SIG.PLATES).filter(([k]) => k !== "none").map(([k, p]) => card(`Both signals runs · Signals guide · signage`, `${p.name} at Stop`,
    `The signal shows Stop and carries ${p.with}. What do you do?`, SIG.lightFig("R", k), p.act, SIG.plateWrongs(k).map(w => w.t), p.note));
  return {
    n: speed.length + route.length + plates.length,
    groups: [{ title: "Speed semaphores (1949)", cards: speed }, { title: "Route signals (modern)", cards: route }, { title: "At a Stop: the plates", cards: plates }],
  };
}


/* ---------- references: what the game shows on its train sheet or warrant form, for questions that need it ---------- */
/* A question names one with ref:"<id>"; the game ignores the field. Each is drawn from the game's data (run-data.js). */

/* The data module's tables the references read, checked before any is used. */
function checkData(D) {
  const bad = [];
  if (!Array.isArray(D.STATIONS) || !D.STATIONS.length || D.STATIONS.some(s => typeof s.n !== "string" || typeof s.mp !== "number"))
    bad.push("STATIONS is not a list of stations with n and mp");
  if (!Array.isArray(D.REGULARS) || !D.REGULARS.length) bad.push("REGULARS is not a list of trains");
  if (!D.TIME_ORDER || typeof D.TIME_ORDER !== "object") bad.push("TIME_ORDER is missing");
  if (!D.TWC_PLAN || typeof D.TWC_PLAN.box5Lead !== "number" || !D.TWC_PLAN.warrants) bad.push("TWC_PLAN has no box5Lead or warrants");
  if (typeof D.semSvg !== "function") bad.push("semSvg is not a function");
  if (bad.length) throw new Error(`run-data.js: ${bad.join("; ")}`);
  return D;
}

/* The special instructions on the 1949 train sheet: SHEET_NOTES.tto, which renderSheet prints. */
function specialInstructions(SHEET_NOTES) {
  if (!SHEET_NOTES || typeof SHEET_NOTES !== "object") throw new Error("run-data.js: no SHEET_NOTES");
  const notes = SHEET_NOTES.tto;
  if (!Array.isArray(notes) || !notes.length || notes.some(t => typeof t !== "string" || !t))
    throw new Error("run-data.js: SHEET_NOTES.tto is not a list of special instructions");
  return notes;
}

/* A warrant of the modern run's TWC_PLAN as the key shows it: {no, at, boxes: {n: {vals, some}}}.
   A box that is null in the plan is set at play time and shows as its slot, such as [time]; a box of a draw is on the
   warrant in some runs only. A box may appear only once across the boxes and the draws. */
function warrant(plan, name) {
  const w = plan.warrants && plan.warrants[name];
  if (!w || !w.no || !w.boxes) throw new Error(`run-data.js: TWC_PLAN has no warrant ${name} with a no and boxes`);
  const boxes = {};
  const put = (n, vals, some) => {
    if (boxes[n]) throw new Error(`run-data.js: warrant ${w.no} sets box ${n} twice`);
    if (vals !== null && !Array.isArray(vals)) throw new Error(`run-data.js: warrant ${w.no} box ${n} is not a list or null`);
    boxes[n] = { vals, some };
  };
  for (const [n, vals] of Object.entries(w.boxes)) put(n, vals, false);
  for (const [draw, sets] of Object.entries(w.draws || {})) {
    if (!Array.isArray(sets) || sets.length !== 2) throw new Error(`run-data.js: warrant ${w.no} draw ${draw} is not a pair of box sets`);
    for (const set of sets) for (const [n, vals] of Object.entries(set)) put(n, vals, true);
  }
  return { no: w.no, at: w.at, boxes };
}

/* A warrant as the key's page draws it: its number and time, and a row for each box with the line as HTML. */
function warrantRows(w, BOXES) {
  const words = Object.fromEntries(BOXES);
  const rows = Object.keys(w.boxes).map(Number).sort((a, b) => a - b).map(n => {
    if (!words[n]) throw new Error(`run-data.js: warrant ${w.no} uses box ${n}, which js/track-warrant.js BOXES does not define`);
    const { vals, some } = w.boxes[n];
    const slots = words[n].match(/\{\w+\}/g) || [];
    if (vals && vals.length !== slots.length) throw new Error(`run-data.js: warrant ${w.no} box ${n} has ${vals.length} values for ${slots.length} blanks`);
    let i = 0;
    const line = words[n].replace(/\{(\w+)\}/g, (_, slot) => vals ? `<b>${esc(vals[i++])}</b>` : `<b>[${SLOT[slot] || slot}]</b>`);
    return { n, line, some };
  });
  return { no: w.no, at: w.at, rows };
}
const SLOT = { s: "station", t: "track", time: "time", train: "train", w: "warrant", mph: "mph", txt: "instructions" };

/* The time order the game writes at an open office (TIME_ORDER), filled with the first of each choice it makes, on the
   first westward regular train (REGULARS). */
function timeOrder({ TIME_ORDER: T, REGULARS }) {
  const train = REGULARS.find(tr => tr.dir === "W");
  if (!Array.isArray(T.no) || !Array.isArray(T.late) || !T.late.length || typeof T.words !== "function")
    throw new Error("run-data.js: TIME_ORDER needs no, late and words");
  if (!train) throw new Error("run-data.js: REGULARS has no westward train");
  return { no: String(T.no[0]), train: train.name, L: String(T.late[0]), words: T.words(train.name, T.late[0]) };
}

/* The track warrant form's boxes (js/track-warrant.js), loaded as the page loads it. */
function warrantBoxes() {
  const ctx = { window: {} };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(TRACK_WARRANT, "utf8"), ctx, { filename: TRACK_WARRANT });
  const TW = ctx.window.TrackWarrant;
  if (!TW || !Array.isArray(TW.BOXES) || !TW.BOXES.length) throw new Error("js/track-warrant.js: no BOXES on window.TrackWarrant");
  return TW.BOXES;
}

/* The reference panels, by id, from the game's data D (run-data.js by default). The page lays each out by its id. */
function references(D = DATA) {
  checkData(D);
  const BOXES = warrantBoxes();
  const plan = D.TWC_PLAN;
  const stations = D.STATIONS.map(st => [st.n, st.mp.toFixed(1), st.sd ? "yes" : "no", [st.off ? "open office (D)" : "", st.yl ? "yard limits" : ""].filter(Boolean).join(", ")]);
  const ord = timeOrder(D);
  return {
    tt: {
      label: "Show the time-table",
      title: "Time-table No 12, Kestrel Valley Second Subdivision",
      stations,
      instructions: specialInstructions(D.SHEET_NOTES),
    },
    order: { label: "Show the order", title: "The time order", no: ord.no, words: ord.words, train: ord.train, late: ord.L },
    w101: { label: "Show warrant 101", title: "Track warrant 101", warrant: warrantRows(warrant(plan, "w1"), BOXES), lead: plan.box5Lead },
    w102: { label: "Show warrant 102", title: "Track warrant 102", warrant: warrantRows(warrant(plan, "w2"), BOXES) },
  };
}

/* ---------- the page's data ---------- */
/* The questions' references and sections must be known ones. */
function checkQuestions(qs, SEC, REFS) {
  const badRef = qs.find(q => q.ref && !REFS[q.ref]);
  if (badRef) throw new Error(`${badRef.file} line ${badRef.line}: unknown reference "${badRef.ref}" (known: ${Object.keys(REFS).join(", ")})`);
  const unknown = qs.filter(q => !Object.hasOwn(SEC, q.sec));
  if (unknown.length) throw new Error(`${unknown[0].file} line ${unknown[0].line}: unknown section "${unknown[0].sec}"`);
}

/* Question number n as a card: its text, its reference button, its choices and the rule behind it. */
function questionCard(q, n, REFS) {
  const ref = q.ref ? REFS[q.ref] : null;
  const search = plain([q.title, q.body, q.right, q.src, q.why, ...q.wrong.flatMap(w => [w.t, w.why]), ref ? refText(ref) : ""].join(" ")).toLowerCase();
  // Alphabetical, so the right answer is not always first when answers are hidden.
  const options = [{ t: q.right, ok: true }, ...q.wrong].sort((a, b) => a.t.localeCompare(b.t)).map(o => ({ t: o.t, ok: !!o.ok, why: o.why || "" }));
  return { search, meta: `${n} · ${q.where} · ${q.src}`, title: q.title, body: q.body, fig: q.extra || "", ref: ref ? q.ref : "", options, why: q.why };
}

/* A reference's words, so that filtering finds the questions that open it. */
const refText = r => [r.title, r.words, ...(r.stations || []).flat(), ...(r.instructions || []), ...(r.warrant ? [r.warrant.no, r.warrant.at, ...r.warrant.rows.map(x => x.line)] : [])].filter(Boolean).join(" ");

/* The answer key's data: qs grouped by the deck's sections SEC, the reference dialogs REFS, the signals run's tables GEN.
   body, fig and why hold the game's own markup, which the page sets as HTML. */
function render(qs, SEC, REFS = {}, GEN = { n: 0, groups: [] }) {
  checkQuestions(qs, SEC, REFS);
  let n = 0;
  const sections = Object.keys(SEC).map(id => {
    const list = qs.filter(q => q.sec === id);
    const questions = list.map((q, i) => questionCard(q, n + 1 + i, REFS));
    n += list.length;
    return { id, name: SEC[id], questions };
  }).filter(s => s.questions.length);
  return { total: n, sections, signals: GEN, refs: REFS };
}

function main() {
  const files = readRun();
  const qs = extract(files);
  const calls = files.reduce((n, f) => n + (f.src.match(/\bask\(\{/g) || []).length, 0);
  if (qs.length + qs.generated !== calls) throw new Error(`read ${qs.length} questions and ${qs.generated} signal templates but the game's scripts have ${calls} ask({ calls`);
  const GEN = qs.generated ? generatedData(loadSignals()) : { n: 0, groups: [] };
  const json = JSON.stringify(render(qs, ENGINE.DECK_SECTIONS, references(), GEN), null, 1) + "\n";
  if (process.argv.includes("--check")) {
    const cur = fs.existsSync(OUT) ? fs.readFileSync(OUT, "utf8") : "";
    if (cur !== json) {
      console.error("www/astro/src/data/exam-answers.json is out of date: run node www/scripts/build_exam_answers.js");
      process.exit(1);
    }
    console.log(`exam-answers.json up to date (${qs.length} questions)`);
    return;
  }
  fs.writeFileSync(OUT, json);
  console.log(`wrote ${path.relative(process.cwd(), OUT)} (${qs.length} questions)`);
}

if (require.main === module) {
  try { main(); } catch (e) { console.error(`build_exam_answers: ${e.message}`); process.exit(1); }
}
module.exports = { DATA, readRun, checkRunFiles, extract, render, references, specialInstructions, warrant, warrantRows, loadSignals, generatedData };
