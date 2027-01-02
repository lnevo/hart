/* tickets: a free message to the crew, kept in localStorage until the portal build lists it as received by the desk */
function hartTicketState(item, received) {
  return received && received.has(item.id) ? "received" : "sent";
}

function hartTicketText(state) {
  return state === "received" ? "Received by the desk" : "Sent, waiting for the desk";
}

// received is a Set of ticket ids the portal lists as received, or null when the portal data is missing
function hartPaintTickets(received) {
  const box = document.getElementById("ticket-box");
  if (!box) return;
  const tickets = hartTicketsLoad(localStorage);
  const now = Date.now();
  const kept = tickets.items.filter(item => now - Date.parse(item.at) < HART_RECORDED_DAYS * 864e5);
  if (kept.length !== tickets.items.length) { tickets.items = kept; hartTicketsSave(localStorage, tickets); }
  const area = document.getElementById("ticket-text");
  if (document.activeElement !== area) area.value = tickets.draft;
  document.getElementById("ticket-save").disabled = !tickets.draft.trim();
  const list = document.getElementById("ticket-list");
  list.replaceChildren();
  tickets.items.slice().reverse().forEach(item => {
    const state = hartTicketState(item, received);
    list.append(hartEl("p", item.id + " · " + hartTicketText(state) + " · " + item.text, { class: "sub", "data-state": state }));
  });
}

async function hartSaveTicket() {
  const tickets = hartTicketsLoad(localStorage);
  const text = tickets.draft.trim();
  if (!text) return;
  if (!window.confirm("Send this ticket to the crew? It is recorded and read by the project leads.")) return;
  const out = document.getElementById("ticket-out");
  const save = document.getElementById("ticket-save");
  save.disabled = true;
  out.textContent = "Sending…";
  // why: a send that failed may still have reached the server; the retry of the same text keeps its id, so the desk gets one ticket
  const id = tickets.pending && tickets.pending.text === text ? tickets.pending.id : hartTicketId(new Date());
  tickets.pending = { id, text };
  hartTicketsSave(localStorage, tickets);
  const sent = await hartSendJson({ type: "ticket", id, text }, (url, init) => fetch(url, init));
  if (!sent.ok) {
    out.textContent = sent.msg;
    save.disabled = false;
    return;
  }
  const fresh = hartTicketsLoad(localStorage);
  fresh.items.push({ id, text, at: sent.at || new Date().toISOString() });
  if (fresh.draft.trim() === text) fresh.draft = "";
  fresh.pending = null;
  hartTicketsSave(localStorage, fresh);
  out.textContent = "";
  hartPaintTickets(window.hartReceived || null);
}

document.getElementById("ticket-save").addEventListener("click", hartSaveTicket);
document.getElementById("ticket-text").addEventListener("input", event => {
  const tickets = hartTicketsLoad(localStorage);
  tickets.draft = event.target.value;
  hartTicketsSave(localStorage, tickets);
  document.getElementById("ticket-save").disabled = !tickets.draft.trim();
});

