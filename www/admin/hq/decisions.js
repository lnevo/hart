document.getElementById("decisions").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button && button.classList.contains("dshow")) {
    try { localStorage.removeItem(HART_HIDDEN_KEY); } catch (e) {}
    if (typeof window.hartRepaintDecisions === "function") window.hartRepaintDecisions();
    return;
  }
  if (button && button.classList.contains("dx")) {
    event.preventDefault(); // the X sits in the summary; it must not fold or open the card
    const card = button.closest("details[data-id]");
    const all = hartHiddenLoad();
    all[card.dataset.id] = Date.now();
    try { localStorage.setItem(HART_HIDDEN_KEY, JSON.stringify(all)); } catch (e) {}
    if (typeof window.hartRepaintDecisions === "function") window.hartRepaintDecisions();
    return;
  }
  const details = button && button.closest("details[data-id]");
  if (!details) return;
  if (button.dataset.letter) hartSetPick(details, button.dataset.letter);
  else if (button.classList.contains("save")) hartSavePick(details);
  else if (button.classList.contains("ask")) {
    hartInfoDrafts[details.dataset.id] = "";
    const box = button.closest(".info-ask");
    hartInfoForm(box, button.closest("details[data-id]").dataset.to);
    box.querySelector("input").focus();
  }
});

document.getElementById("decisions").addEventListener("input", event => {
  const details = event.target.closest("details[data-id]");
  if (details && event.target.id === "ticket-text") return;
  if (details && event.target.classList.contains("info-text")) { hartInfoDrafts[details.dataset.id] = event.target.value; return; }
  if (!details || !event.target.classList.contains("note")) return;
  const picks = hartPicksLoad(localStorage);
  const entry = picks[details.dataset.id] || {};
  entry.note = event.target.value;
  picks[details.dataset.id] = entry;
  hartPicksSave(localStorage, picks);
  hartShowPick(details);
});

/* Ask for more info: a button, then a one-line box with Send; sent, a line names who it waits on until context is added.
   A note with no pick is a comment, not a request. */
const HART_INFO_KEY = "hart.decisions.info";
const hartInfoDrafts = {}; // open boxes by decision id, so a refresh keeps what is typed
function hartInfoLoad() {
  try { const got = JSON.parse(localStorage.getItem(HART_INFO_KEY) || "{}"); return got && typeof got === "object" && !Array.isArray(got) ? got : {}; } catch (e) { return {}; }
}
function hartInfoSave(all) {
  try { localStorage.setItem(HART_INFO_KEY, JSON.stringify(all)); } catch (e) { /* private mode */ }
}

function hartInfoForm(box, to) {
  const id = box.closest("details[data-id]").dataset.id;
  const form = hartEl("form", null, { class: "note-row" });
  const input = hartEl("input", null, { type: "text", class: "info-text", required: "", maxlength: "1000", autocomplete: "off", placeholder: "Ask " + to + "…", "aria-label": "Question for " + to + " on " + id });
  input.value = hartInfoDrafts[id] || "";
  form.append(input, hartEl("button", "Send", { class: "send" }));
  form.addEventListener("submit", event => { event.preventDefault(); hartSendInfo(box, id, to, input.value.trim()); });
  box.replaceChildren(form, hartEl("p", "", { class: "sub info-out", role: "status" }));
}

async function hartSendInfo(box, id, to, text) {
  const send = box.querySelector("button.send");
  if (!text || send.disabled) return;
  send.disabled = true;
  const sent = await hartSendJson({ type: "info", id, text }, (url, init) => fetch(url, init));
  if (!sent.ok) {
    send.disabled = false;
    box.querySelector(".info-out").textContent = sent.msg;
    return;
  }
  const all = hartInfoLoad();
  all[id] = { at: sent.at || new Date().toISOString(), to };
  hartInfoSave(all);
  delete hartInfoDrafts[id];
  if (typeof window.hartRepaintDecisions === "function") window.hartRepaintDecisions();
}

function hartInfoBlock(item, card) {
  const box = hartEl("div", null, { class: "info-ask" });
  const to = item.session || "Superintendent";
  let asked = card.info || hartInfoLoad()[item.id];
  // why: the portal drops card.info once context answers it; the copy kept here goes the same way
  if (asked && card.context_added && Date.parse(card.context_added.at) >= Date.parse(asked.at)) asked = null;
  if (asked) box.append(hartEl("p", "Info requested " + hartClock(asked.at) + " · waiting on " + (asked.to || to), { class: "sub" }));
  else {
    if (!card.context) box.append(hartEl("small", "No context given"));
    box.append(hartEl("button", "Ask for more info", { type: "button", class: "ask" }));
  }
  return box;
}

