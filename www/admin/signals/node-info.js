// What each node on the map reads now. Its selectNode replaces map.js's.

const HART_V4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/g;
const HART_V6 = /(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}|(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4})*)?::(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4})*)?/gi;
const HART_NODE_NAMES = ["Internet", "Orbi router", "Satellite 1", "Satellite 3", "MT3000", "RPi-JMRI", "JMRI", "Command station",
  "Mac mini", "Windows PC", "MQTT", "Bridge", "LCOS", "Backups", "Deploys", "Pocket ID", "Satellite 2"];
const HART_NODE_LAMP = { 7: "cs", 10: "mqtt", 11: "bridge", 12: "lcos" };
const HART_DAY_MARKS = { inet: [25, 60], inet95: [35, 100], orbi: [15, 40], pi: [35, 80], pi95: [100, 200] };
const HART_NODE_SATELLITE = { 2: "Orbi Satellite-1", 3: "Orbi Satellite-3", 16: "Orbi Satellite-2" };
const HART_NODE_HOST = { 8: "mac", 9: "win" };
const HART_NODE_CHECK = { 0: "inet", 1: "orbi", 4: "mt300n", 5: "pi" };
const HART_CHECK_STATE = { good: "ok", warn: "warn", bad: "bad" };
const HART_LOAD_MAX_MS = 15 * 60000; // Windows is sampled every fifth minute
const hartLive = { net: null, layout: null, work: null, hq: null };
let hartSelected = location.hash === "#mesh" ? 1 : 6;

function hartNetText(v) {
  if (v == null || v === "") return "·";
  const s = typeof v === "string" ? v : (typeof v === "number" || typeof v === "boolean") ? String(v) : JSON.stringify(v);
  return s.replace(HART_V4, "[hidden]").replace(HART_V6, "[hidden]");
}

function hartNetErr(net) {
  if (!net || !net.ok || !net.data || typeof net.data !== "object") return (net && net.error) || "Could not read netdata.json";
  return null;
}

function hartNetNum1(n) {
  return typeof n === "number" && Number.isFinite(n) ? String(Math.round(n * 10) / 10) : null;
}

function hartNetMs(n) {
  const t = hartNetNum1(n);
  return t === null ? null : (Math.round(n * 10) / 10).toFixed(1) + " ms";
}

function hartNetPct(n) {
  const t = hartNetNum1(n);
  return t === null ? null : t + "%";
}

function hartNetClear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function hartNetTable(heads, rows) {
  const table = hartEl("table", null);
  const tr = hartEl("tr", null);
  heads.forEach(h => tr.append(hartEl("th", h)));
  const thead = hartEl("thead", null);
  thead.append(tr);
  table.append(thead);
  const body = hartEl("tbody", null);
  rows.forEach(r => {
    const row = hartEl("tr", null);
    r.forEach(c => {
      const td = hartEl("td", null);
      if (c && typeof c === "object") td.append(hartEl("span", c.text, c.cls ? { class: c.cls } : null));
      else td.textContent = c;
      row.append(td);
    });
    body.append(row);
  });
  table.append(body);
  return table;
}

const hartNoReading = (value, rows) => ({ value: value || "—", state: "none", rows: rows || [] });

function hartSatelliteInfo(name) {
  const mesh = hartLive.net.data.mesh;
  const node = mesh && mesh.label === "live" && Array.isArray(mesh.nodes) ? mesh.nodes.find(n => n && n.name === name) : null;
  if (!node) return hartNoReading();
  const down = node.loss >= 100 || (node.backhaul !== "Good" && node.backhaul !== "—");
  const state = down ? "bad" : node.loss > 0 ? "warn" : typeof node.loss === "number" ? "ok" : "none";
  return { value: node.loss >= 100 ? "No answer" : hartNetMs(node.ms) || "—", state,
    rows: [["Backhaul", hartNetText(node.backhaul)], ["Linked to", hartNetText(node.parent)], ["Packet loss", hartNetPct(node.loss) || "—"], ["Clients", hartNetText(node.clients)]] };
}

