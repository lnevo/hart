// Helpers two or more of the admin pages use (/admin/, /admin/signals/, /admin/super/). Loaded before each page's own script.
// A page that declares one of these names again replaces it there (/admin/ has its own hartLoad).
/* hart-wire: live figures. Text from JSON is assigned with textContent. */
const HART_HIDE = 3 * 3600 * 1000;
const HART_ARROWS = { up: "↑", down: "↓", flat: "→", first: "" };
const HART_LAMPS = [["mqtt", "MQTT"], ["bridge", "Bridge"], ["lcos", "LCOS"], ["cs", "CS"]];
function hartFail(file) {
  return "Could not read " + file;
}

function hartField(obj, key) {
  if (!obj || typeof obj !== "object" || !(key in obj) || obj[key] == null) return "Missing " + key;
  return String(obj[key]);
}

function hartNum(obj, key) {
  if (!obj || typeof obj !== "object" || !(key in obj)) return null;
  const n = obj[key];
  if (typeof n !== "number" || !Number.isFinite(n)) return null;
  return n;
}

function hartFormat(n) {
  const r = Math.round(n * 10) / 10;
  return String(r);
}

function hartNword(n, one, many) {
  return n + " " + (n === 1 ? one : many);
}

function hartShownPercent(project, built) {
  if (!project || typeof project !== "object") return null;
  const pct = project.lead_context;
  const at = project.lead_context_at;
  if (!Number.isInteger(pct) || pct < 0 || pct > 100) return null;
  if (typeof at !== "string" || !at || typeof built !== "string" || !built) return null;
  const age = Date.parse(built) - Date.parse(at);
  if (Number.isNaN(age) || age > HART_HIDE) return null;
  return pct;
}

// Today's merges in words, lanes and PRs: "32 lanes, 54 PRs merged today"; an older work.json has no lane count.
function hartMergedToday(work) {
  const prs = hartNum(work, "merged_today");
  if (prs == null) return "Missing merged_today";
  const lanes = hartNum(work, "merged_today_lanes");
  if (lanes == null) return hartNword(prs, "merge today", "merges today");
  return hartNword(lanes, "lane", "lanes") + ", " + hartNword(prs, "PR", "PRs") + " merged today";
}

// A JSON value shown as text is shown only when it is text.
function hartText(value) {
  return typeof value === "string" ? value : "";
}

// The /admin/ pages' one reader of a lane's state: work.json's `state`, else the `status` older data has.
function hartState(lane) {
  if (!lane || typeof lane !== "object") return "";
  if (hartText(lane.state)) return lane.state;
  const status = hartText(lane.status);
  return { remote: "running", review: "in review", ci: "in checks" }[status] || status;
}

function hartWho(lane) {
  return hartText(lane && lane.who);
}

// work.json's block_days, 7 when it has none.
function hartBlockDays(work) {
  return hartNum(work, "block_days") || 7;
}

// An up_next row's state is its lane's, which says more than the row's own status word.
function hartRowLane(projects, row) {
  const project = (Array.isArray(projects) ? projects : []).find(p => p && p.id === row.project);
  return ((project && project.lanes) || []).find(l => l && l.id === row.lane) || {};
}

function hartRowState(projects, row) {
  return hartText(hartRowLane(projects, row).state) || hartText(row.state);
}

// And the one reader of an ETA. work.json writes a full time; a bare "HH:MM" is that time today, or the next day when it is long past.
function hartLaneInstant(eta, nowMs) {
  if (typeof eta !== "string") return null;
  if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(eta)) {
    const full = Date.parse(eta.replace(" ", "T"));
    return Number.isNaN(full) ? null : full;
  }
  const m = /^(\d{1,2}):(\d{2})$/.exec(eta);
  if (!m) return null;
  const d = new Date(nowMs);
  d.setHours(+m[1], +m[2], 0, 0);
  let t = d.getTime();
  if (t < nowMs - 12 * 3600 * 1000) t += 864e5;
  return t;
}

// "14:05", with the day when it is not today.
function hartEtaLabel(t, nowMs) {
  const d = new Date(t);
  const clock = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  if (d.toDateString() === new Date(nowMs).toDateString()) return clock;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + " " + clock;
}

