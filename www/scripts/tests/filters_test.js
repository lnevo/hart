// The shared admin filters, www/admin/filters.js: stateOf and compare, the pieces the Superintendent page's Lanes by
// project table (and its Next up and Up next lists) use to keep and order rows (run: node filters_test.js).
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const window = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "..", "admin", "filters.js"), "utf8"), { window, document: {}, localStorage: {} });
const F = window.HartFilters;

assert.deepStrictEqual(["running", "remote", "review", "ci", "merged", "done", "blocked", "queued", undefined].map(F.stateOf),
  ["running", "running", "review", "landing", "merged", "merged", "queued", "queued", "queued"]);

const lanes = [
  { project: "Roster log", lane: "Join", prio: 2, eta_at: "2026-12-19T16:00:00-05:00", status: "queued" },
  { project: "Golden V3", lane: "Cache", prio: 1, eta_at: "2026-12-19T14:30:00-05:00", status: "ci" },
  { project: "Golden V3", lane: "Gate", prio: 1, eta_at: "2026-12-19T15:15:00-05:00", status: "queued" },
  { project: "Roster log", lane: "Writer", eta_at: "2026-12-19T13:00:00-05:00", status: "running" },
];
const order = sort => lanes.slice().sort(F.compare(sort)).map(l => l.lane);
assert.deepStrictEqual(order("priority"), ["Cache", "Gate", "Join", "Writer"]);  // no PRIO comes last
assert.deepStrictEqual(order("eta"), ["Writer", "Cache", "Gate", "Join"]);
assert.deepStrictEqual(order("project"), ["Cache", "Gate", "Join", "Writer"]);
assert.deepStrictEqual(lanes.filter(l => F.stateOf(l.status) === "queued").map(l => l.lane), ["Join", "Gate"]);
console.log("filters_test: ok");
