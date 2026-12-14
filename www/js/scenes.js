// Scenic plans (build/scenic-plans.html): opens the photos of a scene row in the shared lightbox (HARTViewer in
// photo-viewer.js, the one the Photos page uses). The card shows the photo's label, caption and credit from its
// figure, and the arrows step through that row only. Load it after photo-viewer.js.
(function () {
  var CARD =
    '<img alt="" aria-hidden="true"><div class="meta"><h2 id="scene-lightbox-title"></h2><p></p><div class="credit"></div></div>';
  var items = [];

  function text(el, sel) {
    var node = el.querySelector(sel);
    return node ? node.textContent.trim() : "";
  }

  var lb = HARTViewer.makeLightbox({
    className: "lightbox",
    titleId: "scene-lightbox-title",
    card: CARD,
    at: function (i) { return items[i]; },
    count: function () { return items.length; },
    paint: function (it, box) {
      var img = box.querySelector("img");
      img.src = it.href;
      img.alt = it.alt;
      img.removeAttribute("aria-hidden");
      box.querySelector("h2").textContent = it.label;
      box.querySelector("p").textContent = it.caption;
      box.querySelector(".credit").innerHTML = it.credit; // the figure's own markup, written in the page
    },
  });

  document.querySelectorAll(".scene-row a.scene-photo").forEach(function (a) {
    a.addEventListener("click", function (e) {
      e.preventDefault();
      var row = a.closest(".scene-row");
      var links = Array.prototype.slice.call(row.querySelectorAll("a.scene-photo"));
      items = links.map(function (l) {
        var fig = l.closest("figure");
        var cr = fig.querySelector(".scene-credit");
        return {
          href: l.getAttribute("href"),
          alt: l.querySelector("img").alt,
          label: text(fig, ".scene-label"),
          caption: text(fig, ".scene-caption"),
          credit: cr ? cr.innerHTML : "",
        };
      });
      lb.open(links.indexOf(a));
    });
  });
})();
