// What the page is showing, the rule filter, and the outbox this browser keeps.
/* ==========================================================================
   STATE
   ========================================================================== */
const OUTBOX_KEY = "hart-rules-outbox"; // reword and retire notes not sent yet
const STATE = {
  categoryId: null,       // null = All Categories overview; otherwise category id
  topicId: null,          // highlighted topic id inside selected category
  search: "",
  kind: "all",            // "all" | "safety" | "owner"
  showDormant: false,
  judgmentOnly: false,
  expandRetired: false,
  selectedRuleId: null,
  soloRuleId: null,       // center column lists only this rule
  deskMode: "view",       // "view" | "reword" | "retire"
  draftText: "",
  outbox: outboxLoad(),   // ruleId -> { ruleId, action, kind, categoryName, topicName, oldText, newText, note }
  copied: null,
  prevLocation: null      // for fast "Back" when jumping from search
};

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function highlight(text, query) {
  const safe = esc(text);
  const terms = query.trim().toLowerCase().split(/\s+/).filter(w => w.length >= 2 && !/^r\d+$/.test(w));
  if (!terms.length) return safe;
  const re = new RegExp("(" + terms.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
  return safe.replace(re, "<mark>$1</mark>");
}

function matchesRule(r) {
  if (STATE.kind !== "all") {
    if (r.isRetired) return false;
    if (r.kind !== STATE.kind) return false;
  }
  if (!STATE.showDormant && !r.isRetired && r.state === "dormant") return false;
  if (STATE.judgmentOnly && !r.isJudgment) return false;

  const q = STATE.search.trim().toLowerCase();
  if (!q) return true;
  if (/^r?\d+$/.test(q)) {
    const target = q.startsWith("r") ? q : "r" + q;
    return r.id.toLowerCase() === target;
  }
  const hay = [
    r.categoryName, r.topicName, r.summary, r.text, r.why, r.gap,
    Array.isArray(r.enforcer) ? r.enforcer.join(" ") : "",
    r.isRetired ? "retired withdrawn" : (r.state || "active"),
    r.kind || ""
  ].join(" ").toLowerCase();
  return q.split(/\s+/).every(w => hay.includes(w));
}

function enforcerBadge(entry) {
  if (entry === "judgment") return { cls: "judgment", kind: "judgment", path: "Human / review judgment" };
  const idx = entry.indexOf(":");
  if (idx === -1) return { cls: "", kind: "rule", path: entry };
  const kind = entry.slice(0, idx);
  const path = entry.slice(idx + 1);
  return { cls: kind, kind, path };
}

function outboxLoad() {
  try {
    const got = JSON.parse(localStorage.getItem(OUTBOX_KEY) || "[]");
    return new Map(got.filter(it => it && typeof it.ruleId === "string" && typeof it.newText === "string").map(it => [it.ruleId, it]));
  } catch (_) { return new Map(); }
}

function outboxSave() {
  try { localStorage.setItem(OUTBOX_KEY, JSON.stringify([...STATE.outbox.values()])); } catch (_) { /* private mode */ }
}

// The ticket names the rule and the change only: the desk has the current wording in rulings.toml

export { OUTBOX_KEY, STATE, esc, highlight, matchesRule, enforcerBadge, outboxLoad, outboxSave };
