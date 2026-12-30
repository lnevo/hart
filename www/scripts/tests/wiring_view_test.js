// The wiring viewer, www/js/wiring.js, on a small inventory in a stub page (run: node wiring_view_test.js): the
// search rules, the tabs and their counts, the port map, the URL state, and the errors for a broken inventory.
"use strict";
const assert = require("assert");
const path = require("path");
const { loadPage, same, WWW } = require("./stub_page.js");

const WIRING_JS = path.join(WWW, "js", "wiring.js");
const DROPDOWN_JS = path.join(WWW, "js", "wiring-dropdown.js");
const IDS = ["wr-q", "wr-tabs", "wr-view", "wr-dialog", "wr-dialog-title", "wr-dialog-body", "wr-source", "wr-close", "wr-filters"];

const pin = (port, n, device, kind, extra) => Object.assign({ pin: n, port, device, kind, place: "West" }, extra || {});
const INV = {
  source: { version: "v86" },
  levels: ["Lower", "Main", "Upper"],
  nodes: [
    {
      id: "C4", address: "4", location: "West - Lower", type: "Client", turnouts: ["Switch 3"], signals: ["6LB"], blockNames: ["Track 1"],
      outputs: [{ board: "OU1", rail: "12V", pins: [pin("C4-OU1-1", 1, "Switch 3 N", "motor"), pin("C4-OU1-2", 2, "6LB R", "lamp", { color: "R", head: "6LB" })] }],
      inputs: [{ board: "IN1", pins: [pin("C4-IN1-1", 1, "Switch 3 N FB", "feedback")] }],
      detectors: [{ detector: "C4-B1", channels: [{ channel: "1", port: "C4-B1-1", block: "Track 1" }] }],
    },
    { id: "C35", address: "35", location: "East", type: "Client", turnouts: ["Switch 35"], signals: [], blockNames: [] },
    { id: "C33", address: "33", location: "West - Main", type: "Client", turnouts: [], signals: [], blockNames: [] },
  ],
  signals: [
    { head: "6LB", mast: "6LB", disc: "S", node: "C4", place: "West", type: "Digicon searchlight", lamps: { R: "C4-OU1-2" }, status: "wired" },
    { head: "6LA", mast: "6LA", disc: "S", node: "C4", place: "West", type: "Digicon searchlight", lamps: { R: "C4-OU1-3" }, status: "planned" },
    { head: "6R T", mast: "6R", disc: "T", node: "C4", place: "West", type: "Digicon searchlight", lamps: {}, status: "not placed" },
  ],
  turnouts: [
    { name: "Switch 3", half: "", node: "C4", motorN: "C4-OU1-1", signals: { entry: "6LB" } },
    { name: "Switch 35", half: "35a", node: "C35", signals: {} },
    { name: "Switch 35", half: "35b", node: "C35", signals: {} },
  ],
  blocks: [{ port: "C4-B1-1", node: "C4", block: "Track 1", area: "West" }],
};

async function page(search, inv) {
  const p = loadPage(WIRING_JS, { ids: IDS, json: { "data/wiring-inventory.json": inv || INV }, search, before: [DROPDOWN_JS] });
  await p.ctx.HARTWiring.mount();
  return p;
}

