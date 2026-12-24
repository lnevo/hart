// The alert bell's kinds, grace and order, www/admin/alert-bell.js (run: node admin_alert_bell_test.js).
const assert = require("assert");
const path = require("path");
const A = require(path.join(__dirname, "..", "..", "admin", "alert-bell.js"));

const MIN = 60000;
const now = new Date(2026, 11, 19, 13, 0, 0).getTime();
const iso = ms => new Date(ms).toISOString();
const lane = (id, minsPast) => ({ id, status: "running", eta_at: iso(now - minsPast * MIN) });
const work = (grace, lanes) => ({ ok: true, data: { eta_grace: grace == null ? undefined : { minutes: grace }, projects: [{ id: "p", title: "Proj", status: "running", lanes }] } });
const none = { ok: true, data: { decisions: [] } };
const calm = { ok: true, data: { now: { ts: iso(now), wan_ok: true, jmri_up: true, status: { inet: "good", pi: "good" } }, alerts: [] } };
const ids = rows => rows.map(r => r.id).sort();

// Grace: the feed's minutes kept between 10 and 60; none in the feed is the 10 minute floor.
assert.strictEqual(A.graceMinutes(work(25, [])), 25);
assert.strictEqual(A.graceMinutes(work(3, [])), 10);
assert.strictEqual(A.graceMinutes(work(500, [])), 60);
assert.strictEqual(A.graceMinutes(work(null, [])), 10);
assert.strictEqual(A.graceMinutes({ ok: false, data: null }), 10);
assert.strictEqual(A.graceNote(25), "Overdue = more than 25 min past ETA");

// Overdue: a lane 1 minute late raises nothing; past the grace it does.
assert.deepStrictEqual(ids(A.alertRows(work(25, [lane("a", 1), lane("b", 25), lane("c", 26)]), none, calm, now)), ["late-p-c"]);
const late = A.alertRows(work(25, [lane("c", 26)]), none, calm, now);
assert.strictEqual(late.length, 1);
assert.strictEqual(late[0].type, "late");
assert.strictEqual(late[0].severity, "alert");
assert.strictEqual(late[0].raised, now - 26 * MIN + 25 * MIN);
// A done lane, or a project that is not running, is never overdue.
assert.deepStrictEqual(A.alertRows(work(10, [{ id: "d", status: "merged", eta_at: iso(now - 90 * MIN) }]), none, calm, now), []);

// Decisions: every waiting one is an alert, linked to the Headquarters list.
const sum = { ok: true, data: { decisions: [{ id: "D1", title: "Pick a color", at: iso(now - 30 * MIN) }, { title: "No id", at: iso(now - 5 * MIN) }, { id: "bad", title: "x", at: "nope" }] } };
const dec = A.alertRows(work(10, []), sum, calm, now);
assert.deepStrictEqual(dec.map(r => r.type), ["decision", "decision"]);
assert.ok(dec.every(r => r.href.indexOf("/admin/#decisions") === 0 && r.severity === "alert"));
assert.strictEqual(dec[0].href, "/admin/#decisions");

// Network: internet or JMRI down, a bad link, CRIT/ERROR lines and WARN lines that say unreachable, from the newest batch only.
const t0 = "2026-12-19T12:55";
const bad = { ok: true, data: { now: { ts: iso(now), wan_ok: false, jmri_up: false, status: { inet: "good", pi: "bad" } }, alerts: [
  { t: t0, level: "WARN", text: "Orbi sat3 UNREACHABLE (100% ping loss)" },
  { t: t0, level: "WARN", text: "1 Orbi satellite backhaul(s) degraded" },
  { t: t0, level: "CRIT", text: "Router reboot" },
  { t: "2026-12-19T12:40", level: "ERROR", text: "An older batch" }] } };
