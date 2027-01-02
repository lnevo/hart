// Photos (photos/index.html) and the build timeline (build/timeline.html): the collections with their filters, the
// month by month chapters, and the full screen viewer both pages open. Data: data/archive.json, gallery.json,
// fleet-gallery.json and videos.json. "added" is the day a picture came to the site; for 14 days it is marked New.
// On the local server js/photos-edit.js adds the owner's sorting and editing. Load it after nav.js and photos-edit.js.
// Tests: scripts/tests/photos_test.js.
(() => {
  "use strict";

  const $ = selector => document.querySelector(selector);
  const esc = HARTOps.esc;
  const collections = {
    historical: "Historical", layout: "Layout",
    "rolling-stock": "Rolling stock", videos: "Videos"
  };
  const collection = key => collections[key] || key.replaceAll("-", " ");
  const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");
  const ratio = item => item.width / item.height || 1;
  const path = file => /^(https?:|data:)/i.test(file) ? file : HARTOps.base() + file.split("/").map(encodeURIComponent).join("/");
  const restricted = item => /facebook|ebay/i.test([item.credit, item.source_url].join(" "));
  const mediaKey = item => item.collection + "/" + item.id;
  const watch = item => "https://www.youtube.com/watch?v=" + encodeURIComponent(item.youtube);
  const monthNames = "January February March April May June July August September October November December".split(" ");

  function dateLabel(value) {
    const m = /^(\d{4})-(0[1-9]|1[0-2])(?:-(\d\d))?$/.exec(value);
    if (!m) return value || "";
    return (m[3] ? Number(m[3]) + " " : "") + monthNames[m[2] - 1] + " " + m[1];
  }

  // Compare calendar days, so the viewer's time of day and daylight saving don't affect badges.
  function recent(item, now = new Date()) {
    const day = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    const age = (day - Date.parse(item.added)) / 86400000;
    return age >= 0 && age < 14;
  }

  const marks = {
    historical: '<path d="M2 23h32M3 20h30L27 8H9L3 20Zm6-12v12l6-12 6 12 6-12v12M7 23v5m22-5v5"/><path class="gold" d="M2 31q4-3 8 0t8 0 8 0 8 0"/>',
    layout: '<path d="m2 12 16-8 16 8-16 8zM2 12v5l16 8 16-8v-5M5 19v7m13-6v12m13-13v7"/><ellipse class="gold" cx="18" cy="12" rx="9" ry="3.6"/>',
    "rolling-stock": '<path d="M2 24h32M4 24V10h28v14M2 10l2-3h28l2 3M9 13v8m18-8v8M2 31h32"/><path class="gold" d="M13 24V13h10v11m-10-8h10m-10 3h10"/><circle cx="9" cy="27" r="3"/><circle cx="27" cy="27" r="3"/>',
    videos: '<rect x="3" y="5" width="30" height="26" rx="2"/><path d="M9 5v26M27 5v26M3 12h6m-6 6h6m-6 6h6m18-12h6m-6 6h6m-6 6h6"/><path class="gold" d="M15 12v12l8-6z"/>'
  };
  const strokes = {
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
    left: "M20 12H4m7-7-7 7 7 7", right: "M4 12h16m-7-7 7 7-7 7",
    up: "M12 20V4m-7 7 7-7 7 7", close: "M5 5l14 14M5 19 19 5",
    list: "M3 5h3v3H3zM3 11h3v3H3zM3 17h3v3H3zM10 6.5h11M10 12.5h11M10 18.5h11",
    sort: "M6 4v16m-4-4 4 4 4-4M12 5h10M12 10h7m-7 5h4",
    expand: "M14 4h6v6m0-6-7 7M4 14v6h6m-6 0 7-7",
    link: "M13 4h7v7m0-7L10 14M9 5H4v15h15v-5",
    play: "M7 4v16l13-8z", plus: "M4 12h16m-8-8v16", minus: "M4 12h16",
    info: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v6m0-10v.5",
    fit: "M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5"
  };
  function icon(name) {
    const size = marks[name] ? 36 : 24;
    return '<svg class="glyph" viewBox="0 0 ' + size + ' ' + size + '" aria-hidden="true">' +
      (marks[name] || '<path d="' + strokes[name] + '"/>') + '</svg>';
  }

  function credit(item) {
    const href = item.source_url || (item.youtube && watch(item));
    const name = esc(item.credit || "Credit unknown");
    return '<p class="byline">' + (/^https?:\/\//i.test(href)
      ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + name + ' ' + icon("link") + '</a>'
      : name) + '</p>';
  }

  function thumb(item) {
    const src = item.youtube
      ? "https://i.ytimg.com/vi/" + encodeURIComponent(item.youtube) + "/hqdefault.jpg"
      : path(item.thumb || item.src);
    const source = item.thumb && item.thumb_webp ? '<source type="image/webp" srcset="' + esc(path(item.thumb_webp)) + '">' : "";
    return '<picture' + (item.youtube ? ' class="poster"' : '') + '>' + source +
      '<img loading="lazy" decoding="async"' + (item.width && item.height
        ? ' width="' + Number(item.width) + '" height="' + Number(item.height) + '"' : "") + ' src="' + esc(src) + '" alt=""></picture>';
  }

  const playMark = item => item.youtube ? '<span class="play">' + icon("play") + '</span>' : "";
  function badge(item) {
    return recent(item) ? '<span class="fresh">New</span>' : "";
  }
  function trigger(item) {
    return 'type="button" data-media-id="' + esc(mediaKey(item)) + '" aria-haspopup="dialog" aria-label="' +
      esc([item.title, dateLabel(item.date), recent(item) && "New"].filter(Boolean).join(", ")) + '"';
  }
  function tile(item, lead = false) {
    const video = item.youtube ? playMark(item) +
      (item.duration ? '<span class="duration">' + esc(item.duration) + '</span>' : "") : "";
    return '<button ' + trigger(item) + ' class="print' + (lead ? ' lead' : '') + '">' +
      thumb(item) + badge(item) + video +
      '<span class="label">' + (lead ? '<small>' + esc(collection(item.collection)) + '</small>' : '') +
      '<strong>' + esc(item.title) + '</strong></span>' + (lead ? '<span class="expand">' + icon("expand") + '</span>' : '') +
      '</button>';
  }

  function indexEntry(item) {
    return '<article class="entry" data-entry="' + esc(mediaKey(item)) + '">' + tile(item) + '<div><small>' +
      esc([item.album_label, dateLabel(item.date)].filter(Boolean).join(" · ")) +
      '</small><h2>' + esc(item.title) + '</h2><p>' + esc(item.caption) + '</p>' + credit(item) + (editor ? editor.quick(item) : "") + '</div></article>';
  }

  // Four pictures that open a collection: a wide lead, a tall one, a landscape and a very wide one.
  const PLATES = {
    historical: [x => x.album === "photo" && x.tags?.includes("locomotive") && x.credit_confidence === "verified",
      x => x.album === "ad" && ratio(x) < .9, x => x.album === "photo" && x.tags?.includes("aerial") && ratio(x) > 1.1 && ratio(x) < 2,
      x => x.album === "photo" && ratio(x) > 3],
    layout: [x => x.album === "progress" && ratio(x) > 1.2, x => x.album === "plans" && ratio(x) < 1,
      x => x.album === "layout" && ratio(x) > 1.2, x => x.album === "panels" && ratio(x) > 3]
  };
  function opening(items, key) {
    const pool = items.filter(item => !restricted(item))
      .sort((a, b) => key === "layout" ? (b.date || "").localeCompare(a.date || "") : 0);
    const picks = [];
    for (const test of PLATES[key] || []) picks.push(pool.find(item => test(item) && !picks.includes(item)));
    return picks.length && picks.every(Boolean) ? picks : [];
  }

  // Each row shares a height. Choose the nearer break, then distribute pixels
  // in proportion to the original widths. A short final row stays thumbnail sized.
  function justify(wall, items) {
    const width = wall.clientWidth;
    if (!width) return;
    const gap = parseFloat(getComputedStyle(wall).columnGap);
    const cars = items.every(item => item.collection === "rolling-stock"); // long and low: three across
    const goal = cars ? Math.max(84, width * .11) : Math.max(116, Math.min(width * .215, 196));
    let start = 0;
    while (start < items.length) {
      let sum = 0, end = start, height = Infinity, cap = 255;
      while (end < items.length) {
        const next = (width - gap * (end - start)) / (sum + ratio(items[end]));
        if (height <= cap && Math.abs(next - goal) > Math.abs(height - goal)) break;
        if (restricted(items[end])) cap = 180;
        sum += ratio(items[end++]);
        height = next;
        if (height <= Math.min(cap, goal)) break;
      }
      const row = items.slice(start, end);
      if (end === items.length) height = Math.min(goal * 1.12, cap, height);
      const available = width - gap * (row.length - 1);
      const total = Math.min(available, Math.round(sum * height));
      let used = 0, share = 0;
      row.forEach((item, offset) => {
        share += ratio(item) / sum;
        const edge = Math.round(total * share);
        const style = wall.children[start + offset].style;
        style.width = (edge - used) + "px";
        style.height = Math.round(height) + "px";
        used = edge;
      });
      start = end;
    }
  }

  function searchable(value) {
    return String(value).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  }
  // How each collection divides: its sections, and the one extra menu it has.
  const TYPES = { Locomotive: "Locomotives", Hopper: "Hoppers", Boxcar: "Boxcars", Flatcar: "Flatcars", Tank: "Tank cars",
    Coil: "Coil cars", Gondola: "Gondolas", Reefer: "Reefers", Streetcar: "Streetcars", MOW: "Maintenance of way" };
  const byAlbum = { of: x => x.album, label: x => x.album_label };
  const SPLIT = {
    historical: { ...byAlbum, hint: "Title, caption, credit", menu: "All tags", facet: x => x.tags || [] },
    layout: { ...byAlbum, hint: "Title, caption" },
    "rolling-stock": { of: x => x.type || "Other", label: x => TYPES[x.type] || x.type || "Other",
      hint: "Road, number, type", menu: "All roads", facet: x => x.road ? [x.road] : [] }
  };
  const FIRST = 12; // pictures of a section before "Show all"

  let items = [], visible = [];
  let page = {}; // what the viewer and the editor ask of the page they are on
  let viewer, editor; // editor: js/photos-edit.js, on the local server only
  let bucket = "curated"; // of the Historical items; only the editor shows the others
  const shownHere = item => !item.bucket || item.bucket === bucket;

  // {address after the slash: kind}, from the page (astro/src/scripts/photos-tabs.js). An address may also name an
  // album the sections do not follow (#rolling-stock/freight).
  const subs = key => window.HARTPhotoTabs?.[key]?.subs || {};
  const slugOf = (key, kind) => Object.keys(subs(key)).find(s => subs(key)[s] === kind) || encodeURIComponent(kind);
  const split = key => SPLIT[key] || { ...byAlbum, hint: "Title, caption" };
  const inKind = (item, kind) => !kind || split(item.collection).of(item) === kind || item.album === kind;

  // "#layout/track-plans" -> {key, kind}, "#layout/<item id>" -> {key, id}, "#layout-captions" -> {key, reading}.
  function parseAddress(hash) {
    const [, key, captions, sub] = /^#?([\w-]+?)(-captions)?(?:\/(.*))?$/.exec(hash) || [];
    if (!Object.hasOwn(collections, key || "")) return { key: "historical" };
    if (captions) return { key, reading: true };
    let name = sub || "";
    try { name = decodeURIComponent(name); } catch { /* a malformed escape in a typed link: as written */ }
    if (!name) return { key };
    if (Object.hasOwn(subs(key), name)) return { key, kind: subs(key)[name] };
    const pool = items.filter(item => item.collection === key);
    return pool.some(item => split(key).of(item) === name) ? { key, kind: name } : { key, id: name };
  }

  // fresh, after a save: past the browser's copy, which two saves in one second would leave in place.
  async function load(fresh = false) {
    const read = async file => fresh
      ? (await fetch(HARTOps.base() + file, { cache: "reload" })).json() : HARTOps.loadJson(file);
    const [archive, layout, stock, film] = await Promise.all(["archive", "gallery", "fleet-gallery", "videos"]
      .map(name => read("data/" + name + ".json")));
    const from = (data, collection, album, labels) => data.map(item => ({
      ...item, collection, album: item[album], album_label: labels.find(a => a.id === item[album])?.label || item[album] }));
    items = [
      ...from(archive.items, "historical", "kind", archive.kinds),
      ...from(layout.items, "layout", "album", layout.albums),
      ...from(stock.items, "rolling-stock", "album", stock.albums),
      ...film.videos.map(({ id, blurb, ...video }) => ({ ...video, id, youtube: id, caption: blurb, collection: "videos",
        album: "video", album_label: "Videos", credit: "HART on YouTube", width: 1280, height: 720 }))
    ];
    return { archive, layout };
  }

  function gallery() {
    const tabs = $("#collections"), kinds = $("#kinds"), facet = $("#facet"), search = $("#search");
    const results = $("#results"), fresh = $("#recent"), index = $("#index-toggle");
    const missing = $("#missing"), sources = $("#sources");
    const records = key => document.getElementById(key + "-captions");
    const terms = item => item.terms ??= searchable([
      item.title, item.caption, item.credit, item.date, dateLabel(item.date), item.album_label,
      item.road, item.type, item.number, ...(item.tags || [])
    ].join(" "));
    const groups = Object.keys(collections);
    const pool = key => items.filter(item => item.collection === key && shownHere(item));
    let selected, kind = "", newOnly = false, listing = false, reading = false, address, measuring = 0;
    const walls = new Map();
    const resize = new ResizeObserver(entries => entries.forEach(({ target }) => {
      if (target.isConnected) justify(target, walls.get(target));
    }));

    const drawTabs = () => { tabs.innerHTML = groups.map(key => {
      const n = pool(key).filter(item => recent(item)).length;
      return '<button type="button" data-key="' + esc(key) + '">' + icon(marks[key] ? key : "layout") +
        '<span>' + esc(collection(key)) + '</span> <small>' + pool(key).length + '</small>' +
        (n ? '<i class="tab-new" title="' + n + ' new"><b>' + n + ' new</b></i>' : '') + '</button>';
    }).join(""); };
    drawTabs();

    function setAddress(hash) {
      address = hash;
      history.replaceState(null, "", hash);
    }

    function sections(list) {
      const { of, label } = split(selected), map = new Map();
      for (const item of list) {
        if (!map.has(of(item))) map.set(of(item), { id: of(item), label: label(item), items: [] });
        map.get(of(item)).items.push(item);
      }
      const all = [...map.values()];
      // The build photos have a page of their own, so they come last here.
      return selected === "historical" ? all.sort((a, b) => (b.id === "photo") - (a.id === "photo"))
        : selected === "layout" ? all.sort((a, b) => (a.id === "progress") - (b.id === "progress"))
        : selected === "rolling-stock" ? all.sort((a, b) => (b.id === "Locomotive") - (a.id === "Locomotive") || b.items.length - a.items.length) : all;
    }
    function choose(key, album = "") {
      const s = split(key);
      selected = key;
      kind = album;
      newOnly = false;
      facet.value = "";
      search.value = "";
      search.placeholder = s.hint;
      search.setAttribute("aria-label", "Search " + collection(key) + ": " + s.hint);
      menu();
      render();
    }
    function menu() {
      const s = split(selected), counts = {}, chosen = facet.value, key = selected;
      if (s.facet) pool(key).forEach(item => s.facet(item).forEach(v => { counts[v] = (counts[v] || 0) + 1; }));
      facet.replaceChildren(new Option(s.menu || "", ""), ...Object.keys(counts).sort().map(v =>
        new Option(v.replaceAll("-", " ") + " (" + counts[v] + ")", v)));
      facet.setAttribute("aria-label", s.menu || "");
      facet.hidden = !s.facet;
      if (counts[chosen]) facet.value = chosen;
    }
    function wallHtml(list) { return '<div class="wall">' + list.map(item => tile(item)).join("") + '</div>'; }

    function render() {
      reading = false;
      missing.hidden = true;
      results.hidden = false;
      for (const key of groups) records(key).setAttribute("hidden", "until-found");
      for (const tab of tabs.children) tab.setAttribute("aria-pressed", tab.dataset.key === selected);
      sources.hidden = selected !== "historical";
      const s = split(selected), words = searchable(search.value).split(" ");
      const scope = pool(selected).filter(item => (!facet.value || s.facet(item).includes(facet.value)) &&
        words.every(word => terms(item).includes(word)));
      const additions = scope.filter(item => recent(item));
      fresh.hidden = !additions.length && !newOnly;
      fresh.querySelector("span").textContent = additions.length;
      fresh.setAttribute("aria-pressed", newOnly);
      const found = newOnly ? additions : scope;
      const every = sections(pool(selected));
      const count = id => found.filter(item => inKind(item, id)).length;
      kinds.hidden = every.length < 2;
      kinds.innerHTML = [{ id: "", label: "All" }, ...every].map(k => {
        const n = count(k.id);
        return '<button type="button" data-kind="' + esc(k.id) + '" aria-pressed="' + (k.id === kind) + '"' +
          (n || k.id === kind ? "" : " disabled") + '>' + esc(k.label) + ' <small>' + n + '</small></button>';
      }).join("");

      const album = kind && !every.some(part => part.id === kind); // an album the sections do not follow
      const filtered = newOnly || album || !!facet.value || !!search.value.trim();
      const matches = found.filter(item => inKind(item, kind));
      const spread = !filtered && !kind && !listing ? opening(matches, selected) : [];
      const parts = sections(matches);
      // New ones lead their section, so they are not behind "Show all".
      for (const part of parts) part.items.sort((a, b) => recent(b) - recent(a));
      visible = [...spread, ...parts.flatMap(part => part.items).filter(item => !spread.includes(item))];
      index.setAttribute("aria-pressed", listing);
      $(".summary").hidden = !filtered;
      $("#count").textContent = (album && visible.length ? visible[0].album_label + ": " : "") +
        (visible.length ? plural(visible.length, "item") : "No matches");
      setAddress("#" + selected + (kind ? "/" + slugOf(selected, kind) : ""));
      editor?.bar({ collection: selected, bucket, items: items.filter(item => item.collection === "historical") });

      resize.disconnect();
      walls.clear();
      if (listing) {
        results.innerHTML = visible.map(indexEntry).join("");
        return;
      }
      const shown = [];
      results.innerHTML = (spread.length ? '<div class="opening">' + spread.map((item, i) => tile(item, i === 0)).join("") + '</div>' : '') +
        parts.map(part => {
          const rest = part.items.filter(item => !spread.includes(item));
          const some = kind || filtered || rest.length <= FIRST + 4 ? rest : rest.slice(0, FIRST);
          if (!some.length) return "";
          shown.push(some);
          const more = some.length < rest.length;
          return '<section class="shelf">' + ((kind && !album) || every.length < 2 ? "" : '<h2>' + esc(part.label) + '<small>' + part.items.length + '</small>' +
            (part.id === "progress" ? '<a href="../build/timeline.html">Build timeline</a>' : "") + '</h2>') + wallHtml(some) +
            (more ? '<button type="button" class="tool all-of" data-kind="' + esc(part.id) + '">Show all ' + part.items.length + '</button>' : "") + '</section>';
        }).join("");
      results.querySelectorAll(".wall").forEach((wall, i) => {
        walls.set(wall, shown[i]);
        justify(wall, shown[i]);
        resize.observe(wall);
      });
    }
    function pick(id) {
      kind = id;
      render();
      kinds.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
    }
    tabs.addEventListener("click", event => {
      const tab = event.target.closest("button");
      if (tab) choose(tab.dataset.key);
    });
    kinds.addEventListener("click", event => {
      const chip = event.target.closest("button");
      if (chip) pick(chip.dataset.kind);
    });
    results.addEventListener("click", event => {
      const more = event.target.closest(".all-of");
      if (!more) return;
      pick(more.dataset.kind);
      $("#filters").scrollIntoView({ block: "start" });
    });
    facet.addEventListener("change", render);
    search.addEventListener("input", render);
    fresh.onclick = () => { newOnly = !newOnly; render(); };
    index.onclick = () => { listing = !listing && !reading; render(); };
    $("#reset").onclick = () => {
      choose(selected, sections(pool(selected)).some(part => part.id === kind) ? kind : "");
      search.focus();
    };
    $("#filters").hidden = false;

    // Every caption and credit as the page was built, for find in page, printing and the #<collection>-captions links.
    function read(key) {
      if (reading && selected === key) return;
      choose(key);
      reading = true;
      results.hidden = true;
      records(key).removeAttribute("hidden");
      index.setAttribute("aria-pressed", true);
      setAddress("#" + key + "-captions");
    }
    for (const key of groups) records(key).addEventListener("beforematch", () => read(key));

    function route() {
      const to = parseAddress(location.hash);
      if (to.reading) return read(to.key);
      const item = to.id && items.find(x => x.collection === to.key && x.id === to.id && (editor || shownHere(x)));
      if (item?.bucket) bucket = item.bucket;
      choose(to.key, to.kind || (item ? split(to.key).of(item) : ""));
      if (item) viewer.open(visible.indexOf(item));
      missing.hidden = !to.id || !!item;
    }
    // Leaving the viewer with Back comes here too: that address is already on the page.
    window.addEventListener("popstate", () => { if (viewer.leave()) address = location.hash; });
    window.addEventListener("hashchange", () => { if (location.hash !== address) route(); });

    page = {
      measured() {
        measuring ||= requestAnimationFrame(() => {
          measuring = 0;
          walls.forEach((list, wall) => justify(wall, list));
        });
      },
      address: item => "#" + item.collection + "/" + encodeURIComponent(item.id),
      redraw() { drawTabs(); menu(); render(); },
      showBucket(id) { bucket = id; drawTabs(); choose("historical"); },
      arrange() { listing = !listing; render(); },
      arranging: () => listing
    };

    // ?road=CSX&type=Hopper&q=2738 opens the rolling stock with those filters.
    const query = new URLSearchParams(location.search);
    if (["road", "type", "q"].some(name => query.get(name))) {
      choose("rolling-stock", query.get("type") || "");
      facet.value = query.get("road") || "";
      if (facet.selectedIndex < 0) facet.value = "";
      search.value = query.get("q") || "";
      render();
    } else route();
  }

  function groupMonths(items, descending) {
    const months = new Map();
    const sign = descending ? -1 : 1;
    const newest = (a, b) => sign * (a < b ? -1 : a > b ? 1 : 0);
    const keyOf = item => /^\d{4}-(0[1-9]|1[0-2])/.exec(item.date)?.[0] || "";
    for (const key of [...new Set(items.map(keyOf))].sort(newest)) {
      // A month keeps the album's order, which the owner sorts by hand. Newest first turns the days round, and the
      // photos of one day stay as they are.
      const days = [];
      for (const item of items.filter(x => keyOf(x) === key)) {
        if (days.length && days.at(-1)[0].date === item.date) days.at(-1).push(item);
        else days.push([item]);
      }
      months.set(key || "Undated", (descending ? days.reverse() : days).flat());
    }
    return months;
  }

  // The build's photos, and each video data/videos.json lists for the timeline, at its date.
  function buildMedia() {
    const list = items.filter(item => item.album === "progress");
    for (const video of items.filter(item => item.youtube && item.pages.includes("build/timeline.html"))) {
      const at = list.findIndex(item => item.date > video.date);
      list.splice(at < 0 ? list.length : at, 0, video);
    }
    return list;
  }

  function monthPhoto(item, style) {
    return '<button ' + trigger(item) + ' class="journal-photo ' + style + '">' +
      '<span class="image">' + thumb(item) + badge(item) + playMark(item) + '</span>' +
      '<span class="description"><small>' + esc(dateLabel(item.date).replace(/ \d{4}$/, "")) + '</small>' +
      '<strong>' + esc(item.title) + '</strong>' +
      (style === "cover" ? "" : '<span>' + esc(item.caption) + '</span>') +
      '</span><span class="expand">' + icon("expand") + '</span></button>';
  }

  // The month's other photos fill the height of its lead: picture only, the caption is in the viewer.
  function frames(photos) {
    const n = photos.length, cols = n < 3 ? 1 : n < 7 ? 2 : 3, odd = n % cols;
    return '<div class="frames" style="--cols:' + cols + ';--rows:' + Math.ceil(n / cols) + '">' + photos.map((item, i) =>
      '<button ' + trigger(item) + ' title="' + esc(item.title) + '" class="print"' +
      (!i && odd ? ' style="grid-column: span ' + (cols - odd + 1) + '"' : "") + '>' + thumb(item) + badge(item) + playMark(item) + '</button>').join("") + '</div>';
  }

  function tally(media) {
    const videos = media.filter(item => item.youtube).length;
    return [media.length - videos && plural(media.length - videos, "photo"), videos && plural(videos, "video")]
      .filter(Boolean).join(", ");
  }

  function chapter(key, photos) {
    const [first, ...others] = photos;
    let body;
    if (photos.some(restricted)) {
      body = photos.map(item => monthPhoto(item, "line")).join("");
    } else if (photos.length === 1) {
      body = monthPhoto(first, "solo");
    } else if (photos.length === 2) {
      body = '<div class="pair">' + photos.map(item => monthPhoto(item, "cover")).join("") + '</div>';
    } else {
      body = '<div class="chapter-spread">' + monthPhoto(first, "cover") +
        frames(others) + '</div>';
    }
    return '<section class="chapter" tabindex="-1" id="month-' + key + '">' +
      '<h2>' + dateLabel(key) + '<small>' + tally(photos) + '</small></h2>' + body + '</section>';
  }

  function timeline() {
    const nav = $(".calendar"), years = $("#years"), jump = $("#jump"), order = $("#order");
    const chapters = $("#chapters");
    let descending = true, listing = false, sections = [], active = -1;

    function select(index) {
      if (active === index || !sections[index]) return;
      years.querySelector("[aria-current]")?.removeAttribute("aria-current");
      const link = years.querySelectorAll("a")[index];
      link.setAttribute("aria-current", "date");
      // Keep the active month in view when future chapters fill the whole rail.
      if (years.scrollWidth > years.clientWidth) {
        const rect = link.getBoundingClientRect(), track = years.getBoundingClientRect();
        if (rect.left < track.left || rect.right > track.right) {
          years.scrollLeft += rect.left - track.left - (track.width - rect.width) / 2;
        }
      }
      jump.selectedIndex = index;
      active = index;
      $("#earlier").disabled = index === 0;
      $("#later").disabled = index === sections.length - 1;
    }
    function track() {
      const edge = nav.getBoundingClientRect().bottom + 36;
      const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
      let index = sections.findLastIndex(section => section.getBoundingClientRect().top <= edge);
      if (atEnd) index = sections.length - 1;
      select(Math.max(index, 0));
    }
    function go(index) {
      if (!sections[index]) return;
      sections[index].scrollIntoView({ block: "start", behavior: "instant" });
      select(index);
    }
    function render() {
      editor?.bar({ collection: "layout", arranging: listing });
      nav.hidden = listing;
      if (listing) { // the owner's list, in the album's own order
        visible = items.filter(item => item.album === "progress");
        sections = [];
        chapters.innerHTML = visible.map(indexEntry).join("");
        return;
      }
      const months = groupMonths(buildMedia(), descending);
      visible = Array.from(months.values()).flat();
      if (!visible.length) {
        nav.hidden = true;
        chapters.textContent = "No build photos yet.";
        return;
      }
      let year, group;
      active = -1;
      years.replaceChildren();
      jump.replaceChildren();
      for (const [key] of months) {
        const label = dateLabel(key);
        const y = key.split("-")[0];
        if (year !== y) {
          year = y;
          group = document.createElement("div");
          group.innerHTML = '<strong>' + year + '</strong>';
          years.append(group);
        }
        group.insertAdjacentHTML("beforeend", '<a href="#month-' + key + '" aria-label="' + label +
          '" title="' + label + '">' + label.slice(0, 3) + '</a>');
        jump.add(new Option(label, key));
      }
      chapters.innerHTML = Array.from(months, ([key, photos]) => chapter(key, photos)).join("");
      sections = Array.from(chapters.children);
      order.textContent = descending ? "Newest first" : "Oldest first";
      order.prepend(sortIcon);
      order.dataset.ascending = String(!descending);
      order.title = descending ? "Show oldest first" : "Show newest first";
      $("#earlier").setAttribute("aria-label", descending ? "Earlier month" : "Later month");
      $("#later").setAttribute("aria-label", descending ? "Later month" : "Earlier month");
      nav.hidden = false;
      track();
    }
    const sortIcon = order.querySelector("svg");
    order.onclick = () => {
      descending = !descending;
      render();
      go(0);
    };
    jump.onchange = () => go(jump.selectedIndex);
    $("#earlier").onclick = () => go(active - 1);
    $("#later").onclick = () => go(active + 1);
    window.addEventListener("scroll", track, { passive: true });
    window.addEventListener("resize", track);
    page = {
      redraw: render,
      arrange() { listing = !listing; render(); },
      arranging: () => listing
    };
    render();
    const target = sections.findIndex(section => "#" + section.id === location.hash);
    if (target >= 0) go(target);
    window.addEventListener("popstate", () => viewer.leave());
  }

  const CONFIDENCE = { verified: "Source verified", likely: "Source likely", none: "Source unknown" };
  // Under the caption: who made it, how sure the credit is, its rights, and its larger copies.
  function provenance(item) {
    const copies = [[item.full, "Full size copy"], [item.pdf, "Whole document (PDF)"]].filter(([file]) => file)
      .map(([file, label]) => '<a href="' + esc(path(file)) + '" target="_blank" rel="noopener">' + label + '</a>');
    return credit(item) + (item.collection === "historical"
      ? '<p class="confidence" data-confidence="' + esc(item.credit_confidence || "none") + '">' +
        esc(CONFIDENCE[item.credit_confidence] || CONFIDENCE.none) + '</p>' : "") +
      (item.rights ? '<p class="rights">' + esc(item.rights) + '</p>' : "") +
      (copies.length ? '<p class="rights">' + copies.join(" · ") + '</p>' : "");
  }

  function mountViewer() {
    const dialog = $("#viewer");
    const control = (name, label, mark) =>
      '<button type="button" id="' + name + '" aria-label="' + label + '" title="' + label + '">' + icon(mark) + '</button>';
    dialog.innerHTML =
      '<div class="viewer-bar">' +
        control("previous", "Previous", "left") + '<span id="position"></span>' + control("next", "Next", "right") +
        '<div id="zoom">' + control("smaller", "Zoom out", "minus") + control("fit", "Fit image", "fit") +
        control("larger", "Zoom in", "plus") + '</div>' + control("details", "Caption and credit", "info") +
        control("close", "Close", "close") +
      '</div>' +
      '<div class="stage" tabindex="0" aria-label="Image"><div class="canvas"></div></div>' +
      '<div class="notes" tabindex="0" aria-label="Image details">' +
        '<div id="metadata" aria-live="polite" aria-atomic="true"></div>' +
        '<div id="item-editor" hidden></div>' +
      '</div>' +
      '<div id="film" role="group" aria-label="Nearby items"></div>';

    const stage = $(".stage"), canvas = $(".canvas"), notes = $(".notes"), strip = $("#film");
    let current, origin, touch, drag, zoom = 1;
    const wrap = index => (index + visible.length) % visible.length;

    function scale(value, x = stage.clientWidth / 2, y = stage.clientHeight / 2) {
      const factor = Math.max(1, Math.min(8, value));
      const change = factor / zoom;
      const dx = stage.scrollLeft + x - canvas.clientWidth / 2;
      const dy = stage.scrollTop + y - canvas.clientHeight / 2;
      zoom = factor;
      // Enlarge the image itself, without scaling the empty space beside
      // a portrait or above and below a long bridge.
      const shape = ratio(visible[current]);
      const { width, height } = stage.getBoundingClientRect();
      const fitWidth = Math.min(width, height * shape);
      canvas.style.width = zoom > 1 ? Math.round(fitWidth * zoom) + "px" : "";
      canvas.style.height = zoom > 1 ? Math.round(fitWidth / shape * zoom) + "px" : "";
      stage.classList.toggle("magnified", zoom > 1);
      stage.scrollLeft = canvas.clientWidth / 2 + dx * change - x;
      stage.scrollTop = canvas.clientHeight / 2 + dy * change - y;
      $("#smaller").disabled = $("#fit").disabled = zoom === 1;
      $("#larger").disabled = zoom === 8;
    }
    function show(index) {
      const restore = dialog.open && (canvas.contains(document.activeElement) ||
        notes.contains(document.activeElement) || $("#zoom").contains(document.activeElement));
      current = wrap(index);
      const item = visible[current];
      const n = visible.length;
      canvas.classList.remove("unavailable");
      touch = drag = null;
      scale(1);
      $("#position").textContent = (current + 1) + " / " + n;
      $("#previous").disabled = $("#next").disabled = n < 2;
      $("#zoom").hidden = !!item.youtube;
      canvas.innerHTML = item.youtube
        ? '<a class="watch" target="_blank" rel="noopener noreferrer" href="' + esc(watch(item)) + '">' +
          thumb(item) + '<span>' + icon("play") + 'Watch on YouTube</span></a>'
        : '<img alt="' + esc(item.title) + '" draggable="false" src="' + esc(path(item.src)) + '">';
      const album = item.album_label;
      const name = collection(item.collection);
      const label = album && album !== name ? name + " / " + album : name;
      $("#metadata").innerHTML = '<small>' + esc(label) + '</small>' +
        '<h2 id="item-title">' + esc(item.title) + '</h2>' +
        (item.date || item.duration ? '<p class="taken">' +
          esc([dateLabel(item.date), item.duration].filter(Boolean).join(" · ")) + '</p>' : '') +
        '<p>' + esc(item.caption) + '</p>' + provenance(item);
      const form = $("#item-editor");
      form.innerHTML = editor ? editor.form(item) : "";
      form.hidden = !form.innerHTML;
      if (page.address) history.replaceState({ viewer: true }, "", page.address(item));
      notes.scrollTop = 0;
      dialog.dataset.mediaId = mediaKey(item);
      const count = Math.min(n, 9);
      const start = Math.max(0, Math.min(current - Math.floor(count / 2), n - count));
      strip.hidden = n === 1;
      strip.innerHTML = visible.slice(start, start + count).map((other, offset) =>
        '<button type="button" data-step="' + (start + offset) + '" title="' + esc(other.title) +
        '" aria-label="' + esc(other.title) + '"' + (other === item ? ' aria-current="true"' : '') +
        '>' + thumb(other) + '</button>'
      ).join("");
      if (restore) stage.focus({ preventScroll: true });
    }
    function details(open) {
      notes.hidden = !open;
      $("#details").setAttribute("aria-pressed", open);
    }
    $(".archive-body").addEventListener("click", event => {
      const button = event.target.closest("[data-media-id]");
      if (!button) return;
      const at = visible.findIndex(item => mediaKey(item) === button.dataset.mediaId);
      if (at >= 0) open(at, button);
    });
    // Opening adds a history entry with the picture's own address, so Back closes the viewer and stays on the page.
    function open(at, from = null) {
      origin = from;
      details(true);
      if (!history.state?.viewer) history.pushState({ viewer: true }, "");
      show(at);
      dialog.showModal();
      $("#close").focus({ preventScroll: true });
    }
    function close() {
      if (history.state?.viewer) history.back();
      else dialog.close();
    }
    $("#close").onclick = close;
    dialog.addEventListener("cancel", event => { event.preventDefault(); close(); });
    dialog.addEventListener("close", () => {
      canvas.replaceChildren();
      strip.replaceChildren();
      origin?.focus({ preventScroll: true });
    });
    $("#details").onclick = () => { scale(1); details(notes.hidden); };
    window.addEventListener("resize", () => {
      if (dialog.open && zoom > 1) scale(1);
    });
    $("#previous").onclick = () => show(current - 1);
    $("#next").onclick = () => show(current + 1);
    $("#larger").onclick = () => scale(zoom * 2);
    $("#smaller").onclick = () => scale(zoom / 2);
    $("#fit").onclick = () => scale(1);
    strip.onclick = event => {
      const pick = event.target.closest("button");
      if (!pick) return;
      show(Number(pick.dataset.step));
      strip.querySelector("[aria-current]").focus({ preventScroll: true });
    };
    document.addEventListener("keydown", event => {
      if (!dialog.open) return;
      if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest("input, textarea, select")) return;
      const key = event.key;
      if (key === "Escape") {
        event.preventDefault();
        close();
        return;
      }
      if (key === "ArrowLeft" || key === "ArrowRight") {
        const fromStrip = strip.contains(event.target);
        show(current + (key === "ArrowRight" ? 1 : -1));
        if (fromStrip) strip.querySelector("[aria-current]").focus({ preventScroll: true });
      } else if (key === "Enter" && event.target === stage && !visible[current].youtube) {
        scale(zoom > 1 ? 1 : 2);
      } else if (!visible[current].youtube && ["+", "=", "-", "0"].includes(key)) {
        scale(key === "0" ? 1 : key === "-" ? zoom / 2 : zoom * 2);
      } else return;
      event.preventDefault();
    });

    // Native scrolling pans a magnified photo on touch. Only a single finger
    // moving horizontally on a fitted image switches records.
    stage.addEventListener("touchstart", event => {
      touch = zoom === 1 && event.touches.length === 1 ? event.touches[0] : null;
    }, { passive: true });
    stage.addEventListener("touchend", event => {
      if (!touch) return;
      const dx = event.changedTouches[0].clientX - touch.clientX;
      const dy = event.changedTouches[0].clientY - touch.clientY;
      touch = null;
      if (Math.abs(dx) > Math.max(46, Math.abs(dy) * 1.5)) show(current + (dx < 0 ? 1 : -1));
    }, { passive: true });
    stage.addEventListener("touchcancel", () => { touch = null; });
    stage.onclick = event => {
      if (visible[current].youtube || zoom > 1 || event.pointerType === "touch") return;
      const rect = stage.getBoundingClientRect();
      scale(2, event.clientX - rect.left, event.clientY - rect.top);
    };
    stage.onpointerdown = event => {
      if (event.pointerType !== "mouse" || event.button !== 0 || zoom === 1) return;
      stage.setPointerCapture(event.pointerId);
      drag = { x: event.clientX + stage.scrollLeft, y: event.clientY + stage.scrollTop };
    };
    stage.onpointermove = event => {
      if (!drag) return;
      stage.scrollLeft = drag.x - event.clientX;
      stage.scrollTop = drag.y - event.clientY;
    };
    stage.onlostpointercapture = () => { drag = null; };
    return {
      open,
      // Back was pressed: shut, and say whether the viewer was open.
      leave() {
        const was = dialog.open && !history.state?.viewer;
        if (was) dialog.close();
        return was;
      },
      // After a save: the same picture where it is now, or shut when it has left this page.
      refresh() {
        if (!dialog.open) return;
        const at = visible.findIndex(item => mediaKey(item) === dialog.dataset.mediaId);
        if (at < 0) close();
        else show(at);
      }
    };
  }

  // The local server answers when it can save, and the public site says it is public: no editing there.
  async function startEditing() {
    const site = await HARTOps.loadSite();
    if (site.public || !window.HARTPhotosEdit || !await HARTPhotosEdit.canSave()) return;
    editor = HARTPhotosEdit.mount({
      bar: $("#editor"),
      item: key => items.find(item => mediaKey(item) === key),
      bucket: id => page.showBucket(id),
      arrange: () => page.arrange(),
      open: key => viewer.open(visible.findIndex(item => mediaKey(item) === key)),
      async saved() {
        editor.data = await load(true);
        const top = window.scrollY;
        page.redraw();
        window.scrollTo(0, top);
        viewer.refresh();
      }
    });
  }

  async function start() {
    const status = $("#load");
    status.hidden = false;
    document.querySelectorAll("[data-icon]").forEach(el =>
      el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon)));
    const back = $(".return");
    window.addEventListener("scroll", () => {
      back.hidden = window.scrollY < window.innerHeight;
    }, { passive: true });
    document.addEventListener("error", event => {
      const img = event.target;
      if (img.tagName !== "IMG" || !img.closest("#viewer, .archive-body")) return;
      img.hidden = true;
      const frame = img.closest("picture") || img.parentElement;
      frame.classList.add("unavailable");
      if (!frame.classList.contains("poster")) frame.textContent = "Image unavailable";
    }, true);
    // The local server serves the data as it is in the repository, without sizes: take them from the pictures.
    document.addEventListener("load", event => {
      const img = event.target;
      const key = img.tagName === "IMG" && img.closest(".archive-body [data-media-id]")?.dataset.mediaId;
      const item = key && items.find(x => mediaKey(x) === key);
      if (!item || item.width) return;
      item.width = img.naturalWidth;
      item.height = img.naturalHeight;
      page.measured?.();
    }, true);
    try {
      const data = await load();
      viewer = mountViewer();
      await startEditing();
      if (editor) editor.data = data;
      if (document.body.dataset.page === "build-timeline") timeline();
      else gallery();
      status.hidden = true;
    } catch (error) {
      console.error(error);
      document.querySelectorAll(".photo-records").forEach(el => el.removeAttribute("hidden"));
      status.textContent = "Couldn’t load the photos. ";
      const retry = document.createElement("a");
      retry.href = location.href;
      retry.textContent = "Try again";
      status.append(retry);
    }
  }

  document.addEventListener("DOMContentLoaded", start);

  window.HARTPhotos = {
    start,
    lib: { recent, dateLabel, groupMonths, opening, parseAddress, provenance, tile, tally, load: () => load().then(() => items) }
  };
})();
