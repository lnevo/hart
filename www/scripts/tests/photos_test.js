// Photos and the build timeline, www/js/photos.js, and the owner's editing, www/js/photos-edit.js, on small data in a
// stub page (run: node photos_test.js): the New badge, the addresses, the months, a tile, the credits and the forms.
"use strict";
const assert = require("assert");
const path = require("path");
const { StubEl, loadPage, same, wwwJson, WWW } = require("./stub_page.js");

const js = (name) => path.join(WWW, "js", name);
const JSON_FILES = {
  "data/archive.json": {
    buckets: [{ id: "curated", label: "Curated" }, { id: "review", label: "To review" }], kinds: [{ id: "map", label: "Maps" }],
    items: [
      { id: "plan", kind: "map", bucket: "curated", src: "assets/plan.jpg", title: "Plan <1>", credit: "A & B", source_url: "https://example.org/x", credit_confidence: "likely", rights: "Ask", full: "assets/full/plan.jpg" },
      { id: "odd", kind: "map", bucket: "review", src: "assets/odd.jpg", title: "Odd", source_url: "javascript:alert(1)", reason: "No date" },
    ],
  },
  "data/gallery.json": { albums: [{ id: "progress", label: "The build" }, { id: "plans", label: "Track plans" }], items: [{ id: "p1", album: "progress", src: "assets/p1.jpg", title: "One" }] },
  "data/fleet-gallery.json": { albums: [{ id: "freight", label: "Freight cars" }], items: [{ id: "csx-1", album: "freight", type: "Hopper", src: "assets/c.jpg", title: "CSX 1" }] },
  "data/videos.json": { videos: [{ id: "abc", title: "Ride", blurb: "Round once.", date: "2026-01-23", duration: "1:00", pages: [] }] },
};

async function main() {
  const p = loadPage(js("photos.js"), { ids: [], json: JSON_FILES, before: [js("photos-edit.js"), path.join(WWW, "astro/src/scripts/photos-tabs.js")] });
  const lib = p.ctx.HARTPhotos.lib;

  // New for 30 days from the day a picture was added, by the calendar; no date is not new.
  const on = (added, day) => lib.recent({ added }, new Date(day + "T23:30:00"));
  same([on("2026-12-05", "2026-12-05"), on("2026-12-05", "2027-01-03"), on("2026-12-05", "2027-01-04"), on("2026-12-05", "2026-12-04"), on(undefined, "2026-12-05")], [true, true, false, false, false]);
  same([lib.dateLabel("2025-08-09"), lib.dateLabel("2025-08"), lib.dateLabel("about 1951"), lib.dateLabel(undefined)], ["9 August 2025", "August 2025", "about 1951", ""]);

  // Addresses: a collection, a section or album slug, an item's id, the captions list; anything else is Historical.
  const items = await lib.load();
  same(["", "#nonsense", "#historical/maps", "#layout/track-plans", "#rolling-stock/freight", "#rolling-stock/csx-1", "#historical/a%20b", "#historical/%", "#layout-captions", "#videos/abc"].map(lib.parseAddress), [
    { key: "historical" }, { key: "historical" }, { key: "historical", kind: "map" }, { key: "layout", kind: "plans" },
    { key: "rolling-stock", kind: "freight" }, { key: "rolling-stock", id: "csx-1" }, { key: "historical", id: "a b" },
    { key: "historical", id: "%" }, { key: "layout", reading: true }, { key: "videos", id: "abc" },
  ]);

  // Months: newest first turns the days round and keeps the order inside a day, and a hand-sorted month stays sorted.
  const shots = [["a", "2025-02-01"], ["b", "2025-02-03"], ["c", "2025-02-03"], ["d", "2025-01-09"], ["e", undefined]].map(([id, date]) => ({ id, date }));
  const order = (down) => [...lib.groupMonths(shots, down)].map(([key, list]) => key + ":" + list.map((x) => x.id).join(""));
  same(order(true), ["2025-02:bca", "2025-01:d", "Undated:e"]);
  same(order(false), ["Undated:e", "2025-01:d", "2025-02:abc"]);
  assert.strictEqual(lib.tally([{}, {}, { youtube: "x" }]), "2 photos, 1 video");

  // A tile escapes its title, names its collection in the key, and says nothing of a size it does not know.
  const plan = items.find((x) => x.id === "plan"), odd = items.find((x) => x.id === "odd");
  assert.match(lib.tile(plan), /data-media-id="historical\/plan"[^>]*aria-label="Plan &lt;1&gt;"/);
  assert.doesNotMatch(lib.tile(plan), /width=|NaN|undefined/);
  assert.match(lib.tile(items.find((x) => x.youtube)), /i\.ytimg\.com\/vi\/abc\/hqdefault\.jpg/);

  // Credits: how sure, the rights and the full copy; only a web address becomes a link.
  const from = lib.provenance(plan);
  assert.match(from, /href="https:\/\/example\.org\/x"[^>]*>A &amp; B/);
  assert.match(from, /Source likely[\s\S]*Ask[\s\S]*assets\/full\/plan\.jpg/);
  assert.match(lib.provenance(odd), /Credit unknown[\s\S]*Source unknown/);
  assert.doesNotMatch(lib.provenance(odd), /javascript:/);

  // Editing: not without the server; the controls and forms by collection, with the values escaped.
  const Edit = p.ctx.HARTPhotosEdit;
  assert.strictEqual(await Edit.canSave(), false);
  const live = loadPage(js("photos-edit.js"), { ids: [], json: {}, fetch: async () => ({ ok: true }) }).ctx.HARTPhotosEdit;
  assert.strictEqual(await live.canSave(), true);
  const bar = new StubEl("div", "editor"), editor = Edit.mount({ bar });
  editor.data = { archive: JSON_FILES["data/archive.json"], layout: JSON_FILES["data/gallery.json"] };
  editor.bar({ collection: "historical", bucket: "review", items: items.filter((x) => x.bucket) });
  assert.match(bar.innerHTML, /data-bucket="curated" aria-pressed="false">Curated 1<\/button><button[^>]*data-bucket="review" aria-pressed="true">To review 1/);
  editor.bar({ collection: "videos" });
  assert.ok(bar.hidden);
  assert.match(editor.form(odd), /To review: No date[\s\S]*data-act="to-layout"[\s\S]*name="title" value="Odd"[\s\S]*name="source_url"[\s\S]*name="reason"/);
  const shot = editor.form(items.find((x) => x.id === "p1"));
  assert.match(shot, /<option value="progress" selected>[\s\S]*data-act="up"[\s\S]*data-act="down"[\s\S]*data-act="to-archive"[\s\S]*name="caption"/);
  assert.doesNotMatch(shot, /name="credit"/);
  assert.strictEqual(editor.form(items.find((x) => x.id === "csx-1")), "");

  // Every item of the three files says when it came, and every car type has an address of its own.
  for (const name of ["archive", "gallery", "fleet-gallery"]) {
    same(wwwJson("data/" + name + ".json").items.filter((x) => !/^\d{4}-\d\d-\d\d$/.test(x.added || "")).map((x) => x.id), [], name + ".json: items without added");
  }
  const types = Object.values(p.ctx.HARTPhotoTabs["rolling-stock"].subs);
  same([...new Set(wwwJson("data/fleet-gallery.json").items.map((x) => x.type))].filter((t) => !types.includes(t)), []);
  console.log("photos_test: ok");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
