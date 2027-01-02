// Clicks, search, filters and keys, and the first draw.
import { RAW_DATA } from "./data.js";
import { BY_ID } from "./tree.js";
import { OUTBOX_KEY, STATE, outboxLoad, outboxSave } from "./state.js";
import { outboxSending } from "./notes.js";
import { renderBookBreakdown, renderDirectory } from "./directory.js";
import { renderContent } from "./reading.js";
import { renderDesk } from "./desk.js";
import { syncOutboxButton, renderOutbox } from "./outbox.js";
/* ==========================================================================
   MASTER RENDER & EVENTS
   ========================================================================== */
function renderAll(openDialogIfNarrow = false) {
  renderDirectory();
  renderContent();
  renderDesk(openDialogIfNarrow);
  syncOutboxButton();
}

function openRule(id, mode, openDialogIfNarrow = true) {
  const rule = BY_ID.get(id);
  if (!rule) return;
  STATE.selectedRuleId = id;
  STATE.deskMode = mode;
  STATE.copied = null;
  const existing = STATE.outbox.get(id);
  if (mode === "reword") {
    STATE.draftText = existing && existing.action === "reword" ? existing.newText : rule.text;
  } else if (mode === "retire") {
    STATE.draftText = existing && existing.action === "retire" ? existing.newText : "";
  }
  renderContent();
  renderDesk(openDialogIfNarrow);
}

