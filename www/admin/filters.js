/* Lane filters shared by the admin pages (lane L15 of wiki/projects/gm-pages.md): a Project picker, a State picker and
   Sort buttons (ETA, project, state, start, who). The GM page's "Lanes by project" Gantt, the Superintendent page's Next up
   list and its Up next list all mount one bar from here. Choices are kept in localStorage per page (`key`); two bars
   with the same key on one page follow each other. Items are {project, order, prio, eta_at, state, start, who, lane}; a lane's
   state is reduced to one of the State picker's words by stateOf(). The Lanes bar also hides done and merged lanes. Colours come from the page's own tokens. */
(function () {
"use strict";
const STATES = "all running review landing blocked waiting queued merged".split(" ");
const SORTS = "eta project state start who".split(" ");
/** A picker word as the page shows it. */
const label = v => ({ all: "All states", merged: "Merged today", waiting: "Waiting on you", eta: "ETA" })[v] || v[0].toUpperCase() + v.slice(1);
const STORE = "hart-filters:";
const bars = new Map();  // key -> every bar mounted with it

/** A lane state or status in the State picker's words: in checks (ci) is the merge queue (landing). */
function stateOf(status) {
  if (status === "running" || status === "remote") return "running";
  if (status === "review" || status === "in review") return "review";
  if (status === "ci" || status === "in checks") return "landing";
  if (status === "blocked") return "blocked";
  if (status === "waiting on you") return "waiting";
  if (status === "merged" || status === "done") return "merged";
  return "queued";
}

/** The saved choices, each checked against the words above; anything else falls back to the default. */
function load(key) {
  let got = {};
  try { got = JSON.parse(localStorage.getItem(STORE + key)) || {}; } catch (e) { got = {}; }
  return {
    project: typeof got.project === "string" && got.project ? got.project : "all",
    state: STATES.includes(got.state) ? got.state : "all",
    sort: SORTS.includes(got.sort) ? got.sort : (key === "gm" ? "eta" : "project"),
    done: got.done === true,
  };
}
function save(key, choice) {
  try { localStorage.setItem(STORE + key, JSON.stringify(choice)); } catch (e) { /* a private window keeps them for the visit only */ }
}

const rank = v => (Number.isInteger(v) ? v : Infinity);
const when = v => { const t = typeof v === "string" && v ? Date.parse(v) : NaN; return Number.isNaN(t) ? Infinity : t; };
const text = (a, b) => String(a || "").localeCompare(String(b || ""));
/** The comparer for a sort word. Ties keep the project page's order (`order`, else PRIO, then ETA); a missing value comes last. */
function compare(sort) {
  const prio = (a, b) => rank(a.prio) - rank(b.prio);
  const eta = (a, b) => when(a.eta_at) - when(b.eta_at);
  const project = (a, b) => text(a.project, b.project);
  const page = (a, b) => rank(a.order) - rank(b.order);
  const first = {
    eta: eta,
    project: project,
    state: (a, b) => STATES.indexOf(stateOf(a.state)) - STATES.indexOf(stateOf(b.state)),
    start: (a, b) => when(a.start) - when(b.start),
    who: (a, b) => (a.who && b.who ? text(a.who, b.who) : (a.who ? -1 : b.who ? 1 : 0)),
  }[sort];
  const order = [first, project, page, prio, eta];
  return (a, b) => {
    for (const f of order) { const d = f ? f(a, b) : 0; if (d && !Number.isNaN(d)) return d; }
    return text(a.lane, b.lane);
  };
}

function css() {
  if (document.getElementById("hart-filters-css")) return;
  const s = document.createElement("style");
  s.id = "hart-filters-css";
  s.textContent = ".fbar{display:flex;flex-wrap:wrap;align-items:center;gap:.4em .9em;margin:.5em 0 .7em;font-size:.82rem}" +
    ".fbar label{display:flex;align-items:center;gap:.4em;color:var(--mute)}" +
    ".fbar select{padding:.3em .5em;font-size:.82rem;min-width:0;max-width:11em}" +
    ".fbar .fsort{display:flex;align-items:center;gap:.3em;color:var(--mute)}" +
    ".fbar .fsort button{padding:.3em .6em;font-size:.8rem}" +
    ".fbar .fcount{margin-left:auto;color:var(--mute)}";
  document.head.append(s);
}

const el = (tag, attrs, ...kids) => {
  const n = document.createElement(tag);
  Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v));
  n.append(...kids);
  return n;
};

