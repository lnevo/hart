// A rule's record and the reword and retire desk.
import { BY_ID } from "./tree.js";
import { STATE, esc, enforcerBadge, outboxSave } from "./state.js";
import { sendOutbox, buildDispatchNote, isNarrow } from "./notes.js";
import { renderContent } from "./reading.js";
import { syncOutboxButton } from "./outbox.js";
function buildDeskHtml(forDialog) {
  const rule = STATE.selectedRuleId ? BY_ID.get(STATE.selectedRuleId) : null;

  if (!rule) {
    return `
      <div class="desk-bar">
        <span class="desk-bar-title">Rule Record &amp; Dispatch</span>
      </div>
      <div class="desk-empty">
        <h3>Select any rule to open its record</h3>
        <p>The list stays clean and plain-language for fast scanning. Tap <strong>Details &amp; ID</strong> on any rule to inspect its <code>rulings.toml</code> number, original wording, automated enforcers, scope, and known gaps.</p>
        <p>Tap <strong>Reword</strong> or <strong>Retire</strong> to draft a comfortable preview note for Dispatch without losing your place in the book.</p>
      </div>
    `;
  }

  const closeBtn = forDialog
    ? `<button type="button" class="r-btn" data-close-dlg="1">Close ×</button>`
    : `<button type="button" class="r-btn" data-close-desk="1" title="Clear selection">Clear</button>`;

  /* --- REWORD or RETIRE FORM --- */
  if (STATE.deskMode === "reword" || STATE.deskMode === "retire") {
    const isReword = STATE.deskMode === "reword";
    const val = STATE.draftText;
    const trimmed = val.trim();
    const valid = trimmed.length > 0 && (!isReword || trimmed !== rule.text.trim());
    const previewNote = valid ? buildDispatchNote(rule, STATE.deskMode, trimmed) : "";
    const existing = STATE.outbox.get(rule.id);

    return `
      <div class="desk-bar">
        <span class="desk-bar-title">${isReword ? "Reword Rule" : "Retire Rule"} · ${esc(rule.id)}</span>
        <div style="display:flex;gap:0.4rem">
          <button type="button" class="r-btn" data-inspect="${esc(rule.id)}">← Record</button>
          ${closeBtn}
        </div>
      </div>
      <div class="desk-body">
        <div class="preview-banner">Goes to the crew as a ticket when you send it from the Dispatch Outbox. The rule itself changes only through a pull request.</div>

        ${rule.kind === "safety" ? `<div class="safety-warn">Safety rule (${esc(rule.id)}): changing or retiring a safety rule always goes through the owner directly.</div>` : ""}

        <div class="rec-sec">
          <h4>Where it sits</h4>
          <p>${esc(rule.categoryName)} › ${esc(rule.topicName)}</p>
        </div>

        <div class="rec-sec">
          <h4>Current wording in rulings.toml</h4>
          <blockquote class="record-quote ${rule.kind === "safety" ? "safety" : ""}">${esc(rule.text)}</blockquote>
        </div>

        <div class="form-fld">
          <label for="draftArea">${isReword ? "Proposed new wording" : "Why should this rule be retired?"}</label>
          <textarea id="draftArea" placeholder="${isReword ? "Write the updated standing rule in one clear sentence…" : "Explain what replaced it or why it no longer applies…"}">${esc(val)}</textarea>
        </div>

        ${previewNote ? `<div class="rec-sec">
          <h4>Dispatch note preview</h4>
          <pre class="note-box">${esc(previewNote)}</pre>
        </div>` : `<p class="dir-note">${isReword ? "Edit the wording above to generate the Dispatch note." : "Enter a brief reason to generate the retirement note."}</p>`}

        <div style="display:flex;flex-wrap:wrap;gap:0.5rem;align-items:center">
          <button type="button" class="btn-brass" id="queueDraftBtn" ${valid ? "" : "disabled"}>${existing ? "Update in Outbox" : "Queue in Dispatch Outbox"}</button>
          <button type="button" class="r-btn" id="copyNoteBtn" ${valid ? "" : "disabled"}>${STATE.copied === rule.id ? "Copied!" : "Copy note"}</button>
          ${existing ? `<button type="button" class="r-btn retire" data-drop-draft="${esc(rule.id)}">Remove draft</button>` : ""}
        </div>
      </div>
    `;
  }

  /* --- VIEW RECORD MODE (Reveals ID, original wording, enforcers, scope, gap) --- */
  const scopes = Array.isArray(rule.scope) ? rule.scope : (rule.scope ? [rule.scope] : []);
  const enforcers = Array.isArray(rule.enforcer) ? rule.enforcer : [];
  const carried = Array.isArray(rule.carried_by) ? rule.carried_by : [];
  const draft = STATE.outbox.get(rule.id);

  return `
    <div class="desk-bar">
      <span class="desk-bar-title">Rule Record</span>
      ${closeBtn}
    </div>
    <div class="desk-body">
      <div class="record-id-head">
        <span class="record-id ${rule.kind === "safety" ? "safety" : ""}">${esc(rule.id)}</span>
        <span class="record-date">Issued ${esc(rule.date || "—")}${rule.withdrawn ? " · Retired " + esc(rule.withdrawn) : ""}</span>
      </div>

      <div class="rule-top">
        ${rule.isRetired ? '<span class="r-badge retired">Retired</span>' : `<span class="r-badge ${rule.kind === "safety" ? "safety" : "owner"}">${esc(rule.kind)}</span>`}
        ${!rule.isRetired && rule.state === "dormant" ? '<span class="r-badge dormant">Dormant</span>' : ""}
        ${rule.adr ? `<span class="r-badge owner">${esc(rule.adr)}</span>` : ""}
        ${draft ? `<span class="r-badge draft">${draft.action === "reword" ? "Reword queued" : "Retire queued"}</span>` : ""}
      </div>

      <div class="rec-sec">
        <h4>Category &amp; Topic</h4>
        <p>${esc(rule.categoryName)} › ${esc(rule.topicName)}</p>
      </div>

      <div class="rec-sec">
        <h4>Original wording in rulings.toml</h4>
        <blockquote class="record-quote ${rule.kind === "safety" ? "safety" : ""}">${esc(rule.text)}</blockquote>
      </div>

      ${!rule.isRetired ? `<div style="display:flex;flex-wrap:wrap;gap:0.5rem">
        <button type="button" class="btn-brass" data-reword="${esc(rule.id)}">Reword this rule</button>
        <button type="button" class="r-btn retire" data-retire="${esc(rule.id)}">Retire this rule</button>
      </div>` : ""}

      ${rule.why ? `<div class="rec-sec">
        <h4>${rule.isRetired ? "Why it was retired" : "Judgment &amp; rationale"}</h4>
        <p>${esc(rule.why)}</p>
      </div>` : ""}

      ${rule.gap ? `<div class="gap-callout">
        <strong>Known enforcement gap</strong>
        ${esc(rule.gap)}
      </div>` : ""}

      ${enforcers.length ? `<div class="rec-sec">
        <h4>Enforced by (${enforcers.length})</h4>
        <ul class="enf-list">
          ${enforcers.map(e => {
            const b = enforcerBadge(e);
            return `<li class="enf-item"><span class="enf-tag ${esc(b.cls)}">${esc(b.kind)}</span><span class="enf-path">${esc(b.path)}</span></li>`;
          }).join("")}
        </ul>
      </div>` : ""}

      ${carried.length ? `<div class="rec-sec">
        <h4>Carried by</h4>
        <div class="scope-list">${carried.map(c => `<span class="scope-pill">${esc(c)}</span>`).join("")}</div>
      </div>` : ""}

      ${scopes.length ? `<div class="rec-sec">
        <h4>Applies to (${scopes.length})</h4>
        <div class="scope-list">${scopes.map(s => `<span class="scope-pill">${esc(s)}</span>`).join("")}</div>
      </div>` : ""}

      ${rule.motive ? `<div class="rec-sec">
        <h4>Origin</h4>
        <p>${esc(rule.motive)}</p>
      </div>` : ""}
    </div>
  `;
}

