/* The alert bell of every www/admin page: what raises an alert, the order of the list, and the bell itself.
   Three kinds raise an alert and no other:
     network  netdata.json: the internet or JMRI reported down, a link status marked bad, or a CRIT or ERROR line (or a
              WARN line that says unreachable, down or failed) in the newest alert batch
     late     a running lane more than the grace past its ETA; the grace is work.json eta_grace.minutes (factory/status/eta_grace.py)
     decision a decision still waiting in summary.json
   alertRows(work, summary, net, now) gives them as board rows; order(alerts) puts unacknowledged above acknowledged,
   newest first inside each group (raised, epoch ms: when the fault began, not the newest sample). mount(opts) wires a page with no board of its own: it reads the
   feeds, keeps the acknowledgements and draws the bell. The home page's duty board calls alertRows and renderBell itself.
   Tested by www/scripts/tests/admin_alert_bell_test.js. */
(function (root) {
  "use strict";
  var MIN = 60000;
  var FLOOR = 10;
  var CEIL = 60;
  var STALE_MS = 15 * MIN;
  var ACK_COOKIE = "hart_alert_acks";
  var ACK_FALLBACK_KEY = "hart-alert-acks-fallback";
  var ACK_MAX_AGE = 60 * 60 * 24 * 30;
  var BAD_STATUS = /^(bad|down|crit|critical|error|fail|failed)$/i;
  var BAD_LINE = /unreachable|\bdown\b|fail/i;

  function graceMinutes(work) {
    var g = work && work.ok && work.data && work.data.eta_grace;
    var m = g && typeof g.minutes === "number" && isFinite(g.minutes) ? g.minutes : FLOOR;
    return Math.min(CEIL, Math.max(FLOOR, Math.round(m)));
  }

  function graceNote(minutes) {
    return "Overdue = more than " + minutes + " min past ETA";
  }

  function upper(text) {
    return String(text || "").replace(/\s+/g, " ").trim().toUpperCase();
  }

  function span(prefix, ms) {
    var mins = Math.max(1, Math.round(ms / MIN));
    if (mins < 60) return prefix + " " + mins + " MIN";
    if (mins < 60 * 48) return prefix + " " + Math.floor(mins / 60) + " H";
    return prefix + " " + Math.floor(mins / (60 * 24)) + " D";
  }

  // a lane's HH:MM ETA as an instant: today, or the next day when it is over 12 h gone
  function laneInstant(lane, now) {
    var at = typeof lane.eta_at === "string" ? Date.parse(lane.eta_at) : NaN;
    if (!isNaN(at)) return at;
    var m = typeof lane.eta === "string" ? /^(\d{1,2}):(\d{2})$/.exec(lane.eta) : null;
    if (!m) return null;
    var d = new Date(now);
    d.setHours(+m[1], +m[2], 0, 0);
    var t = d.getTime();
    if (t < now - 12 * 3600 * 1000) t += 864e5;
    return t;
  }

  function lateRows(work, now, base) {
    var rows = [];
    var data = work && work.ok ? work.data : null;
    if (!data || !Array.isArray(data.projects)) return rows;
    var grace = graceMinutes(work) * MIN;
    data.projects.forEach(function (project) {
      if (!project || project.status !== "running" || !Array.isArray(project.lanes)) return;
      var item = upper(project.title || project.id || "Work");
      if (!item) return;
      project.lanes.forEach(function (lane, index) {
        if (!lane || lane.status === "done" || lane.status === "merged") return;
        var instant = laneInstant(lane, now);
        if (instant == null || now - instant <= grace) return;
        var laneKey = lane.id != null && String(lane.id) !== "" ? String(lane.id) : "lane" + index;
        var many = project.lanes.length > 1 && lane.id != null && String(lane.id) !== "";
        var who = typeof lane.who === "string" && lane.who ? upper(lane.who) : "";
        rows.push({
          id: "late-" + String(project.id || item) + "-" + laneKey,
          type: "late",
          at: instant,
          raised: instant + grace,
          priority: 1,
          severity: "alert",
          overdue: true,
          item: item + ((many || who) && lane.id != null && String(lane.id) !== "" ? " · " + upper(lane.id) : "") + (who ? " · " + who : ""),
          dept: "SUPERINTEND",
          project: String(project.id || ""),
          value: "LATE BY " + Math.max(1, Math.round((now - instant) / MIN)) + " MIN",
          href: base + "/admin/super/#projects"
        });
      });
    });
    return rows;
  }

  function decisionRows(summary, now, base) {
    var list = summary && summary.ok && summary.data && Array.isArray(summary.data.decisions) ? summary.data.decisions : [];
    var rows = [];
    list.forEach(function (d) {
      if (!d || typeof d.at !== "string") return;
      var t = Date.parse(d.at);
      if (isNaN(t)) return;
      var label = upper(d.title || d.project || "Decision");
      if (!label) return;
      rows.push({
        id: "decision-" + String(d.id || d.at),
        type: "decision",
        at: t,
        raised: t,
        priority: 2,
        severity: "alert",
        item: label,
        dept: "GENERAL OFFICE",
        project: String(d.project || ""),
        value: span("WAIT", Math.max(0, now - t)),
        href: base + "/admin/#decisions"
      });
    });
    return rows;
  }

  function fault(rows, id, item, value, at, base) {
    rows.push({
      id: "net-" + id, type: "network", at: at, raised: at, priority: 1, severity: "alert", outage: true,
      item: item, dept: "SIGNALS", value: value, href: base + "/admin/signals/#status"
    });
  }

  // When a flag fault (internet, JMRI, a link) was first seen: the feed has no since field, so this browser keeps the
  // first sample time per fault id while the fault stands and drops it when the fault clears.
  var FIRST_KEY = "hart-net-first-seen";
  var firstSeen = null;
  function loadFirst() {
    if (firstSeen) return firstSeen;
    firstSeen = {};
    try {
      var o = JSON.parse(root.localStorage.getItem(FIRST_KEY) || "{}");
      if (o && typeof o === "object") firstSeen = o;
    } catch (e) { /* no storage: first seen lasts for this page load */ }
    return firstSeen;
  }
  function saveFirst() {
    try { root.localStorage.setItem(FIRST_KEY, JSON.stringify(firstSeen)); } catch (e) { /* no storage */ }
  }
  function applyFirstSeen(rows) {
    var first = loadFirst();
    var live = {};
    rows.forEach(function (r) {
      if (r.since) return;
      live[r.id] = 1;
      if (typeof first[r.id] !== "number" || first[r.id] > r.raised) first[r.id] = r.raised;
      r.raised = first[r.id];
    });
    Object.keys(first).forEach(function (k) { if (!live[k]) delete first[k]; });
    saveFirst();
  }

  // the start of a line fault: the earliest batch of the unbroken run, ending at the newest, that carries the same text
  function lineSince(lines, text, newest) {
    var times = [];
    lines.forEach(function (a) { var t = Date.parse(a.t); if (times.indexOf(t) < 0) times.push(t); });
    times.sort(function (x, y) { return y - x; });
    var since = newest;
    for (var i = 0; i < times.length; i++) {
      var has = lines.some(function (a) { return Date.parse(a.t) === times[i] && String(a.text || "").trim() === text; });
      if (!has) break;
      since = times[i];
    }
    return since;
  }

  function networkRows(net, now, base) {
    var rows = [];
    var data = net && net.ok ? net.data : null;
    var cur = data && data.now && typeof data.now === "object" ? data.now : null;
    if (!cur) return rows;
    var ts = typeof cur.ts === "string" ? Date.parse(cur.ts) : NaN;
    var at = isNaN(ts) ? now : ts;
    if (cur.wan_ok === false) fault(rows, "wan", "INTERNET", "DOWN", at, base);
    if (cur.jmri_up === false) fault(rows, "jmri", "JMRI", "DOWN", at, base);
    if (cur.status && typeof cur.status === "object") {
      Object.keys(cur.status).forEach(function (k) {
        if (typeof cur.status[k] === "string" && BAD_STATUS.test(cur.status[k])) fault(rows, "link-" + k, upper(k) + " LINK", "DOWN", at, base);
      });
    }
    // only the newest batch of lines, and only while it is fresh: the log repeats a standing fault every sample
    var lines = Array.isArray(data.alerts) ? data.alerts.filter(function (a) { return a && typeof a.t === "string" && !isNaN(Date.parse(a.t)); }) : [];
    var newest = 0;
    lines.forEach(function (a) { newest = Math.max(newest, Date.parse(a.t)); });
    if (newest && now - newest <= 2 * STALE_MS) {
      var seen = {};
      lines.forEach(function (a) {
        if (Date.parse(a.t) !== newest) return;
        var text = String(a.text || "").trim();
        var bad = a.level === "CRIT" || a.level === "ERROR" || (a.level === "WARN" && BAD_LINE.test(text));
        if (!bad || !text || seen[text]) return;
        seen[text] = 1;
        fault(rows, "line-" + text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, ""), upper(text), "ERROR", lineSince(lines, text, newest), base);
        rows[rows.length - 1].since = true;
      });
    }
    applyFirstSeen(rows);
    return rows;
  }

  function alertRows(work, summary, net, now, base) {
    var b = base || "";
    return networkRows(net, now, b).concat(lateRows(work, now, b), decisionRows(summary, now, b));
  }

  // unacknowledged above acknowledged, newest first inside each group
  function order(alerts) {
    return alerts.map(function (a, i) { return { a: a, i: i }; }).sort(function (x, y) {
      var ax = x.a.acknowledged ? 1 : 0;
      var ay = y.a.acknowledged ? 1 : 0;
      if (ax !== ay) return ax - ay;
      var rx = typeof x.a.raised === "number" ? x.a.raised : 0;
      var ry = typeof y.a.raised === "number" ? y.a.raised : 0;
      if (rx !== ry) return ry - rx;
      return x.i - y.i;
    }).map(function (e) { return e.a; });
  }

  function safeHref(h) {
    var s = typeof h === "string" ? h.trim() : "";
    if (!s || /^(javascript|data|vbscript):/i.test(s)) return "/admin/signals/";
    return s;
  }

  // acknowledgements: a cookie, or localStorage when cookies are off
  var cookiesWork = null;
  function readCookie(name) {
    var prefix = name + "=";
    var parts = document.cookie ? document.cookie.split(";") : [];
    for (var i = 0; i < parts.length; i++) {
      var c = parts[i].trim();
      if (c.indexOf(prefix) === 0) return c.slice(prefix.length);
    }
    return null;
  }
  function writeCookie(name, value, maxAge) {
    document.cookie = name + "=" + value + "; path=/; max-age=" + maxAge + "; SameSite=Lax";
  }
  function checkCookies() {
    if (cookiesWork !== null) return cookiesWork;
    try {
      writeCookie("hart_ack_probe", "1", 60);
      cookiesWork = readCookie("hart_ack_probe") === "1";
      writeCookie("hart_ack_probe", "", 0);
    } catch (e) {
      cookiesWork = false;
    }
    return cookiesWork;
  }
  function loadAcks() {
    var raw = readCookie(ACK_COOKIE);
    if (raw === null && !checkCookies()) {
      try { raw = localStorage.getItem(ACK_FALLBACK_KEY); } catch (e) { raw = null; }
    }
    if (!raw) return {};
    try {
      var parsed = JSON.parse(decodeURIComponent(raw));
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        var clean = {};
        Object.keys(parsed).forEach(function (k) { if (parsed[k]) clean[String(k)] = 1; });
        return clean;
      }
    } catch (e) { /* a bad cookie reads as none */ }
    return {};
  }
  function saveAcks(map) {
    var keys = Object.keys(map).filter(function (k) { return map[k]; });
    if (!keys.length) {
      writeCookie(ACK_COOKIE, "", 0);
      try { localStorage.removeItem(ACK_FALLBACK_KEY); } catch (e) { /* no storage */ }
      return;
    }
    var clean = {};
    keys.forEach(function (k) { clean[k] = 1; });
    var encoded = encodeURIComponent(JSON.stringify(clean));
    writeCookie(ACK_COOKIE, encoded, ACK_MAX_AGE);
    try {
      if (!checkCookies()) localStorage.setItem(ACK_FALLBACK_KEY, encoded);
      else localStorage.removeItem(ACK_FALLBACK_KEY);
    } catch (e) { /* no storage */ }
  }

  var styled = false;
  function addStyle() {
    if (styled || typeof document === "undefined") return;
    styled = true;
    var s = document.createElement("style");
    s.textContent = ".alert-panel-note{margin:0;padding:.4rem .6rem;border-bottom:1px solid var(--edge);font:600 11px/1.3 ui-monospace,Menlo,Consolas,monospace;letter-spacing:.03em;opacity:.76}";
    document.head.append(s);
  }

  function bellEls() {
    var btn = document.getElementById("alert-bell-btn");
    return {
      btn: btn,
      wrap: btn ? btn.closest(".alert-bell-wrap") : null,
      count: document.getElementById("alert-bell-count"),
      panel: document.getElementById("alert-bell-panel"),
      meta: document.getElementById("alert-panel-meta"),
      list: document.getElementById("alert-panel-list"),
      foot: document.getElementById("alert-panel-foot"),
      reset: document.getElementById("alert-panel-reset")
    };
  }

  // Draw the bell: alerts is the list with `acknowledged` set; it is ordered here. state: { stale, grace }; onAck(id)
  function renderBell(els, alerts, state, onAck) {
    if (!els.btn || !els.count || !els.list || !els.meta || !els.foot) return;
    addStyle();
    var list = order(alerts);
    var unack = list.filter(function (a) { return !a.acknowledged; }).length;
    var acked = list.length - unack;
    els.count.textContent = String(unack);
    els.btn.classList.toggle("has-unack", unack > 0);
    els.btn.setAttribute("aria-label", "Alerts, " + unack + " unacknowledged" + (acked ? ", " + acked + " acknowledged" : ""));
    var note = graceNote(state.grace);
    els.btn.title = note;
    if (list.length === 0) els.meta.textContent = state.stale ? "Feed stale" : "No active alerts";
    else if (unack > 0) els.meta.textContent = unack + " unacknowledged";
    else els.meta.textContent = "All acknowledged";

    els.list.replaceChildren();
    if (!list.length) {
      var p = document.createElement("p");
      p.className = "alert-empty";
      p.textContent = state.stale ? "Feed is stale — no active alerts in last update." : "No active alerts.";
      els.list.append(p);
    } else {
      list.forEach(function (alert) {
        var row = document.createElement("div");
        row.className = "alert-item" + (alert.acknowledged ? " is-acked" : "");
        var body = document.createElement("div");
        body.className = "alert-item-body";
        var link = document.createElement("a");
        link.className = "alert-item-link";
        link.href = safeHref(alert.href);
        link.textContent = alert.item;
        var sub = document.createElement("span");
        sub.className = "alert-item-sub";
        sub.textContent = [alert.dept, alert.status || alert.value, alert.acknowledged ? "Acknowledged" : ""].filter(Boolean).join(" · ");
        body.append(link, sub);
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "alert-ack-btn" + (alert.acknowledged ? " is-acked" : "");
        if (alert.acknowledged) {
          btn.textContent = "Acknowledged";
          btn.disabled = true;
          btn.setAttribute("aria-disabled", "true");
        } else {
          btn.textContent = "Acknowledge";
          btn.dataset.ackId = alert.id;
          btn.addEventListener("click", function (e) { e.stopPropagation(); onAck(alert.id); });
        }
        row.append(body, btn);
        els.list.append(row);
      });
    }
    var foot = els.panel ? els.panel.querySelector(".alert-panel-note") : null;
    if (!foot && els.panel) {
      foot = document.createElement("p");
      foot.className = "alert-panel-note";
      els.list.before(foot);
    }
    if (foot) foot.textContent = note;
    els.foot.hidden = acked === 0;
  }

  // open, close and reset: the same on every page
  function wire(els, onReset) {
    if (!els.btn || !els.panel || !els.wrap) return;
    function setOpen(open) {
      els.panel.hidden = !open;
      els.btn.setAttribute("aria-expanded", open ? "true" : "false");
    }
    els.btn.addEventListener("click", function () { setOpen(els.panel.hidden); });
    els.panel.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("a")) setOpen(false); });
    document.addEventListener("click", function (e) { if (!els.panel.hidden && !els.wrap.contains(e.target)) setOpen(false); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !els.panel.hidden) { setOpen(false); els.btn.focus(); }
    });
    if (els.reset) els.reset.addEventListener("click", function (e) { e.stopPropagation(); onReset(); });
  }

  function load(file) {
    return fetch("/status/data/" + file, { cache: "no-cache", credentials: "same-origin" }).then(function (r) {
      if (!r.ok) throw new Error(String(r.status));
      return r.json();
    }).then(function (data) {
      if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("not an object");
      return { ok: true, data: data };
    }).catch(function () { return { ok: false, data: null }; });
  }

  function oldest(isos) {
    var best = NaN;
    isos.forEach(function (iso) {
      var t = typeof iso === "string" ? Date.parse(iso) : NaN;
      if (!isNaN(t) && (isNaN(best) || t < best)) best = t;
    });
    return best;
  }

  // A page with no board: read the feeds, keep the acknowledgements, draw the bell, refresh every minute.
  function mount() {
    var els = bellEls();
    if (!els.btn || !els.panel || !els.wrap) return;
    var acks = loadAcks();
    var found = [];
    var state = { stale: true, grace: FLOOR };

    function draw() {
      var list = found.map(function (a) { return Object.assign({}, a, { acknowledged: Boolean(acks[a.id]) }); });
      renderBell(els, list, state, function (id) { acks[id] = 1; saveAcks(acks); draw(); });
    }

    function refresh() {
      return Promise.all([load("summary.json"), load("work.json"), load("netdata.json")]).then(function (got) {
        var summary = got[0], work = got[1], net = got[2];
        var now = Date.now();
        var built = oldest([work.ok && work.data.built, summary.ok && summary.data.built, net.ok && net.data.now && net.data.now.ts]);
        state.stale = !(work.ok && summary.ok && net.ok) || isNaN(built) || now - built > STALE_MS;
        state.grace = graceMinutes(work);
        found = alertRows(work, summary, net, now, "");
        if (!state.stale) {
          // an acknowledgement for an alert that is gone is dropped, so a return of the fault rings again
          var live = {};
          found.forEach(function (a) { live[a.id] = 1; });
          var pruned = false;
          Object.keys(acks).forEach(function (id) { if (!live[id]) { delete acks[id]; pruned = true; } });
          if (pruned) saveAcks(acks);
        }
        draw();
      });
    }

    wire(els, function () { acks = {}; saveAcks(acks); draw(); });
    draw();
    refresh();
    setInterval(refresh, 60000);
  }

  var api = {
    graceMinutes: graceMinutes, graceNote: graceNote, alertRows: alertRows, networkRows: networkRows,
    order: order, renderBell: renderBell, bellEls: bellEls, wire: wire, mount: mount,
    loadAcks: loadAcks, saveAcks: saveAcks, safeHref: safeHref, STALE_MS: STALE_MS
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.HARTAlerts = api;
})(this);
