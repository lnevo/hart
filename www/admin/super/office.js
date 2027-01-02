/* hq-office: fill the live office sections from work.json and news.json.
   Score sparklines stay. Their captions say the history is not recorded.
   Lane hour-bars have no times in the feed, so that column is not drawn. */
const HQ_FMT = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
function hqParts(value) {
  const t = typeof value === "number" ? value : Date.parse(value);
  if (Number.isNaN(t)) return null;
  const o = {};
  for (const p of HQ_FMT.formatToParts(new Date(t))) o[p.type] = p.value;
  return { date: o.month + " " + o.day, time: o.hour + ":" + o.minute };
}
function hqWhen(value, now) {
  const p = hqParts(value);
  if (!p) return HQ_NR;
  const n = hqParts(now == null ? Date.now() : now);
  return p.date === n.date ? p.time : p.date + " · " + p.time;
}
function hqDay(value) { const p = hqParts(value); return p ? p.date : HQ_NR; }
function hqH(tag, attrs, ...kids) {
  const node = document.createElement(tag);
  if (attrs) for (const k of Object.keys(attrs)) {
    if (k === "class") node.className = attrs[k];
    else node.setAttribute(k, attrs[k]);
  }
  for (const c of kids) {
    if (c == null || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}
function hqNote(text) { return hqH("p", null, text || HQ_NR); }
function hqCap(s) { s = String(s == null ? "" : s); return s ? s.charAt(0).toUpperCase() + s.slice(1) : HQ_NR; }
function hqTable(heads, rows) {
  if (!rows.length) return hqNote("None");
  const body = hqH("tbody");
  rows.forEach(r => body.append(hqH("tr", null, ...r.map(c => hqH("td", null, c)))));
  return hqH("div", { class: "scroll" }, hqH("table", null, hqH("thead", null, hqH("tr", null, ...heads.map(t => hqH("th", null, t)))), body));
}
const HQ_NS = "http://www.w3.org/2000/svg";
function hqSvg(tag, attrs) {
  const n = document.createElementNS(HQ_NS, tag);
  for (const k of Object.keys(attrs)) n.setAttribute(k, attrs[k]);
  return n;
}
function hqChart(title, pts, unit) {
  const real = pts.filter(p => typeof p.v === "number" && Number.isFinite(p.v));
  if (!real.length) return hqH("figure", null, hqH("figcaption", null, hqH("b", null, title), hqH("span", null, HQ_NR)));
  let use = real;
  if (use.length > 120) {
    const step = Math.ceil(use.length / 120);
    use = use.filter((p, i) => i % step === 0 || i === use.length - 1);
  }
  const vals = use.map(p => p.v);
  const hi = Math.max(...vals), lo = Math.min(...vals);
  const fmt = v => String(Math.round(v)) + (unit || "");
  const x = i => use.length === 1 ? 50 : 2 + i * 96 / (use.length - 1);
  const y = v => 5 + (hi === lo ? 32 : (hi - v) / (hi - lo) * 64);
  const svg = hqSvg("svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", role: "img" });
  svg.append(hqSvg("polyline", { fill: "none", stroke: "var(--ok)", "stroke-width": "3", "vector-effect": "non-scaling-stroke", points: use.map((p, i) => x(i) + "," + y(p.v)).join(" ") }));
  return hqH("figure", null,
    hqH("figcaption", null, hqH("b", null, title), hqH("span", null, "Peak " + fmt(hi) + " · Latest " + fmt(vals[vals.length - 1]))),
    svg,
    hqH("div", { class: "scale" }, hqH("span", null, use[0].label), hqH("span", null, use[use.length - 1].label)));
}
function hqMark(key, prefix) {
  let h = document.querySelector('[data-hq="' + key + '"]');
  if (h) return h;
  h = [...document.querySelectorAll("main h2")].find(n => n.textContent.trim().startsWith(prefix));
  if (h) h.setAttribute("data-hq", key);
  return h || null;
}
function hqFill(key, prefix, title, nodes) {
  const h = hqMark(key, prefix);
  if (!h) return;
  h.textContent = title;
  while (h.nextSibling) h.parentNode.removeChild(h.nextSibling);
  nodes.forEach(n => { if (n) h.parentNode.append(n); });
}
// The sample's Lanes by project draws a bar per lane on a 12-hour scale with the dashed line at now; the live table keeps that bar column.
function hqLaneBar(l, now) {
  const W = 12 * 3600e3, x0 = now - W / 2;
  const t = v => (typeof v === "string" ? Date.parse(v) : NaN);
  const a = t(l.started) || t(l.planned_start) || now;
  const eta = t(l.eta_at);
  const b = l.status === "merged" ? (t(l.updated) || a) : eta >= now ? eta : now;
  const pc = v => Math.min(100, Math.max(0, (v - x0) / W * 100));
  const left = Math.min(pc(Math.min(a, b)), 98.5);
  const width = Math.max(pc(Math.max(a, b)) - left, 1.5);
  const attrs = { style: "left:" + left + "%;width:" + width + "%" + (l.blocker ? ";background:var(--rust)" : "") };
  return hqH("div", { class: "trackway", title: hqLaneWords(l) }, hqH("i", attrs));
}
function hqLaneScale(now) {
  const W = 12 * 3600e3, x0 = now - W / 2, spans = [];
  for (let k = 0; k < 7; k++) spans.push(hqH("span", null, String(new Date(x0 + k * 2 * 3600e3).getHours()).padStart(2, "0")));
  return hqH("div", { class: "scale" }, ...spans);
}
function hqLaneWords(l) {
  const note = l && typeof l.text === "string" ? l.text : "";
  const what = l && typeof l.what === "string" ? l.what : "";
  if (!what) return note;
  if (note && note !== what && !/^worktree\b/.test(note)) return what + " — " + note;
  return what;
}
function hqMacPts(samples) {
  return samples.filter(s => typeof s.mac_load1 === "number" && s.mac_cpus > 0).map(s => ({ label: hqWhen(s.at), v: s.mac_load1 / s.mac_cpus * 100 }));
}
function hqWinPts(samples) {
  return samples.filter(s => typeof s.win_load1 === "number" && s.win_cpus > 0).map(s => ({ label: hqWhen(s.at), v: s.win_load1 / s.win_cpus * 100 }));
}
function hqCountPts(samples, key) {
  return samples.filter(s => typeof s[key] === "number").map(s => ({ label: hqWhen(s.at), v: s[key] }));
}
function hqEventRows(events, now, limit, withProject, byId) {
  return events.filter(e => e && e.text).slice(0, limit).map(e => {
    const row = [hqWhen(e.at, now)];
    if (withProject) row.push(byId[e.project] ? (byId[e.project].title || e.project) : (e.project || "—"));
    else row.push(hqCap(e.kind));
    row.push(e.text);
    return row;
  });
}
function hqClearSampleHeadings() {
  document.querySelectorAll("main h2").forEach(h => {
    const t = h.textContent.trim();
    if (t.startsWith("Sample · Scoring record") || t.startsWith("Sample · All grades")) h.textContent = t.replace(/^Sample · /, "");
  });
}
