/* "Recently answered" frame of the GM Signature tray (www/admin/index.html), lane T12 of wiki/projects/headquarters.md.
   Shown only in the Signature tray's section view, /admin/?view=decisions, which is also what its expand popup loads (the page itself hides it). The same 3-day list as the Decisions page (www/admin/decisions.js paintHistory), from GET /admin/api/decisions.php:
   one row per answer, newest as the endpoint sends them. The list scrolls inside a fixed-height frame so the tray does not
   grow. Text is set with textContent only. Reads #tray-history-list. */
(function () {
  "use strict";
  var API = "/admin/api/decisions.php";
  var REFRESH_MS = 60000;
  var host = document.getElementById("tray-history-list");
  if (!host || new URLSearchParams(location.search).get("view") !== "decisions") return; // only the decisions view shows it

  function el(tag, text, cls) {
    var node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  function when(iso) {
    var t = new Date(iso);
    if (isNaN(t)) return "";
    return t.toLocaleDateString("en-US", { month: "short", day: "numeric" }) + " " + t.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
  }
  function paint(rows) {
    host.replaceChildren();
    if (!rows.length) { host.append(el("p", "Nothing answered in the last 3 days.", "none")); return; }
    rows.forEach(function (a) {
      var row = el("div", null, "rec");
      row.append(el("strong", a.question || a.id));
      var what = el("div");
      what.append(el("b", a.pick, "letter"), document.createTextNode(a.option || ""));
      if (a.note) what.append(el("small", "\u201c" + a.note + "\u201d"));
      row.append(what, el("time", when(a.at)));
      host.append(row);
    });
  }
  function fail(msg) {
    host.replaceChildren(el("p", msg, "none"));
  }
  async function load() {
    var text = "";
    var status = 0;
    try {
      var r = await fetch(API, { credentials: "same-origin", cache: "no-store", redirect: "manual", headers: { "X-Requested-With": "hart" } });
      status = r.status;
      text = await r.text();
    } catch (err) { fail("The recent answers did not load (no connection)."); return; }
    var body = null;
    try { body = JSON.parse(text); } catch (err) { body = null; }
    if (status !== 200 || !body || body.ok !== true || !Array.isArray(body.answers)) { fail("The recent answers did not load."); return; }
    paint(body.answers);
  }
  load();
  setInterval(load, REFRESH_MS);
})();
