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

function hartRunning(work) {
  if (!work || typeof work !== "object" || !Array.isArray(work.projects)) return null;
  return work.projects.filter(p => p && p.status === "running");
}

function hartLaneTotal(projects) {
  let n = 0;
  for (const p of projects) {
    if (!Array.isArray(p.lanes)) return null;
    n += p.total ?? p.lanes.length;  // work.json's total, as the status page's rings count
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
    const response = await fetch("/status/data/" + file, { cache: "no-store", credentials: "same-origin" });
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
