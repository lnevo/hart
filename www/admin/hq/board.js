(() => {
  const board = document.getElementById("duty-board");
  const colsHost = document.getElementById("led-cols");
  const rowsHost = document.getElementById("led-rows");
  const sampleBadge = document.getElementById("led-sample");
  const stateBadge = document.getElementById("led-state");
  const asOfEl = document.getElementById("led-asof");
  const pageBtn = document.getElementById("led-page-btn");
  const sortSel = document.getElementById("led-sort");
  const typeSel = document.getElementById("led-type");
  const ageSel = document.getElementById("led-age");
  const allBtn = document.getElementById("led-all");
  const staleMsgEl = document.getElementById("led-stale-msg");
  const demoBtns = Array.from(board.querySelectorAll(".led-demo button[data-demo]"));
  const demoResetBtn = board.querySelector(".led-demo button[data-demo-action='reset-acks']");

  const bellEls = window.HARTAlerts.bellEls();

  const mqPhone = window.matchMedia("(max-width: 640px)");
  const mqMid = window.matchMedia("(max-width: 1199px)");
  const mqMidDept = window.matchMedia("(min-width: 980px)");
  const mqDesk = window.matchMedia("(max-width: 1799px)");
  const mqDeskDept = window.matchMedia("(min-width: 1600px)");
  const mqUltraDept = window.matchMedia("(min-width: 2150px)");
  const mqReduce = window.matchMedia("(prefers-reduced-motion: reduce)");

  const ROTATE_MS = 5800;
  const DEFAULT_STALE_MS = 15 * 60 * 1000;
  const PREF_PREFIX = "hart-gm-board-";
  const TYPE_NAMES = { late: "Late", due: "Due", started: "Started", decision: "Decisions", network: "Network", merge: "Merges", deploy: "Deploys", build: "Build times" };

  let currentFeed = null;
  let normalizedRows = [];
  let activeAlerts = [], resolvedAlerts = [];
  let pinnedRows = [];
  let rotatingRows = [];
  let ackMap = {};
  let pageIndex = 0;
  let isStale = false;
  let paused = false;
  let rotateTimer = null;
  let layoutKey = "";
  let slots = [];
  let sortMode = "priority";
  let typeFilter = "all";
  let ageFilter = "4h";
  let showAll = false;

  function readPref(key, fallback) {
    try { return localStorage.getItem(PREF_PREFIX + key) || fallback; } catch { return fallback; }
  }
  function savePref(key, value) {
    try { localStorage.setItem(PREF_PREFIX + key, value); } catch {}
  }
  sortMode = readPref("sort", "priority") === "time" ? "time" : "priority";
  typeFilter = readPref("type", "all");
  ageFilter = window.HARTBoardWindow.startAge(readPref("age", ""), readPref("ageV", ""));
  if (readPref("ageV", "") !== "2") { savePref("age", ageFilter); savePref("ageV", "2"); }
  const popped = document.documentElement.classList.contains("board-pop");
  showAll = popped || readPref("all", "") === "1";

  // acknowledgements are kept by the shared bell (alert-bell.js), the same on every page
  const loadAckMap = window.HARTAlerts.loadAcks;
  const saveAckMap = window.HARTAlerts.saveAcks;

  function getLayout() {
    if (mqPhone.matches) return { key: "phone", lanes: 1, rows: 3, dept: false };
    if (mqMid.matches) return { key: mqMidDept.matches ? "mid-d" : "mid", lanes: 2, rows: 2, dept: mqMidDept.matches };
    if (mqDesk.matches) return { key: mqDeskDept.matches ? "desk-d" : "desk", lanes: 3, rows: 2, dept: mqDeskDept.matches };
    return { key: mqUltraDept.matches ? "ultra-d" : "ultra", lanes: 4, rows: 2, dept: mqUltraDept.matches };
  }

  function safeHref(h) {
    const s = typeof h === "string" ? h.trim() : "";
    if (!s || /^(javascript|data|vbscript):/i.test(s)) return "/admin/signals/";
    return s;
  }

  function formatAge(ms) {
    const mins = Math.max(1, Math.round(ms / 60000));
    if (mins < 60) return mins + " min";
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m ? h + "h " + m + "m" : h + "h";
  }

  function formatClock(asOf, fallback) {
    if (fallback) return String(fallback);
    if (typeof asOf === "string") {
      const t = Date.parse(asOf);
      if (!Number.isNaN(t)) {
        const d = new Date(t);
        return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
      }
      return asOf;
    }
    return "12:02 ET";
  }

  function rowSignature(row) {
    if (!row) return "EMPTY";
    return [row.id, row.item, row.dept, row.project, row.status, row.severity, row.href, row.pinned ? 1 : 0, row.acknowledged ? 1 : 0].join("|");
  }

  function buildCols(layout) {
    colsHost.replaceChildren();
    board.style.setProperty("--lanes", String(layout.lanes));
    board.classList.toggle("has-dept", layout.dept);
    for (let i = 0; i < layout.lanes; i++) {
      const bank = document.createElement("div");
      bank.className = "led-col-bank";
      const sItem = document.createElement("span"); sItem.textContent = "Item";
      const sDept = document.createElement("span"); sDept.className = "led-col-dept"; sDept.textContent = "Dept";
      const sSt = document.createElement("span"); sSt.className = "led-col-st"; sSt.textContent = "Time / ETA";
      const sGo = document.createElement("span"); sGo.textContent = "";
      bank.append(sItem, sDept, sSt, sGo);
      colsHost.append(bank);
    }
  }

  function makeLayer(cls) {
    const layer = document.createElement("span");
    layer.className = "led-layer " + cls;
    const cItem = document.createElement("span"); cItem.className = "led-c-item";
    const cDept = document.createElement("span"); cDept.className = "led-c-dept";
    const cStatus = document.createElement("span"); cStatus.className = "led-c-status";
    const cGo = document.createElement("span"); cGo.className = "led-c-go";
    layer.append(cItem, cDept, cStatus, cGo);
    return { el: layer, cItem, cDept, cStatus, cGo };
  }

  function fillLayer(layer, row) {
    layer.el.className = "led-layer " + (layer.el.classList.contains("led-prev") ? "led-prev" : "led-curr");
    if (!row) {
      layer.cItem.textContent = "\u00a0";
      layer.cDept.textContent = "\u00a0";
      layer.cStatus.textContent = "\u00a0";
      layer.cGo.textContent = "";
      return;
    }
    const toneClass = row.severity === "alert" && row.acknowledged ? "t-ack" : ("t-" + (row.severity || "info"));
    layer.el.classList.add(toneClass);
    if (row.isClearBanner) layer.el.classList.add("is-clear-banner");
    layer.cItem.textContent = row.item || "";
    layer.cDept.textContent = row.dept || "";
    layer.cStatus.replaceChildren();
    if (row.severity === "alert" && row.acknowledged) {
      const ack = document.createElement("span");
      ack.className = "led-ack";
      ack.textContent = "ACK";
      layer.cStatus.append(ack);
    } else if (row.pinned && row.severity === "alert") {
      const pin = document.createElement("span");
      pin.className = "led-pin";
      pin.textContent = "PIN";
      layer.cStatus.append(pin);
    }
    layer.cStatus.append(document.createTextNode(row.status || ""));
    layer.cGo.textContent = "→";
  }

  // Row tooltip: the row's full text after 300 ms of mouse hover, at once on keyboard focus; never on touch, so a tap
  // only follows the link. Hidden when the row's layer swaps, the board rebuilds, or the page scrolls.
  const tipEl = document.getElementById("led-tip");
  let tipSlot = null;
  function slotOf(target) {
    const a = target && target.closest ? target.closest("a.led-row") : null;
    return a ? slots.find(s => s.el === a && s.row) || null : null;
  }
  const tip = window.HARTBoardWindow.tipTimer({
    delay: 300,
    show: slot => {
      if (!slot.row) return false;
      tipSlot = slot;
      tipEl.style.left = "0px"; tipEl.style.top = "0px"; // measure at the corner, so an old left does not narrow it
      tipEl.textContent = window.HARTBoardWindow.rowText(slot.row);
      tipEl.hidden = false;
      const r = slot.el.getBoundingClientRect();
      const t = tipEl.getBoundingClientRect();
      const at = window.HARTBoardWindow.tipPlace(r, { w: t.width, h: t.height }, { w: document.documentElement.clientWidth, h: window.innerHeight });
      tipEl.style.left = at.left + "px";
      tipEl.style.top = at.top + "px";
    },
    hide: () => { tipSlot = null; tipEl.hidden = true; }
  });
  rowsHost.addEventListener("pointerover", e => {
    if (e.pointerType === "touch") return;
    const s = slotOf(e.target);
    if (s) tip.hover(s);
  });
  rowsHost.addEventListener("pointerout", e => {
    if (e.pointerType === "touch") return;
    const to = slotOf(e.relatedTarget);
    if (!to) tip.hover(null);
    else if (to !== tipSlot) tip.hover(to);
  });
  rowsHost.addEventListener("focusin", e => {
    const s = slotOf(e.target);
    if (s && e.target.matches(":focus-visible")) tip.focus(s);
  });
  rowsHost.addEventListener("focusout", () => tip.blur());
  rowsHost.addEventListener("pointerdown", () => tip.hide());
  document.addEventListener("keydown", e => { if (e.key === "Escape") tip.hide(); });
  document.addEventListener("scroll", () => tip.hide(), { passive: true, capture: true });
  window.addEventListener("resize", () => tip.hide());

  function buildSlots(layout) {
    tip.hide();
    buildCols(layout);
    rowsHost.replaceChildren();
    slots = [];
    layoutKey = layout.key;
    const count = layout.lanes * layout.rows;
    for (let i = 0; i < count; i++) {
      const a = document.createElement("a");
      a.className = "led-row is-empty";
      a.href = "/admin/signals/";
      const prev = makeLayer("led-prev");
      prev.el.setAttribute("aria-hidden", "true");
      prev.el.hidden = true;
      const curr = makeLayer("led-curr");
      const beam = document.createElement("span");
      beam.className = "led-beam";
      beam.setAttribute("aria-hidden", "true");
      a.append(curr.el, prev.el, beam);
      rowsHost.append(a);
      slots.push({ el: a, curr, prev, beam, row: null, sig: "", timer: null, endTimer: null });
    }
  }

  function applySlot(slot, row, animate, delayMs) {
    const sig = rowSignature(row);
    if (sig === slot.sig) return;
    if (slot.timer) { clearTimeout(slot.timer); slot.timer = null; }
    if (slot.endTimer) { clearTimeout(slot.endTimer); slot.endTimer = null; }

    const prevRow = slot.row;
    slot.row = row;
    slot.sig = sig;
    if (tipSlot === slot) {
      // the content changes under the pointer or focus: draw the new text in place, or hide when the row is gone
      if (row) tip.refresh(); else tip.hide();
    }

    slot.el.classList.remove("is-wiping", "is-empty", "sev-alert", "sev-alert-ack", "is-pinned");
    if (!row) {
      slot.el.classList.add("is-empty");
      slot.el.removeAttribute("data-dept");
      slot.el.removeAttribute("data-project");
      slot.el.removeAttribute("href");
      slot.el.setAttribute("tabindex", "-1");
      slot.el.setAttribute("aria-hidden", "true");
    } else {
      slot.el.href = safeHref(row.href);
      slot.el.setAttribute("data-dept", window.HARTBoardWindow.deptKey(row.dept));
      slot.el.setAttribute("data-project", window.HARTBoardWindow.projectSlot(row.project));
      slot.el.removeAttribute("tabindex");
      slot.el.removeAttribute("aria-hidden");
      if (row.severity === "alert") {
        slot.el.classList.add(row.acknowledged ? "sev-alert-ack" : "sev-alert");
      }
      if (row.pinned) slot.el.classList.add("is-pinned");
      const prefix = row.severity === "alert"
        ? (row.acknowledged ? "Alert, acknowledged: " : (row.pinned ? "Alert, pinned: " : "Alert: "))
        : "";
      slot.el.setAttribute("aria-label", prefix + window.HARTBoardWindow.rowText(row));
    }

    const doAnim = animate && !mqReduce.matches && prevRow !== null;
    if (!doAnim) {
      slot.prev.el.hidden = true;
      fillLayer(slot.curr, row);
      return;
    }

    fillLayer(slot.prev, prevRow);
    slot.prev.el.hidden = false;
    fillLayer(slot.curr, row);

    slot.timer = setTimeout(() => {
      slot.el.classList.remove("is-wiping");
      void slot.el.offsetWidth;
      slot.el.classList.add("is-wiping");
      slot.endTimer = setTimeout(() => {
        slot.el.classList.remove("is-wiping");
        slot.prev.el.hidden = true;
      }, 470);
    }, delayMs);
  }

  // Show all draws every row at once: as many grid rows as the board holds, no paging
  function boardLayout() {
    const layout = getLayout();
    if (!showAll) return layout;
    const total = pinnedRows.length + rotatingRows.length;
    const rows = Math.max(layout.rows, Math.ceil(total / layout.lanes));
    return Object.assign({}, layout, { rows, key: layout.key + "-all" + rows });
  }

  function totalPages() {
    if (showAll) return 1;
    const layout = getLayout();
    const cap = layout.lanes * layout.rows;
    const rotSlots = Math.max(1, cap - Math.min(pinnedRows.length, Math.max(0, cap - 1)));
    return Math.max(1, Math.ceil(rotatingRows.length / rotSlots));
  }

  function renderPage(animate) {
    const layout = boardLayout();
    const cap = layout.lanes * layout.rows;
    const rebuilt = layout.key !== layoutKey || slots.length !== cap;
    if (rebuilt) buildSlots(layout);
    board.classList.toggle("is-all", showAll);

    const maxPinned = showAll ? cap : Math.max(0, cap - 1);
    const shownPinned = pinnedRows.slice(0, maxPinned);
    const rotSlots = Math.max(1, cap - shownPinned.length);
    const pages = Math.max(1, Math.ceil(rotatingRows.length / rotSlots));
    pageIndex = ((pageIndex % pages) + pages) % pages;

    const start = pageIndex * rotSlots;
    const slice = rotatingRows.slice(start, start + rotSlots);
    const display = shownPinned.concat(slice);
    while (display.length < cap) display.push(null);

    let wave = 0;
    for (let i = 0; i < cap; i++) {
      const row = display[i];
      const changed = rowSignature(row) !== slots[i].sig;
      applySlot(slots[i], row, animate && !rebuilt, wave * 55);
      if (changed) wave++;
    }

    pageBtn.hidden = showAll || pages <= 1;
    pageBtn.textContent = (pageIndex + 1) + " / " + pages + " ▸";
    if (popped) fitPopWindow();
  }

  // The pop-out window is the board's own size: measured here, in the pop view (which lays out differently from the card on
  // the page), once its rows are drawn and again when the rows change. min-height is lifted while measuring, because the
  // pop view stretches the board to the window.
  let popSize = "";
  function fitPopWindow() {
    setTimeout(() => {
      const prior = board.style.minHeight;
      board.style.minHeight = "0";
      const w = Math.ceil(board.scrollWidth) + (window.outerWidth - window.innerWidth);
      const h = Math.ceil(board.scrollHeight) + (window.outerHeight - window.innerHeight);
      board.style.minHeight = prior;
      const key = w + "x" + h;
      if (key === popSize) return;
      popSize = key;
      try { window.resizeTo(Math.min(w, screen.availWidth), Math.min(h, screen.availHeight)); } catch (e) { /* a tab, not a popup window */ }
    }, 0);
  }

  function renderBell() {
    const list = activeAlerts.concat(resolvedAlerts).map(a => Object.assign({}, a, { status: a.status || a.value }));
    window.HARTAlerts.renderBell(bellEls, list, { stale: isStale }, ackAlert);
  }

  function refreshHeaderAndStale() {
    if (!currentFeed) return;
    const threshold = typeof currentFeed.staleAfterMs === "number" ? currentFeed.staleAfterMs : DEFAULT_STALE_MS;
    let ageMs = 0;
    if (typeof currentFeed.asOf === "string") {
      const parsed = Date.parse(currentFeed.asOf);
      if (!Number.isNaN(parsed)) ageMs = Math.max(0, Date.now() - parsed);
    }
    const autoStale = currentFeed.stale === true || (typeof currentFeed.asOf === "string" && !Number.isNaN(Date.parse(currentFeed.asOf)) && currentFeed.stale !== false && ageMs > threshold);
    isStale = autoStale;

    const isSample = currentFeed.sample !== false;
    sampleBadge.hidden = !isSample;

    const asOfText = formatClock(currentFeed.asOf, currentFeed.asOfLabel);
    const ageLabel = currentFeed.staleLabel || (ageMs ? formatAge(ageMs) + " old" : "no recent update");
    const unackAlerts = activeAlerts.filter(a => !a.acknowledged).length;
    const ackAlerts = activeAlerts.filter(a => a.acknowledged).length;

    board.classList.toggle("is-stale", isStale);
    board.classList.toggle("is-alert", !isStale && unackAlerts > 0);
    board.classList.toggle("is-ack", !isStale && unackAlerts === 0 && ackAlerts > 0);

    if (isStale) {
      stateBadge.textContent = "Feed stale · " + ageLabel;
      asOfEl.textContent = "As of " + asOfText + " · Stale";
      staleMsgEl.textContent = "Feed stopped · Last update " + asOfText + " (" + ageLabel + ") · Showing last known state";
    } else if (unackAlerts > 0) {
      stateBadge.textContent = unackAlerts === 1 ? "1 alert pinned" : unackAlerts + " alerts pinned";
      asOfEl.textContent = "As of " + asOfText;
    } else if (ackAlerts > 0) {
      stateBadge.textContent = (ackAlerts === 1 ? "1 alert" : ackAlerts + " alerts") + " · ack";
      asOfEl.textContent = "As of " + asOfText;
    } else {
      stateBadge.textContent = "All clear";
      asOfEl.textContent = "As of " + asOfText;
    }

    renderBell();
  }

  function scheduleRotate() {
    if (rotateTimer) { clearInterval(rotateTimer); rotateTimer = null; }
    if (mqReduce.matches || isStale || totalPages() <= 1) return;
    rotateTimer = setInterval(() => {
      if (paused || document.hidden || isStale || mqReduce.matches) return;
      if (totalPages() <= 1) return;
      pageIndex = (pageIndex + 1) % totalPages();
      renderPage(true);
    }, ROTATE_MS);
  }

  function typeOptions(rows) {
    const seen = {};
    rows.forEach(r => { if (r.type) seen[r.type] = (seen[r.type] || 0) + 1; });
    const out = [{ id: "all", label: "All types (" + rows.length + ")" }];
    Object.keys(TYPE_NAMES).forEach(id => { if (seen[id]) out.push({ id, label: TYPE_NAMES[id] + " (" + seen[id] + ")" }); });
    return out;
  }

  function fillSelect(select, options, value) {
    const sig = options.map(o => o.id + "|" + o.label).join("\n");
    if (select.dataset.sig !== sig) {
      select.replaceChildren();
      options.forEach(o => { const opt = document.createElement("option"); opt.value = o.id; opt.textContent = o.label; select.append(opt); });
      select.dataset.sig = sig;
    }
    select.value = value;
  }

  // By priority is the order the rows already have. By time lists what is due soonest first, then what already happened
  // (late, waiting, arrived), newest first; rows with no time come last.
  function sortRows(rows, mode, now) {
    const list = rows.slice();
    if (mode !== "time") return list.sort((a, b) => a.priority - b.priority);
    const group = r => (r.at == null ? 2 : r.at >= now ? 0 : 1);
    return list.sort((a, b) => {
      const ga = group(a), gb = group(b);
      if (ga !== gb) return ga - gb;
      if (ga === 0) return a.at - b.at;
      if (ga === 1) return b.at - a.at;
      return a.priority - b.priority;
    });
  }

  function partitionRows(animate) {
    activeAlerts = [];
    resolvedAlerts = [];
    const prepared = normalizedRows.map(r => {
      const isAlert = r.severity === "alert";
      const acked = (isAlert || r.resolved) && Boolean(ackMap[r.id]);
      const pinned = isAlert ? (!acked && r.wantPin) : r.wantPin;
      const item = Object.assign({}, r, { acknowledged: acked, pinned });
      if (isAlert) activeAlerts.push(item);
      else if (r.resolved) resolvedAlerts.push(item);
      return item;
    });

    const now = Date.now();
    const types = typeOptions(prepared);
    if (!types.some(t => t.id === typeFilter)) typeFilter = "all";
    const typed = prepared.filter(r => typeFilter === "all" || r.type === typeFilter || r.pinned);
    const ages = window.HARTBoardWindow.windows(typed, now);
    ageFilter = window.HARTBoardWindow.pick(ageFilter, ages);
    fillSelect(typeSel, types.map(t => ({ id: t.id, label: t.label })), typeFilter);
    fillSelect(ageSel, ages, ageFilter);
    sortSel.value = sortMode;
    allBtn.setAttribute("aria-pressed", showAll ? "true" : "false");
    // why: an alert is never past-dated and is not typed away, so a pinned alert stays on the board whatever the filters say
    const shown = sortRows(window.HARTBoardWindow.visible(typed, ageFilter, ages, now), sortMode, now);

    pinnedRows = shown.filter(r => r.pinned);
    rotatingRows = shown.filter(r => !r.pinned);
    if (pageIndex >= totalPages()) pageIndex = 0;

    refreshHeaderAndStale();
    renderPage(animate);
    scheduleRotate();
  }

  function ackAlert(id) {
    if (!id) return;
    ackMap[id] = 1;
    saveAckMap(ackMap);
    partitionRows(true);
  }

  function resetAcks() {
    ackMap = {};
    saveAckMap(ackMap);
    pageIndex = 0;
    if (currentFeed) partitionRows(true);
    else renderBell();
  }

  /**
   * Public JSON entry point for the Headquarters LED station board.
   * Feed real JSON here without modifying any animation code.
   */
  window.updateStationBoard = function updateStationBoard(feed) {
    const src = feed && typeof feed === "object" ? feed : {};
    currentFeed = src;
    const rawRows = Array.isArray(src.rows) ? src.rows.filter(r => r && typeof r === "object") : [];

    const normalized = rawRows.map((r, idx) => {
      const status = String(r.value || r.status || r.time || "").trim();
      const isDown = r.outage === true || /^DOWN\b/i.test(status);
      const sev = r.severity || (isDown ? "alert" : "info");
      const prio = typeof r.priority === "number" ? r.priority : (sev === "alert" ? 1 : 6);
      const wantPin = sev === "alert" ? r.pinned !== false : Boolean(r.pinned);
      return {
        id: String(r.id || ("row-" + idx + "-" + (r.item || ""))),
        priority: prio,
        severity: sev,
        wantPin,
        resolved: r.resolved === true,
        isClearBanner: Boolean(r.isClearBanner),
        item: String(r.item || ""),
        dept: String(r.dept || ""),
        project: String(r.project || ""),
        status,
        type: typeof r.type === "string" ? r.type : "",
        raised: typeof r.raised === "number" && Number.isFinite(r.raised) ? r.raised : null,
        at: typeof r.at === "number" && Number.isFinite(r.at) ? r.at : null,
        pastAt: typeof r.pastAt === "number" && Number.isFinite(r.pastAt) ? r.pastAt : null,
        href: safeHref(r.href)
      };
    }).filter(r => r.isClearBanner || Boolean(r.status));

    normalized.sort((a, b) => a.priority - b.priority);

    const hasAlert = normalized.some(r => r.severity === "alert");
    const threshold = typeof src.staleAfterMs === "number" ? src.staleAfterMs : DEFAULT_STALE_MS;
    const parsedAsOf = typeof src.asOf === "string" ? Date.parse(src.asOf) : NaN;
    const feedIsStale = src.stale === true || (!Number.isNaN(parsedAsOf) && src.stale !== false && (Date.now() - parsedAsOf) > threshold);

    ackMap = loadAckMap();
    if (!feedIsStale) {
      const activeIds = new Set(normalized.filter(r => r.severity === "alert" || r.resolved).map(r => r.id));
      let pruned = false;
      Object.keys(ackMap).forEach(id => {
        if (!activeIds.has(id)) {
          delete ackMap[id];
          pruned = true;
        }
      });
      if (pruned) saveAckMap(ackMap);
    }

    if (!feedIsStale && !hasAlert && !normalized.length) {
      normalized.push({
        id: "all-clear-auto",
        priority: 0,
        severity: "ok",
        wantPin: false,
        isClearBanner: true,
        item: "ALL CLEAR · ON SCHEDULE",
        dept: "DISPATCH",
        status: "AS OF " + formatClock(src.asOf, src.asOfLabel).replace(/\s*ET$/i, ""),
        href: "/admin/signals/#status"
      });
    }

    normalizedRows = normalized;
    pageIndex = 0;
    partitionRows(slots.length > 0);
  };


  window.HARTAlerts.wire(bellEls, () => resetAcks());
  if (demoResetBtn) {
    demoResetBtn.addEventListener("click", () => resetAcks());
  }

  sortSel.addEventListener("change", () => { sortMode = sortSel.value === "time" ? "time" : "priority"; savePref("sort", sortMode); pageIndex = 0; if (currentFeed) partitionRows(true); });
  typeSel.addEventListener("change", () => { typeFilter = typeSel.value; savePref("type", typeFilter); pageIndex = 0; if (currentFeed) partitionRows(true); });
  ageSel.addEventListener("change", () => { ageFilter = ageSel.value; savePref("age", ageFilter); pageIndex = 0; if (currentFeed) partitionRows(true); });
  // Pop out: the same page with ?board=pop, in its own window; a button, so Enter and Space open it
  document.getElementById("led-pop").addEventListener("click", () => {
    // opens near the card's size; the pop view then sizes its own window to its content (fitPopWindow), also when the named window is reused
    const card = document.getElementById("duty-board").getBoundingClientRect();
    const width = Math.max(320, Math.min(Math.ceil(card.width), screen.availWidth));
    const height = Math.max(240, Math.min(Math.ceil(card.height), screen.availHeight));
    const w = window.open(window.HARTBoardWindow.popoutUrl(location.href), "hart-duty-board", "popup,width=" + width + ",height=" + height);
    if (w) w.focus();
  });
  allBtn.addEventListener("click", () => { showAll = !showAll; savePref("all", showAll ? "1" : ""); pageIndex = 0; if (currentFeed) { partitionRows(false); scheduleRotate(); } });

  pageBtn.addEventListener("click", () => {
    if (totalPages() <= 1) return;
    pageIndex = (pageIndex + 1) % totalPages();
    renderPage(true);
    scheduleRotate();
  });

  board.addEventListener("mouseenter", () => { paused = true; });
  board.addEventListener("mouseleave", () => { paused = false; });
  board.addEventListener("focusin", () => { paused = true; });
  board.addEventListener("focusout", e => { if (!board.contains(e.relatedTarget)) paused = false; });

  const onMediaChange = () => {
    if (!currentFeed) return;
    renderPage(false);
    scheduleRotate();
  };
  [mqPhone, mqMid, mqMidDept, mqDesk, mqDeskDept, mqUltraDept, mqReduce].forEach(mq => mq.addEventListener("change", onMediaChange));

  setInterval(() => {
    if (!currentFeed) return;
    const wasStale = isStale;
    refreshHeaderAndStale();
    if (wasStale !== isStale) scheduleRotate();
  }, 15000);

  window.updateStationBoard({
    sample: false,
    stale: true,
    asOfLabel: "…",
    staleLabel: "waiting",
    rows: []
  });
})();
