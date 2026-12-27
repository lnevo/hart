// The shared admin filters, www/admin/filters.js: stateOf and compare, the pieces the Superintendent page's Lanes by
// project table (and its Next up and Up next lists) use to keep and order rows (run: node filters_test.js).
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const window = {};
const admin = name => fs.readFileSync(path.join(__dirname, "..", "..", "admin", name), "utf8");
const ctx = vm.createContext({ window, document: {}, localStorage: {} });
vm.runInContext(admin("admin-wire.js"), ctx);
vm.runInContext(admin("filters.js"), ctx);
const F = window.HartFilters;

assert.deepStrictEqual(["running", "remote", "review", "ci", "merged", "done", "blocked", "queued", undefined].map(F.stateOf),
  ["running", "running", "review", "landing", "merged", "merged", "blocked", "queued", "queued"]);
assert.deepStrictEqual(["in review", "in checks", "waiting on you"].map(F.stateOf), ["review", "landing", "waiting"]);

const lanes = [
  { project: "Roster log", lane: "Join", prio: 2, eta_at: "2026-12-19T16:00:00-05:00", status: "queued" },
  { project: "Golden V3", lane: "Cache", prio: 1, eta_at: "2026-12-19T14:30:00-05:00", status: "ci" },
  { project: "Golden V3", lane: "Gate", prio: 1, eta_at: "2026-12-19T15:15:00-05:00", status: "queued" },
  { project: "Roster log", lane: "Writer", eta_at: "2026-12-19T13:00:00-05:00", status: "running" },
];
const order = sort => lanes.slice().sort(F.compare(sort)).map(l => l.lane);
assert.deepStrictEqual(order("eta"), ["Writer", "Cache", "Gate", "Join"]);
assert.deepStrictEqual(order("project"), ["Cache", "Gate", "Join", "Writer"]);  // older data: PRIO, no PRIO last
const paged = [{ lane: "b", project: "P", order: 1, who: "Ann", start: "2026-12-19T12:00:00Z", state: "queued" },
  { lane: "a", project: "P", order: 0, state: "blocked" }, { lane: "c", project: "P", order: 2, who: "Bo", start: "2026-12-19T11:00:00Z", state: "running" }];
const by = sort => paged.slice().sort(F.compare(sort)).map(l => l.lane);
assert.deepStrictEqual([by("project"), by("state"), by("start"), by("who")], [["a", "b", "c"], ["c", "a", "b"], ["c", "b", "a"], ["b", "c", "a"]]);
assert.deepStrictEqual(lanes.filter(l => F.stateOf(l.status) === "queued").map(l => l.lane), ["Join", "Gate"]);
// A lane's state is hartState's: a `state` that is not text leaves the status to file the lane.
const work = { projects: [{ id: "p", lanes: [{ id: "bad", state: { a: 1 }, status: "running" }, { id: "q", status: "queued" }] }] };
const ids = state => F.projects(work, { project: "all", state, sort: "project" }).flatMap(p => p.lanes.map(l => l.id)).join();
assert.deepStrictEqual([ids("running"), ids("queued")], ["bad", "q"]);
const two = { projects: [{ id: "a", lanes: [{ status: "queued" }] }, { id: "b", lanes: [{ state: { a: 1 }, status: "running" }] }] };
assert.strictEqual(F.projects(two, { project: "all", state: "all", sort: "state" }).map(p => p.id).join(), "b,a");
console.log("filters_test: ok");
