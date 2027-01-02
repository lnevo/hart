// Reword and retire notes: their text and sending them as tickets.
import { STATE, outboxSave } from "./state.js";
import { syncOutboxButton, renderOutbox } from "./outbox.js";
import { renderContent } from "./reading.js";
import { renderDesk } from "./desk.js";
function ticketText(it) {
  return `${it.action === "reword" ? "Reword" : "Retire"} rule ${it.ruleId}${it.kind === "safety" ? " (safety)" : ""}. ${it.action === "reword" ? "Proposed wording" : "Reason"}: ${it.newText}`.replace(/\s+/g, " ");
}

let outboxSending = false;
async function sendOutbox(out) {
  if (outboxSending || !STATE.outbox.size) return;
  if (!window.confirm("Send these notes to the crew as tickets? They are recorded and read by the project leads.")) return;
  outboxSending = true;
  const lines = [];
  for (const ruleId of [...STATE.outbox.keys()]) {
    const it = STATE.outbox.get(ruleId);
    if (!it) continue; // sent or removed in another tab meanwhile
    out.textContent = `Sending ${it.ruleId}…`;
    const text = ticketText(it);
    // why: a send that failed may still have reached the server; the same text keeps its id, so the desk gets one ticket
    if (!it.ticket || it.ticket.text !== text) it.ticket = { id: hartTicketId(new Date()), text };
    outboxSave();
    const sent = await hartSendTicket(it.ticket.id, text, (url, init) => fetch(url, init), localStorage);
    lines.push(`${it.ruleId}: ${sent.ok ? "sent as ticket " + it.ticket.id : sent.msg}`);
    const held = STATE.outbox.get(ruleId);
    if (sent.ok && held && ticketText(held) === text) STATE.outbox.delete(ruleId);
    outboxSave();
    if (sent.signin) break;
  }
  outboxSending = false;
  syncOutboxButton();
  renderContent();
  renderDesk(false);
  renderOutbox();
  document.getElementById("outboxResult").textContent = lines.join(" · ");
}

function buildDispatchNote(rule, action, text) {
  const verb = action === "reword" ? "REWORD" : "RETIRE";
  const hdr = `To Dispatch · ${(rule.kind || "RULE").toUpperCase()} · ${verb} ${rule.id}`;
  const loc = `Location: ${rule.categoryName} › ${rule.topicName}`;
  if (action === "reword") {
    return `${hdr}\n${loc}\n\nCurrent wording:\n${rule.text}\n\nProposed wording:\n${text.trim()}`;
  }
  return `${hdr}\n${loc}\n\nCurrent wording:\n${rule.text}\n\nReason to retire:\n${text.trim()}`;
}

function isNarrow() {
  return window.innerWidth <= 1220;
}


export { ticketText, outboxSending, sendOutbox, buildDispatchNote, isNarrow };
