// Session paperwork: crew sheets, YM-01, DS-01, station maps, TT-23, colors, EQ-01, spot sheets.
// Every page is a thin HTML shell that calls HARTCrew.page(kind, id); the content lives in data/crew.json.
// The build draws each page's no-JavaScript copy with this file (scripts/build_static.js); test: tests/crew_pages_test.js.
(function () {
  "use strict";
  let data = null;
  let site = null;
  // True while the build draws the no-JavaScript copy: the same markup, less the controls that need a script.
  const still = !!window.HARTStatic;

  const esc = HARTOps.esc;
  const u = (rel) => HARTOps.base() + rel;
  const join = (items, fn, sep = "") => (items || []).map(fn).join(sep);

  // The archive pages (crew/maps/archive/) keep the earlier hand-drawn maps and link only among themselves.
  let archive = false;

  const mapHref = (id) => u(`crew/maps/${archive ? "archive/" : ""}${id}/index.html`);
  const sheetSrc = (file) => u(`crew/maps/generated-sheets/${file}.svg`);
  // Thumbnail for a map card: the generated sheet, or the hand-drawn picture in the archive.
  const mapThumb = (m) => (archive || !m.sheets || !m.sheets.length ? u(m.img) : sheetSrc(m.sheets[0]));
  const spotHref = (id) => `${u("crew/industries/index.html")}#${id}`;
  const colorById = (id) => (data.colors || []).find((c) => c.id === id);
  const mapById = (id) => (data.maps || []).find((m) => m.id === id);

  // A map's lede. The ten map pages carry the same text; crew_pages_test.js compares them.
  function mapLede(m, archive) {
    if (archive) return `${m.what} This is the earlier drawing, kept for reference; at the layout use the current ${m.title} map.`;
    const n = (m.switches || []).map((s) => String(s.n)).sort((a, b) => a - b);
    const sw = n.length < 2 ? n.join("") : n.slice(0, -1).join(", ") + " and " + n[n.length - 1];
    return (m.now || m.what) + (sw ? ` A crew lines a route by the switch numbers on it (${sw}) and the track names.` : "");
  }

  function pubLine(o) {
    const bits = [];
    if (o.pub) bits.push(`Publication ${o.pub}`);
    if (o.revision) bits.push(`Revision ${o.revision}`);
    if (o.effective) bits.push(`Effective ${o.effective}`);
    return bits.join(" · ");
  }

  // —— Shared HTML pieces ——
  // The chip's ink, or black or white when its own is under 4.5:1 on the chip (white on pure red is 4.0:1).
  function inkFor(c) {
    const lum = (hex) => {
      const m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(hex || "");
      if (!m) return -1;
      const h = m[1].length === 3 ? m[1].replace(/./g, "$&$&") : m[1];
      const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
    if (lum(c.ink) < 0 || lum(c.hex) < 0 || ratio(c.ink, c.hex) >= 4.5) return c.ink;
    return ratio("#000", c.hex) >= ratio("#fff", c.hex) ? "#000" : "#fff";
  }

  function chip(c, opts = {}) {
    if (!c) return "";
    const cls = `cchip${opts.dim ? " is-dim" : ""}${opts.small ? " is-small" : ""}`;
    const label = opts.swatchOnly ? ` role="img" aria-label="${esc(c.label)}"` : "";
    return `<span class="${cls}" style="--chip:${esc(c.hex)};--chip-ink:${esc(inkFor(c))}"${label}>${opts.swatchOnly ? "" : esc(c.label)}</span>`;
  }

  const chips = (ids, opts) => join(ids, (id) => chip(colorById(id), opts), " ");

  // A data table: a head row, then one row per item from rowHtml. With a label, its scroller is a
  // labelled region that takes keyboard focus, so arrow keys scroll it.
  const dataTable = (cls, heads, rows, rowHtml, label) =>
    `<div class="table-wrap"${label ? ` role="region" aria-label="${esc(label)}" tabindex="0"` : ""}><table class="${cls}"><thead><tr>${join(heads, (h) => `<th>${h}</th>`)}</tr></thead>` +
    `<tbody>${join(rows, rowHtml)}</tbody></table></div>`;

  function colorTable(withSpots) {
    return dataTable("data-table color-table", ["Color", "Destination", "Train"], data.colors, (c) => {
      const dest = withSpots ? `<a href="${spotHref(c.spot)}">${esc(c.dest)}</a>` : esc(c.dest);
      return `<tr><td>${chip(c)}</td><td>${dest}</td><td>${esc(c.train)}</td></tr>`;
    });
  }

  function ttTable() {
    const tt = data.timetable;
    return (
      dataTable("data-table tt-table", tt.columns.map(esc), tt.rows,
        (r) => `<tr><td>${esc(r[0])}</td><th scope="row">${esc(r[1])}</th><td>${esc(r[2])}</td></tr>`) +
      `<p class="tt-note">${esc(tt.note)}</p>`
    );
  }

  function sourceButton(rel, label) {
    // Published docx/pptx live in ../external (not on the public site): local desk only.
    if (!rel || still || (site && site.public)) return "";
    return `<a class="btn btn-ghost" href="${esc(encodeURI(u(rel)))}">${esc(label || "Source docx")}</a>`;
  }

  const whenLive = (html) => (still ? "" : html);
  const printButton = (label) => whenLive(`<button type="button" class="btn btn-ghost" data-print>${esc(label || "Print")}</button>`);
  // A map picture: tap to zoom, or in the static copy a link to the drawing.
  const mapOpen = (src, label, img) =>
    still ? `<a class="map-open" href="${src}">${img}</a>` : `<button type="button" class="map-open" data-zoom aria-label="${label}">${img}</button>`;
  const ghostLink = (rel, label) => `<a class="btn btn-ghost" href="${u(rel)}">${label}</a>`;
  const actions = (html) => `<div class="sheet-actions no-print">${html}</div>`;
  const listItems = (items, fn = esc) => join(items, (x) => `<li>${fn(x)}</li>`);

  function wirePrint(root) {
    root.querySelectorAll("[data-print]").forEach((b) => b.addEventListener("click", () => window.print()));
  }

  // Closed <details> do not print; open the ones marked for print, then put them back.
  let printOpened = [];
  window.addEventListener("beforeprint", () => {
    printOpened = [];
    document.querySelectorAll("details[data-print-open]").forEach((d) => {
      if (!d.open) {
        d.open = true;
        printOpened.push(d);
      }
    });
  });
  window.addEventListener("afterprint", () => {
    printOpened.forEach((d) => {
      d.open = false;
    });
    printOpened = [];
  });

  // "Operations › Crew sheets ›" above the title.
  function extendCrumb(extra) {
    const crumb = document.querySelector("main .page-head .crumb ol");
    if (!crumb) return;
    (extra || []).forEach((e) => {
      crumb.insertAdjacentHTML("beforeend", `<li><a href="${esc(e.href)}">${esc(e.label)}</a></li>`);
    });
  }

  // —— Full-screen map viewer with pinch zoom ——
  let viewer = null;
  function openViewer(src, alt) {
    if (!viewer) viewer = buildViewer();
    viewer.open(src, alt);
  }

  const VIEWER_HTML =
    '<div class="zoomer-bar">' +
    '<button type="button" data-z="out" aria-label="Zoom out">−</button>' +
    '<button type="button" data-z="fit">Fit</button>' +
    '<button type="button" data-z="in" aria-label="Zoom in">+</button>' +
    '<button type="button" data-z="close" class="zoomer-close">Close</button>' +
    "</div>" +
    '<div class="zoomer-stage"><img alt=""></div>' +
    '<p class="zoomer-hint">Pinch or use + and − to zoom. <span class="rotate-hint">Turn your phone sideways for a bigger view.</span></p>';

  // The viewer zooms from 1 (the map fits the stage) to 6.
  const clampScale = (s) => Math.max(1, Math.min(6, s));

  // Zoom for the image in the scrolling stage: set(scale, cx, cy) keeps the map point under (cx, cy) in place
  // (the stage centre when they are left out).
  function stageZoom(stage, img) {
    let scale = 1;
    function set(newScale, cx, cy) {
      newScale = clampScale(newScale);
      const rect = stage.getBoundingClientRect();
      if (cx == null) cx = rect.width / 2;
      if (cy == null) cy = rect.height / 2;
      const fx = (stage.scrollLeft + cx) / (img.offsetWidth || 1);
      const fy = (stage.scrollTop + cy) / (img.offsetHeight || 1);
      scale = newScale;
      img.style.width = scale * 100 + "%";
      stage.scrollLeft = fx * img.offsetWidth - cx;
      stage.scrollTop = fy * img.offsetHeight - cy;
    }
    function reset() {
      scale = 1;
      img.style.width = "100%";
      stage.scrollTop = 0;
      stage.scrollLeft = 0;
    }
    return { set, reset, scale: () => scale };
  }

  // Pinch, double-click and ctrl+wheel on the stage.
  function wireStageGestures(stage, zoom) {
    let pinch = null;
    const dist = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    // A point on the stage, from a pointer's page position.
    const onStage = (x, y) => {
      const r = stage.getBoundingClientRect();
      return [x - r.left, y - r.top];
    };
    stage.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 2) return;
      const [cx, cy] = onStage((e.touches[0].clientX + e.touches[1].clientX) / 2, (e.touches[0].clientY + e.touches[1].clientY) / 2);
      pinch = { d: dist(e.touches), s: zoom.scale(), cx, cy };
    }, { passive: true });
    stage.addEventListener("touchmove", (e) => {
      if (pinch && e.touches.length === 2) {
        e.preventDefault();
        zoom.set(pinch.s * (dist(e.touches) / pinch.d), pinch.cx, pinch.cy);
      }
    }, { passive: false });
    stage.addEventListener("touchend", (e) => {
      if (e.touches.length < 2) pinch = null;
    });
    stage.addEventListener("dblclick", (e) => zoom.set(zoom.scale() > 1 ? 1 : 2.5, ...onStage(e.clientX, e.clientY)));
    stage.addEventListener("wheel", (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      zoom.set(zoom.scale() * (e.deltaY < 0 ? 1.15 : 1 / 1.15), ...onStage(e.clientX, e.clientY));
    }, { passive: false });
  }

  function buildViewer() {
    const el = document.createElement("div");
    el.className = "zoomer";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-label", "Map viewer");
    el.hidden = true;
    el.innerHTML = VIEWER_HTML;
    document.body.appendChild(el);
    const stage = el.querySelector(".zoomer-stage");
    const img = el.querySelector("img");
    const zoom = stageZoom(stage, img);
    let lastFocus = null;

    function close() {
      el.hidden = true;
      document.documentElement.classList.remove("zoomer-open");
      if (lastFocus) lastFocus.focus();
    }

    el.querySelector(".zoomer-bar").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const z = b.getAttribute("data-z");
      if (z === "in") zoom.set(zoom.scale() * 1.5);
      else if (z === "out") zoom.set(zoom.scale() / 1.5);
      else if (z === "fit") zoom.set(1);
      else if (z === "close") close();
    });
    wireStageGestures(stage, zoom);
    document.addEventListener("keydown", (e) => {
      if (el.hidden) return;
      HARTOps.trapTab(el, e);
      if (e.key === "Escape") close();
      if (e.key === "+" || e.key === "=") zoom.set(zoom.scale() * 1.5);
      if (e.key === "-") zoom.set(zoom.scale() / 1.5);
    });

    return {
      open(src, alt) {
        lastFocus = document.activeElement;
        img.src = src;
        img.alt = alt || "";
        el.hidden = false;
        document.documentElement.classList.add("zoomer-open");
        zoom.reset();
        el.querySelector(".zoomer-close").focus();
      },
    };
  }

  function wireZoom(root) {
    root.querySelectorAll("[data-zoom]").forEach((b) => {
      b.addEventListener("click", () => {
        const img = b.querySelector("img");
        openViewer(img.currentSrc || img.src, img.alt);
      });
    });
  }

  function mapCard(m) {
    if (!m) return "";
    return (
      `<a class="map-card" href="${mapHref(m.id)}"><img src="${esc(mapThumb(m))}" alt="" loading="lazy">` +
      `<span><strong>${esc(m.title)}</strong><small>${esc(m.pub)}</small></span></a>`
    );
  }

  const ROTATE_HINT = '<span class="rotate-hint">Turn your phone sideways for a bigger view.</span>';

  // —— Crew sheet / YM-01 / DS-01 ——
  const storageKey = (job) => `hart.crew.${job.id}.steps`;

  function readTicks(job) {
    try {
      return JSON.parse(localStorage.getItem(storageKey(job)) || "[]") || [];
    } catch (e) {
      return []; // no storage (a private window): the boxes start clear
    }
  }

  function writeTicks(job, ticks) {
    try {
      localStorage.setItem(storageKey(job), JSON.stringify(ticks));
    } catch (e) {
      return; // no storage: the ticks last until the page closes
    }
  }

  // A crew sheet's publication number spelled out once in its head: CI- is Crew Instructions.
  const pubName = (pub) => (/^CI-/.test(pub || "") ? `Crew Instructions ${pub}` : pub);

  function sheetHead(job) {
    let engine = "";
    if (job.engine) {
      const pic = job.engine.img
        ? `<img src="${esc(u(job.engine.img))}" alt="${esc(job.engine.label)}" width="160" height="45">`
        : '<span class="engine-none" aria-hidden="true">?</span>';
      engine = `<div class="sheet-engine">${pic}<span><small>Engine</small>${esc(job.engine.label)}</span></div>`;
    }
    return (
      `<div class="sheet-id"><p class="sheet-code">${esc(job.code)}</p>` +
      `<div><h1>${esc(job.name)}</h1><p class="sheet-pub">${esc(pubName(job.pub))} · Revision ${esc(job.revision)}` +
      ` <span class="sheet-eff">· Effective ${esc(job.effective)}</span></p></div></div>` +
      engine
    );
  }

  function stepsSection(job) {
    const ticks = still ? [] : readTicks(job);
    // The static copy's boxes are disabled until the script redraws them, so no tick is made that the redraw drops.
    return (
      '<section class="sheet-sec" aria-labelledby="steps-h"><div class="sec-head"><h2 id="steps-h">Crew steps</h2>' +
      whenLive('<button type="button" class="link-btn no-print" data-reset>Clear ticks</button>') + '</div><ol class="steps">' +
      join(job.steps, (s, i) =>
        `<li><label><input type="checkbox" class="no-print" data-step="${i}"${still ? " data-static disabled" : ticks[i] ? " checked" : ""}><span>${esc(s)}</span></label></li>`) +
      "</ol></section>"
    );
  }

  function rowsSection(title, rows, id) {
    return (
      `<section class="sheet-sec"><h2 id="${id}">${esc(title)}</h2><ol class="seq">` +
      join(rows, (r) =>
        `<li><span class="seq-n">${esc(r.n)}</span><div><p class="seq-train">${esc(r.train)}</p>` +
        `<p class="seq-action">${esc(r.action)}</p>` +
        (r.colors ? `<p class="seq-chips">${chips(r.colors, { small: true })}</p>` : "") +
        "</div></li>") +
      "</ol></section>"
    );
  }

  // The job's colors: every color when the job has them all, else every color with the job's own bright.
  function colorsSection(job) {
    const mine = job.colors || [];
    const all = mine.length >= data.colors.length;
    // every color in the job's order, then its rows with no id or spot (YM-01's NONE)
    const shown = all ? mine.map(colorById).concat(job.legend_extra || []) : data.colors;
    return (
      `<section class="sheet-sec sheet-colors" aria-labelledby="colors-h"><h2 id="colors-h">${all ? "Destinations" : "Your colors"}</h2>` +
      (all ? "" : '<p class="muted small">Your blocks are bright; the rest are dimmed.</p>') +
      '<ul class="cc-list">' +
      join(shown, (c) => {
        const on = !c.id || mine.includes(c.id);
        const dest = c.spot ? `<a href="${spotHref(c.spot)}">${esc(c.dest)}</a>` : `<strong>${esc(c.dest)}</strong>`;
        return `<li class="${on ? "is-mine" : "is-other"}">${chip(c, { dim: !on })}${dest}<small>${esc(c.train)}</small></li>`;
      }) +
      "</ul></section>"
    );
  }

  function talkSection(job) {
    return (
      '<section class="sheet-sec no-print" aria-labelledby="talk-h"><h2 id="talk-h">Who you talk to</h2><dl class="talk">' +
      join(job.talk, (t) => `<dt>${esc(t.who)}</dt><dd>${esc(t.why)}</dd>`) +
      "</dl>" +
      join(job.links, (l) => `<p class="small"><a href="${u(l.href)}">${esc(l.label)}</a></p>`) +
      "</section>"
    );
  }

  function prioritySection(job) {
    return (
      '<section class="sheet-sec" aria-labelledby="prio-h"><h2 id="prio-h">Priority</h2><ol class="prio-strip">' +
      listItems(job.priority, (p) => `<span>${esc(p)}</span>`) +
      '</ol><p class="muted small">When moves conflict, the train further left goes first.</p></section>'
    );
  }

  function whereSection(job) {
    return (
      '<section class="sheet-sec no-print" aria-labelledby="where-h"><h2 id="where-h">Where you work</h2><div class="map-cards">' +
      join(job.maps, (id) => mapCard(mapById(id))) +
      `</div><p class="small"><a href="${u("crew/maps/index.html")}">All station maps</a></p></section>`
    );
  }

  // The back of the printed card: TT-23 beside the subdivision diagram.
  function timetableBack(job) {
    return (
      `<details class="sheet-more print-back" data-print-open${job.ttOpen ? " open" : ""}>` +
      "<summary>Route 23 timetable (TT-23)</summary>" +
      `<div class="back-page"><figure class="back-map print-only"><img src="${esc(u("assets/maps/station_map_diagram_only.png"))}"` +
      ` alt="Subdivision diagram"></figure><div>${ttTable()}` +
      `<p class="small no-print"><a href="${u("crew/tt23/index.html")}">Full timetable page</a></p></div></div></details>`
    );
  }

  // The jump row under the summary: one link per section this job's sheet has (ids on the h2s above).
  function sheetJump(job) {
    const links = [];
    if (job.priority) links.push(["prio-h", "Priority"]);
    if (job.steps) links.push(["steps-h", "Steps"]);
    if (job.sequence) links.push(["sequence-h", "Sequence"]);
    if (job.lineup) links.push(["lineup-h", "Train lineup"]);
    links.push(["colors-h", "Colors"]);
    if (job.maps && job.maps.length) links.push(["where-h", "Maps"]);
    if (job.talk && job.talk.length) links.push(["talk-h", "Talk"]);
    return links.length < 3 ? "" :
      '<nav class="jump no-print" aria-label="On this page"><ul>' +
      join(links, (l) => `<li><a href="#${l[0]}">${l[1]}</a></li>`) + "</ul></nav>";
  }

  // A crew sheet's body: each section the job has data for, in the order the printed card has them.
  function sheetBody(job) {
    return (
      `<p class="sheet-summary">${esc(job.summary)}</p>` + sheetJump(job) +
      (job.priority ? prioritySection(job) : "") +
      (job.steps ? stepsSection(job) : "") +
      (job.sequence ? rowsSection("Sequence", job.sequence, "sequence-h") : "") +
      (job.lineup ? rowsSection("Train lineup", job.lineup, "lineup-h") : "") +
      colorsSection(job) +
      (job.maps && job.maps.length ? whereSection(job) : "") +
      (job.talk && job.talk.length ? talkSection(job) : "") +
      timetableBack(job) +
      `<details class="sheet-more no-print"><summary>All destinations</summary>${colorTable(true)}</details>` +
      actions(printButton("Print 5×8 card") + sourceButton(job.source) +
        ghostLink("crew/index.html", "All sheets") + ghostLink("briefing/index.html", "Primer"))
    );
  }

  function renderSheet(job) {
    const root = document.getElementById("crew-root");
    document.title = `${job.code} ${job.name} — HART`;
    document.getElementById("sheet-head").innerHTML = sheetHead(job);
    root.innerHTML = sheetBody(job);
    wireTicks(root, job);
    wirePrint(root);
  }

  // The step boxes keep their ticks per job in this browser; Clear ticks empties them.
  function wireTicks(root, job) {
    root.querySelectorAll("[data-step]").forEach((box) => {
      box.addEventListener("change", () => {
        const t = readTicks(job);
        t[Number(box.getAttribute("data-step"))] = box.checked;
        writeTicks(job, t);
      });
    });
    const reset = root.querySelector("[data-reset]");
    if (reset) {
      reset.addEventListener("click", () => {
        writeTicks(job, []);
        root.querySelectorAll("[data-step]").forEach((b) => {
          b.checked = false;
        });
      });
    }
  }

  // One generated sheet (docs/ops/stations, published under crew/maps/generated-sheets/), tap to zoom.
  function sheetFigure(id, withTitle) {
    const info = (data.sheets || {})[id];
    if (!info) throw new Error(`No sheet ${id}`);
    const [title, what] = info;
    const src = esc(sheetSrc(id));
    return (
      `<figure class="map-figure">${withTitle ? `<h2 class="sub-h" id="sheet-${esc(id)}">${esc(title)}</h2>` : ""}` +
      mapOpen(src, `Open ${esc(title)} map full screen`,
        `<img src="${src}" alt="${esc(`${title} station map, ${what.charAt(0).toLowerCase()}${what.slice(1)}`)}" width="1056" height="816">`) +
      `<figcaption class="no-print">${esc(`${title}: ${what}`)}. ${whenLive("Tap the map to zoom. ")}<a href="${src}">Open the drawing full size</a>. ${ROTATE_HINT}</figcaption></figure>`
    );
  }

  // —— Station map page ——
  function mapTracks(m) {
    return (
      '<section class="sheet-sec no-print"><h2 id="tracks-h">Tracks</h2>' +
      dataTable("data-table", ["Track", "What is there", "Color"], m.tracks, (t) => {
        let purpose = esc(t.purpose);
        if (t.spots) {
          const links = join(t.spots, (s) => {
            const label = t.spots.length > 1 ? `Spot sheet: ${spotName(s)}` : "Spot sheet";
            return `<a href="${spotHref(s)}">${esc(label)}</a>`;
          }, " · ");
          purpose += `<br><span class="small">${links}</span>`;
        }
        if (t.map) purpose += `<br><a class="small" href="${mapHref(t.map)}">${esc(mapById(t.map).title)} map</a>`;
        return `<tr><th scope="row">${esc(t.track)}</th><td>${purpose}</td><td>${chips(t.colors, { small: true })}</td></tr>`;
      }) +
      "</section>"
    );
  }

  function mapSwitches(m) {
    return (
      '<section class="sheet-sec no-print"><h2>Switches</h2>' +
      dataTable("data-table", ["No.", "What it does"], m.switches,
        (s) => `<tr><th scope="row"><span class="sw-badge">${esc(s.n)}</span></th><td>${esc(s.what)}</td></tr>`) +
      "</section>"
    );
  }

  // The jump row on a current map with two drawings: one link per drawing, then Tracks and Connects to.
  function mapJump(m) {
    if (archive || !m.sheets || m.sheets.length < 2) return "";
    const links = m.sheets.map((id) => [`sheet-${id}`, data.sheets[id][0]]).concat([["tracks-h", "Tracks"], ["connects-h", "Connects to"]]);
    return '<nav class="jump no-print" aria-label="On this page"><ul>' +
      join(links, (l) => `<li><a href="#${esc(l[0])}">${esc(l[1])}</a></li>`) + "</ul></nav>";
  }

  function renderMap(m) {
    const root = document.getElementById("crew-root");
    document.title = `${archive ? "Archive: " : ""}${m.title} station map — HART`;
    document.getElementById("page-title").textContent = m.title;
    // A current map is drawn from the system schematic, so it carries the schematic's revision and date.
    const sc = data.schematic;
    // a crew.json without the schematic's fields (a stale copy) keeps the line the page was published with
    if (archive || (sc.revision && sc.effective))
      document.getElementById("page-pub").textContent = pubLine(archive ? m : { pub: m.pub, revision: sc.revision, effective: sc.effective });
    document.getElementById("page-lede").textContent = mapLede(m, archive);

    const toggle = still || !m.rotated ? "" :
      '<div class="seg no-print" role="group" aria-label="Map orientation">' +
      `<button type="button" aria-pressed="true" data-src="${esc(u(m.img))}">Standard</button>` +
      `<button type="button" aria-pressed="false" data-src="${esc(u(m.rotated))}">Rotated (desk view)</button></div>`;
    const connects =
      `<section class="sheet-sec no-print"><h2 id="connects-h">Connects to</h2><div class="map-cards">${join(m.connects, (id) => mapCard(mapById(id)))}</div></section>`;
    const figures = archive
      ? '<figure class="map-figure">' +
        mapOpen(esc(u(m.img)), `Open ${esc(m.title)} map full screen`, `<img src="${esc(u(m.img))}" alt="${esc(m.alt)}" width="1600" height="1000">`) +
        `<figcaption class="no-print">${whenLive("Tap the map to zoom. ")}${ROTATE_HINT}</figcaption></figure>`
      : join(m.sheets, (id) => sheetFigure(id, m.sheets.length > 1));
    const note = !archive ? "" :
      `<p class="muted small no-print">Earlier hand-drawn map with the old switch numbers. <a href="${u(`crew/maps/${m.id}/index.html`)}">Current ${esc(m.title)} map</a></p>`;

    root.innerHTML =
      mapJump(m) + note + toggle + figures + mapTracks(m) + (archive ? mapSwitches(m) : "") + connects +
      actions((archive ? printButton("Print map (8×5)") + sourceButton(m.source) : "") +
        ghostLink(archive ? "crew/maps/archive/index.html" : "crew/maps/index.html", "All maps") +
        ghostLink("crew/index.html", "Crew sheets"));

    root.querySelectorAll(".seg button").forEach((b) => {
      b.addEventListener("click", () => {
        root.querySelectorAll(".seg button").forEach((o) => {
          o.setAttribute("aria-pressed", o === b ? "true" : "false");
        });
        root.querySelector(".map-figure img").src = b.getAttribute("data-src");
      });
    });
    wireZoom(root);
    wirePrint(root);
  }

  function spotName(id) {
    const hit = (data.spotsheet.industries || []).concat(data.spotsheet.offline || []).find((i) => i.id === id);
    return hit ? hit.name : id;
  }

  // One entry of a map list: a picture, a title, a small line and a description. The built data's img_webp is a WebP copy.
  const withWebp = (tag, webp) => (webp ? `<picture><source srcset="${esc(u(webp))}" type="image/webp">${tag}</picture>` : tag);
  const mapListItem = (href, img, title, small, what, webp) =>
    `<li><a href="${href}">${withWebp(`<img src="${esc(img)}" alt="" loading="lazy" decoding="async">`, webp)}` +
    `<span><strong>${esc(title)}</strong><small>${esc(small)}</small><em>${esc(what)}</em></span></a></li>`;

  function renderMapsIndex() {
    const root = document.getElementById("crew-root");
    if (archive) return renderMapsArchive(root);
    const sc = data.schematic;
    const levels = join(data.levels, (id) =>
      `<li><a href="${esc(sheetSrc(id))}"><img src="${esc(sheetSrc(id))}" alt="" loading="lazy" width="1056" height="816">` +
      `<span><strong>${esc(data.sheets[id][0])}</strong><em>${esc(data.sheets[id][1])}</em></span></a></li>`);
    const revision = sc.revision ? ` Revision ${sc.revision}${sc.effective ? ` · Effective ${sc.effective}` : ""}.` : "";
    root.innerHTML =
      '<section class="maps-index">' +
      '<figure class="key-map">' +
      mapOpen(esc(u(sc.svg)), "Open the system schematic full screen", `<img src="${esc(u(sc.svg))}" alt="${esc(sc.alt)}" width="1056" height="816">`) +
      `<figcaption>${esc(sc.caption + revision)} <a href="${esc(u(sc.pdf))}">PDF to print</a>.${whenLive(' <span class="no-print">Tap to zoom.</span>')}</figcaption></figure>` +
      '<div><h2 class="sub-h">Station maps</h2><ul class="map-list">' +
      join(data.maps, (m) => mapListItem(mapHref(m.id), mapThumb(m), m.title, m.pub + (sc.revision ? ` · Rev ${sc.revision}` : ""), m.now || m.what)) +
      "</ul>" +
      `<h2 class="sub-h">Levels</h2><ul class="map-list">${levels}</ul>` +
      `<p class="small">The earlier hand-drawn maps, with the old switch numbers, are in the <a href="${u("crew/maps/archive/index.html")}">archive</a>.</p></div></section>` +
      actions(ghostLink("crew/index.html", "Crew sheets"));
    wireZoom(root);
  }

  function renderMapsArchive(root) {
    const o = data.overview;
    root.innerHTML =
      '<section class="maps-index">' +
      '<figure class="key-map">' +
      mapOpen(esc(u(o.img)), "Open the subdivision diagram full screen", withWebp(`<img src="${esc(u(o.img))}" alt="${esc(o.alt)}">`, o.img_webp)) +
      `<figcaption><strong>${esc(o.title)}</strong> · ${esc(pubLine(o))}<br>${esc(o.what)}` +
      whenLive(' <span class="no-print">Tap to zoom.</span>') + '</figcaption></figure><div><h2 class="sub-h">Station maps</h2><ul class="map-list">' +
      join(data.maps, (m) => mapListItem(mapHref(m.id), u(m.img), m.title, m.pub + (m.revision ? ` · Rev ${m.revision}` : ""), m.what, m.img_webp)) +
      "</ul></div></section>" +
      actions(sourceButton(o.source, "SM-01 source docx") + ghostLink("crew/maps/index.html", "Current station maps"));
    wireZoom(root);
  }

  // —— Reference pages ——
  function renderColors() {
    const root = document.getElementById("crew-root");
    const industry = (id) => data.spotsheet.industries.find((i) => i.id === id).name;
    const card = (n, label) => `<button type="button" class="customer" data-customer="${esc(n)}">${esc(label)}</button>`;
    const name = (n) => (still || !data.customers[n] ? esc(n) : card(n, n));
    const group = (g, title) =>
      `<section class="sheet-sec"><h2>${esc(title)}</h2><ul class="cc-list cc-big">` +
      join(data.colors.filter((c) => c.group === g),
        (c) => `<li>${chip(c)}${still ? `<a href="${spotHref(c.spot)}">${esc(c.dest)}</a>` : card(industry(c.spot), c.dest)}<small>${esc(c.train)}</small></li>`) +
      "</ul></section>";
    const names = (title, items) => `<div><h4>${title}</h4><ul>${listItems(items, name)}</ul></div>`;
    const offsite = (c) => {
      const o = data.spotsheet.offline.find((y) => y.id === c.spot);
      const yard = still
        ? `<a href="${spotHref(c.spot)}">${esc(c.dest)}</a>`
        : `<button type="button" class="customer" data-yard="${esc(c.spot)}">${esc(c.dest)}</button>`;
      return `<div class="offsite" id="${esc(c.id)}"><h3>${chip(c)} ${yard} <small>${esc(c.train)}</small></h3>` +
        `<div class="offsite-lists">${names("Ship to the island", o.inbound)}${names("Receive from the island", o.outbound)}` +
        `${names("Passing through: from", o.through_in)}${names("Passing through: to", o.through_out)}</div></div>`;
    };
    // An interchange yard's card: what the real yard was, and the jobs that work it here.
    const yardCard = (id) => {
      const o = data.spotsheet.offline.find((y) => y.id === id);
      return `<div class="customer-info"><h2 id="customer-name">${esc(o.name)}</h2><p class="customer-place">${esc(o.tag)}</p>` +
        story({ about: o.story }) + `<h3>In a session</h3><ul class="yard-list">${listItems(o.jobs)}</ul>` +
        `<p><a href="${spotHref(o.id)}">Spot sheet</a></p></div>`;
    };
    root.innerHTML =
      group("island", "Local industries") +
      `<section class="sheet-sec"><h2>Interchange</h2>` +
      `<p>Blue and orange cover everything beyond the island. These are the customers behind each color, and the ones whose cars only pass through the interchange.</p>` +
      join(data.colors.filter((c) => c.group === "interchange"), offsite) + "</section>" +
      actions(printButton() + ghostLink("crew/index.html", "Crew sheets"));
    wirePrint(root);
    if (!still) wireCustomers(root, yardCard);
  }

  // A customer's card: its waybill as the CC/WB form prints it, what it ships and receives, and the company.
  function waybill(name, c, b) {
    const ships = b.way === "ships";
    const row = (k, v) => `<tr><th scope="row">${k}</th><td>${esc(v)}</td></tr>`;
    const bar = data.colors.find((x) => x.id === b.color);
    return `<div class="wb" style="--bar:${esc(bar.hex)}"><div class="wb-top">` +
      (c.logo ? `<img src="${esc(u(`assets/logos/customers/${c.logo}.png`))}" alt="${esc(name)} logo">` : `<b>${esc(name.replace(/ \(.*/, ""))}</b>`) +
      `<strong>${ships ? "EMPTY" : "FREIGHT"}</strong></div>` +
      `<p class="wb-to"><b>TO:</b> <span class="wb-code">${esc(b.to)}</span><br><b>STATION:</b> ${esc(b.station)}<br><b>TRACK / SPOT:</b> ${esc(b.spot)}</p>` +
      `<table>${ships
        ? row("ASSIGNMENT", "Empty car to load") + row("CAR TYPE", b.car) + row("LOADS", b.load) + row("SHIPMENT", `${b.station} to ${b.other}`)
        : row("CONTENTS", b.load) + row("CAR TYPE", b.car) + row("FROM", b.from) + row("FROM STA.", b.other)}</table>` +
      `<p class="wb-ship">${esc(b.code)}</p><p class="wb-form">Form HART-CCWB-001</p></div>`;
  }

  function wireCustomers(root, yardCard) {
    const dlg = document.createElement("dialog");
    dlg.className = "customer-card";
    dlg.addEventListener("click", (e) => { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); });
    const close = `<button type="button" class="customer-close" data-close aria-label="Close">×</button>`;
    const party = (b) => b.other.replace(/, [^()]*$/, ""); // an island industry without its track
    const show = (name, n) => {
      const c = data.customers[name];
      const local = data.spotsheet.industries.find((i) => i.name === name);
      const [, short, place] = /^(.*?)(?: \((.*)\))?$/.exec(name);
      const item = (b, i) => `<li><button type="button" data-bill="${i}" aria-pressed="${i === n}"><b>${esc(b.load)}</b> ` +
        `<span>${b.way === "ships" ? "to" : "from"} ${esc(party(b))}</span></button></li>`;
      const list = (way, title) => {
        const same = (b) => c.bills.findIndex((x) => x.way === b.way && x.load === b.load && party(x) === party(b));
        const rows = c.bills.map((b, i) => (b.way === way && same(b) === i ? item(b, i) : "")).join("");
        return rows && `<h3>${title}</h3><ul class="bills">${rows}</ul>`;
      };
      dlg.innerHTML = `${close}<div class="customer-info"><h2 id="customer-name">${esc(short)}</h2>${place || local ? `<p class="customer-place">${esc(place || "Neville Island")}</p>` : ""}` +
        story(c) +
        list("ships", "Ships") + list("receives", "Receives") +
        (local ? `<p><a href="${spotHref(local.id)}">Where to spot its cars</a></p>` : "") + `</div>${waybill(name, c, c.bills[n])}`;
      dlg.querySelectorAll("[data-bill]").forEach((b) => b.addEventListener("click", () => {
        show(name, Number(b.dataset.bill));
        dlg.querySelector(`[data-bill="${b.dataset.bill}"]`).focus();
        dlg.querySelector(".wb").scrollIntoView({ block: "nearest" });
      }));
    };
    root.addEventListener("click", (e) => {
      const b = e.target.closest("[data-customer], [data-yard]");
      if (!b) return;
      dlg.setAttribute("aria-labelledby", "customer-name");
      root.append(dlg);
      dlg.classList.toggle("yard-card", Boolean(b.dataset.yard));
      if (b.dataset.yard) dlg.innerHTML = close + yardCard(b.dataset.yard);
      else show(b.dataset.customer, 0);
      dlg.showModal();
    });
  }

  function renderTT23() {
    const root = document.getElementById("crew-root");
    const tt = data.timetable;
    document.getElementById("page-pub").textContent = pubLine(tt);
    root.innerHTML =
      `<p class="tt-sub">${esc(tt.subtitle)}</p>` +
      `<div class="tt-layout"><div>${ttTable()}</div>` +
      `<section class="sheet-sec"><h2>Special instructions</h2><ol>${listItems(tt.instructions)}` +
      `</ol><p class="muted small">${esc(tt.bulletin)}</p>` +
      `<p class="small no-print">Where the stations are: <a href="${u("crew/maps/index.html")}">subdivision diagram and station maps</a>.</p></section></div>` +
      actions(printButton() + sourceButton(tt.source, "Source pptx") +
        ghostLink("crew/dispatcher/index.html", "Dispatcher train list") + ghostLink("crew/index.html", "Crew sheets"));
    wirePrint(root);
  }

  // A scale rule; "PASS — ..." and "REJECTED — ..." lead with the verdict as a badge.
  function ruleItem(i) {
    const m = /^(PASS|REJECTED) — (.*)$/.exec(i);
    if (m) return `<li><strong class="verdict verdict-${m[1].toLowerCase()}">${m[1]}</strong> ${esc(m[2])}</li>`;
    return `<li>${esc(i)}</li>`;
  }

  function renderScale() {
    const root = document.getElementById("crew-root");
    const s = data.scale;
    document.getElementById("page-pub").textContent = pubLine(s);
    root.innerHTML =
      `<p class="sheet-summary">${esc(s.summary)}</p>` +
      join(s.sections, (sec) =>
        `<section class="sheet-sec"><h2>${esc(sec.heading)}</h2>` +
        join(sec.parts, (p) => {
          const tag = p.ordered ? "ol" : "ul";
          return `<h3>${esc(p.h)}</h3><${tag} class="rule-list">${join(p.items, ruleItem)}</${tag}>`;
        }) +
        "</section>") +
      actions(printButton() + sourceButton(s.source) +
        ghostLink("crew/ck1/index.html", "CK1 crew sheet") + ghostLink("crew/index.html", "Crew sheets"));
    wirePrint(root);
  }

  // A company's story, a blank line between paragraphs, and what became of it, with a link if it is in business.
  function story(c) {
    return (c.about ? join(c.about.split("\n\n"), (p) => `<p>${esc(p)}</p>`) : "") +
      (c.today ? `<p><strong>Today:</strong> ${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.today)}</a>` : esc(c.today)}.</p>` : "");
  }

  // For a plant that was part of Pittsburgh Coke & Chemical: its branch on the Plants page and the full history.
  function historyLinks(i) {
    const link = (path, text) => `<a href="${u(path)}">${text}</a>`;
    return i.plants_lane
      ? `<p><strong>More:</strong> ${link(`plants/index.html#lane-${esc(i.plants_lane)}`, "who ran this plant")} · ` +
        `${link("library/neville-island-coke-cement-chemical-history.html", "Pittsburgh Coke &amp; Chemical and the island plants")}</p>`
      : "";
  }

  // —— Spot sheets (EQ-01) ——
  function industryHtml(i, where) {
    const head = i.trackHead || ["Spot", "Track", "Cars", "In", "Out"];
    return (
      `<section class="panel spot-sheet" id="${esc(i.id)}"><div class="spot-head">${chip(colorById(i.color))}` +
      `<h2>${esc(i.name)}</h2></div><p class="spot-meta">Track ${esc(i.track)} · ${where(i)}` +
      ` · Served by ${esc(i.served)}</p>` +
      // The company's story (industries.csv, else customers.csv), open under the header; off the printed card.
      `<details class="spot-history no-print" open><summary>About the company</summary>${story({ ...data.customers[i.name], ...(i.story && { about: i.story }) })}${historyLinks(i)}</details>` +
      `<p class="spot-traffic"><strong>Traffic:</strong> ${esc(i.traffic)}</p>` +
      `<h3>${i.trackHead ? "Tracks" : "Tracks &amp; spots"}</h3>` +
      dataTable("data-table", head.map(esc), i.spots,
        (r) => `<tr>${join(r, (c, ci) => (ci === 0 ? `<th scope="row">${esc(c)}</th>` : `<td>${esc(c)}</td>`))}</tr>`,
        `${i.name} tracks`) +
      (i.spotNote ? `<p class="small muted">${esc(i.spotNote)}</p>` : "") +
      "</section>"
    );
  }

  function renderIndustries() {
    const root = document.getElementById("crew-root");
    const sh = data.spotsheet;
    const jump =
      '<nav class="jump no-print" aria-label="Jump to"><ul>' +
      join(sh.industries.concat(sh.offline),
        (i) => `<li><a href="#${esc(i.id)}">${chip(colorById(i.color), { small: true, swatchOnly: true })}${esc(i.name)}</a></li>`) +
      join(sh.desk, (d) => `<li><a href="#${esc(d.id)}">${esc(d.name)}</a></li>`) +
      "</ul></nav>";

    const where = (i) => {
      const m = mapById(i.map);
      return m ? `<a href="${mapHref(m.id)}">${esc(m.title)} map</a>` : "";
    };
    const list = (label, items, ordered) => {
      const tag = ordered ? "ol" : "ul";
      return `<h3>${esc(label)}</h3><${tag}>${listItems(items)}</${tag}>`;
    };
    const paragraphs = (ps) => join(ps, (p) => `<p>${esc(p)}</p>`);

    const off = join(sh.offline, (o) =>
      `<section class="panel spot-sheet" id="${esc(o.id)}"><div class="spot-head">${chip(colorById(o.color))}` +
      `<h2>${esc(o.name)}</h2></div><p class="spot-meta">${esc(o.tag)} · ${where(o)}</p>` +
      paragraphs(o.about) +
      `<div class="two-col"><div>${list(o.inLabel, o.inbound)}</div><div>${list(o.outLabel, o.outbound)}</div></div>` +
      `${list("Jobs", o.jobs)}</section>`);

    const desk = join(sh.desk, (d) =>
      `<section class="panel spot-sheet" id="${esc(d.id)}"><h2>${esc(d.name)}</h2><p class="spot-meta">${esc(d.tag)}` +
      `${d.map ? ` · ${where(d)}` : ""}</p>` +
      paragraphs(d.about) +
      join(d.lists, (l) => list(l.label, l.items, l.ordered)) +
      "</section>");

    root.innerHTML =
      `<p class="sheet-summary">${esc(sh.summary)}</p>${jump}` +
      `<h2 class="sub-h">On the island</h2>${join(sh.industries, (i) => industryHtml(i, where))}` +
      `<h2 class="sub-h">Interchange</h2>${off}` +
      `<h2 class="sub-h">Yard and desk notes</h2>${desk}` +
      actions(printButton() + sourceButton(sh.source) +
        ghostLink("briefing/index.html#industries", "Industries") + ghostLink("crew/index.html", "Crew sheets"));
    wirePrint(root);
    // Re-apply the hash now that the anchors exist.
    if (location.hash) {
      const t = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (t) t.scrollIntoView();
    }
  }

  // The publications shelf links here with #print: wait for the images, then open the print dialog.
  function printWhenReady() {
    const imgs = Array.from(document.querySelectorAll("#crew-root img"));
    Promise.all(imgs.map((img) => {
      img.loading = "eager";
      return img.complete ? null : new Promise((res) => {
        img.addEventListener("load", res);
        img.addEventListener("error", res);
      });
    })).then(() => {
      try {
        history.replaceState(null, "", location.pathname + location.search);
      } catch (e) {
        console.warn("crew: the #print stays in the address bar", e); // a file:// page may refuse it
      }
      setTimeout(() => window.print(), 150);
    });
  }

  // The page kinds; a page's id in the nav is "crew-" and its kind.
  const KINDS = ["sheet", "map", "maps", "colors", "tt23", "scale", "industries"];
  const RENDER = { maps: renderMapsIndex, colors: renderColors, tt23: renderTT23, scale: renderScale, industries: renderIndustries };

  function crumbsFor(kind) {
    const crumbs = [{ href: u("crew/index.html"), label: "Crew sheets" }];
    if (kind === "map") crumbs.push({ href: u("crew/maps/index.html"), label: "Station maps" });
    if (kind === "map" && archive) crumbs.push({ href: u("crew/maps/archive/index.html"), label: "Archive" });
    if (kind === "maps" && archive) crumbs.push({ href: u("crew/maps/index.html"), label: "Station maps" });
    return crumbs;
  }

  async function page(kind, id) {
    if (/-archive$/.test(kind)) {
      archive = true;
      kind = kind.replace(/-archive$/, "");
    }
    const root = document.getElementById("crew-root");
    try {
      if (!KINDS.includes(kind)) throw new Error(`No crew page kind ${kind}`);
      site = await HARTOps.mountChrome(`crew-${kind}`);
      extendCrumb(crumbsFor(kind));
      data = await HARTOps.loadJson("data/crew.json");
      // From here the page script draws the root; a render error shows the error box, not the static copy.
      if (root && root.removeAttribute) root.removeAttribute("data-static");
      if (kind === "sheet") {
        const job = (data.jobs || []).find((j) => j.id === id);
        if (!job) throw new Error(`No job ${id}`);
        renderSheet(job);
      } else if (kind === "map") {
        const m = mapById(id);
        if (!m) throw new Error(`No map ${id}`);
        renderMap(m);
      } else RENDER[kind]();
      if (location.hash === "#print") printWhenReady();
    } catch (err) {
      console.error(err);
      // The built page carries the sheet as plain HTML (data-static, scripts/build_static.js): keep it.
      if (root && !(root.hasAttribute && root.hasAttribute("data-static"))) {
        HARTOps.renderError(root, {
          what: "this sheet",
          err,
          // The schematic PDF opens without crew.json (or JavaScript).
          links: [
            { href: "crew/maps/schematic/system-schematic.pdf", label: "System schematic (SM-01, PDF)" },
            { href: "docs/index.html", label: "Publications shelf" },
          ],
        });
      }
    }
  }

  window.HARTCrew = { page, chip, lib: { clampScale, stageZoom, readTicks, writeTicks } };
})();
