// Tickets to the crew, shared by the GM page and the Rules page: one JSON line to /admin/api/decisions.php, and the
// list of sent tickets this browser keeps, which the GM page shows with "Received by the desk".
const HART_TICKETS_KEY = "hart-gm-tickets";
const HART_TICKET_MAX = 1000; // MAX_TEXT in api/decisions.php, which cuts a longer text without saying so

function hartInterpretReply(status, type, text) {
  if (status === 401 || type === "opaqueredirect") return { ok: false, signin: true, msg: "Not sent: sign in again, then save." };
  let body = null;
  try { body = JSON.parse(text); } catch (err) { body = null; }
  if (!body || typeof body !== "object") return { ok: false, signin: true, msg: "Not sent: sign in again, then save." };
  if (status === 200 && body.ok === true) return { ok: true, at: typeof body.at === "string" ? body.at : "" };
  if (status === 404) return { ok: false, signin: false, msg: "Not sent: that decision is no longer waiting; it may be recorded already." };
  return { ok: false, signin: false, msg: "Not sent: " + (typeof body.error === "string" ? body.error : "the server refused it") + "." };
}

async function hartSendJson(payload, doFetch) {
  let response;
  try {
    response = await doFetch("/admin/api/decisions.php", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: { "Content-Type": "application/json", "X-Requested-With": "hart" },
      body: JSON.stringify(payload)
    });
  } catch (err) {
    return { ok: false, signin: false, msg: "Not sent: no connection." };
  }
  let text = "";
  try { text = await response.text(); } catch (err) { text = ""; }
  return hartInterpretReply(response.status, response.type, text);
}

function hartTicketsLoad(store) {
  try {
    const got = JSON.parse(store.getItem(HART_TICKETS_KEY) || "{}");
    const items = got && Array.isArray(got.items) ? got.items.filter(x => x && typeof x.id === "string" && typeof x.text === "string") : [];
    const pending = got && got.pending && typeof got.pending.id === "string" && typeof got.pending.text === "string" ? got.pending : null;
    return { draft: got && typeof got.draft === "string" ? got.draft : "", items, pending };
  } catch (err) {
    return { draft: "", items: [], pending: null };
  }
}

function hartTicketsSave(store, tickets) {
  try { store.setItem(HART_TICKETS_KEY, JSON.stringify(tickets)); } catch (err) { /* private mode */ }
}

function hartTicketId(now) {
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  const hex = Array.from(crypto.getRandomValues(new Uint8Array(3)), b => b.toString(16).padStart(2, "0")).join("");
  return "T" + month + day + "-" + hex;
}

// Send one ticket. The caller keeps the id, so a retry after a lost reply is the same ticket.
async function hartSendTicket(id, text, doFetch, store) {
  if (text.length > HART_TICKET_MAX) return { ok: false, signin: false, msg: "Not sent: " + text.length + " characters; a ticket holds " + HART_TICKET_MAX + "." };
  const sent = await hartSendJson({ type: "ticket", id, text }, doFetch);
  if (sent.ok) {
    const tickets = hartTicketsLoad(store);
    tickets.items.push({ id, text, at: sent.at || new Date().toISOString() });
    hartTicketsSave(store, tickets);
  }
  return sent;
}