/** Mount a bar in `host`. `onChange(choice)` runs after each change, also one made by another bar with the same key.
    Returns {choice(), projects(list), count(shown, all, noun)}: `projects` sets the picker's [{id, title}] list. */
function mount(host, key, onChange) {
  css();
  const choice = load(key);
  const uid = key + "-" + (bars.get(key) || []).length;
  const pick = el("select", { id: "f-project-" + uid });
  const state = el("select", { id: "f-state-" + uid });
  STATES.forEach(v => state.append(el("option", { value: v }, label(v))));
  const buttons = SORTS.map(v => el("button", { type: "button", "data-sort": v }, label(v)));
  const sort = el("span", { class: "fsort", role: "group", "aria-label": "Sort by" }, "Sort ", ...buttons);
  const tally = el("span", { class: "fcount", "aria-live": "polite" });
  const bar = el("div", { class: "fbar", role: "group", "aria-label": "Filters" },
    el("label", { for: pick.id }, "Project ", pick), el("label", { for: state.id }, "State ", state), sort, tally);
  // why: only the Lanes bar hides done and merged; picking "Merged today" shows them anyway
  const done = key === "super-lanes" ? el("input", { type: "checkbox", id: "f-done-" + uid }) : null;
  if (done) bar.insertBefore(el("label", { for: done.id }, done, "Done and merged"), tally);
  host.prepend(bar);
  let list = [];
  const self = {
    choice: () => ({ ...choice, project: list.some(p => p.id === choice.project) ? choice.project : "all" }),
    projects(next) {
      list = next;
      pick.replaceChildren(el("option", { value: "all" }, "All projects"), ...list.map(p => el("option", { value: p.id }, p.title || p.id)));
      self.paint();
    },
    count(shown, all, noun) { tally.textContent = (shown === all ? all : shown + " of " + all) + " " + noun; },
    paint() {
      pick.value = self.choice().project;
      state.value = choice.state;
      if (done) done.checked = choice.done;
      buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.sort === choice.sort)));
    },
  };
  const set = patch => {
    Object.assign(choice, patch);
    save(key, choice);
    bars.get(key).forEach(b => { if (b !== self) b.sync(choice); });
    self.paint();
    onChange(self.choice());
  };
  self.sync = next => { Object.assign(choice, next); self.paint(); onChange(self.choice()); };
  pick.addEventListener("change", () => set({ project: pick.value }));
  state.addEventListener("change", () => set({ state: state.value }));
  if (done) done.addEventListener("change", () => set({ done: done.checked }));
  sort.addEventListener("click", e => { const b = e.target.closest("button[data-sort]"); if (b) set({ sort: b.dataset.sort }); });
  bars.set(key, [...(bars.get(key) || []), self]);
  self.paint();
  return self;
}

/** The lanes of work.projects that pass a choice, as Gantt data: projects in the sort order, each with only the
    lanes in the chosen state. A project left with none is dropped. */
function projects(work, c) {
  const eta = l => (OPENISH(l) ? l.eta_at : "");
  const item = (p, l) => ({ project: p.title || p.id, prio: l.prio, eta_at: eta(l), state: (typeof l.state === "string" && l.state) || l.status, start: l.started || l.planned_start, who: l.who, lane: l.id });
  const rows = (work.projects || []).filter(p => p && (c.project === "all" || p.id === c.project)).map(p => {
    const lanes = (p.lanes || []).filter(l => c.state === "all" || stateOf(l.state || l.status) === c.state);
    const top = lanes.map(l => item(p, l)).sort(compare(c.sort))[0] || {};
    return { p: { ...p, lanes }, key: { ...top, project: p.title || p.id, eta_at: soonest(lanes.map(eta)) } };
  }).filter(r => r.p.lanes.length);
  return rows.sort((a, b) => compare(c.sort)(a.key, b.key)).map(r => r.p);
}
const OPENISH = l => stateOf(l.status) !== "merged";
const soonest = list => list.filter(Boolean).sort((a, b) => when(a) - when(b))[0] || "";

window.HartFilters = { STATES, SORTS, stateOf, compare, mount, projects };
})();
