// The dispatch outbox.
import { STATE, esc, outboxSave } from "./state.js";
import { sendOutbox } from "./notes.js";
import { renderContent } from "./reading.js";
import { renderDesk } from "./desk.js";
/* ==========================================================================
   DISPATCH OUTBOX MODAL
   ========================================================================== */
function syncOutboxButton() {
  const n = STATE.outbox.size;
  const btn = document.getElementById("outboxBtn");
  document.getElementById("outboxCount").textContent = "" + String(n);
  btn.classList.toggle("has-drafts", n > 0);
}

function renderOutbox() {
  const dlg = document.getElementById("outboxDialog");
  const items = [...STATE.outbox.values()];
  dlg.innerHTML = `
    <div class="desk-bar">
      <span class="desk-bar-title">Dispatch Outbox (${items.length})</span>
      <button type="button" class="r-btn" data-close-outbox="1">Close ×</button>
    </div>
    <div class="desk-body">
      <div class="preview-banner">Each note is sent as a ticket, like the ones on the GM page, which shows when the desk has it. Notes wait here, in this browser, until sent.</div>
      ${items.length === 0
        ? `<p class="dir-note">No staged reword or retire notes yet. Choose <strong>Reword</strong> or <strong>Retire</strong> on any rule to draft one.</p>`
        : `
          <div style="display:grid;gap:0.75rem">
            ${items.map(it => `<article class="outbox-item">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem">
                <strong>${it.action === "reword" ? "Reword" : "Retire"} ${esc(it.ruleId)} · ${esc(it.topicName)}</strong>
                <div style="display:flex;gap:0.35rem">
                  <button type="button" class="r-btn" data-edit-draft="${esc(it.ruleId)}">Edit</button>
                  <button type="button" class="r-btn retire" data-drop-draft="${esc(it.ruleId)}">Remove</button>
                </div>
              </div>
              <pre class="note-box">${esc(it.note)}</pre>
            </article>`).join("")}
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:0.5rem">
            <button type="button" class="btn-brass" id="sendOutbox">Send as tickets</button>
            <button type="button" class="r-btn" id="copyAllOutbox">Copy all notes</button>
            <button type="button" class="r-btn retire" id="clearOutbox">Clear outbox</button>
          </div>
        `}
      <output class="dir-note" id="outboxResult"></output>
    </div>
  `;
  const send = dlg.querySelector("#sendOutbox");
  if (send) send.addEventListener("click", () => sendOutbox(dlg.querySelector("#outboxResult")));
  const copyAll = dlg.querySelector("#copyAllOutbox");
  if (copyAll) {
    copyAll.addEventListener("click", async () => {
      const joined = items.map(i => i.note).join("\n\n---\n\n");
      try { await navigator.clipboard.writeText(joined); } catch (_) {}
      copyAll.textContent = "All notes copied!";
    });
  }
  const clearAll = dlg.querySelector("#clearOutbox");
  if (clearAll) {
    clearAll.addEventListener("click", () => {
      STATE.outbox.clear();
      outboxSave();
      syncOutboxButton();
      renderContent();
      renderDesk(false);
      renderOutbox();
    });
  }
}


export { syncOutboxButton, renderOutbox };
