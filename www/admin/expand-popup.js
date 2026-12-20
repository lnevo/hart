/* Expand popup for the admin pages (lane T12 of wiki/projects/headquarters.md).
   One modal shared by every expand button. A section carrying data-expand="<url>#<id>" (and data-expand-title) gets an
   Expand button; the button opens the page itself in a same-origin iframe, cut down to that one element, in a near
   full-screen dialog. The dialog has Close (button, Escape, a click on the backdrop) and "Open in new tab", traps focus,
   is labelled, and hands focus back to the button on close.
   HARTExpand.open({url, title, onFrame}) opens one from code: the Decisions-in-popup preview uses it, and a decision card on
   the GM tray or duty board can do the same. data-expand-into="<selector>" puts the button in a heading row of the host. onFrame(win, look) runs once the frame has loaded, so a caller can paint
   its own data first, then call show().
   Only that element stays visible: its ancestors are marked, and the CSS inside the frame hides every other child of
   an ancestor, so rows the page adds later stay hidden too. The expand buttons and the page's own menu are not shown. */
(function () {
  "use strict";
  var STYLE = [
    ".hq-expand{position:absolute;top:.5rem;right:.5rem;z-index:2;display:inline-flex;align-items:center;gap:.35em;margin:0;padding:.3em .6em;font-size:.82rem}",
    "[data-expand] .hq-expand svg{display:inline-block!important;width:1em!important;height:1em!important;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}",
    "[data-expand]>h2{padding-right:6.5rem}",
    ".hq-expand.inline{position:static;margin-left:auto}",
    "dialog.hq-pop{inset:0;margin:auto;width:min(96vw,1500px);height:min(92vh,1000px);max-width:none;max-height:none;padding:0;overflow:hidden;color:var(--ink);background:var(--paper);border:1px solid var(--line);border-top:4px solid var(--brand);border-radius:7px}",
    "dialog.hq-pop[open]{display:flex;flex-direction:column}",
    "dialog.hq-pop::backdrop{background:var(--hq-061b21a8)}",
    ".hq-pop-head{display:flex;align-items:center;gap:.7em;flex-wrap:wrap;padding:.55rem .8rem;border-bottom:1px solid var(--line);background:var(--sheet)}",
    ".hq-pop-head h2{margin:0;padding:0;border:0;flex:1 1 auto;min-width:0;font-size:1.2rem;color:var(--ink)}",
    ".hq-pop-head a{white-space:nowrap}",
    ".hq-pop-body{position:relative;flex:1 1 auto;min-height:0}",
    ".hq-pop-body iframe{display:block;width:100%;height:100%;border:0;background:var(--paper)}",
    ".hq-pop-body p{position:absolute;inset:0;margin:0;padding:1rem;color:var(--mute)}",
    "html.hq-pop-open{overflow:hidden}",
    "@media(max-width:700px){dialog.hq-pop{width:100vw;height:100dvh;border-radius:0;border-width:0;border-top:4px solid var(--brand)}}"
  ].join("\n");
  // why: the style the frame gets. Hidden until the target is found, so the full page never flashes.
  var FRAME_STYLE = [
    "html:not([data-hq-ready]) body{visibility:hidden}",
    "[data-hq-anc]>:not([data-hq-anc]):not([data-hq-self]):not(script):not(style):not(link){display:none!important}",
    "[data-hq-self]{margin:0!important;width:auto!important;max-width:none!important;height:auto!important;max-height:none!important}",
    "[data-hq-anc]{display:block!important;width:auto!important;max-width:none!important;height:auto!important;margin:0!important;padding:0!important;border:0!important;background:none!important;box-shadow:none!important;min-height:0!important}",
    "body[data-hq-anc]{padding:.6rem!important}",
    ".hq-expand{display:none!important}",
    "html{scroll-padding-top:0!important}"
  ].join("\n");
  var ICON = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>';
  var WAIT_MS = 8000;
  var last = null;
  var seq = 0;

  function addStyle(doc, text) {
    var s = doc.createElement("style");
    s.textContent = text;
    (doc.head || doc.documentElement).appendChild(s);
  }

  function dark() {
    return document.documentElement.classList.contains("night") || document.documentElement.dataset.theme === "dark";
  }

  function withTheme(url) {
    var u = new URL(url, location.href);
    if (!u.searchParams.has("theme")) u.searchParams.set("theme", dark() ? "dark" : "light");
    return u;
  }

  // Mark the ancestors of the target and the target, so the frame CSS can hide the rest.
  function isolate(win) {
    var doc = win.document;
    var id = (win.location.hash || "").slice(1);
    try { id = decodeURIComponent(id); } catch (err) { /* a malformed escape: use the raw hash */ }
    var target = id ? doc.getElementById(id) : null;
    if (!target) return false;
    for (var n = target.parentElement; n; n = n.parentElement) n.setAttribute("data-hq-anc", "");
    target.setAttribute("data-hq-self", "");
    return true;
  }

  function open(opts) {
    var opener = document.activeElement;
    var url = withTheme(opts.url);
    var plain = new URL(opts.url, location.href);
    var title = opts.title || "Expanded view";
    var dlg = document.createElement("dialog");
    var tid = "hq-pop-title-" + (++seq);
    dlg.className = "hq-pop";
    dlg.setAttribute("aria-modal", "true");
    dlg.setAttribute("aria-labelledby", tid);
    var head = document.createElement("div");
    head.className = "hq-pop-head";
    var h = document.createElement("h2");
    h.id = tid;
    h.textContent = title;
    var tab = document.createElement("a");
    tab.href = plain.href;
    tab.target = "_blank";
    tab.rel = "noopener";
    tab.textContent = "Open in new tab \u2197";
    var close = document.createElement("button");
    close.type = "button";
    close.textContent = "Close";
    head.append(h, tab, close);
    var body = document.createElement("div");
    body.className = "hq-pop-body";
    var wait = document.createElement("p");
    wait.textContent = "Loading\u2026";
    var frame = document.createElement("iframe");
    frame.title = title;
    body.append(wait, frame);
    dlg.append(head, body);
    document.body.append(dlg);

    function shut() {
      if (dlg.open) dlg.close();
    }
    dlg.addEventListener("close", function () {
      document.documentElement.classList.remove("hq-pop-open");
      dlg.remove();
      // why: a pick or note sent inside the frame is kept in localStorage; the page repaints from it
      document.dispatchEvent(new CustomEvent("hq-expand-close", { detail: { url: plain.href } }));
      if (opener && opener.focus && document.contains(opener)) opener.focus();
    });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) shut(); });
    close.addEventListener("click", shut);

    frame.addEventListener("load", function () {
      var win = frame.contentWindow;
      var doc;
      try { doc = win.document; } catch (err) { wait.textContent = "This page did not open here."; return; }
      addStyle(doc, FRAME_STYLE);
      // a key pressed inside the frame never reaches this page, so Escape is handled there too
      doc.addEventListener("keydown", function (e) { if (e.key === "Escape") shut(); });
      var started = Date.now();
      var shown = false;
      function show() {
        if (shown) return;
        shown = true;
        doc.documentElement.setAttribute("data-hq-ready", "");
        wait.remove();
        frame.focus();
      }
      function missing() {
        shown = true;
        wait.textContent = "Section not found. ";
        var more = document.createElement("a");
        more.href = plain.href;
        more.target = "_blank";
        more.rel = "noopener";
        more.textContent = "Open in new tab \u2197";
        wait.append(more);
      }
      function look() {
        if (shown) return;
        if (isolate(win)) show();
        else if (Date.now() - started > WAIT_MS) missing();
        else setTimeout(look, 120);
      }
      if (opts.onFrame) opts.onFrame(win, look); else look();
    });
    document.documentElement.classList.add("hq-pop-open");
    dlg.showModal();
    close.focus();
    frame.src = url.href;
    return dlg;
  }

  function attach(host) {
    if (window.parent !== window) return; // inside a popup frame: no button
    if (host.querySelector(".hq-expand")) return;
    var title = host.getAttribute("data-expand-title") || "Expanded view";
    var b = document.createElement("button");
    b.type = "button";
    b.className = "hq-expand";
    b.innerHTML = ICON + "<span>Expand</span>";
    b.setAttribute("aria-label", "Expand " + title);
    b.setAttribute("aria-haspopup", "dialog");
    // data-expand-into names a heading row inside the host that takes the button in its flow
    var row = host.getAttribute("data-expand-into") && host.querySelector(host.getAttribute("data-expand-into"));
    if (row) {
      b.classList.add("inline");
      row.append(b);
    } else {
      if (getComputedStyle(host).position === "static") host.style.position = "relative";
      host.append(b);
    }
    b.addEventListener("click", function () { open({ url: host.getAttribute("data-expand"), title: title }); });
  }

  function init() {
    addStyle(document, STYLE);
    document.querySelectorAll("[data-expand]").forEach(attach);
  }

  window.HARTExpand = { open: open, attach: attach };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
