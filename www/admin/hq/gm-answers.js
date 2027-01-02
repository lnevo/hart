/* gm-answers: a pick is kept per decision id in localStorage, sent to /admin/api/decisions.php and
   recorded by the portal cron's pull; the list repaints on every refresh and re-applies what is kept here */
const HART_PICKS_KEY = "hart-gm-picks";
const HART_RECORDED_DAYS = 3;
const HART_LETTERS = "ABCDEF";

function hartPicksLoad(store) {
  try {
    const got = JSON.parse(store.getItem(HART_PICKS_KEY) || "{}");
    return got && typeof got === "object" && !Array.isArray(got) ? got : {};
  } catch (err) {
    return {};
  }
}

function hartPicksSave(store, picks) {
  try { store.setItem(HART_PICKS_KEY, JSON.stringify(picks)); } catch (err) { /* private mode: the pick lasts until the next repaint only */ }
}

// none: nothing picked; draft: picked, not sent or changed since it was sent; sent: what is saved is what was sent
function hartPickState(entry) {
  if (!entry || (!entry.pick && !(entry.note || "").trim())) return "none";
  const sent = entry.sent;
  return sent && sent.pick === (entry.pick || "") && sent.note === (entry.note || "").trim() ? "sent" : "draft";
}

// Keep the entry of every decision still waiting, and a sent one that has left the list (recorded) for a few days.
function hartPicksPrune(picks, waitingIds, now) {
  const kept = {};
  Object.keys(picks).forEach(id => {
    const entry = picks[id];
    if (!entry || typeof entry !== "object") return;
    if (waitingIds.has(id)) kept[id] = entry;
    else if (entry.sent && entry.sent.at && now - Date.parse(entry.sent.at) < HART_RECORDED_DAYS * 864e5) kept[id] = entry;
  });
  return kept;
}

function hartPickText(id, entry) {
  const state = hartPickState(entry);
  const letter = entry && entry.pick;
  if (state === "none") return "No pick yet.";
  const what = letter ? "pick " + letter : "note only (the decision stays open)";
  if (state === "sent") return "Sent: " + what + ". The crew records it at the next portal run; you can change it until then.";
  const earlier = entry.sent ? " Sent earlier: " + (entry.sent.pick || "note only") + "; save to change it." : "";
  return "Draft: " + what + ", not sent." + earlier;
}

// The reply of the answers endpoint. A 401, a redirect to the sign-in page, or anything that is not its JSON means signed out.
function hartSendPick(id, entry, doFetch) {
  return hartSendJson({ type: "answer", id, pick: entry.pick || "", note: (entry.note || "").trim() }, doFetch);
}

function hartShowPick(details) {
  const id = details.dataset.id;
  const entry = hartPicksLoad(localStorage)[id];
  const state = hartPickState(entry);
  details.querySelectorAll("button[data-letter]").forEach(button =>
    button.setAttribute("aria-pressed", entry && button.dataset.letter === entry.pick ? "true" : "false"));
  const save = details.querySelector("button.save");
  save.disabled = state !== "draft";
  save.textContent = state === "sent" ? "Sent" : entry && entry.sent ? "Save change" : "Save";
  const note = details.querySelector("textarea.note");
  if (note && document.activeElement !== note && note.value !== ((entry && entry.note) || "")) note.value = (entry && entry.note) || "";
  const out = details.querySelector("output");
  if (!details.dataset.problem) out.textContent = hartPickText(id, entry);
}

function hartSetPick(details, letter) {
  const picks = hartPicksLoad(localStorage);
  const id = details.dataset.id;
  const entry = picks[id] || {};
  entry.pick = letter;
  entry.note = details.querySelector("textarea.note").value;
  picks[id] = entry;
  hartPicksSave(localStorage, picks);
  delete details.dataset.problem;
  hartShowPick(details);
}

async function hartSavePick(details) {
  const id = details.dataset.id;
  const picks = hartPicksLoad(localStorage);
  const entry = picks[id];
  if (hartPickState(entry) !== "draft") return;
  const question = entry.pick
    ? "Send pick " + entry.pick + " for " + id + " to the crew? It is recorded and acted on."
    : "Send your note for " + id + " to the crew? The decision stays open.";
  if (!window.confirm(question)) return;
  const out = details.querySelector("output");
  const save = details.querySelector("button.save");
  save.disabled = true;
  out.textContent = "Sending…";
  const sent = await hartSendPick(id, entry, (url, init) => fetch(url, init));
  if (sent.ok) {
    const fresh = hartPicksLoad(localStorage);
    // why: a refresh or another edit while the request ran must not lose what was typed; the sent copy is what went out
    fresh[id] = Object.assign(fresh[id] || entry, { sent: { pick: entry.pick || "", note: (entry.note || "").trim(), at: sent.at || new Date().toISOString() } });
    hartPicksSave(localStorage, fresh);
    delete details.dataset.problem;
    hartShowPick(details);
    return;
  }
  details.dataset.problem = "1";
  out.textContent = sent.msg;
  save.disabled = false;
}