function focusSoloRule(id) {
  const already = STATE.soloRuleId === id && STATE.selectedRuleId === id && STATE.deskMode === "view";
  STATE.soloRuleId = id;
  const dlg = document.getElementById("mobileDialog");
  if (dlg.open) dlg.close();
  if (already) return;
  openRule(id, "view", false);
  requestAnimationFrame(() => {
    document.getElementById("soloBack")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

/* Global click delegation */
document.addEventListener("click", e => {
  const catBtn = e.target.closest("[data-cat]");
  if (catBtn) {
    const cid = catBtn.dataset.cat || null;
    const tid = catBtn.dataset.topic || null;
    STATE.categoryId = cid;
    STATE.topicId = tid;
    STATE.soloRuleId = null;
    document.getElementById("mobileCatBar").open = false;
    renderAll(false);
    if (tid) {
      requestAnimationFrame(() => {
        document.getElementById(tid)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    } else {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    return;
  }

  if (e.target.closest("[data-clear-solo]")) {
    const id = STATE.soloRuleId;
    STATE.soloRuleId = null;
    renderAll(false);
    if (id) {
      requestAnimationFrame(() => {
        document.querySelector(`[data-rule-card="${id}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    }
    return;
  }

  if (e.target.closest("[data-reset-home]")) {
    STATE.categoryId = null;
    STATE.topicId = null;
    STATE.soloRuleId = null;
    STATE.search = "";
    document.getElementById("searchInput").value = "";
    document.getElementById("searchClear").hidden = true;
    renderAll(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
    return;
  }

  if (e.target.closest("[data-clear-search]")) {
    STATE.search = "";
    STATE.soloRuleId = null;
    document.getElementById("searchInput").value = "";
    document.getElementById("searchClear").hidden = true;
    renderAll(false);
    return;
  }

  if (e.target.closest("[data-clear-all]")) {
    STATE.categoryId = null;
    STATE.topicId = null;
    STATE.soloRuleId = null;
    STATE.search = "";
    STATE.kind = "all";
    STATE.showDormant = false;
    STATE.judgmentOnly = false;
    STATE.expandRetired = false;
    document.getElementById("searchInput").value = "";
    document.getElementById("searchClear").hidden = true;
    syncFilterButtons();
    renderAll(false);
    return;
  }

  const kindBtn = e.target.closest("[data-kind]");
  if (kindBtn) {
    STATE.kind = kindBtn.dataset.kind;
    STATE.soloRuleId = null;
    syncFilterButtons();
    renderAll(false);
    return;
  }

  const insp = e.target.closest("[data-inspect]");
  if (insp) {
    if (insp.closest("#contentArea")) focusSoloRule(insp.dataset.inspect);
    else openRule(insp.dataset.inspect, "view");
    return;
  }

  const rew = e.target.closest("[data-reword]");
  if (rew) { openRule(rew.dataset.reword, "reword"); return; }

  const ret = e.target.closest("[data-retire]");
  if (ret) { openRule(ret.dataset.retire, "retire"); return; }

  const card = e.target.closest("#contentArea [data-rule-card]");
  if (card && !e.target.closest("button, a, textarea, input, summary")) {
    focusSoloRule(card.dataset.ruleCard);
    return;
  }

  if (e.target.closest("[data-close-desk]")) {
    STATE.selectedRuleId = null;
    STATE.deskMode = "view";
    renderContent();
    renderDesk(false);
    return;
  }
  if (e.target.closest("[data-close-dlg]")) {
    document.getElementById("mobileDialog").close();
    return;
  }
  if (e.target.closest("[data-close-outbox]")) {
    document.getElementById("outboxDialog").close();
    return;
  }

  const editDraft = e.target.closest("[data-edit-draft]");
  if (editDraft) {
    const id = editDraft.dataset.editDraft;
    const it = STATE.outbox.get(id);
    document.getElementById("outboxDialog").close();
    if (it) openRule(id, it.action);
    return;
  }

  const dropDraft = e.target.closest("[data-drop-draft]");
  if (dropDraft) {
    const id = dropDraft.dataset.dropDraft;
    STATE.outbox.delete(id);
    outboxSave();
    syncOutboxButton();
    renderContent();
    renderDesk(false);
    const ob = document.getElementById("outboxDialog");
    if (ob.open) renderOutbox();
    return;
  }
});

// Another tab changed the outbox: take its notes, so this tab never writes back an old list
window.addEventListener("storage", e => {
  if (e.key !== OUTBOX_KEY && e.key !== null) return;
  STATE.outbox = outboxLoad();
  syncOutboxButton();
  renderContent();
  if (STATE.deskMode === "view") renderDesk(false);
  if (!outboxSending && document.getElementById("outboxDialog").open) renderOutbox();
});

/* Search & Filter Controls */
const searchInput = document.getElementById("searchInput");
const searchClear = document.getElementById("searchClear");
searchInput.addEventListener("input", () => {
  STATE.search = searchInput.value;
  STATE.soloRuleId = null;
  searchClear.hidden = !STATE.search;
  renderContent();
});
searchClear.addEventListener("click", () => {
  STATE.search = "";
  STATE.soloRuleId = null;
  searchInput.value = "";
  searchClear.hidden = true;
  renderContent();
  searchInput.focus();
});

function syncFilterButtons() {
  document.querySelectorAll("[data-kind]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.kind === STATE.kind)));
  const d = document.getElementById("togDormant");
  d.setAttribute("aria-pressed", String(STATE.showDormant));
  d.textContent = STATE.showDormant ? "Dormant: Shown" : "Dormant: Hidden";
  const j = document.getElementById("togJudgment");
  j.setAttribute("aria-pressed", String(STATE.judgmentOnly));
  const r = document.getElementById("togRetired");
  r.setAttribute("aria-pressed", String(STATE.expandRetired));
  r.textContent = STATE.expandRetired ? "Retired: Expanded" : "Retired: Tucked";
}

document.getElementById("togDormant").addEventListener("click", () => {
  STATE.showDormant = !STATE.showDormant;
  STATE.soloRuleId = null;
  syncFilterButtons();
  renderContent();
});
document.getElementById("togJudgment").addEventListener("click", () => {
  STATE.judgmentOnly = !STATE.judgmentOnly;
  STATE.soloRuleId = null;
  syncFilterButtons();
  renderContent();
});
document.getElementById("togRetired").addEventListener("click", () => {
  STATE.expandRetired = !STATE.expandRetired;
  STATE.soloRuleId = null;
  syncFilterButtons();
  renderContent();
});

document.getElementById("outboxBtn").addEventListener("click", () => {
  renderOutbox();
  document.getElementById("outboxDialog").showModal();
});

/* Keyboard shortcuts: / focuses search, Escape clears search when focused */
document.addEventListener("keydown", e => {
  if (e.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) {
    e.preventDefault();
    searchInput.focus();
  } else if (e.key === "Escape" && document.activeElement === searchInput && STATE.search) {
    STATE.search = "";
    STATE.soloRuleId = null;
    searchInput.value = "";
    searchClear.hidden = true;
    renderContent();
  }
});


const blankRules=RAW_DATA.ruling.filter(r=>!r.enforcer?.some(e=>e.trim()))
document.getElementById('coverage').textContent='Rules without an enforcer · '+blankRules.length
document.getElementById('missing').textContent=blankRules.map(r=>r.id).join(', ')||'All standing rules name an enforcer.'
fetch("/status/data/headquarters.json", { cache: "no-store", credentials: "same-origin" }).then(r => { if (!r.ok) throw new Error(); return r.json(); }).then(d => {
  const r = d && d.rules_without_enforcer;
  if (!r || typeof r.count !== "number" || !Array.isArray(r.ids)) return;
  document.getElementById("coverage").textContent = "Rules without an enforcer · " + r.count;
  document.getElementById("missing").textContent = r.ids.join(", ") || "All standing rules name an enforcer.";
}).catch(() => {});

if(location.hash==='#enforcement')document.getElementById('coverage').parentElement.open=true
renderBookBreakdown();
syncFilterButtons();
renderAll(false);
