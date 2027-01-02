// What www/js/crew.js keeps in the browser (run: node crew_pages_test.js): the step ticks and the map viewer's zoom.
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const CREW_JS = path.join(__dirname, "..", "..", "js", "crew.js");

// crew.js's library, loaded with no page and this localStorage.
function load(localStorage) {
  const ctx = { localStorage };
  ctx.window = ctx;
  vm.runInNewContext(fs.readFileSync(CREW_JS, "utf8"), ctx);
  return ctx.HARTCrew.lib;
}

// The step ticks: kept per job under the same key as before, and a browser with no storage (it throws) starts clear.
const store = new Map();
const lib = load({ getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) });
lib.writeTicks("ck1", [true, false, true]);
assert.deepStrictEqual(Array.from(lib.readTicks("ck1")), [true, false, true]);
assert.deepStrictEqual([...store.keys()], ["hart.crew.ck1.steps"]);
const closed = load({ getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } });
assert.deepStrictEqual(Array.from(closed.readTicks("ck1")), []);
closed.writeTicks("ck1", [true]); // does not throw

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

console.log("crew pages: ticks and zoom OK");
