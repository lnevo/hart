// The GM page's network timetable layout, www/admin/timetable-layout.js (run: node admin_timetable_layout_test.js).
// Runs the approved mockup's rebuild cases: the current mesh and cases A to G, plus H and I.
const assert = require("assert");
const path = require("path");
const T = require(path.join(__dirname, "..", "..", "admin", "timetable-layout.js"));

const key = (key, label, how) => ({ key, label, how });
const node = (name, parent, hops, clients, ms, keys = []) => ({ name, parent, hops, backhaul: parent ? "Good" : "\u2014", clients, loss: 0, ms, keys });
const sample = {
  now: { ts: "2026-12-19T12:15:01", inet_ms: 16.7, wan_ok: true, status: { inet: "good", orbi: "good", pi: "good", mt300n: "good" }, pi_ap: "MT3000/RPi-JMRI", pi_ms: 12.1, jmri_up: true },
  mesh: {
    nodes: [
      node("Orbi Router", null, 0, 27, 8.5, [key("minipc", "MINIPC", "5G"), key("mt300n", "MT3000", "wired")]),
      node("Orbi Satellite-1", "Orbi Router", 1, 6, 15.6),
      node("Orbi Satellite-3", "Orbi Satellite-1", 2, 3, 19.2),
      node("Orbi Satellite-2", "Orbi Router", 1, 8, 9.8, [key("mac", "Mac mini", "5G")])
    ],
    unplaced: 2
  },
  train_ap: { ssid: "RPi-JMRI", radio: "2.4 GHz ch11 + 5 GHz ch100" },
  train_clients: { label: "live", clients: [1, 2, 3] }
};
const sat = i => "Orbi Satellite-" + i;
const host = (d, i) => d.mesh.nodes.find(n => n.name === (i ? sat(i) : "Orbi Router"));
const cases = {
  current: () => {},
  a: d => { host(d, 3).parent = "Orbi Router"; },
  b: d => { host(d, 3).parent = sat(2); },
  c: d => { host(d, 3).parent = "Orbi Router"; d.mesh.nodes = d.mesh.nodes.filter(n => n.name !== sat(1)); },
  d: d => { d.mesh.nodes.push({ ...host(d, 3), name: sat(4), parent: sat(2), clients: 2, ms: 21.4 }); },
  e: d => { for (const n of d.mesh.nodes) if (n.parent) n.parent = "Orbi Router"; host(d, 1).keys.push(host(d, 2).keys.pop()); },
  f: d => { host(d, 2).parent = sat(1); host(d, 3).parent = sat(2); },
  g: d => { delete d.train_ap; delete d.train_clients; host(d, 0).keys = host(d, 0).keys.filter(k => k.key !== "mt300n"); d.now.pi_ap = null; },
  h: d => { host(d, 1).keys.push(host(d, 0).keys.shift()); host(d, 3).keys.push(host(d, 2).keys.pop()); },
  i: d => { host(d, 3).parent = sat(2); host(d, 3).keys.push(host(d, 0).keys.shift()); }
};
const plan = (name, mutate = d => d) => {
  const d = structuredClone(sample);
  cases[name](d);
  mutate(d);
  const built = T.stops(d, Date.parse(d.now.ts));
  return T.layout(built.tree);
};
const names = p => p.rows.map(r => r.name);

// Every case: no crossings, at most four lanes, one lane per row, and each row after the first has a parent on an earlier row.
for (const c of Object.keys(cases)) {
  const p = plan(c);
  assert.deepStrictEqual(p.crossings, [], "crossings in case " + c);
  assert.ok(p.lane + 1 <= 4, "more than four lanes in case " + c + ": " + (p.lane + 1));
  p.rows.forEach((r, i) => {
    assert.ok(Number.isInteger(r.lane) && r.lane >= 0 && r.lane <= p.lane, "lane of " + r.name);
    if (i) assert.ok(p.rows.indexOf(r.parent) >= 0 && p.rows.indexOf(r.parent) < i, r.name + " follows its parent in case " + c);
  });
}

// The current mesh lists satellites in mesh order (Satellite-3 right after its parent Satellite-1) and a left rail from Internet to RPi-JMRI.
const cur = plan("current");
assert.deepStrictEqual(names(cur), ["Internet", "Used today", "Orbi Router", "Orbi Satellite-1", "Orbi Satellite-3", "Orbi Satellite-2", "MINIPC", "Mac mini", "MT3000", "RPi-JMRI"]);
assert.strictEqual(cur.rows[0].lane, 0);
assert.strictEqual(cur.rows.at(-1).lane, 0);

