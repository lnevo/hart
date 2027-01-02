// The photo lightbox of the scenic plans (js/scenes.js). Photos and the build timeline have their own viewer, in
// js/photos.js. Load it after nav.js. Tests: scripts/tests/photo_viewer_test.js.
(function () {
  // (i + d) wrapped into 0..n-1; null when there is nothing to step through.
  function wrapIndex(i, d, n) {
    return n ? (i + d + n) % n : null;
  }

  var isField = (t) => t === "INPUT" || t === "TEXTAREA" || t === "SELECT";

  // —— The lightbox ——
  // A modal dialog like the crew map viewer: focus on Close, Tab kept inside, Esc closes, arrows step (not while
  // typing in a field), and focus goes back to whatever opened it. Opening adds a history entry, so the browser's Back
  // closes the viewer and stays on the page. o: className, titleId (the heading that names the
  // dialog), card (the HTML beside the ‹ › buttons), at(i) (item i of what the page shows now), count() (how many
  // there are) and paint(it, lb) (fills the card for item it).
  function makeLightbox(o) {
    ["className", "titleId", "card"].forEach(function (k) {
      if (typeof o[k] !== "string" || !o[k]) throw new Error("photo viewer: the lightbox needs " + k);
    });
    ["at", "count", "paint"].forEach(function (k) {
      if (typeof o[k] !== "function") throw new Error("photo viewer: the lightbox needs a function " + k);
    });
    var lb = document.createElement("div");
    lb.className = o.className;
    lb.setAttribute("role", "dialog");
    lb.setAttribute("aria-modal", "true");
    lb.setAttribute("aria-labelledby", o.titleId);
    lb.innerHTML =
      '<button type="button" class="lightbox-close" aria-label="Close">Close</button>' +
      '<button type="button" class="lightbox-nav prev" aria-label="Previous">‹</button>' +
      '<button type="button" class="lightbox-nav next" aria-label="Next">›</button>' +
      '<div class="lightbox-card">' + o.card + "</div>";
    document.body.appendChild(lb);
    var index = 0;
    var returnTo = null;

    function paint() {
      var it = o.at(index);
      if (it) o.paint(it, lb);
    }

    function isOpen() {
      return lb.classList.contains("open");
    }

    function open(i) {
      index = i;
      paint();
      if (!isOpen()) {
        returnTo = document.activeElement;
        history.pushState({ lightbox: true }, "");
      }
      lb.classList.add("open");
      lb.querySelector(".lightbox-close").focus();
    }

    function close() {
      if (!isOpen()) return;
      history.back(); // drops the entry open() added; popstate then hides the viewer
    }

    function hide() {
      if (!isOpen()) return;
      lb.classList.remove("open");
      // The opener may have been redrawn (a save re-renders the grid); then focus stays put.
      // After the browser's own step back, which drops the focus when the address has a #part.
      var opener = returnTo;
      setTimeout(function () {
        if (opener && opener.focus && !isOpen() && document.contains(opener)) opener.focus();
      });
      returnTo = null;
    }

    function step(d) {
      var next = wrapIndex(index, d, o.count());
      if (next === null) return;
      index = next;
      paint();
    }

    // Show item i again after a save, or close when the save moved it out of view.
    function show(i) {
      index = i;
      if (o.at(index)) paint();
      else close();
    }

    window.addEventListener("popstate", hide);
    lb.querySelector(".lightbox-close").addEventListener("click", close);
    lb.addEventListener("click", function (e) {
      if (e.target === lb) close();
    });
    lb.querySelector(".prev").addEventListener("click", function (e) {
      e.stopPropagation();
      step(-1);
    });
    lb.querySelector(".next").addEventListener("click", function (e) {
      e.stopPropagation();
      step(1);
    });
    document.addEventListener("keydown", function (e) {
      if (!isOpen()) return;
      HARTOps.trapTab(lb, e);
      if (isField(e.target && e.target.tagName)) return;
      if (e.key === "Escape") close();
      if (e.key === "ArrowLeft") step(-1);
      if (e.key === "ArrowRight") step(1);
    });
    return { el: lb, open: open, close: close, step: step, show: show, isOpen: isOpen };
  }

  window.HARTViewer = { wrapIndex: wrapIndex, makeLightbox: makeLightbox };
})();
