// The addresses inside each collection: photos/#layout/track-plans shows that section, and any other value after the
// slash is an item's id (photos/#rolling-stock/csx-2738). js/photos.js reads them here, and the search index and the
// build check read them from the built page (scripts/photo_tabs.py). "freight" and "mow" are albums; the rest of the
// rolling stock goes by car type.
window.HARTPhotoTabs = {
  historical: { subs: { photos: "photo", ads: "ad", clippings: "clipping", maps: "map", documents: "document", graphics: "graphic" } },
  layout: { subs: { "session-night": "layout", panels: "panels", build: "progress", "track-plans": "plans", wiring: "build" } },
  "rolling-stock": {
    subs: {
      locomotives: "Locomotive", freight: "freight", mow: "mow", hoppers: "Hopper", boxcars: "Boxcar", flatcars: "Flatcar",
      "tank-cars": "Tank", "coil-cars": "Coil", gondolas: "Gondola", reefers: "Reefer", streetcars: "Streetcar",
      "maintenance-of-way": "MOW",
    },
  },
};
