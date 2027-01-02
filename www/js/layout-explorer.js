(function () {
  var DATA_URL = "data/layout-index-cats.json";
  var IMAGE_FALLBACK = "assets/layout/HART_cats_digicon.png";
  var ZOOM_MAX = 1.5; // past the image's own pixels it only blurs
  var ZOOM_FACTOR = 1.25; // one press of + or -, and the most one wheel event may zoom
  var HOTSPOT_PX = 14; // a dot's size on the map image (.hotspot in styles/parts/explorer.css)
  var HOTSPOT_BOX_PX = 48; // a dot's tap box on the map image (.hotspot in styles/parts/explorer.css)
  var HOTSPOT_MIN_PX = 12; // the smallest a dot may look on screen
  var PHONE_VIEW_PX = 600; // a view narrower than this is a phone
  var PHONE_DOT_PX = 40.5; // a dot's tap box on a phone, whatever the zoom: 40px plus a rounding margin
  var PHONE_ZOOM = 2.15; // where the map opens on a phone: the two closest dots are 19.2 map px apart, so 41px apart here
  var PHONE_ZOOM_MAX = 2.4; // a phone may zoom past the image's pixels so the closest dots stay 40px apart
  var MV = window.HARTMapView;

  var state = {
    data: null,
    kind: { turnout: true, signal: true },
    q: "",
    activeId: null,
    zoom: 1,
    fit: 1, // the zoom that shows the whole map; also the lowest zoom
    naturalW: 0,
    naturalH: 0,
  };

  function $(sel) {
    return document.querySelector(sel);
  }

  function isPhone() {
    return $("#map-scroll").clientWidth < PHONE_VIEW_PX;
  }

  function zoomMax() {
    return isPhone() ? PHONE_ZOOM_MAX : ZOOM_MAX;
  }

  var base = HARTOps.base;
  var esc = HARTOps.esc;

  // One fact of the panel; a fact the device does not have takes no room.
  function row(k, v) {
    return v == null || v === "" ? "" : "<div><dt>" + esc(k) + "</dt><dd>" + esc(String(v)) + "</dd></div>";
  }

  function showDetail(item) {
    var el = $("#detail");
    if (!el) return;
    if (!item) {
      el.innerHTML =
        '<p class="empty">Click a switch or mast on the Digicon board.</p>';
      return;
    }
    el.innerHTML =
      "<h2>" +
      esc(item.publicName || item.systemName) +
      "</h2><dl>" +
      row("System", item.systemName === item.publicName ? "" : item.systemName) +
      row("Place", (item.cp || "").split(";").filter(Boolean).join(", ")) +
      row("Hardware", item.hardware === item.publicName ? "" : item.hardware) +
      row("MQTT", item.mqtt) +
      row("Block", item.block) +
      row("Notes", item.comment) +
      '</dl><a href="' +
      base() +
      "roster/#" +
      encodeURIComponent(item.id) +
      '">Open in device viewer →</a>';
  }

  function matches(item) {
    if (!state.kind[item.kind]) return false;
    if (item.x == null) return false;
    if (!state.q) return true;
    var q = state.q.toLowerCase();
    return [item.publicName, item.systemName, item.cp, item.hardware, item.mqtt, item.comment]
      .join(" ")
      .toLowerCase()
      .indexOf(q) >= 0;
  }

  // The scroll box, the scaled map's box inside it, and where that box starts (centred while smaller than the view).
  function view() {
    var scroll = $("#map-scroll");
    var wrap = $("#map-zoom-wrap");
    return {
      scroll: scroll,
      v: {
        scrollLeft: scroll.scrollLeft,
        scrollTop: scroll.scrollTop,
        offX: wrap.offsetLeft,
        offY: wrap.offsetTop,
        zoom: state.zoom,
      },
      w: scroll.clientWidth,
      h: scroll.clientHeight,
    };
  }

  // Zoom to z keeping the map point under view position (fx, fy) where it is; the view centre when fx is null.
  function zoomTo(z, fx, fy) {
    if (!state.naturalW) return;
    var before = view();
    if (fx == null) {
      fx = before.w / 2;
      fy = before.h / 2;
    }
    var p = MV.pointAt(before.v, fx, fy);
    state.zoom = MV.clamp(z, state.fit, zoomMax());
    var stage = $("#map-stage");
    var wrap = $("#map-zoom-wrap");
    stage.style.transform = "scale(" + state.zoom + ")";
    // On a phone every dot's tap box is the same size on screen at any zoom, so close dots do not share a tap area.
    var dotScale = isPhone()
      ? PHONE_DOT_PX / (HOTSPOT_BOX_PX * state.zoom)
      : Math.max(1, HOTSPOT_MIN_PX / (HOTSPOT_PX * state.zoom));
    stage.style.setProperty("--hotspot-scale", String(dotScale));
    // floor: a box rounded up past the frame would show scrollbars at Fit
    wrap.style.width = Math.floor(state.naturalW * state.zoom) + "px";
    wrap.style.height = Math.floor(state.naturalH * state.zoom) + "px";
    var after = view(); // the box has moved now the map is a new size
    var s = MV.scrollFor(p, state.zoom, fx, fy, after.v.offX, after.v.offY);
    after.scroll.scrollLeft = s.left;
    after.scroll.scrollTop = s.top;
    $("#zoom-label").textContent = Math.round(state.zoom * 100) + "%";
    $("#zoom-range").value = String(Math.round(state.zoom * 100));
    updateView();
  }

  // Measure the frame with nothing in it, so scrollbars from the current zoom do not shrink the fit.
  function measureFit() {
    var scroll = $("#map-scroll");
    var wrap = $("#map-zoom-wrap");
    var saved = [wrap.style.width, wrap.style.height];
    wrap.style.width = wrap.style.height = "0px";
    state.fit = MV.fitZoom(scroll.clientWidth, scroll.clientHeight, state.naturalW, state.naturalH);
    wrap.style.width = saved[0];
    wrap.style.height = saved[1];
    var range = $("#zoom-range");
    range.min = String(Math.ceil(state.fit * 100));
    range.max = String(Math.round(zoomMax() * 100));
  }

  function fitAll() {
    measureFit();
    zoomTo(state.fit);
  }

  // The overview in the corner: the whole map, with a box round the part the main view shows. Hidden at Fit.
  function updateOverview() {
    var box = $("#overview");
    if (!box || !state.naturalW) return;
    var vw = view();
    var r = MV.viewRect(vw.v, vw.w, vw.h, state.naturalW, state.naturalH);
    box.hidden = MV.showsAll(r);
    var frame = $("#overview-view");
    frame.style.left = r.x * 100 + "%";
    frame.style.top = r.y * 100 + "%";
    frame.style.width = r.w * 100 + "%";
    frame.style.height = r.h * 100 + "%";
  }

  // On a phone only the dots whose centre is in the view are on the page. A dot scrolled out of the box would
  // still have a tap area over the controls above it; the 1.5rem gap under the toolbar holds a dot at the edge.
  // A dot with focus stays, so Tab and the scroll it causes do not lose their place.
  function cullDots() {
    var stage = $("#map-stage");
    if (!state.dots || !stage) return;
    var phone = isPhone();
    var vw = view();
    state.dots.forEach(function (btn) {
      var it = btn._item;
      var x = vw.v.offX + it.x * state.zoom - vw.v.scrollLeft;
      var y = vw.v.offY + it.y * state.zoom - vw.v.scrollTop;
      var on = !phone || btn === document.activeElement || (x >= 0 && x <= vw.w && y >= 0 && y <= vw.h);
      if (on && !btn.isConnected) stage.appendChild(btn);
      else if (!on && btn.isConnected) btn.remove();
    });
  }

  function updateView() {
    updateOverview();
    cullDots();
  }

  // Centre the main view on the map point under the pointer in the overview.
  function panFromOverview(ev) {
    var img = $("#overview-img").getBoundingClientRect();
    var p = {
      x: MV.clamp((ev.clientX - img.left) / img.width, 0, 1) * state.naturalW,
      y: MV.clamp((ev.clientY - img.top) / img.height, 0, 1) * state.naturalH,
    };
    var vw = view();
    var s = MV.scrollFor(p, state.zoom, vw.w / 2, vw.h / 2, vw.v.offX, vw.v.offY);
    vw.scroll.scrollLeft = s.left;
    vw.scroll.scrollTop = s.top;
  }

  // The control points the map's devices belong to, most devices first. A device may list several, split by ";".
  function controlPoints() {
    var by = {};
    (state.data.items || []).forEach(function (item) {
      if (item.x == null || item.y == null) return;
      (item.cp || "")
        .split(";")
        .map(function (n) {
          return n.trim();
        })
        .filter(Boolean)
        .forEach(function (name) {
          (by[name] = by[name] || []).push(item);
        });
    });
    return Object.keys(by)
      .map(function (name) {
        return { name: name, items: by[name] };
      })
      .sort(function (a, b) {
        return b.items.length - a.items.length || a.name.localeCompare(b.name);
      });
  }

  // The middle of the w by h box (map pixels) that holds the most of the items: a control point can be wider than the view.
  function densest(items, w, h) {
    var best = null;
    var bestN = -1;
    items.forEach(function (a) {
      var inside = items.filter(function (b) {
        return Math.abs(b.x - a.x) <= w / 2 && Math.abs(b.y - a.y) <= h / 2;
      });
      if (inside.length > bestN) {
        bestN = inside.length;
        best = {
          x: inside.reduce(function (t, b) { return t + b.x; }, 0) / inside.length,
          y: inside.reduce(function (t, b) { return t + b.y; }, 0) / inside.length,
        };
      }
    });
    return best;
  }

  // Zoom in on a control point and put the middle of its devices in the middle of the view; "" shows the whole map.
  function showControlPoint(name) {
    var cp = state.cps.filter(function (c) {
      return c.name === name;
    })[0];
    var status = $("#cp-status");
    if (!cp) {
      fitAll();
      status.textContent = "Showing the whole map.";
      return;
    }
    zoomTo(isPhone() ? PHONE_ZOOM : Math.max(state.zoom, 1));
    var vw = view();
    var p = densest(cp.items, vw.w / state.zoom, vw.h / state.zoom);
    var s = MV.scrollFor(p, state.zoom, vw.w / 2, vw.h / 2, vw.v.offX, vw.v.offY);
    vw.scroll.scrollLeft = s.left;
    vw.scroll.scrollTop = s.top;
    status.textContent = "Showing " + cp.name + ": " + cp.items.length + " devices. Drag the map to see more.";
  }

  function fillControlPoints() {
    var pick = $("#cp-pick");
    if (!pick) return;
    state.cps = controlPoints();
    pick.innerHTML = '<option value="">Whole map</option>';
    state.cps.forEach(function (c) {
      var o = document.createElement("option");
      o.value = c.name;
      o.textContent = c.name + " (" + c.items.length + ")";
      pick.appendChild(o);
    });
  }

  function wireView() {
    var scroll = $("#map-scroll");
    scroll.addEventListener("scroll", updateView);

    // Pinch on a trackpad, or Ctrl/Cmd + wheel, zooms at the pointer; a plain wheel scrolls as usual.
    scroll.addEventListener(
      "wheel",
      function (ev) {
        if (!ev.ctrlKey && !ev.metaKey) return;
        ev.preventDefault();
        var b = scroll.getBoundingClientRect();
        var dy = ev.deltaY * (ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? b.height : 1); // lines, pages → px
        var f = MV.clamp(Math.exp(-dy * 0.01), 1 / ZOOM_FACTOR, ZOOM_FACTOR); // a mouse notch is one + press
        zoomTo(state.zoom * f, ev.clientX - b.left, ev.clientY - b.top);
      },
      { passive: false }
    );

    // Double-click zooms in at the spot; Shift + double-click zooms out.
    scroll.addEventListener("dblclick", function (ev) {
      if (ev.target.closest(".hotspot") || Date.now() - lastDragEnd < 500) return; // two quick pans are not a zoom
      var b = scroll.getBoundingClientRect();
      var f = ev.shiftKey ? 1 / 2 : 2;
      zoomTo(state.zoom * f, ev.clientX - b.left, ev.clientY - b.top);
    });

    // Drag with the mouse to pan (touch already scrolls the box).
    var drag = null;
    var lastDragEnd = 0;
    scroll.addEventListener("pointerdown", function (ev) {
      if (ev.pointerType !== "mouse" || ev.button !== 0 || ev.target.closest(".hotspot")) return;
      var b = scroll.getBoundingClientRect();
      if (ev.clientX - b.left >= scroll.clientWidth || ev.clientY - b.top >= scroll.clientHeight) return; // a scrollbar
      drag = { x: ev.clientX, y: ev.clientY, left: scroll.scrollLeft, top: scroll.scrollTop, moved: false };
      scroll.setPointerCapture(ev.pointerId);
      ev.preventDefault(); // no image drag or text selection to take the gesture over
    });
    scroll.addEventListener("pointermove", function (ev) {
      if (!drag) return;
      var dx = ev.clientX - drag.x;
      var dy = ev.clientY - drag.y;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      drag.moved = true;
      scroll.classList.add("dragging");
      scroll.scrollLeft = drag.left - dx;
      scroll.scrollTop = drag.top - dy;
    });
    function endDrag() {
      if (drag && drag.moved) lastDragEnd = Date.now();
      drag = null;
      scroll.classList.remove("dragging");
    }
    scroll.addEventListener("pointerup", endDrag);
    scroll.addEventListener("pointercancel", endDrag);

    var ov = $("#overview");
    var ovDrag = false;
    ov.addEventListener("pointerdown", function (ev) {
      ovDrag = true;
      ov.setPointerCapture(ev.pointerId);
      panFromOverview(ev);
      ev.preventDefault();
    });
    ov.addEventListener("pointermove", function (ev) {
      if (ovDrag) panFromOverview(ev);
    });
    ov.addEventListener("pointerup", function () {
      ovDrag = false;
    });
    ov.addEventListener("pointercancel", function () {
      ovDrag = false;
    });

    // Keep the same part of the map in view when the window changes size; stay at Fit if it was at Fit.
    window.addEventListener("resize", function () {
      if (!state.naturalW) return;
      var atFit = state.zoom <= state.fit + 1e-6;
      measureFit();
      zoomTo(atFit ? state.fit : state.zoom);
    });
  }

  function nearestDot(x, y) {
    var best = null;
    var bestD = Infinity;
    document.querySelectorAll("#map-stage .hotspot").forEach(function (n) {
      var r = n.getBoundingClientRect();
      var d = Math.hypot(r.left + r.width / 2 - x, r.top + r.height / 2 - y);
      if (d < bestD) {
        bestD = d;
        best = n._item;
      }
    });
    return best;
  }

  function paint() {
    var stage = $("#map-stage");
    if (!stage || !state.data) return;
    stage.querySelectorAll(".hotspot").forEach(function (n) {
      n.remove();
    });
    state.dots = [];
    (state.data.items || []).forEach(function (item) {
      if (item.x == null || item.y == null) return;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "hotspot " + item.kind + (matches(item) ? "" : " dim");
      if (item.id === state.activeId) btn.classList.add("active");
      btn.style.left = item.x + "px";
      btn.style.top = item.y + "px";
      btn.title = item.publicName || item.systemName;
      btn.setAttribute("aria-label", item.publicName || item.systemName || item.kind);
      btn._item = item;
      btn.addEventListener("click", function (ev) {
        // A dot's 48px tap area can overlap a neighbour's: a pointer tap opens the dot whose centre is nearest.
        var pick = ev.detail > 0 ? nearestDot(ev.clientX, ev.clientY) : item;
        state.activeId = pick.id;
        paint();
        showDetail(pick);
        if (ev.detail === 0) { // from the keyboard: the dots were redrawn, so put focus back on the one opened
          state.dots.forEach(function (d) {
            if (d._item === pick && d.isConnected) d.focus({ preventScroll: true });
          });
        }
      });
      state.dots.push(btn);
    });
    cullDots();
  }

  function updateMeta() {
    var c = (state.data && state.data.counts) || {};
    var meta = $("#layout-meta");
    if (!meta) return;
    meta.textContent =
      "Digicon Master · " +
      (c.mapped || 0) +
      " devices · " +
      (c.turnout || 0) +
      " switches · " +
      (c.signal || 0) +
      " masts · panel photos in Photos → Control panels";
  }

  async function load() {
    state.activeId = null;
    state.cps = [];
    var b = base();
    var res = await fetch(b + DATA_URL, { cache: "no-cache" });
    if (!res.ok) throw new Error(DATA_URL + " " + res.status);
    state.data = await res.json();
    var img = $("#schematic");
    var imagePath = (state.data.image && state.data.image.path) || IMAGE_FALLBACK;

    function onReady() {
      state.naturalW = img.naturalWidth || (state.data.image && state.data.image.width) || 0;
      state.naturalH = img.naturalHeight || (state.data.image && state.data.image.height) || 0;
      $("#overview-img").src = img.src;
      $("#map-scroll").style.aspectRatio = state.naturalW + " / " + state.naturalH; // the board's own shape
      fitAll();
      fillControlPoints();
      if (isPhone()) {
        // The arrow keys pan the map once it has focus.
        var box = $("#map-scroll");
        box.tabIndex = 0;
        box.setAttribute("role", "region");
        box.setAttribute("aria-label", "Digicon map");
      }
      if (isPhone() && state.cps.length) {
        // A phone opens on the control point with the most devices, at a zoom where each dot is a 40px tap.
        var pick = $("#cp-pick");
        pick.value = state.cps[0].name;
        showControlPoint(pick.value);
      }
      paint();
    }

    if (img) {
      img.onload = onReady;
      img.onerror = function () {
        failed(new Error("Map image failed to load: " + imagePath));
      };
      img.src = b + imagePath;
      if (img.complete && img.naturalWidth) onReady();
    }
    updateMeta();
    showDetail(null);
  }

  async function init() {
    document.querySelectorAll("[data-kind]").forEach(function (el) {
      el.addEventListener("change", function () {
        state.kind[el.getAttribute("data-kind")] = el.checked;
        paint();
      });
    });
    var search = $("#layout-search");
    if (search) {
      search.addEventListener("input", function () {
        state.q = search.value.trim();
        paint();
      });
    }

    $("#zoom-range").addEventListener("input", function (ev) {
      zoomTo(Number(ev.target.value) / 100);
    });
    $("#zoom-in").addEventListener("click", function () {
      zoomTo(state.zoom * ZOOM_FACTOR);
    });
    $("#zoom-out").addEventListener("click", function () {
      zoomTo(state.zoom / ZOOM_FACTOR);
    });
    $("#zoom-fit").addEventListener("click", function () {
      $("#cp-pick").value = "";
      $("#cp-status").textContent = "";
      fitAll();
    });
    wireView();
    $("#cp-pick").addEventListener("change", function (ev) {
      showControlPoint(ev.target.value);
    });

    await load();
  }

  // Friendly error box under the page title (HARTOps.renderError) in place of "Loading layout map…".
  function failed(err) {
    var meta = $("#layout-meta");
    if (!meta) return;
    // The built page carries the meta line and map as plain HTML (data-static, astro/src/pages/layout/index.astro): keep them.
    if (meta.hasAttribute("data-static")) return;
    meta.textContent = "";
    var box = $("#layout-error");
    if (!box) {
      box = document.createElement("div");
      box.id = "layout-error";
      meta.parentNode.appendChild(box);
    }
    HARTOps.renderError(box, { what: "the layout map", err: err });
  }

  window.HARTLayoutExplorer = {
    reload: function () {
      return load().catch(function (err) {
        console.error(err);
        failed(err);
      });
    },
  };

  document.addEventListener("DOMContentLoaded", function () {
    Promise.resolve(HARTOps.mountChrome("layout"))
      .then(init)
      .catch(function (err) {
        console.error(err);
        failed(err);
      });
  });
})();