async function main() {
  const { ctx } = await page("");
  const lib = ctx.HARTWiring.lib;

  // The search: "sw 35" and "switch35" mean Switch 35, and a number matches whole.
  same(lib.terms("sw 35"), ["switch 35"]);
  same(lib.terms("Switch35"), ["switch 35"]);
  same(lib.terms("  "), []);
  assert.ok(lib.hit("Switch 3 N", lib.terms("switch 3")));
  assert.ok(!lib.hit("Switch 35 N", lib.terms("switch 3")), "Switch 3 does not find Switch 35");
  assert.ok(lib.hit("6LA 6LB", lib.terms("6l")), "letters match partway");

  // The index: masts from the heads, pins by port, and a missing list is an error naming it.
  const ix = lib.indexInventory(INV);
  same(ix.masts.map((m) => m.key), ["6LB", "6LA", "6R"]);
  same(ix.masts.map((m) => m.status), ["wired", "planned", "not placed"]);
  same(ix.places, { zones: ["East", "West"], levels: ["Lower", "Main"] });
  assert.strictEqual(ix.pinByPort["C4-IN1-1"].device, "Switch 3 N FB");
  assert.throws(() => lib.indexInventory(Object.assign({}, INV, { blocks: undefined })), /has no blocks list/);
  assert.throws(() => lib.indexInventory(Object.assign({}, INV, { source: {} })), /no source version/);

  // A board with nothing at a pin shows a spare there.
  same(lib.pinAt(INV.nodes[0].outputs[0], 5), { pin: 5, kind: "spare", port: "" });

  // Matches and tabs: a crossover's halves count once, and a tab with nothing found is marked while searching.
  const res = lib.matchInventory(ix, "switch 35");
  same(res.nodes.map((n) => n.id), ["C35"]);
  assert.strictEqual(lib.groupTurnouts(res.turnouts).length, 1);
  const tabs = lib.tabsHtml(res, "turnouts", "switch 35");
  assert.match(tabs, /data-tab="turnouts" aria-selected="true">Turnouts <span class="wr-count">1</);
  assert.match(tabs, /data-tab="signals" aria-selected="false" class="is-empty">/);

  // Nothing found: the message names the search, escaped.
  const none = lib.matchInventory(ix, "<b>");
  assert.match(lib.viewHtml("nodes", none, INV.signals, "<b>"), /Nothing here matches “&lt;b&gt;”/);

  // The port map: the chosen pin is selected and described; a node with no boards says so.
  const map = lib.portMapHtml(INV.nodes[0], "C4-OU1-2");
  assert.match(map, /class="wr-pin k-lamp c-R is-sel" data-port="C4-OU1-2"/);
  assert.match(map, /Signal lamp, red/);
  assert.match(map, /Block detectors/);
  assert.strictEqual(lib.portMapHtml(INV.nodes[1], ""), '<p class="muted">This node has no output or input boards in the inventory.</p>');

  // Planned and not placed masts: a badge, a note, and a not placed head with no pins.
  const sigs = lib.viewHtml("signals", lib.matchInventory(ix, ""), INV.signals, "");
  assert.match(sigs, /<h3>6LA<\/h3><span class="wr-status s-planned">planned<\/span>/);
  assert.match(sigs, /<h3>6R<\/h3><span class="wr-status s-not-placed">not placed<\/span>/);
  assert.match(sigs, /no pins yet/);
  same(lib.matchInventory(ix, "not placed").signals.map((m) => m.key), ["6R"]);

  // Filters: zone, level and node keep each tab to their nodes; the node list follows the zone and level.
  same(lib.matchInventory(ix, "", { zone: "West" }).nodes.map((n) => n.id), ["C4", "C33"]);
  same(lib.matchInventory(ix, "", { zone: "West", level: "Main" }).nodes.map((n) => n.id), ["C33"]);
  same(lib.matchInventory(ix, "", { level: "Main" }).signals, []);
  same(lib.matchInventory(ix, "", { at: "C35" }).turnouts.map((t) => t.half), ["35a", "35b"]);
  // Several at once: any chosen zone, any chosen level, any chosen node; an old single value is one choice.
  same(lib.matchInventory(ix, "", { zone: ["West", "East"] }).nodes.map((n) => n.id), ["C4", "C35", "C33"]);
  same(lib.matchInventory(ix, "", { zone: ["West"], level: ["Lower", "Main"] }).nodes.map((n) => n.id), ["C4", "C33"]);
  same(lib.matchInventory(ix, "", { level: ["Lower", "Main"] }).nodes.map((n) => n.id), ["C4", "C33"]);
  same(lib.matchInventory(ix, "", { zone: ["West"], at: ["C4", "C35"] }).nodes.map((n) => n.id), ["C4"]);
  same(lib.matchInventory(ix, "", { at: ["C4", "C35"] }).nodes.map((n) => n.id), ["C4", "C35"]);
  same(lib.matchInventory(ix, "switch", { at: ["C35", "C33"] }).turnouts.map((t) => t.half), ["35a", "35b"]);
  same(lib.matchInventory(ix, "", { zone: [], level: [], at: [] }).nodes.length, 3);
  same(lib.list("West, North,West"), ["West", "North"]);
  const fh = lib.filtersHtml(ix, { zone: ["West"], level: [], at: [] });
  assert.match(fh, /<input type="checkbox" id="wr-zone-West" name="wr-zone" value="West" checked>/);
  assert.ok(!/aria-haspopup/.test(fh), "a checkbox panel is not a menu");
  assert.match(fh, /aria-expanded="false" aria-controls="wr-panel-zone">Zones: West<\/button>/);
  assert.match(fh, /id="wr-panel-zone" role="group" aria-labelledby="wr-lbl-zone" hidden>/);
  assert.match(fh, /aria-controls="wr-panel-level">All levels<\/button>/);
  assert.match(lib.filtersHtml(ix, { zone: [], level: [], at: [], open: "level" }), /aria-expanded="true" aria-controls="wr-panel-level"/);
  assert.strictEqual(ctx.HARTWiringDropdown.summary("Zones", "All zones", ["West", "North"]), "Zones: West, North");
  assert.strictEqual(ctx.HARTWiringDropdown.summary("Nodes", "All nodes", ["a", "b", "c", "d"]), "Nodes: 4 chosen");
  assert.match(fh, /name="wr-zone" value="East"><span>East/);
  assert.ok(!/value="C35"/.test(fh), "a node outside the zone is not offered");
  assert.match(fh, /id="wr-clear"/);
  assert.ok(!/id="wr-clear"/.test(lib.filtersHtml(ix, { zone: [], level: [], at: [] })));

  // Values in the URL the inventory does not have drop out; a node the zones and levels exclude does too.
  same(lib.knownFilters(ix, { zone: ["Bogus", "West"], level: ["Nowhere"], at: ["C99", "C4", "C35"] }), { zone: ["West"], level: [], at: ["C4"] });

  // Typed ids: a node, a pin of a node, and nothing for an unknown node.
  same(lib.nodeQuery("c4-ou1-2", ix.nodeById), { node: "C4", pin: "C4-OU1-2" });
  same(lib.nodeQuery("c35", ix.nodeById), { node: "C35", pin: "" });
  assert.strictEqual(lib.nodeQuery("C9", ix.nodeById), null);

  // URL state: ?signal= is a signals search, an unknown tab is Nodes, and the URL leaves out what is default.
  same(lib.stateFromUrl("?signal=6LB"), { tab: "signals", q: "6LB", node: "", pin: "", zone: [], level: [], at: [], open: "" });
  same(lib.stateFromUrl("?zone=West&level=Lower&at=C4").at, ["C4"]);
  same(lib.stateFromUrl("?zone=West,North&level=Main&at=C4,C13").at, ["C4", "C13"]);
  same(lib.stateFromUrl("?zone=West&zone=North&level=Main").zone, ["West", "North"]);
  assert.strictEqual(lib.urlFor({ tab: "signals", q: "", node: "", pin: "", zone: ["West", "North"], level: ["Main"], at: [] }), "?tab=signals&zone=West%2CNorth&level=Main");
  assert.strictEqual(lib.stateFromUrl("?tab=bogus").tab, "nodes");
  assert.strictEqual(lib.urlFor({ tab: "nodes", q: "", node: "", pin: "x" }), "");
  assert.strictEqual(lib.urlFor({ tab: "blocks", q: "T 1", node: "C4", pin: "C4-B1-1" }), "?tab=blocks&q=T+1&node=C4&pin=C4-B1-1");

  // The page: the source line, the Nodes tab, and ?node= opening that node's port map.
  const home = await page("");
  assert.strictEqual(home.els["wr-source"].innerHTML, "From the LCOS layout inventory v86.");
  assert.match(home.els["wr-view"].innerHTML, /data-node="C4"/);
  assert.strictEqual(home.els["wr-view"].className, "wr-view view-nodes");
  const opened = await page("?node=C4&pin=C4-OU1-1");
  assert.strictEqual(opened.els["wr-dialog"].getAttribute("open"), "");
  assert.match(opened.els["wr-dialog-title"].innerHTML, /^C4 <small class="muted">radio 4 · West - Lower<\/small>$/);
  assert.match(opened.els["wr-dialog-body"].innerHTML, /is-sel" data-port="C4-OU1-1"/);
  assert.strictEqual(opened.urls[opened.urls.length - 1], "/page/?node=C4&pin=C4-OU1-1");

  // A filter in the URL draws its chips ticked and keeps the view to it; ticking a zone adds it, and a chosen node
  // the zones leave out drops.
  const filtered = await page("?zone=West&at=C4");
  assert.match(filtered.els["wr-filters"].innerHTML, /id="wr-at-C4" name="wr-at" value="C4" checked>/);
  assert.ok(!/data-node="C35"/.test(filtered.els["wr-view"].innerHTML));
  const tick = (name, value, checked) => filtered.els["wr-filters"].listeners.change.forEach((f) => f({ target: { name, value, checked } }));
  tick("wr-zone", "East", true);
  assert.strictEqual(filtered.urls[filtered.urls.length - 1], "/page/?zone=West%2CEast&at=C4");
  assert.match(filtered.els["wr-view"].innerHTML, /data-node="C4"/);
  assert.ok(!/data-node="C35"/.test(filtered.els["wr-view"].innerHTML));
  // The drop-down button opens its panel and a second press closes it; Escape closes it too.
  const btn = (k) => ({ closest: (sel) => (sel === "[data-dd-btn]" ? { getAttribute: () => k } : null) });
  filtered.els["wr-filters"].listeners.click.forEach((f) => f({ target: btn("zone") }));
  assert.match(filtered.els["wr-filters"].innerHTML, /aria-expanded="true" aria-controls="wr-panel-zone"/);
  filtered.els["wr-filters"].listeners.click.forEach((f) => f({ target: btn("zone") }));
  assert.match(filtered.els["wr-filters"].innerHTML, /aria-expanded="false" aria-controls="wr-panel-zone"/);
  tick("wr-zone", "West", false);
  assert.strictEqual(filtered.urls[filtered.urls.length - 1], "/page/?zone=East");

  // An unknown zone or node in the URL is dropped at load, so the tabs are not emptied by a value with no box.
  const bogus = await page("?zone=Bogus&at=C99");
  assert.match(bogus.els["wr-view"].innerHTML, /data-node="C35"/);
  assert.strictEqual(bogus.urls[bogus.urls.length - 1], "/page/");

  // Enter on a pin id opens its node; closing clears the node and the pin from the URL.
  const typed = await page("");
  typed.els["wr-q"].value = "c4-in1-1";
  typed.els["wr-q"].listeners.keydown.forEach((f) => f({ key: "Enter" }));
  assert.match(typed.els["wr-dialog-body"].innerHTML, /is-sel" data-port="C4-IN1-1"/);
  typed.els["wr-close"].listeners.click.forEach((f) => f());
  assert.strictEqual(typed.urls[typed.urls.length - 1], "/page/");

  // A two-head mast reads "6R (2)" in its node's Signals list and "2 heads" on its card, so masts are not counted
  // as heads.
  const twoHead = JSON.parse(JSON.stringify(INV));
  twoHead.signals.push({ head: "6R B", mast: "6R", disc: "B", node: "C4", place: "West", type: "Digicon searchlight", lamps: {}, status: "not placed" });
  const cards = await page("", twoHead);
  assert.match(cards.els["wr-view"].innerHTML, /<dt>Signals<\/dt><dd>6LB, 6LA, 6R \(2\)<\/dd>/);
  const sigTab = await page("?tab=signals", twoHead);
  assert.match(sigTab.els["wr-view"].innerHTML, /<h3>6R <small class="muted">2 heads<\/small><\/h3>/);
  assert.match(sigTab.els["wr-view"].innerHTML, /<h3>6LB<\/h3>/);

  // A page without one of its elements is an error naming it.
  const broken = loadPage(WIRING_JS, { ids: IDS.filter((i) => i !== "wr-close"), json: { "data/wiring-inventory.json": INV }, before: [DROPDOWN_JS] });
  await assert.rejects(broken.ctx.HARTWiring.mount(), /the wiring page has no #wr-close/);

  console.log("wiring_view_test: ok");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
