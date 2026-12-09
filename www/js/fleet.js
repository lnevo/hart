// Rolling stock: album tabs, a road / car type / number filter bar, and three views
// (Grid = the masonry cards, List = a sortable-looking table, Gallery = one big image
// with a thumbnail strip). Data: data/fleet-gallery.json items carry road, number, type.
// The view bar, view memory, Gallery stage controls and lightbox come from js/photo-viewer.js (load it first).
(function () {
  if (!window.HARTViewer) throw new Error("fleet.js needs js/photo-viewer.js loaded before it");
  var VIEW_KEY = "hart.fleet.view";

  var esc = HARTOps.esc;

  // Grid, list, and strip show the build's thumbnail (item.thumb, with the full image's width/height
  // to reserve space); the stage and lightbox open the full src.
  function thumbImg(it, alt) {
    var img =
      '<img src="' + esc(resolveSrc(it.thumb || it.src)) + '" alt="' + esc(alt) + '"' +
      (it.width && it.height ? ' width="' + Number(it.width) + '" height="' + Number(it.height) + '"' : "") +
      ' loading="lazy" decoding="async">';
    // thumb_webp: the build's WebP copy of the thumbnail; the img stays the fallback and the lightbox's trigger.
    return it.thumb && it.thumb_webp
      ? '<picture><source type="image/webp" srcset="' + esc(resolveSrc(it.thumb_webp)) + '">' + img + "</picture>"
      : img;
  }

  function resolveSrc(src) {
    if (!src) return "";
    if (/^https?:\/\//i.test(src) || src.startsWith("data:")) return src;
    return HARTOps.base() + src;
  }

  // The note after "ROAD · Type ·" in the caption; road and type have their own columns.
  // Captions without that shape (the power art) are shown whole.
  function note(it) {
    var parts = String(it.caption || "").split(" · ");
    if (parts.length > 2) return parts.slice(2).join(" · ");
    return parts.length === 2 ? "" : it.caption || "";
  }

  window.HARTFleet = {
    // opts.heading === false keeps the page's own title and lede (the Photos page).
    mount: async function (opts) {
      opts = opts || {};
      var data = await HARTOps.loadJson("data/fleet-gallery.json");
      var items = data.items || [];
      if (opts.heading !== false) {
        document.getElementById("gallery-title").textContent = "Rolling stock";
        document.getElementById("gallery-lede").textContent = data.lede || "";
      }

      var albumBar = document.getElementById("album-bar");
      var viewBar = document.getElementById("view-bar");
      var roadSel = document.getElementById("filter-road");
      var typeSel = document.getElementById("filter-type");
      var numInput = document.getElementById("filter-number");
      var clearBtn = document.getElementById("filter-clear");
      var countEl = document.getElementById("filter-count");
      var out = document.getElementById("fleet-view");

      var view = HARTViewer.storedView(VIEW_KEY);

      var state = { album: "all", road: "", type: "", q: "" };
      // ?view=list&road=B%26O&type=Hopper&q=4674 opens a shareable filtered view.
      var params = new URLSearchParams(location.search);
      if (HARTViewer.isView(params.get("view"))) view = params.get("view");
      state.road = params.get("road") || "";
      state.type = params.get("type") || "";
      state.q = params.get("q") || "";
      numInput.value = state.q;
      var visible = [];
      var shown = []; // the part of visible Grid and List draw (js/photo-viewer.js, Show more)
      var paging = {};
      var galleryIndex = 0;

      function inAlbum() {
        if (state.album === "all") return items;
        return items.filter(function (it) { return it.album === state.album; });
      }

      function filtered() {
        var q = state.q.trim().toLowerCase();
        return inAlbum().filter(function (it) {
          if (state.road && it.road !== state.road) return false;
          if (state.type && it.type !== state.type) return false;
          if (q) {
            var hay = (String(it.number || "") + " " + (it.title || "")).toLowerCase();
            if (hay.indexOf(q) === -1) return false;
          }
          return true;
        });
      }

      function optionList(sel, field, allLabel) {
        // Counts reflect the album and the other filter, so empty choices never appear.
        var pool = inAlbum().filter(function (it) {
          if (field !== "road" && state.road && it.road !== state.road) return false;
          if (field !== "type" && state.type && it.type !== state.type) return false;
          return true;
        });
        var counts = {};
        pool.forEach(function (it) {
          var v = it[field];
          if (v) counts[v] = (counts[v] || 0) + 1;
        });
        var keys = Object.keys(counts).sort();
        if (state[field] && keys.indexOf(state[field]) === -1) state[field] = "";
        sel.innerHTML =
          '<option value="">' + esc(allLabel) + "</option>" +
          keys
            .map(function (k) {
              return '<option value="' + esc(k) + '"' + (k === state[field] ? " selected" : "") + ">" + esc(k) + " (" + counts[k] + ")</option>";
            })
            .join("");
      }

      function renderAlbums() {
        var albums = [{ id: "all", label: "All", count: items.length }].concat(data.albums || []);
        albumBar.innerHTML = albums
          .map(function (a) {
            return (
              '<button type="button" data-album="' + esc(a.id) + '" aria-pressed="' + (a.id === state.album) + '">' +
              esc(a.label) + " (" + a.count + ")</button>"
            );
          })
          .join("");
        albumBar.querySelectorAll("button").forEach(function (b) {
          b.addEventListener("click", function () {
            state.album = b.getAttribute("data-album");
            galleryIndex = 0;
            renderAll();
          });
        });
      }

      function renderViews() {
        HARTViewer.mountViewBar(viewBar, VIEW_KEY, view, function (v) {
          view = v;
          renderItems();
        });
      }

      function gridHtml() {
        return (
          '<div class="gallery-masonry">' +
          shown
            .map(function (it, i) {
              return (
                '<button type="button" class="g-item" data-idx="' + i + '">' +
                thumbImg(it, it.title) +
                "<figcaption><strong>" + esc(it.title) + "</strong><span>" + esc(it.caption) + "</span></figcaption></button>"
              );
            })
            .join("") +
          "</div>"
        );
      }

      function listHtml() {
        return (
          '<div class="fleet-list-wrap"><table class="fleet-list">' +
          "<thead><tr><th><span class=\"sr-only\">Picture</span></th><th>Road</th><th>Number</th><th>Type</th><th class=\"fl-note\">Notes</th></tr></thead><tbody>" +
          shown
            .map(function (it, i) {
              return (
                '<tr data-idx="' + i + '" tabindex="0">' +
                '<td class="fl-thumb">' + thumbImg(it, "") + "</td>" +
                "<td>" + esc(it.road || "—") + "</td>" +
                '<td class="fl-num">' + esc(it.number || "—") + "</td>" +
                "<td>" + esc(it.type || "—") + "</td>" +
                '<td class="fl-note">' + esc(note(it)) + "</td></tr>"
              );
            })
            .join("") +
          "</tbody></table></div>"
        );
      }

      function galleryHtml() {
        var it = visible[galleryIndex];
        return (
          '<div class="fleet-stage">' +
          '<button type="button" class="fleet-stage-nav prev" aria-label="Previous">‹</button>' +
          '<figure><img src="' + esc(resolveSrc(it.src)) + '" alt="' + esc(it.title) + '">' +
          "<figcaption><strong>" + esc(it.title) + "</strong> " +
          '<span class="muted">' + esc(galleryIndex + 1) + " of " + visible.length + "</span><br>" +
          esc(it.caption) + "</figcaption></figure>" +
          '<button type="button" class="fleet-stage-nav next" aria-label="Next">›</button>' +
          "</div>" +
          '<div class="fleet-strip" role="list">' +
          visible
            .map(function (x, i) {
              return (
                '<button type="button" role="listitem" data-stage="' + i + '"' + (i === galleryIndex ? ' aria-current="true"' : "") +
                ' title="' + esc(x.title) + '">' + thumbImg(x, x.title) + "</button>"
              );
            })
            .join("") +
          "</div>"
        );
      }

      function setStage(i) {
        galleryIndex = i;
        renderItems();
      }

      function step(d) {
        var next = HARTViewer.wrapIndex(galleryIndex, d, visible.length);
        if (next !== null) setStage(next);
      }

      function renderItems() {
        visible = filtered();
        countEl.textContent = visible.length + " of " + inAlbum().length;
        clearBtn.hidden = !(state.road || state.type || state.q);
        if (!visible.length) {
          out.innerHTML = '<p class="muted fleet-empty">No cars match. Try another road, type, or number.</p>';
          HARTViewer.pageMore(out, 0, 0, null);
          return;
        }
        if (galleryIndex >= visible.length) galleryIndex = 0;
        out.className = "fleet-view view-" + view;
        shown = visible.slice(0, HARTViewer.pageLimit(paging, [state.album, state.road, state.type, state.q, view].join("|")));
        if (view === "list") out.innerHTML = listHtml();
        else if (view === "gallery") out.innerHTML = galleryHtml();
        else out.innerHTML = gridHtml();
        var paged = view !== "gallery";
        HARTViewer.pageMore(out, paged ? shown.length : 0, paged ? visible.length : 0, function () {
          var first = shown.length;
          paging.limit += HARTViewer.PAGE;
          renderItems();
          HARTViewer.focusItem(out, first);
        });

        if (view === "gallery") {
          HARTViewer.bindStage(out, step, setStage);
        } else {
          out.querySelectorAll("[data-idx]").forEach(function (el) {
            el.addEventListener("click", function () { lightbox.open(Number(el.getAttribute("data-idx"))); });
            el.addEventListener("keydown", function (e) {
              if (e.key === "Enter") lightbox.open(Number(el.getAttribute("data-idx")));
            });
          });
        }
      }

      function renderAll() {
        renderAlbums();
        optionList(roadSel, "road", "All roads");
        optionList(typeSel, "type", "All car types");
        renderItems();
      }

      roadSel.addEventListener("change", function () {
        state.road = roadSel.value;
        galleryIndex = 0;
        renderAll();
      });
      typeSel.addEventListener("change", function () {
        state.type = typeSel.value;
        galleryIndex = 0;
        renderAll();
      });
      numInput.addEventListener("input", function () {
        state.q = numInput.value;
        galleryIndex = 0;
        renderItems();
      });
      clearBtn.addEventListener("click", function () {
        state.road = state.type = state.q = "";
        numInput.value = "";
        renderAll();
      });

      // —— Lightbox (grid and list) ——
      var lightbox = HARTViewer.makeLightbox({
        className: "lightbox",
        titleId: "fleet-lightbox-title",
        card: '<img alt="" aria-hidden="true"><div class="meta"><h2 id="fleet-lightbox-title"></h2><p></p><div class="credit"></div></div>',
        at: function (i) { return visible[i]; },
        count: function () { return visible.length; },
        paint: function (it, lb) {
          var img = lb.querySelector("img");
          img.src = resolveSrc(it.src);
          img.alt = it.title || "";
          img.removeAttribute("aria-hidden"); // the card starts as a hidden placeholder
          lb.querySelector("h2").textContent = it.title || "";
          lb.querySelector("p").textContent = it.caption || "";
          lb.querySelector(".credit").textContent = it.credit || "";
        },
      });

      // Arrow keys step the Gallery stage while the lightbox is shut (the shared lightbox handles its own).
      document.addEventListener("keydown", function (e) {
        if (lightbox.isOpen()) return;
        if (view === "gallery" && visible.length && !HARTViewer.isField(e.target && e.target.tagName)) {
          if (e.key === "ArrowLeft") step(-1);
          if (e.key === "ArrowRight") step(1);
        }
      });

      // Deep link: photos/#rolling-stock/<item id> (ids are in data/fleet-gallery.json; the search
      // index links them). Clears the filters, scrolls to the item, highlights it and opens its lightbox.
      // Returns false when no item has that id.
      window.HARTFleet.openItem = function (id) {
        var item = items.filter(function (it) { return it.id === id; })[0];
        if (!item) return false;
        state.album = "all";
        state.road = state.type = state.q = "";
        numInput.value = "";
        renderAll();
        var at = visible.indexOf(item);
        if (at >= paging.limit && view !== "gallery") {
          paging.limit = HARTViewer.limitFor(at);
          renderItems();
        }
        return HARTOps.revealItem({
          index: at,
          galleryView: view === "gallery",
          setStage: setStage,
          grid: out,
          openLightbox: lightbox.open,
        });
      };

      renderViews();
      renderAll();
    },
  };
})();
