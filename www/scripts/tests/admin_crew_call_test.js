// The sessions on the GM and Transportation pages, www/admin/crew-call.js, and the Rules page's notes sent as tickets
// (run: node admin_crew_call_test.js).
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const admin = name => fs.readFileSync(path.join(__dirname, "..", "..", "admin", name), "utf8");

(async () => {
  const ctx = { window: {}, Date };
  vm.createContext(ctx);
  vm.runInContext(admin("crew-call.js"), ctx);
  const C = ctx.window.HARTCrewCall, now = "2026-12-30";
  const s = (title, date, status, yes = 0) => ({ title, date, status, summary: { yes, maybe: 1, no: 2, min_crew: 4 } });
  const answer = (status, body) => { ctx.fetch = async () => ({ ok: status === 200, status, json: async () => body }); };

  answer(200, { sessions: [s("B", "2027-02-03", "open"), s("A", "2027-01-13", "open", 3), s("Off", "2027-01-02", "cancelled"),
    s("Plan", "2027-01-05", "draft"), s("Old", "2026-12-01", "closed")] });
  let got = await C.load();
  assert.deepStrictEqual([...got.sessions].map(x => x.title), ["Old", "Plan", "A", "B"], "by date, a cancelled one left out");
  assert.strictEqual(C.nextText(got, now), "Jan 13 · A", "a draft is not the next session");
  assert.strictEqual(C.repliesText(got, now), "3 yes of 4 needed · 1 maybe · 2 no");
  assert.strictEqual(C.nextText(got, "2027-01-13"), "Jan 13 · A", "the day itself still counts");
  assert.strictEqual(C.nextText(got, "2027-03-01"), "None planned");
  const unset = { ok: true, sessions: [{ ...s("A", "2027-01-13", "open", 3), summary: { yes: 3, maybe: 1, no: 2, min_crew: 0 } }] };
  assert.strictEqual(C.repliesText(unset, now), "3 yes · 1 maybe · 2 no", "no minimum set is not a minimum of 0");
  answer(401, {});
  got = await C.load();
  assert.strictEqual(C.nextText(got, now), "not recorded", "a failed read is never None planned");
  assert.ok(/sign in again/.test(got.error));

  const jan = C.weeks("2027-01-13");
  assert.strictEqual(jan[0][0].iso, "2026-12-27");
  assert.strictEqual(jan.length, 6);
  assert.strictEqual(jan.flat().filter(d => !d.out).length, 31);
  assert.strictEqual(C.weeks("2026-02-10").length, 4, "February 2026 fills four weeks exactly");

  // Rules: what is sent, what stays queued, and a retry that keeps its id
  const html = admin("rules/state.js") + admin("rules/notes.js");
  const grab = name => {
    const at = html.search(new RegExp("(async )?function " + name + "\\("));
    assert.ok(at >= 0, name + " is in the page");
    return html.slice(at, html.indexOf("\n}\n", at) + 3);
  };
  const box = {}, bodies = [];
  const store = { d: {}, getItem(k) { return this.d[k] ?? null; }, setItem(k, v) { this.d[k] = v; } };
  let mode = "drop";
  const r = { window: { confirm: () => true }, localStorage: store, crypto: globalThis.crypto, document: { getElementById: () => box },
    fetch: async (url, init) => { bodies.push(JSON.parse(init.body)); if (mode === "drop") throw new Error("lost"); return { status: 200, type: "basic", text: async () => '{"ok":true}' }; } };
  vm.createContext(r);
  vm.runInContext(admin("tickets.js"), r);
  vm.runInContext('const OUTBOX_KEY = "k"; const STATE = { outbox: new Map() }; let outboxSending = false;'
    + ["syncOutboxButton", "renderContent", "renderDesk", "renderOutbox"].map(n => `function ${n}(){}`).join("")
    + ["outboxLoad", "outboxSave", "ticketText", "sendOutbox"].map(grab).join(""), r);
  vm.runInContext('STATE.outbox.set("R1", { ruleId: "R1", action: "reword", kind: "safety", newText: "Say\\nit so." });'
    + 'STATE.outbox.set("R2", { ruleId: "R2", action: "retire", kind: "owner", newText: "x".repeat(1200) });', r);
  await vm.runInContext("sendOutbox({})", r);
  assert.strictEqual(vm.runInContext("outboxLoad().size", r), 2, "unsent notes are kept in the browser");
  mode = "ok";
  await vm.runInContext("sendOutbox({})", r);
  assert.strictEqual(bodies.length, 2, "a note too long for a ticket is not sent cut short");
  assert.strictEqual(bodies[0].id, bodies[1].id, "the retry is the same ticket");
  assert.deepStrictEqual([bodies[1].type, bodies[1].text], ["ticket", "Reword rule R1 (safety). Proposed wording: Say it so."]);
  assert.deepStrictEqual([...vm.runInContext("[...STATE.outbox.keys()]", r)], ["R2"]);
  assert.ok(/R1: sent as ticket T\d{4}-/.test(box.textContent) && /R2: Not sent: 1\d{3} characters/.test(box.textContent));
  // Another tab's change arrives while a note is on its way: the sent note goes, the other tab's note stays
  vm.runInContext('STATE.outbox = new Map([["R3", { ruleId: "R3", action: "retire", kind: "owner", newText: "old" }]]);', r);
  const send = r.fetch;
  r.fetch = async (url, init) => {
    vm.runInContext('STATE.outbox = outboxLoad(); STATE.outbox.set("R4", { ruleId: "R4", action: "retire", kind: "owner", newText: "new" });', r);
    return send(url, init);
  };
  await vm.runInContext("sendOutbox({})", r);
  assert.deepStrictEqual([...vm.runInContext("[...outboxLoad().keys()]", r)], ["R4"]);
  assert.strictEqual(JSON.parse(store.d["hart-gm-tickets"]).items.length, 2, "the GM page lists the tickets");
  console.log("ok");
})().catch(err => { console.error(err); process.exit(1); });