function hartLateText(t, nowMs) {
  return t == null || t >= nowMs ? "" : "late by " + Math.max(1, Math.round((nowMs - t) / 60000)) + " min";
}

// Up next: the expected start of a row, "" for data without one.
function hartStartText(row, nowMs) {
  const t = row && typeof row.start_at === "string" && row.start_at ? Date.parse(row.start_at) : NaN;
  if (!Number.isNaN(t)) return (t > nowMs ? "starts " : "started ") + hartEtaLabel(t, nowMs);
  return row && typeof row.start_text === "string" ? row.start_text : "";
}

function hartRunning(work) {
  if (!work || typeof work !== "object" || !Array.isArray(work.projects)) return null;
  return work.projects.filter(p => p && p.status === "running");
}

function hartLaneTotal(projects) {
  let n = 0;
  for (const p of projects) {
    if (!Array.isArray(p.lanes)) return null;
    n += p.total ?? p.lanes.length;  // work.json's total
  }
  return n;
}

function hartHandoffs(projects, built) {
  if (typeof built !== "string" || !built) return null;
  let n = 0;
  for (const p of projects) {
    const pct = hartShownPercent(p, built);
    if (pct != null && pct > 70) n += 1;
  }
  return n;
}

// The highest context reading of the last 2 h before the build (sessions.py STALE) and how many are over 70%.
const HART_LIVE_MS = 2 * 3600 * 1000;
function hartOverContext(work) {
  if (!work || typeof work !== "object" || !Array.isArray(work.sessions)) return null;
  const built = Date.parse(work.built);
  const live = work.sessions.filter(s => s && Number.isInteger(s.context) && !(built - Date.parse(s.at) > HART_LIVE_MS));
  const top = live.reduce((a, s) => (!a || s.context > a.context ? s : a), null);
  return { name: top ? String(top.name || "untitled") : "", pct: top ? top.context : null, over: live.filter(s => s.context > 70).length };
}

function hartLetter(card) {
  if (!card || typeof card !== "object") return null;
  if (typeof card.letter !== "string" || !card.letter) return null;
  if (!Object.prototype.hasOwnProperty.call(HART_ARROWS, card.trend)) return null;
  const arrow = HART_ARROWS[card.trend];
  return arrow ? card.letter + " " + arrow : card.letter;
}

function hartCard(cards, id) {
  if (!Array.isArray(cards)) return undefined;
  return cards.find(c => c && c.id === id);
}

function hartMain(main) {
  if (main == null) return { fail: "Could not read main" };
  if (typeof main !== "object") return { fail: "Could not read main" };
  if (!("median_min" in main) || typeof main.median_min !== "number" || !Number.isFinite(main.median_min)) return { fail: "Missing median_min" };
  if (!("status" in main) || main.status == null) return { fail: "Missing status" };
  let state = "not-clear";
  if (main.status !== "completed") state = "running";
  else if (main.conclusion === "success") state = "clear";
  return { mins: hartFormat(main.median_min), state };
}

function hartMainText(main, where) {
  const part = hartMain(main);
  if (part.fail) return part.fail;
  if (where === "ribbon") {
    if (part.state === "clear") return "Main ✓ · " + part.mins + " min";
    if (part.state === "running") return "Main · running · " + part.mins + " min";
    return "Main · not clear · " + part.mins + " min";
  }
  if (part.state === "clear") return part.mins + " min ✓";
  if (part.state === "running") return part.mins + " min · running";
  return part.mins + " min · not clear";
}

function hartNewsLine(item) {
  if (!item || typeof item !== "object") return "Missing news item";
  return ["date", "kind", "title"].map(key => hartField(item, key)).join(" · ");
}

function hartNewsEntries(news) {
  if (!news || typeof news !== "object" || !Array.isArray(news.tagged) || !Array.isArray(news.items)) return null;
  return news.tagged.concat(news.items);
}

function hartLamp(value) {
  if (value === "on" || value === "off" || value === "unknown") return value;
  return null;
}