// A host that sends no load sample may be off or only out of reach, so that is no reading and never a fault
function hartHostInfo(host) {
  const work = hartLive.work;
  const list = work && work.ok && Array.isArray(work.data.samples) ? work.data.samples : [];
  const last = list.filter(x => x && typeof x[host + "_load1"] === "number" && x[host + "_cpus"] > 0)
    .reduce((a, x) => (!a || Date.parse(x.at) > Date.parse(a.at) ? x : a), null);
  if (!last || Date.now() - Date.parse(last.at) > HART_LOAD_MAX_MS) return hartNoReading();
  const load = Math.round(100 * last[host + "_load1"] / last[host + "_cpus"]) + "%";
  return { value: "Load " + load, state: "ok", rows: [["Load", load + " of " + last[host + "_cpus"] + " cores"], ["Read", hartWhen(last.at) || "·"]] };
}

function hartDeploysInfo() {
  const work = hartLive.work;
  const last = work && work.ok ? work.data.last_deploy : null;
  if (!last || typeof last !== "object") return hartNoReading();
  const hosts = [["pi", "RPi-JMRI"], ["win", "Windows"], ["website", "Website"]].filter(([k]) => last[k] && typeof last[k].exit === "number");
  if (!hosts.length) return hartNoReading();
  const failed = hosts.filter(([k]) => last[k].exit !== 0);
  return { value: failed.length ? failed.map(h => h[1]).join(", ") + " failed" : "Passed", state: failed.length ? "bad" : "ok",
    rows: hosts.map(([k, name]) => [name, (last[k].exit === 0 ? "Passed" : "Failed") + " · " + (hartWhen(last[k].at) || "·")]) };
}

// Days a saved copy may age: a month between operating sessions is normal, 90 days is not (owner, 2026-12-30).
// The roster and Operations count only while the Pi holds changes to them that are not saved
const HART_BACKUP_WARN_DAYS = 30, HART_BACKUP_BAD_DAYS = 90;
function hartBackupsInfo() {
  const hq = hartLive.hq;
  const ages = hq && hq.ok ? hq.data.backup_ages : null;
  if (!ages || typeof ages !== "object") return hartNoReading();
  const rows = [["sts", "STS snapshot"], ["pi_tables", "Pi tables"], ["roster", "DecoderPro roster"], ["operations", "Operations Pro"]]
    .filter(([k]) => ages[k] && typeof ages[k].age_seconds === "number").map(([k, name]) => [name, Math.floor(ages[k].age_seconds / 86400), k]);
  if (!rows.length) return hartNoReading();
  const unsaved = Array.isArray(hq.data.pi_unsaved) ? hq.data.pi_unsaved : null;
  const counts = k => !unsaved || !({ roster: 1, operations: 1 })[k] || unsaved.includes(k === "operations" ? "ops" : k);
  const oldest = Math.max(...rows.map(r => r[1]));
  const late = Math.max(0, ...rows.filter(r => counts(r[2])).map(r => r[1]));
  return { value: "Oldest " + oldest + " d", state: late > HART_BACKUP_BAD_DAYS ? "bad" : late > HART_BACKUP_WARN_DAYS ? "warn" : "ok",
    rows: rows.map(([n, d]) => [n, d + " d ago"]) };
}

// The status build asks, signed out, whether Pocket ID answers and whether the private pages send a visitor to it
function hartSignInInfo() {
  const hq = hartLive.hq;
  const s = hq && hq.ok && !window.Portal.stale(hq.data.built) ? hq.data.sign_in : null;
  if (!s) return hartNoReading();
  const rows = [["Sign-in service", s.up ? "Answers" : "No answer"],
    ["Private pages", s.open.length ? "OPEN: " + s.open.join(", ") : s.unread.length ? s.unread.length + " not read" : s.locked + " locked"]];
  const state = !s.up || s.open.length ? "bad" : s.unread.length ? "warn" : "ok";
  return { value: s.open.length ? "Pages open without sign-in" : !s.up ? "No answer" : s.unread.length ? "Not all pages read" : "Pages locked", state, rows };
}

