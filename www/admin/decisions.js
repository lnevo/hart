/* The Decisions page (www/admin/decisions/): one card per decision waiting on the owner, oldest first, and the answers of the
   last 3 days (D1219-e550 A, lane T11b of wiki/projects/headquarters.md).
   Reads the waiting decisions and their card fields from /status/data/summary.json and the recent answers from
   GET /admin/api/decisions.php; sends a pick or note as POST {type: "answer"} and the owner's "Ask for more info" as
   POST {type: "info"} to the same endpoint. A draft pick is kept in localStorage under the GM tray's key and shape, so a
   pick started on the tray shows here and the other way round. Card text is set with textContent only. */
(function () {
  "use strict";
  var API = "/admin/api/decisions.php";
  var PICKS_KEY = "hart-gm-picks";
  var INFO_KEY = "hart.decisions.info";
  var LETTERS = "ABCDEF";
  var REFRESH_MS = 60000;
  var MOCKUP_HOST = /^https:\/\/claude\.ai\//;
  var PR_URL = "https://github.com/lnevo/hart/pull/";
  var $ = function (id) { return document.getElementById(id); };

  function el(tag, text, attrs) {
    var node = document.createElement(tag);
    if (text !== null && text !== undefined) node.textContent = text;
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  function load(key) {
    try {
      var got = JSON.parse(localStorage.getItem(key) || "{}");
      return got && typeof got === "object" && !Array.isArray(got) ? got : {};
    } catch (err) { return {}; }
  }
  function save(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (err) { /* private mode: kept until the next repaint */ }
  }

  function clock(iso) {
    var t = new Date(iso);
    return isNaN(t) ? "" : t.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
  }
  function day(iso) {
    var t = new Date(iso);
    return isNaN(t) ? "" : t.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }
  function waited(iso, now) {
    var ms = now - Date.parse(iso);
    if (isNaN(ms) || ms < 0) return "";
    var m = Math.floor(ms / 60000);
    if (m < 60) return m + "m";
    var h = Math.floor(m / 60);
    if (h < 48) return h + "h " + String(m % 60).padStart(2, "0") + "m";
    return Math.floor(h / 24) + "d " + (h % 24) + "h";
  }

  // The pick state of one card: none, draft (not sent, or changed since it was sent) or sent.
  function pickState(entry) {
    if (!entry || (!entry.pick && !(entry.note || "").trim())) return "none";
    var sent = entry.sent;
    return sent && sent.pick === (entry.pick || "") && sent.note === (entry.note || "").trim() ? "sent" : "draft";
  }
  function pickText(entry) {
    var state = pickState(entry);
    if (state === "none") return "No pick yet.";
    var what = entry.pick ? "pick " + entry.pick : "note only (the decision stays open)";
    if (state === "sent") return "Sent: " + what + ". The crew records it at the next portal run; you can change it until then.";
    var earlier = entry.sent ? " Sent earlier: " + (entry.sent.pick || "note only") + "; send to change it." : "";
    return "Draft: " + what + ", not sent." + earlier;
  }

  // The reply of the endpoint. A 401, a redirect to the sign-in page or anything that is not its JSON means signed out.
  function interpret(status, type, text) {
    var signedOut = { ok: false, msg: "Not sent: sign in again, then send." };
    if (status === 401 || type === "opaqueredirect") return signedOut;
    var body = null;
    try { body = JSON.parse(text); } catch (err) { body = null; }
    if (!body || typeof body !== "object") return signedOut;
    if (status === 200 && body.ok === true) return { ok: true, at: typeof body.at === "string" ? body.at : "", body: body };
    if (status === 404) return { ok: false, msg: "Not sent: that decision is no longer waiting; it may be recorded already." };
    return { ok: false, msg: "Not sent: " + (typeof body.error === "string" ? body.error : "the server refused it") + "." };
  }

  async function call(method, payload) {
    var init = {
      method: method,
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: { "X-Requested-With": "hart" }
    };
    if (payload) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(payload);
    }
    var response;
    try { response = await fetch(API, init); } catch (err) { return { ok: false, msg: "Not sent: no connection." }; }
    var text = "";
    try { text = await response.text(); } catch (err) { text = ""; }
    return interpret(response.status, response.type, text);
  }

  async function getJson(path) {
    try {
      var r = await fetch(path, { cache: "no-cache", credentials: "same-origin" });
      if (!r.ok) return { ok: false, error: "HTTP " + r.status };
      return { ok: true, data: await r.json() };
    } catch (err) { return { ok: false, error: "no connection" }; }
  }

  function linkFor(raw) {
    var pr = /^pr:(\d+)$/.exec(raw);
    if (pr) return { text: "PR #" + pr[1], href: PR_URL + pr[1], out: true };
    var project = /^project:([a-z0-9][a-z0-9-]*)$/.exec(raw);
    if (project) return { text: project[1] + " project", href: "/admin/super/#projects", out: false };
    if (/^https:\/\//.test(raw)) {
      var host = raw.replace(/^https:\/\//, "").split(/[/?#]/)[0];
      return { text: host, href: raw, out: true };
    }
    return null;
  }

  // Ask for more info: a button, then a one-line box with Send to its right; sent, a band names who it waits on.
  function infoBlock(item, card, now) {
    var box = el("div", null, { class: "missing" });
    var asked = card.info || load(INFO_KEY)[item.id];
    var to = (card.info && card.info.to) || item.session || "Superintendent";
    if (asked) {
      box.append(el("div", "Info requested " + clock(asked.at) + " \u00b7 waiting on " + (asked.to || to), { class: "band" }));
      return box;
    }
    var button = el("button", "Ask for more info", { type: "button", class: "ask" });
    button.addEventListener("click", function () {
      var form = el("form", null, { class: "request" });
      var input = el("input", null, { required: "", maxlength: "1000", "aria-label": "Question for " + to, placeholder: "Ask " + to + "\u2026" });
      var send = el("button", "Send", { class: "primary send" });
      var out = el("output");
      form.append(input, send);
      form.addEventListener("submit", async function (event) {
        event.preventDefault();
        var text = input.value.trim();
        if (!text) return;
        send.disabled = true;
        var got = await call("POST", { type: "info", id: item.id, text: text });
        if (!got.ok) { send.disabled = false; out.textContent = got.msg; return; }
        var all = load(INFO_KEY);
        all[item.id] = { at: got.at || new Date().toISOString(), to: to };
        save(INFO_KEY, all);
        box.replaceChildren(el("div", "Info requested " + clock(all[item.id].at) + " \u00b7 waiting on " + to, { class: "band" }));
      });
      box.replaceChildren(form, out);
      input.focus();
    });
    box.append(el("small", "No context given", { class: "none" }), el("br"), button);
    return box;
  }

  function contextBlock(item, card, now) {
    var box = el("div", null, { class: "context" });
    box.append(el("div", "Context", { class: "cap" }));
    if (card.context) {
      if (card.context_added) {
        var by = card.context_added.session ? " by " + card.context_added.session : "";
        box.append(el("small", "Added " + clock(card.context_added.at) + by));
      }
      box.append(el("p", card.context));
    } else box.append(infoBlock(item, card, now));
    if (card.blocks) {
      var blocks = el("p");
      blocks.append(el("strong", "Blocks"), document.createTextNode(" \u00b7 " + card.blocks));
      box.append(blocks);
    }
    var links = (Array.isArray(card.links) ? card.links : []).map(linkFor).filter(Boolean);
    if (links.length) {
      var row = el("div", null, { class: "links" });
      links.forEach(function (l) {
        var a = el("a", l.text, { href: l.href });
        if (l.out) { a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener noreferrer"); }
        row.append(a);
      });
      box.append(row);
    }
    return box;
  }

  function showPick(article) {
    var entry = load(PICKS_KEY)[article.dataset.id];
    var state = pickState(entry);
    article.querySelectorAll("button[data-letter]").forEach(function (b) {
      b.setAttribute("aria-pressed", entry && b.dataset.letter === entry.pick ? "true" : "false");
    });
    var send = article.querySelector("button.send-pick");
    send.disabled = state !== "draft";
    send.textContent = state === "sent" ? "Sent" : "Send";
    var out = article.querySelector("output.pick-out");
    if (!article.dataset.problem) out.textContent = pickText(entry);
  }

  async function sendPick(article) {
    var id = article.dataset.id;
    var picks = load(PICKS_KEY);
    var entry = picks[id];
    if (pickState(entry) !== "draft") return;
    var question = entry.pick
      ? "Send pick " + entry.pick + " for " + id + " to the crew? It is recorded and acted on."
      : "Send your note for " + id + " to the crew? The decision stays open.";
    if (!window.confirm(question)) return;
    var send = article.querySelector("button.send-pick");
    send.disabled = true;
    var note = (entry.note || "").trim();
    var got = await call("POST", { type: "answer", id: id, pick: entry.pick || "", note: note });
    if (!got.ok) {
      article.dataset.problem = "1";
      article.querySelector("output.pick-out").textContent = got.msg;
      send.disabled = false;
      return;
    }
    delete article.dataset.problem;
    picks = load(PICKS_KEY);
    entry = picks[id] || entry;
    entry.sent = { pick: entry.pick || "", note: note, at: got.at || new Date().toISOString() };
    picks[id] = entry;
    save(PICKS_KEY, picks);
    showPick(article);
  }

  function card(item, now) {
    var c = item.card && typeof item.card === "object" ? item.card : {};
    var article = el("article", null, { class: "box dcard", id: item.id });
    article.dataset.id = item.id;
    var head = el("div", null, { class: "head" });
    head.append(el("h3", item.text));
    var meta = el("div", null, { class: "meta" });
    if (typeof c.mockup === "string" && MOCKUP_HOST.test(c.mockup)) {
      meta.append(el("a", "Open mockup", { href: c.mockup, target: "_blank", rel: "noopener noreferrer", class: "mockup" }));
    }
    meta.append(el("code", item.id), document.createTextNode(" \u00b7 Waiting " + (waited(item.at, now) || "?")));
    head.append(meta);
    article.append(head);

    var options = el("div", null, { class: "options" });
    (Array.isArray(item.options) ? item.options : []).forEach(function (text, i) {
      var b = el("button", null, { type: "button", class: "choice", "data-letter": LETTERS[i], "aria-pressed": "false" });
      b.append(el("b", LETTERS[i], { class: "letter" }), el("span", String(text)));
      if (i === 0) b.append(el("em", "Recommended"));
      options.append(b);
      if (i === 0 && c.why) {
        var why = el("div", null, { class: "why" });
        why.append(el("strong", "Why"), document.createTextNode(" \u00b7 " + c.why));
        options.append(why);
      }
    });
    var grid = el("div", null, { class: "cols" });
    grid.append(options, contextBlock(item, c, now));
    article.append(grid);

    var foot = el("div", null, { class: "foot" });
    var who = [item.session || "no session", item.title || item.project, item.lane].filter(Boolean).join(" \u00b7 ");
    foot.append(el("small", who + "  /  Asked " + day(item.at) + " at " + clock(item.at)));
    if (c.confidence) {
      var conf = el("small", "Advisor confidence \u00b7 ");
      conf.append(el("strong", c.confidence));
      foot.append(conf);
    }
    article.append(foot);

    var form = el("form", null, { class: "answer" });
    var note = el("textarea", null, { rows: "1", maxlength: "1000", placeholder: "Add a note", "aria-label": "Note for " + item.id });
    note.value = (load(PICKS_KEY)[item.id] || {}).note || "";
    form.append(note, el("button", "Send", { class: "primary send-pick", type: "submit" }));
    article.append(form, el("output", null, { class: "pick-out" }));

    options.addEventListener("click", function (event) {
      var b = event.target.closest("button[data-letter]");
      if (!b) return;
      var picks = load(PICKS_KEY);
      var entry = picks[item.id] || {};
      entry.pick = entry.pick === b.dataset.letter ? "" : b.dataset.letter;
      entry.note = note.value;
      picks[item.id] = entry;
      save(PICKS_KEY, picks);
      delete article.dataset.problem;
      showPick(article);
    });
    note.addEventListener("input", function () {
      var picks = load(PICKS_KEY);
      var entry = picks[item.id] || {};
      entry.note = note.value;
      picks[item.id] = entry;
      save(PICKS_KEY, picks);
      delete article.dataset.problem;
      showPick(article);
    });
    form.addEventListener("submit", function (event) { event.preventDefault(); sendPick(article); });
    showPick(article);
    return article;
  }

  function paintWaiting(list, now) {
    var host = $("waiting");
    var sorted = list.filter(function (d) { return d && typeof d.id === "string"; })
      .sort(function (a, b) { return Date.parse(a.at) - Date.parse(b.at); });
    $("count").textContent = sorted.length + " waiting";
    var oldest = sorted.length ? Date.parse(sorted[0].at) : NaN;
    $("oldest").textContent = isNaN(oldest) ? "Nothing waiting" : "Oldest first \u00b7 " + day(sorted[0].at) + ", " + clock(sorted[0].at);
    host.replaceChildren();
    if (!sorted.length) host.append(el("p", "Nothing is waiting on you.", { class: "empty" }));
    sorted.forEach(function (d) { host.append(card(d, now)); });
    var all = load(PICKS_KEY);
    var ids = new Set(sorted.map(function (d) { return d.id; }));
    // a sent pick stays for 3 days after its decision leaves the list; a draft goes with it
    Object.keys(all).forEach(function (id) {
      var e = all[id];
      if (!ids.has(id) && !(e && e.sent && now - Date.parse(e.sent.at) < 3 * 864e5)) delete all[id];
    });
    save(PICKS_KEY, all);
    var info = load(INFO_KEY);
    Object.keys(info).forEach(function (id) { if (!ids.has(id)) delete info[id]; });
    save(INFO_KEY, info);
    if (location.hash.length > 1) {
      var target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (target && target.matches("article")) target.scrollIntoView();
    }
  }

  function paintHistory(got) {
    var host = $("history-list");
    host.replaceChildren();
    if (!got.ok) { host.append(el("p", got.msg || "The recent answers did not load.", { class: "empty" })); return; }
    if (!got.body.answers.length) { host.append(el("p", "Nothing answered in the last 3 days.", { class: "empty" })); return; }
    got.body.answers.forEach(function (a) {
      var row = el("div", null, { class: "record" });
      row.append(el("strong", a.question || a.id));
      var what = el("div");
      what.append(el("b", a.pick, { class: "letter" }), document.createTextNode(a.option));
      if (a.note) what.append(el("small", "\u201c" + a.note + "\u201d"));
      row.append(what, el("time", (a.where === "chat" ? "chat" : "GM tray") + " \u00b7 " + day(a.at) + " " + clock(a.at), { datetime: a.at }));
      host.append(row);
    });
  }

  var last = "";
  async function refresh() {
    var got = await Promise.all([getJson("/status/data/summary.json"), call("GET")]);
    var summary = got[0];
    var answers = got[1];
    var now = Date.now();
    var list = summary.ok && summary.data && Array.isArray(summary.data.decisions) ? summary.data.decisions : null;
    var sig = JSON.stringify([list, answers.ok ? answers.body.answers : answers.msg, Object.keys(load(INFO_KEY))]);
    if (sig === last) return;
    last = sig;
    if (list) paintWaiting(list, now);
    else {
      $("count").textContent = "Decisions did not load";
      $("waiting").replaceChildren(el("p", "The waiting decisions did not load (" + (summary.error || "no list") + ").", { class: "empty" }));
    }
    if (!answers.ok) answers.msg = answers.msg.replace(/^Not sent: /, "");
    paintHistory(answers);
  }

  // why: the contrast sweep (www/scripts/admin_contrast.py) paints sample cards through this, as it has no feed
  window.HARTDecisions = { paintWaiting: paintWaiting, paintHistory: paintHistory };
  refresh();
  setInterval(refresh, REFRESH_MS);
})();