// why: the X hides a card on this browser only (localStorage); nothing is sent and the decision stays open
const HART_HIDDEN_KEY = "hart.decisions.hidden";
function hartHiddenLoad() {
  try { const got = JSON.parse(localStorage.getItem(HART_HIDDEN_KEY) || "{}"); return got && typeof got === "object" && !Array.isArray(got) ? got : {}; } catch (e) { return {}; }
}
function hartHiddenPrune(waitingIds) {
  const all = hartHiddenLoad();
  const kept = {};
  Object.keys(all).forEach(id => { if (waitingIds.has(id)) kept[id] = all[id]; });
  if (Object.keys(kept).length !== Object.keys(all).length) try { localStorage.setItem(HART_HIDDEN_KEY, JSON.stringify(kept)); } catch (e) {}
  return kept;
}

function hartPaintDecisions(got, now) {
  window.hartRepaintDecisions = () => hartPaintDecisions(got, now);
  const count = document.getElementById("decision-count");
  const age = document.getElementById("decision-age");
  const items = document.getElementById("decision-items");
  // why: the list is rebuilt on every refresh; the open items and the kept picks come back after it
  const opened = new Set(Array.from(items.querySelectorAll("details[open][data-id]"), node => node.dataset.id));
  const typing = document.activeElement && items.contains(document.activeElement) ? document.activeElement : null;
  const typingId = typing && typing.closest("details[data-id]") ? typing.closest("details[data-id]").dataset.id : "";
  const typingBox = typing && typing.classList.contains("info-text") ? "input.info-text" : "textarea.note";
  items.replaceChildren();
  window.hartReceived = got.ok && Array.isArray(got.data.tickets_received) ? new Set(got.data.tickets_received) : null;
  window.hartRefused = got.ok && Array.isArray(got.data.answers_refused) ? new Set(got.data.answers_refused) : new Set();
  hartPaintTickets(window.hartReceived);
  if (!got.ok) {
    count.textContent = got.error;
    age.textContent = got.error;
    items.append(hartEl("p", got.error));
    return;
  }
  const list = got.data.decisions;
  if (!Array.isArray(list)) {
    count.textContent = "Missing decisions";
    age.textContent = "Missing decisions";
    items.append(hartEl("p", "Missing decisions"));
    return;
  }
  count.textContent = hartNword(list.length, "decision waiting", "decisions waiting");
  const waitingIds = new Set(list.map(item => item && typeof item.id === "string" ? item.id : "").filter(Boolean));
  const before = hartPicksLoad(localStorage);
  const picks = hartPicksPrune(before, waitingIds, now);
  if (Object.keys(picks).length !== Object.keys(before).length) hartPicksSave(localStorage, picks);
  const recorded = Object.keys(picks).filter(id => !waitingIds.has(id)).sort();
  const info = hartInfoLoad();
  Object.keys(info).forEach(id => { if (!waitingIds.has(id)) delete info[id]; });
  hartInfoSave(info);
  if (!list.length) {
    age.textContent = "Nothing waiting";
    items.append(hartEmpty());
    hartPaintRecorded(items, picks, recorded);
    return;
  }
  const stamped = list.map(item => ({ item, t: item && typeof item.at === "string" ? Date.parse(item.at) : NaN }));
  const known = stamped.filter(row => !Number.isNaN(row.t));
  if (known.length !== stamped.length) age.textContent = "Missing at";
  else {
    const oldest = known.reduce((a, b) => a.t < b.t ? a : b);
    const label = hartAges(oldest.item.at, now);
    age.textContent = "Oldest · " + (label ? label.long : "Missing at");
  }
  const hidden = hartHiddenPrune(waitingIds);
  let hiddenCount = 0;
  stamped.sort((a, b) => {
    if (Number.isNaN(a.t) && Number.isNaN(b.t)) return 0;
    if (Number.isNaN(a.t)) return 1;
    if (Number.isNaN(b.t)) return -1;
    return a.t - b.t;
  }).forEach(row => {
    const item = row.item || {};
    const details = document.createElement("details");
    if (typeof item.id === "string") details.dataset.id = item.id;
    details.open = opened.has(item.id);
    const summary = document.createElement("summary");
    const when = hartAges(item.at, now);
    summary.append(document.createTextNode(hartField(item, "text")));
    if (details.dataset.id) summary.append(hartEl("button", "×", { type: "button", class: "dx", title: "Hide this card here. The decision stays open.", "aria-label": "Hide " + details.dataset.id + " on this browser; the decision stays open" }));
    const meta = ["id", "project", "title", "lane"].map(key => hartField(item, key));
    if (!item || typeof item !== "object" || !("flag" in item)) meta.push("Missing flag");
    else if (item.flag) meta.push(String(item.flag));
    const sub = hartEl("p", meta.join(" · "), { class: "sub" });
    details.append(summary, sub);
    if (details.dataset.id) {
      // why: the card fields (why, context, blocks, links, mockup) show here, so the tray and its Expand hold the whole card
      const card = item.card && typeof item.card === "object" ? item.card : {};
      const lines = [["Why", card.why], ["Context", card.context], ["Blocks", card.blocks]].filter(row => typeof row[1] === "string" && row[1]);
      lines.forEach(row => {
        const line = hartEl("p", null, { class: "sub" });
        line.append(hartEl("strong", row[0]), document.createTextNode(" · " + row[1]));
        details.append(line);
      });
      const links = [];
      (Array.isArray(card.links) ? card.links : []).forEach(raw => {
        const pr = /^pr:(\d+)$/.exec(raw);
        const project = /^project:([a-z0-9][a-z0-9-]*)$/.exec(raw);
        if (pr) links.push(hartEl("a", "PR #" + pr[1], { href: "https://github.com/lnevo/hart/pull/" + pr[1], target: "_blank", rel: "noopener noreferrer" }));
        else if (project) links.push(hartEl("a", project[1] + " project", { href: "/admin/super/#projects" }));
        else if (typeof raw === "string" && /^https:\/\//.test(raw)) links.push(hartEl("a", raw.replace(/^https:\/\//, "").split(/[/?#]/)[0], { href: raw, target: "_blank", rel: "noopener noreferrer" }));
      });
      if (typeof card.mockup === "string" && /^https:\/\/claude\.ai\//.test(card.mockup)) {
        links.push(hartEl("a", "Mockup", { href: card.mockup, target: "_blank", rel: "noopener noreferrer" }));
      }
      if (links.length) {
        const more = hartEl("p", null, { class: "sub" });
        links.forEach((link, i) => more.append(...(i ? [document.createTextNode(" · "), link] : [link])));
        details.append(more);
      }
      details.dataset.to = item.session || "Superintendent";
      details.append(hartInfoBlock(item, card));
      const box = details.lastChild;
      if (item.id in hartInfoDrafts && box.querySelector("button.ask")) hartInfoForm(box, details.dataset.to);
    }
    const options = item && Array.isArray(item.options) ? item.options : null;
    if (!options) details.append(hartEl("p", "Missing options"));
    else options.forEach((option, i) => {
      details.append(hartEl("button", HART_LETTERS[i] + ". " + String(option), { type: "button", "data-letter": HART_LETTERS[i] }), document.createTextNode(" "));
    });
    if (options && details.dataset.id) {
      const note = hartEl("textarea", null, { class: "note", maxlength: "1000", rows: "1", placeholder: "Add a note", "aria-label": "Note for " + details.dataset.id });
      note.value = (picks[details.dataset.id] && picks[details.dataset.id].note) || "";
      details.append(hartEl("div", null, { class: "note-row" }));
      details.lastChild.append(note, hartEl("button", "Save", { type: "button", class: "save" }));
    }
    details.append(document.createElement("output"));
    details.append(hartEl("small", when ? when.short : "Missing at", { class: "dwhen" }));
    if (details.dataset.id && hidden[details.dataset.id]) { hiddenCount += 1; return; }
    items.append(details);
    if (options && details.dataset.id) hartShowPick(details);
  });
  if (hiddenCount) items.append(hartEl("button", hiddenCount + " hidden here · show", { type: "button", class: "dshow" }));
  hartPaintRecorded(items, picks, recorded);
  if (typingId) {
    const again = items.querySelector('details[data-id="' + typingId + '"] ' + typingBox);
    if (again) {
      again.focus();
      again.setSelectionRange(again.value.length, again.value.length);
    }
  }
}

function hartPaintRecorded(items, picks, ids) {
  const refused = window.hartRefused || new Set();
  ids.forEach(id => {
    const what = picks[id].sent.pick ? "pick " + picks[id].sent.pick : "note";
    const text = refused.has(id)
      ? id + " · " + what + " sent, but not applied: the decision was already recorded with an earlier pick."
      : id + " · " + what + " sent; recorded (no longer waiting).";
    items.append(hartEl("p", text, { class: "sub" }));
  });
}