function renderDesk(openDialogIfNarrow) {
  const pane = document.getElementById("deskPane");
  const rule = STATE.selectedRuleId ? BY_ID.get(STATE.selectedRuleId) : null;
  pane.className = "desk-pane" + (STATE.deskMode !== "view" ? " is-form" : (rule && rule.kind === "safety" ? " is-safety" : ""));
  pane.innerHTML = buildDeskHtml(false);
  wireDeskInputs(pane);

  const dlg = document.getElementById("mobileDialog");
  if (isNarrow() && rule && openDialogIfNarrow) {
    dlg.innerHTML = buildDeskHtml(true);
    wireDeskInputs(dlg);
    if (!dlg.open) dlg.showModal();
  } else if (dlg.open && rule) {
    dlg.innerHTML = buildDeskHtml(true);
    wireDeskInputs(dlg);
  }
}

function wireDeskInputs(container) {
  const ta = container.querySelector("#draftArea");
  if (ta) {
    ta.addEventListener("input", () => {
      STATE.draftText = ta.value;
      STATE.copied = null;
      const rule = BY_ID.get(STATE.selectedRuleId);
      const isReword = STATE.deskMode === "reword";
      const trimmed = ta.value.trim();
      const valid = trimmed.length > 0 && (!isReword || trimmed !== rule.text.trim());
      const qBtn = container.querySelector("#queueDraftBtn");
      const cBtn = container.querySelector("#copyNoteBtn");
      if (qBtn) qBtn.disabled = !valid;
      if (cBtn) cBtn.disabled = !valid;
      let box = container.querySelector(".note-box");
      if (valid) {
        const note = buildDispatchNote(rule, STATE.deskMode, trimmed);
        if (box) box.textContent = note;
        else renderDesk(false);
      } else if (box) {
        renderDesk(false);
      }
    });
  }
  const qBtn = container.querySelector("#queueDraftBtn");
  if (qBtn) {
    qBtn.addEventListener("click", () => {
      const rule = BY_ID.get(STATE.selectedRuleId);
      if (!rule) return;
      const note = buildDispatchNote(rule, STATE.deskMode, STATE.draftText);
      STATE.outbox.set(rule.id, {
        ruleId: rule.id,
        action: STATE.deskMode,
        kind: rule.kind,
        categoryName: rule.categoryName,
        topicName: rule.topicName,
        oldText: rule.text,
        newText: STATE.draftText.trim(),
        note,
        ticket: STATE.outbox.get(rule.id)?.ticket // sendOutbox drops it when the text changed
      });
      outboxSave();
      STATE.deskMode = "view";
      syncOutboxButton();
      renderContent();
      renderDesk(false);
    });
  }
  const cBtn = container.querySelector("#copyNoteBtn");
  if (cBtn) {
    cBtn.addEventListener("click", async () => {
      const rule = BY_ID.get(STATE.selectedRuleId);
      if (!rule) return;
      const note = buildDispatchNote(rule, STATE.deskMode, STATE.draftText);
      try { await navigator.clipboard.writeText(note); } catch (_) {}
      STATE.copied = rule.id;
      cBtn.textContent = "Copied!";
    });
  }
}


export { renderDesk };