function hartNodeInfo(i) {
  const { net, layout } = hartLive;
  if (HART_NODE_HOST[i]) return hartHostInfo(HART_NODE_HOST[i]);
  if (i === 13) return hartBackupsInfo();
  if (i === 14) return hartDeploysInfo();
  if (i === 15) return hartSignInInfo();
  if (HART_NODE_LAMP[i]) {
    if (!layout || !layout.ok || !layout.data || window.Portal.stale(layout.data.built)) return hartNoReading();
    const box = layout.data.lamps;
    const word = box && typeof box === "object" ? hartLamp(box[HART_NODE_LAMP[i]]) : null;
    if (word !== "on" && word !== "off") return hartNoReading();
    return { value: word, state: word === "on" ? "ok" : "bad", rows: [["State", word]] };
  }
  const d = hartNetErr(net) ? null : net.data;
  const now = d && d.now && typeof d.now === "object" ? d.now : null;
  if (!now || window.Portal.stale(now.ts)) return hartNoReading();
  if (HART_NODE_SATELLITE[i]) return hartSatelliteInfo(HART_NODE_SATELLITE[i]);
  if (i === 6) {
    if (typeof now.jmri_up !== "boolean") return hartNoReading();
    return { value: now.jmri_up ? "Running" : "Down", state: now.jmri_up ? "ok" : "bad", rows: [["Status", now.jmri_up ? "Running" : "Down"]] };
  }
  const key = HART_NODE_CHECK[i];
  if (!key) return hartNoReading();
  const state = HART_CHECK_STATE[(now.status || {})[key]] || "none";
  const ms = hartNetMs(now[key + "_ms"]);
  const rows = [["Latency", ms || "—"], ["Packet loss", hartNetPct(now[key + "_loss"]) || "—"]];
  if (i === 0) rows.unshift(["WAN", now.wan_ok === true ? "Up" : now.wan_ok === false ? "Down" : "—"], ["Orbi report", hartNetText(now.orbi_wan_link)]);
  if (i === 1) {
    rows.push(["Device table", hartNetText(now.orbi_table)]);
    const router = d.mesh && Array.isArray(d.mesh.nodes) ? d.mesh.nodes.find(n => n && n.hops === 0) : null;
    if (router) rows.push(["Mesh clients", hartNetText(router.clients) + (d.mesh.unplaced > 0 ? " · " + hartNetText(d.mesh.unplaced) + " unplaced" : "")]);
  }
  if (i === 5) rows.push(["JMRI", now.jmri_up === true ? "Running" : now.jmri_up === false ? "Down" : "—"]);
  return { value: ms || (state === "bad" ? "No answer" : "—"), state, rows };
}

function hartNodeIndex(node) {
  const m = /selectNode\((\d+)/.exec(node.getAttribute("onclick") || "");
  return m ? Number(m[1]) : -1;
}

function selectNode(i, jump) {
  hartSelected = i;
  document.querySelectorAll(".node").forEach(n => n.setAttribute("aria-pressed", hartNodeIndex(n) === i ? "true" : "false"));
  const box = document.getElementById("detail");
  if (!box || !HART_NODE_NAMES[i]) return;
  const info = hartNodeInfo(i);
  hartNetClear(box);
  const head = hartEl("div", null, { class: "head" });
  head.append(hartEl("small", "Signal detail"));
  const badge = hartEl("span", info.state === "ok" ? "● Healthy" : info.state === "bad" ? "● Fault" : info.state === "warn" ? "● Warning" : "● No reading",
    { class: "push badge" + (info.state === "bad" ? " bad" : "") });
  if (info.state === "none") badge.style.color = "var(--dim)";
  if (info.state === "warn") badge.style.color = "var(--lamp-warn)";
  head.append(badge);
  const pad = hartEl("div", null, { class: "pad" });
  pad.append(hartEl("h2", HART_NODE_NAMES[i]));
  pad.append(hartEl("p", info.value === "—" ? "No reading" : info.value, info.state === "bad" ? { class: "red" } : null));
  info.rows.forEach(([a, b]) => {
    const row = hartEl("div", a, { class: "row" });
    row.append(hartEl("b", b));
    pad.append(row);
  });
  const dest = i === 4 ? "channels" : HART_NODE_SATELLITE[i] ? "mesh" : i <= 5 ? "latency" : "tools";
  const label = typeof links === "object" && links[dest] ? links[dest].toLowerCase() : dest;
  box.append(head, pad, hartEl("a", "View " + label + " →", { href: "#" + dest }));
  box.scrollTop = 0;
}

