// Deep links: #historical, #layout/session-night, #rolling-stock/freight. The part after the slash
// is a sub-chip (any other value is an item's id, as in #rolling-stock/csx-2738); SUBS maps its slug to the chip's data-kind / data-album value.
var CATS = {
  historical: { chips: "#archive-kinds", attr: "data-kind", subs: { photos: "photo", ads: "ad", clippings: "clipping", maps: "map", documents: "document", graphics: "graphic" } },
  layout: { chips: "#layout-albums", attr: "data-album", subs: { "session-night": "layout", panels: "panels", build: "progress", "track-plans": "plans", wiring: "build" } },
  "rolling-stock": { chips: "#album-bar", attr: "data-album", subs: { locomotives: "locos", freight: "freight", mow: "mow" } },
};
// Per tab: the note shown for an id that is not in its data, and the module whose openItem opens an id.
var NOTES = { historical: "historical-missing", layout: "layout-missing", "rolling-stock": "fleet-missing" };
function openerFor(cat) {
  switch (cat) {
    case "historical":
      return window.HARTArchive && HARTArchive.openItem;
    case "layout":
      return window.HARTGallery && HARTGallery.openers && HARTGallery.openers["#layout-grid"];
    case "rolling-stock":
      return window.HARTFleet && HARTFleet.openItem;
    default:
      return undefined;
  }
}
var site = null;
var mounted = {};
var photoRequest = 0;

// Each tab loads its own JSON the first time it opens, so a phone after Session night
// doesn't fetch the whole archive.
function mountCat(cat) {
  if (!mounted[cat]) {
    if (cat === "historical") mounted[cat] = HARTArchive.mount({ site: site, hash: false });
    else if (cat === "layout")
      mounted[cat] = HARTGallery.mount({
        dataUrl: "data/gallery.json",
        albums: ["progress", "layout", "panels", "plans", "build"],
        monthAlbums: ["progress"],
        album: "progress",
        heading: false,
        albumBar: "#layout-albums",
        grid: "#layout-grid",
        viewBar: "#layout-view-bar",
        curate: "/api/gallery",
      });
    else mounted[cat] = HARTFleet.mount({ heading: false });
    mounted[cat] = mounted[cat].then(function () {
      var panel = document.getElementById("cat-" + cat);
      panel.classList.add("live");
      var button = panel.querySelector(".caption-switch");
      if (button) button.hidden = false;
    }, function (err) {
      console.error(err);
      var panel = document.getElementById("cat-" + cat);
      if (panel.querySelector(".photo-records")) {
        setCaptions(panel, true);
        return;
      }
      var grid = { historical: "archive-grid", layout: "layout-grid", "rolling-stock": "fleet-view" }[cat];
      HARTOps.renderError(document.getElementById(grid), { what: "the photos", err: err });
    });
  }
  return mounted[cat];
}

function slugFor(cat, value) {
  var subs = CATS[cat].subs;
  for (var k in subs) if (subs[k] === value) return k;
  return "";
}

function setHash(cat, sub) {
  try {
    history.replaceState(null, "", "#" + cat + (sub ? "/" + sub : ""));
  } catch (e) {}
}

function selectCategory(cat) {
  if (!Object.prototype.hasOwnProperty.call(CATS, cat)) return; // only the known tabs reach the code below
  document.querySelectorAll(".photo-tabs [role=tab]").forEach(function (t) {
    t.setAttribute("aria-selected", String(t.getAttribute("data-cat") === cat));
    t.tabIndex = t.getAttribute("data-cat") === cat ? 0 : -1;
  });
  Object.keys(CATS).forEach(function (c) {
    var panel = document.getElementById("cat-" + c);
    if (c === cat) panel.removeAttribute("hidden");
    else panel.setAttribute("hidden", "until-found");
  });
}

async function show(cat, sub) {
  var request = ++photoRequest;
  selectCategory(cat);
  var panel = document.getElementById("cat-" + cat);
  if (!mounted[cat] || panel.classList.contains("live")) {
    setCaptions(panel, location.hash === "#" + cat + "-captions");
  }
  await mountCat(cat);
  if (request !== photoRequest || panel.hasAttribute("hidden") || !panel.classList.contains("live")) return;
  var reading = location.hash === "#" + cat + "-captions";
  setCaptions(panel, reading);
  if (reading) return;
  Object.keys(NOTES).forEach(function (c) {
    var n = document.getElementById(NOTES[c]);
    if (n) n.hidden = true;
  });
  var value = sub && Object.prototype.hasOwnProperty.call(CATS[cat].subs, sub) && CATS[cat].subs[sub];
  var open = openerFor(cat);
  if (value) {
    var btn = document.querySelector(CATS[cat].chips + " [" + CATS[cat].attr + '="' + value + '"]');
    if (btn) btn.click();
  } else if (sub && open) {
    // Any other value is an item's id: #historical/<id>, #layout/<id>, #rolling-stock/<id>.
    var id;
    try {
      id = decodeURIComponent(sub);
    } catch (e) {
      id = sub; // a malformed escape in a typed link: look it up as written
    }
    var note = document.getElementById(NOTES[cat]);
    if (note) note.hidden = open(id);
  }
}

function fromHash() {
  var parts = location.hash.slice(1).split("/");
  var target = document.getElementById(parts[0]);
  var panel = target && target.closest(".photo-cat");
  if (panel) parts[0] = panel.id.slice(4);
  if (target && target.dataset.cat) parts[0] = target.dataset.cat;
  return { cat: Object.prototype.hasOwnProperty.call(CATS, parts[0]) ? parts[0] : "historical", sub: parts[1] || "" };
}

document.addEventListener("DOMContentLoaded", async function () {
  site = await HARTOps.loadSite();
  prepareAlbums();
  var tabs = Array.prototype.slice.call(document.querySelectorAll(".photo-tabs [role=tab]"));
  tabs.forEach(function (t) {
    t.addEventListener("click", function () {
      var cat = t.getAttribute("data-cat");
      setHash(cat, "");
      show(cat, "");
    });
  });
  // Sub-chip clicks keep the hash in step, so the address can be shared.
  Object.keys(CATS).forEach(function (cat) {
    document.querySelector(CATS[cat].chips).addEventListener("click", function (e) {
      var btn = e.target.closest("button");
      if (btn) setHash(cat, slugFor(cat, btn.getAttribute(CATS[cat].attr)));
    });
  });
  var toggle = document.getElementById("fleet-filter-toggle");
  toggle.addEventListener("click", function () {
    var open = document.getElementById("fleet-controls").classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  window.addEventListener("hashchange", function () {
    var h = fromHash();
    show(h.cat, h.sub);
  });
  var h = fromHash();
  show(h.cat, h.sub);
});