async function hartLoad(file) {
  try {
    const response = await fetch((file === "netdata.json" ? "/status/data/" : "/admin/data/") + file, { cache: "no-store", credentials: "same-origin" });
    if (response.status === 404) return { ok: false, data: null, error: hartFail(file), missing: true };
    const type = response.headers && response.headers.get ? (response.headers.get("content-type") || "") : "";
    if (response.type === "opaqueredirect" || /text\/html/i.test(type)) {
      return { ok: false, data: null, error: "Sign in to read " + file };
    }
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("not an object");
    return { ok: true, data };
  } catch (err) {
    return { ok: false, data: null, error: hartFail(file) };
  }
}

function hartEl(tag, text, attrs) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (attrs) {
    for (const key of Object.keys(attrs)) {
      if (key === "class") node.className = attrs[key];
      else node.setAttribute(key, attrs[key]);
    }
  }
  return node;
}

function hartEmpty() {
  const line = hartEl("p", null);
  line.append(document.createElement("br"));
  return line;
}

function hartSet(id, text) {
  const node = document.getElementById(id);
  if (node) node.textContent = text;
  return node;
}

function hartStamp(iso) {
  const t = typeof iso === "string" ? Date.parse(iso) : NaN;
  if (Number.isNaN(t)) return "";
  const d = new Date(t);
  const mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const zone = (d.getTimezoneOffset() === 300 || d.getTimezoneOffset() === 240) ? " ET" : "";
  return d.getDate() + " " + mon[d.getMonth()] + " " + d.getFullYear() + " · " +
    String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0") + zone;
}

function hartOldest(isos) {
  let best = null;
  for (const iso of isos) {
    const t = typeof iso === "string" ? Date.parse(iso) : NaN;
    if (Number.isNaN(t)) continue;
    if (!best || t < best.t) best = { t, iso };
  }
  return best ? best.iso : "";
}

function hartPaintTaken(isos, failed) {
  const node = document.getElementById("data-taken");
  if (!node) return;
  if (failed) {
    node.textContent = "Could not read the feed";
    return;
  }
  node.textContent = hartStamp(hartOldest(isos)) || "Missing built";
}

const HQ_NR = "not recorded";
function hartWhen(iso) {
  const t = typeof iso === "string" ? Date.parse(iso) : NaN;
  if (Number.isNaN(t)) return "";
  const d = new Date(t);
  const mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return d.getDate() + " " + mon[d.getMonth()] + " · " +
    String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

function hartAt(iso, key) {
  const name = key || "at";
  if (typeof iso !== "string" || !iso) return "Missing " + name;
  return hartWhen(iso) || "Missing " + name;
}

// The project's ETA: work.json's due_at (the latest among its started lanes, so lanes with no ETA are counted beside it),
// else the soonest lane ETA.
function hartProjectDue(project, nowMs, over) {
  const t = typeof project.due_at === "string" && project.due_at ? Date.parse(project.due_at) : NaN;
  if (Number.isNaN(t)) {
    const soon = hartSoonest(project, nowMs);
    return soon.overdue ? (soon.eta ? soon.eta + " · " + over : over) : soon.eta;
  }
  // why: due_at is the latest of the lanes, so a lane already late must win the line over one due later
  const late = hartLateText(t, nowMs), none = project.unscheduled, soon = late ? null : hartSoonest(project, nowMs);
  if (soon && soon.overdue) return soon.eta + " · " + over;
  return hartEtaLabel(t, nowMs) + (late ? " · " + late : "") + (none > 0 ? " · " + none + " with no ETA" : "");
}

function hartSoonest(project, nowMs) {
  if (!project || !Array.isArray(project.lanes)) return { overdue: false, eta: "" };
  let soon = null;
  let overdue = false;
  for (const lane of project.lanes) {
    if (!lane || lane.status === "done" || lane.status === "merged") continue;
    if (hartOverdue(lane, nowMs)) overdue = true;
    const t = hartLaneInstant(lane.eta_at, nowMs);
    if (t == null) continue;
    if (soon == null || t < soon) soon = t;
  }
  return { overdue, eta: soon == null ? "" : hartEtaLabel(soon, nowMs) };
}

function hartOverdue(lane, nowMs) {
  if (!lane || typeof lane !== "object") return false;
  if (lane.status === "done" || lane.status === "merged") return false;
  const t = hartLaneInstant(lane.eta_at, nowMs);
  if (t == null) return false;
  return t < nowMs;
}