// A branch is one straight line from its parent's dot: Satellite-3 continues the Router to Satellite-1 line at the same angle.
const ys = cur.rows.map((r, i) => 20 + i * 34);
cur.rows.forEach((r, i) => { r.y = ys[i]; });
T.columns(cur.rows, 11);
const [, , router, s1, s3] = cur.rows;
const slope = (a, b) => (b.x - a.x) / (b.y - a.y);
assert.ok(Math.abs(slope(router, s1) - slope(s1, s3)) < 1e-9, "Router, Satellite-1 and Satellite-3 are on one line");
assert.ok(s3.x > s1.x, "Satellite-3 is right of Satellite-1");
// Satellites off the Router share one column; their lines fan out from the Router at different angles without a joint.
const s2c = cur.rows.find(r => r.name === "Orbi Satellite-2");
assert.strictEqual(s1.x, s2c.x, "Satellite-1 and Satellite-2 are in the same column");
assert.ok(s1.y - router.y < s2c.y - router.y, "Satellite-1 is the shallower line");
// A device on an off-trunk satellite continues that satellite's line too (Router, Satellite-2, Mac mini).
const s2 = cur.rows.find(r => r.name === "Orbi Satellite-2"), mac = cur.rows.find(r => r.name === "Mac mini");
assert.ok(Math.abs(slope(router, s2) - slope(s2, mac)) < 1e-9, "Router, Satellite-2 and Mac mini are on one line");
// Devices on the Router stay on the trunk's rail.
assert.strictEqual(cur.rows.find(r => r.name === "MINIPC").x, router.x);

// Bandwidth used today sits right below Internet: MB under 1 GB, GB (two decimals) from 1 GB, "not recorded" when a reading is missing.
const used = (mut) => plan("current", mut).rows[1];
assert.strictEqual(used(d => { d.now.today_down_mb = 9380; d.now.today_up_mb = 620; }).mid, "9.16 GB down \u00b7 620 MB up");
assert.strictEqual(used(d => { d.now.today_down_mb = 1023.6; d.now.today_up_mb = 1024; }).mid, "1024 MB down \u00b7 1.00 GB up");
assert.strictEqual(used(d => { delete d.now.today_up_mb; }).mid, "not recorded");
assert.strictEqual(used(d => { delete d.now.today_down_mb; delete d.now.today_up_mb; }).mid, "not recorded");
assert.strictEqual(used(d => {}).lane, 0, "on the left rail, so its drop is straight");
assert.ok(used(d => { d.now.today_down_mb = 5; d.now.today_up_mb = 5; }).sub, "a child row, like MINIPC and Mac mini");

// A count of one is singular everywhere.
const one = plan("current", d => { d.mesh.nodes.forEach(n => { n.clients = 1; }); d.train_clients.clients = [1]; });
assert.deepStrictEqual(one.rows.filter(r => /client/.test(r.mid)).map(r => r.mid), ["1 client", "1 client", "1 client", "1 client", "1 client"]);
assert.strictEqual(plan("current").rows.find(r => r.name === "MT3000").mid, "3 clients");

// A rebuilt mesh lists the added or moved stops once each, and a stop with no train network drops MT3000 and RPi-JMRI.
assert.ok(names(plan("d")).includes(sat(4)));
assert.ok(!names(plan("g")).includes("MT3000") && !names(plan("g")).includes("RPi-JMRI"));

// The same input gives the same layout, whatever the order of the nodes and the keys, and whatever the readings.
for (const c of Object.keys(cases)) {
  const first = plan(c);
  const shuffled = plan(c, d => { d.mesh.nodes.reverse(); d.mesh.nodes.forEach(n => n.keys.reverse()); });
  assert.deepStrictEqual(names(shuffled), names(first), "order in case " + c);
  assert.deepStrictEqual(shuffled.lanes, first.lanes, "lanes in case " + c);
  const loaded = plan(c, d => { d.mesh.nodes.forEach(n => { n.ms += 5; n.clients += 1; }); });
  assert.deepStrictEqual(names(loaded), names(first), "readings in case " + c);
}

// No usable mesh gives no tree.
for (const bad of [null, {}, { mesh: { nodes: [null, "x", {}] } }]) assert.strictEqual(T.stops(bad, 0), null);

// IP addresses never reach a label.
const masked = plan("current", d => { host(d, 2).keys[0].label = "Mac 10.0.0.5"; });
assert.ok(names(masked).includes("Mac [hidden]"));
// A large mesh (six satellites, two devices each) is laid out within the search budget, not by trying every order.
const big = structuredClone(sample);
for (let i = 4; i <= 7; i++) big.mesh.nodes.push(node(sat(i), "Orbi Router", 1, 1, 10));
big.mesh.nodes.forEach(n => { if (n.parent) n.keys = [key("a" + n.name, "A " + n.name, "5G"), key("b" + n.name, "B " + n.name, "5G")]; });
const t0 = Date.now();
const bigPlan = T.layout(T.stops(big, Date.parse(big.now.ts)).tree);
assert.ok(Date.now() - t0 < 10000, "large mesh took " + (Date.now() - t0) + " ms");
assert.deepStrictEqual(bigPlan.crossings, []);
assert.deepStrictEqual(names(T.layout(T.stops(big, Date.parse(big.now.ts)).tree)), names(bigPlan), "large mesh is repeatable");
console.log("ok");
