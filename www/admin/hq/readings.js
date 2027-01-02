function hqSet(id, text) { const n = document.getElementById(id); if (n) n.textContent = text; }
function hqHeadquarters(hq) { return hq && hq.ok ? hq.data : null; }
function hqResetDay(epoch) {
  return typeof epoch === "number" ? new Date(epoch * 1000).toLocaleDateString("en-US", { timeZone: "America/New_York", month: "short", day: "numeric" }) : null;
}
function hqPoolInfo(hq, key) {
  const d = hqHeadquarters(hq), p = d && d.model_pools ? d.model_pools[key] : null;
  if (!p || typeof p.used_percentage !== "number") return null;
  return { pct: p.used_percentage, reset: hqResetDay(p.resets_at) };
}
// The API pool: a grant of `cap` on the 21st (Eastern), ending on the next 21st. Its percent used is cap less the balance
// left, from a balance reading taken since the grant; the week's ledger spend is not a share of the grant.
function hqApiInfo(hq, now) {
  const d = hqHeadquarters(hq), a = d ? d.api_spend : null;
  const day = t => new Date(t).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const [y, m, date] = day(now).split("-").map(Number);
  const opened = new Date(Date.UTC(y, m - (date < 21 ? 2 : 1), 21)), ends = new Date(Date.UTC(opened.getUTCFullYear(), opened.getUTCMonth() + 1, 21));
  const read = !!a && typeof a.cap === "number" && a.cap > 0 && typeof a.left === "number" && typeof a.read_at === "number" && day(a.read_at * 1000) >= opened.toISOString().slice(0, 10);
  const money = read ? "$" + a.left.toFixed(2) + " left" : null;
  return { pct: read ? Math.max(0, Math.min(100, 100 * (a.cap - a.left) / a.cap)) : null, money, reset: ends.toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" }) };
}
function hqBackupAge(hq, key) {
  const d = hqHeadquarters(hq), b = d && d.backup_ages ? d.backup_ages[key] : null;
  return b && typeof b.age_seconds === "number" ? b.age_seconds : null;
}
function hqFlag(hq) {
  const d = hqHeadquarters(hq);
  return d && (d.operating_flag === "clear" || d.operating_flag === "set") ? d.operating_flag.charAt(0).toUpperCase() + d.operating_flag.slice(1) : HQ_NR;
}
function hqUnsaved(hq) {
  const d = hqHeadquarters(hq), names = { ops: "Operations", tables: "Panel tables", roster: "Roster" };
  if (!d || !Array.isArray(d.pi_unsaved)) return HQ_NR;
  return d.pi_unsaved.map(w => names[w] || w).join(" · ") || "Nothing unsaved";
}
function hqAge(seconds) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return HQ_NR;
  const d = Math.floor(seconds / 86400);
  if (d >= 2) return d + " days";
  const h = Math.floor(seconds / 3600);
  if (h >= 2) return h + " hours";
  const m = Math.max(1, Math.round(seconds / 60));
  return m + (m === 1 ? " minute" : " minutes");
}
async function hqLoad(file) {
  try {
    const response = await fetch((file === "netdata.json" ? "/status/data/" : "/admin/data/") + file, { cache: "no-store", credentials: "same-origin" });
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("not an object");
    return { ok: true, data };
  } catch (err) {
    return { ok: false, data: null };
  }
}
function hqPoolRow(hq, key, id) {
  const p = key === "api" ? hqApiInfo(hq, Date.now()) : hqPoolInfo(hq, key);
  const label = document.getElementById(id + "-l");
  if (label && p && p.reset) label.textContent = label.textContent.replace(/ · resets .*$/, "") + " · resets " + p.reset;
  const known = p && p.pct != null;
  hqSet(id, known ? Math.round(p.pct) + "%" + (p.money ? " · " + p.money : "") : HQ_NR);
  const bar = document.getElementById(id + "-m");
  if (bar) bar.style.width = known ? Math.max(0, Math.min(100, p.pct)) + "%" : "0";
}
function hqPaintHome(hq) {
  hqPoolRow(hq, "claude", "pl-claude");
  hqPoolRow(hq, "grok", "pl-grok");
  hqPoolRow(hq, "codex", "pl-codex");
  hqPoolRow(hq, "api", "pl-api");
  hqSet("tm-flag", hqFlag(hq));
  hqSet("tm-unsaved", hqUnsaved(hq));
  HARTCrewCall.load().then(got => {
    hqSet("tm-next", HARTCrewCall.nextText(got));
    hqSet("tm-replies", HARTCrewCall.repliesText(got));
  });
  const m = hq && hq.ok ? hq.data.speed_match : null;
  hqSet("loco-matched", m ? [m.matched.length, ...m.matched].join(" · ") : HQ_NR);
  hqSet("loco-unmatched", m ? String(m.unmatched) : HQ_NR);
  hqSet("loco-latest", m && m.latest ? hqResetDay(m.latest.at) + " · " + m.latest.loco : HQ_NR);
  const d = hqHeadquarters(hq), piNone = d && d.backup_ages && d.backup_ages.pi_tables && d.backup_ages.pi_tables.none === true;
  [["pi_tables", "ba-pi"], ["roster", "ba-roster"], ["operations", "ba-ops"], ["sts", "ba-sts"]].forEach(([key, id]) => {
    const s = hqBackupAge(hq, key);
    hqSet(id, key === "pi_tables" && piNone ? "No Pi Store pulled" : s == null ? HQ_NR : hqAge(s));
  });
  const r = d ? d.rules_without_enforcer : null;
  hqSet("idx-rules", r && typeof r.count === "number" ? "Rules without an enforcer · " + r.count : "Rules without an enforcer · " + HQ_NR);
}