const net = A.alertRows(work(10, []), none, bad, now);
assert.ok(net.every(r => r.type === "network" && r.severity === "alert"));
assert.deepStrictEqual(ids(net), ["net-jmri", "net-line-orbi-sat3-unreachable-100-ping-loss", "net-line-router-reboot", "net-link-pi", "net-wan"]);
// Healthy network and a WARN that is not a fault: nothing. A batch over 30 minutes old: nothing.
assert.deepStrictEqual(A.alertRows(work(10, []), none, calm, now), []);
const warn = { ok: true, data: { now: calm.data.now, alerts: [{ t: t0, level: "WARN", text: "satellite backhaul degraded" }] } };
assert.deepStrictEqual(A.networkRows(warn, now, ""), []);
const old = { ok: true, data: { now: calm.data.now, alerts: [{ t: "2026-12-19T11:00", level: "CRIT", text: "Old" }] } };
assert.deepStrictEqual(A.networkRows(old, now, ""), []);
// Raised is when the fault began: a line standing over three batches takes the first of the run, a gap breaks the run,
// and a flag fault keeps the first sample time it was seen at until it clears.
const stand = "Orbi sat3 UNREACHABLE";
const run = { ok: true, data: { now: calm.data.now, alerts: [
  { t: "2026-12-19T12:55", level: "WARN", text: stand }, { t: "2026-12-19T12:50", level: "WARN", text: stand },
  { t: "2026-12-19T12:45", level: "WARN", text: stand }, { t: "2026-12-19T12:40", level: "WARN", text: "Other" },
  { t: "2026-12-19T12:35", level: "WARN", text: stand }] } };
assert.strictEqual(A.networkRows(run, now, "")[0].raised, Date.parse("2026-12-19T12:45"));
const stDown = ts => ({ ok: true, data: { now: { ts: iso(ts), wan_ok: false, jmri_up: true, status: {} }, alerts: [] } });
assert.strictEqual(A.networkRows(stDown(now - 120 * MIN), now, "")[0].raised, now - 120 * MIN);
assert.strictEqual(A.networkRows(stDown(now), now, "")[0].raised, now - 120 * MIN);
A.networkRows(calm, now, "");
assert.strictEqual(A.networkRows(stDown(now), now, "")[0].raised, now);
// A standing outage sits below a newer decision.
const dnew = { ok: true, data: { decisions: [{ id: "d", at: iso(now - 10 * MIN), title: "Pick" }] } };
const mix = A.order(A.alertRows(work(10, []), dnew, stDown(now - 120 * MIN), now));
assert.deepStrictEqual(mix.map(r => r.type), ["decision", "network"]);

// A feed that failed to read raises nothing; the page shows it stale.
assert.deepStrictEqual(A.alertRows({ ok: false }, { ok: false }, { ok: false }, now), []);

// Order: unacknowledged above acknowledged, newest first inside each group, ties in feed order.
const mk = (id, raised, acknowledged) => ({ id, raised, acknowledged });
const sorted = A.order([mk("old", 1, false), mk("ack-new", 9, true), mk("new", 5, false), mk("ack-old", 2, true), mk("tie1", 3, false), mk("tie2", 3, false)]);
assert.deepStrictEqual(sorted.map(a => a.id), ["new", "tie1", "tie2", "old", "ack-new", "ack-old"]);

// Bad input is refused: a link that would run script, a saved acknowledgement cookie or first-seen store that is not what
// was written, and an alert line with no readable time.
assert.deepStrictEqual([" javascript:x", "data:x", "", undefined, " /a "].map(A.safeHref), ["/admin/signals/", "/admin/signals/", "/admin/signals/", "/admin/signals/", "/a"]);
for (const bad of ["%5B1%5D", "5", "junk%", "{"]) {
  global.document = { cookie: "hart_alert_acks=" + bad };
  assert.deepStrictEqual(A.loadAcks(), {}, bad);
}
for (const stored of ["{", "5", "null"]) {
  delete require.cache[require.resolve(path.join(__dirname, "..", "..", "admin", "alert-bell.js"))];
  const B = require(path.join(__dirname, "..", "..", "admin", "alert-bell.js"));
  B.localStorage = { getItem: () => stored, setItem: () => {} };
  assert.strictEqual(B.networkRows(stDown(now), now, "")[0].raised, now, stored);
}
const untimed = { ok: true, data: { now: calm.data.now, alerts: [{ t: "bad", level: "CRIT", text: "x" }, null, { level: "CRIT" }] } };
assert.deepStrictEqual(A.networkRows(untimed, now, ""), []);
console.log("admin_alert_bell_test ok");
