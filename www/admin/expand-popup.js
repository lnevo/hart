/* Expand popup and section views for the admin pages (lane T12 of archive/history/wiki/projects/headquarters.md).
   A page marks a section data-view="<name>". Opening the page with ?view=<name> shows only that section, full window, with
   live data and controls: /admin/?view=decisions (the Signature tray), /admin/?view=lanes (the Gantt),
   /admin/signals/?view=mesh (the mesh). A slim bar with a link back to Headquarters sits above it. Nothing is copied:
   the page marks the section's ancestors and the CSS below hides every other child of an ancestor, so rows the page adds
   later stay hidden too. A section that also carries data-view-fill fills the frame's height (see FILL_STYLE); any other view makes the popup as tall as its content, up to the viewport maximum (fit). It is a normal navigation, so it is bookmarkable and the back button works.
   One modal shared by every expand button: a host carrying data-expand="<url with ?view=>" (and data-expand-title) gets an
   Expand button that opens that same URL in a same-origin iframe in a near full-screen dialog (no bar inside the frame).
   The dialog has Close (button, Escape, a click on the backdrop) and "Open in new tab" (the same URL), traps focus, is
   labelled, hands focus back to the button on close, and fires hq-expand-close on the document so the page can repaint. */
(function () {
  "use strict";
  var STYLE = [
    ".hq-expand{position:absolute;top:.5rem;right:.5rem;z-index:2;display:inline-flex;align-items:center;gap:.35em;margin:0;padding:.3em .6em;font-size:.82rem}",
    "[data-expand] .hq-expand svg{display:inline-block!important;width:1em!important;height:1em!important;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}",
    "[data-expand]>h2{padding-right:6.5rem}",
    "dialog.hq-pop{inset:0;margin:auto;width:min(96vw,1500px);height:var(--hq-fit,min(92vh,1000px));max-width:none;max-height:min(92vh,1000px);padding:0;overflow:hidden;color:var(--ink);background:var(--paper);border:1px solid var(--line);border-top:4px solid var(--brand);border-radius:7px}",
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
    "[data-hq-anc]>:not([data-hq-anc]):not([data-hq-self]):not(.hq-view-bar):not(script):not(style):not(link){display:none!important}",
    ".hq-view-bar{display:flex;gap:1em;align-items:baseline;padding:.4rem .2rem .6rem;color:var(--ink)}.hq-view-bar strong{font:normal 1.2rem var(--font-title)}",
    "[data-hq-self]{margin:0!important;width:auto!important;max-width:none!important;height:auto!important;max-height:none!important}",
    "[data-hq-anc]{display:block!important;width:auto!important;max-width:none!important;height:auto!important;margin:0!important;padding:0!important;border:0!important;box-shadow:none!important;min-height:0!important}",
    "[data-hq-anc]:not(html):not(body){background:none!important}",
    "body[data-hq-anc]{padding:.6rem!important}",
    ".hq-expand{display:none!important}",
    "html{scroll-padding-top:0!important}"
  ].join("\n");
  // why: a view marked data-view-fill takes the whole frame height: every ancestor is a column, the section grows to the
  // foot of the frame, and the section decides how its parts share the height (the Signature tray pins its history there).
  var FILL_STYLE = [
    "html[data-hq-fill]{height:100%!important}",
    "html[data-hq-fill] body{height:100%!important;box-sizing:border-box}",
    "html[data-hq-fill] [data-hq-anc]:not(html),html[data-hq-fill] [data-hq-self]{display:flex!important;flex-direction:column}",
    "html[data-hq-fill] [data-hq-anc]:not(html):not(body),html[data-hq-fill] [data-hq-self]{flex:1 1 auto;min-height:0!important}",
    "html[data-hq-fill] [data-hq-self]{overflow-y:auto}",
    "html[data-hq-fill] .hq-view-bar{flex:none}"
  ].join("\n");
  var ICON = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>';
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

  // ?view=<name>: keep only the section marked data-view="<name>". True when the page has it.
  function applyView() {
    var name = new URLSearchParams(location.search).get("view");
    if (!name) return;
    var target = null;
    document.querySelectorAll("[data-view]").forEach(function (n) { if (n.getAttribute("data-view") === name) target = n; });
    if (!target) return;
    var root = document.documentElement;
    addStyle(document, FRAME_STYLE);
    for (var n = target.parentElement; n; n = n.parentElement) n.setAttribute("data-hq-anc", "");
    target.setAttribute("data-hq-self", "");
    if (target.hasAttribute("data-view-fill")) { addStyle(document, FILL_STYLE); root.setAttribute("data-hq-fill", ""); }
    root.setAttribute("data-hq-view", name);
    root.setAttribute("data-hq-ready", "");
    if (window.parent === window) {
      var bar = document.createElement("div");
      bar.className = "hq-view-bar";
      var back = document.createElement("a");
      back.href = "/admin/";
      back.textContent = "\u2190 Headquarters";
      var t = document.createElement("strong");
      t.textContent = target.getAttribute("data-view-title") || name;
      bar.append(back, t);
      document.body.prepend(bar);
    }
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

    // why: the frame is as tall as its content, up to the viewport maximum (the CSS max-height). A fill view keeps the full height.
    function fit(doc) {
      if (doc.documentElement.hasAttribute("data-hq-fill")) return;
      var set = function () {
        var r = doc.body.getBoundingClientRect(), cs = frame.contentWindow.getComputedStyle(doc.body);
        var h = Math.ceil(r.height + parseFloat(cs.marginTop) + parseFloat(cs.marginBottom));
        if (h > 0) dlg.style.setProperty("--hq-fit", (head.offsetHeight + h + 6) + "px");
      };
      set();
      if (window.ResizeObserver) new ResizeObserver(set).observe(doc.body);
    }

    // why: the frame sits over the message (it comes later in the body), so a frame that cannot show the view is hidden;
    // otherwise a blocked or signed-out frame (a sign-in redirect, a refused frame) is an empty box with no message.
    function fail(text, probe) {
      wait.textContent = "";
      var note = document.createElement("span");
      wait.append(text + " ", note);
      var more = document.createElement("a");
      more.href = plain.href;
      more.target = "_blank";
      more.rel = "noopener";
      more.textContent = "Open in new tab \u2197";
      wait.append(more);
      wait.hidden = false;
      frame.hidden = true;
      if (!probe) return;
      // why: say what the server answered, so a sign-in redirect and a frame block are told apart without a debugger
      fetch(plain.href, { credentials: "same-origin", redirect: "manual", cache: "no-store" }).then(function (r) {
        var h = ["status " + (r.type === "opaqueredirect" ? "redirect" : r.status)];
        ["x-frame-options", "content-security-policy"].forEach(function (k) { if (r.headers.get(k)) h.push(k + ": " + r.headers.get(k)); });
        note.textContent = "(" + h.join("; ") + ") ";
      }, function () {});
    }

    frame.addEventListener("load", function () {
      var doc;
      try { doc = frame.contentWindow.document; } catch (err) { fail("This page did not open here (sign in again, or the page refused to be framed).", true); return; }
      // a key pressed inside the frame never reaches this page, so Escape is handled there too
      doc.addEventListener("keydown", function (e) { if (e.key === "Escape") shut(); });
      if (doc.documentElement.hasAttribute("data-hq-view")) {
        wait.remove();
        frame.focus();
        fit(doc);
        return;
      }
      fail("Section not found.");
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
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    host.append(b);
    b.addEventListener("click", function () { open({ url: host.getAttribute("data-expand"), title: title }); });
  }

  function init() {
    addStyle(document, STYLE);
    applyView();
    document.querySelectorAll("[data-expand]").forEach(attach);
  }

  window.HARTExpand = { open: open, attach: attach };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
