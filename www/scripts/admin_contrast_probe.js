/* Headquarters contrast probe, run in the page by www/scripts/admin_contrast.py.
   Returns the text, control and focus-ring colours of the page as painted, for the sweep to rate against WCAG AA. */
(() => {
  const cv = document.createElement("canvas");
  cv.width = cv.height = 1;
  const cx = cv.getContext("2d", { willReadFrequently: true });
  // why: the canvas turns any CSS colour syntax (color-mix, hsl, named) into one rgba
  function parseColour(str) {
    if (!str || str === "transparent") return [0, 0, 0, 0];
    cx.clearRect(0, 0, 1, 1);
    cx.fillStyle = str;
    cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2], d[3] / 255];
  }
  function over(top, base) {
    const a = top[3];
    return [0, 1, 2].map((i) => top[i] * a + base[i] * (1 - a)).concat([1]);
  }
  function lum(c) {
    const l = c.slice(0, 3).map((v) => {
      v /= 255;
      return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
  }
  function ratio(a, b) {
    const x = lum(a), y = lum(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  }
  const hex = (c) => "#" + c.slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
  const isSvg = (e) => e instanceof SVGElement;
  const CANVAS = [255, 255, 255, 1];

  // the colour a layer paints, or null when it paints none
  function layer(e) {
    const s = getComputedStyle(e);
    let c;
    if (isSvg(e)) {
      // the svg root and groups only pass their fill down; the shapes paint it
      if (!/^(rect|path|circle|ellipse|polygon)$/.test(e.localName)) return null;
      if (s.fill === "none") return null;
      c = parseColour(s.fill);
      c[3] *= parseFloat(s.fillOpacity || "1");
    } else {
      c = parseColour(s.backgroundColor);
    }
    const img = s.backgroundImage && s.backgroundImage !== "none";
    if (c[3] === 0 && !img) return null;
    c[3] *= parseFloat(s.opacity || "1");
    return { c, img };
  }
  function fold(layers) {
    let base = CANVAS;
    for (let i = layers.length - 1; i >= 0; i--) base = over(layers[i], base);
    return base;
  }
  // the layers painted under (and with) an element, topmost first, until one is opaque; img is set when a gradient or picture sits in it
  function collect(list) {
    const layers = [];
    let img = false;
    for (const e of list) {
      const l = layer(e);
      if (!l) continue;
      if (l.img) img = true;
      layers.push(l.c);
      if (l.c[3] >= 1) break;
    }
    return { c: fold(layers), img };
  }
  function ancestors(e) {
    const list = [];
    for (let n = e; n && n.nodeType === 1; n = n.parentElement) list.push(n);
    return list;
  }
  // what is painted behind the element e at the point rect() gives: the hit-test stack when e is hit there, else its ancestors
  function stackFor(e, rect) {
    let r = rect();
    for (let tries = 0; tries < 2; tries++) {
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (x >= 0 && y >= 0 && x < innerWidth && y < innerHeight) {
        const els = document.elementsFromPoint(x, y);
        const at = els.indexOf(e);
        if (at >= 0) return collect(els.slice(at));
      }
      e.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      r = rect();
    }
    return collect(ancestors(e));
  }
  // what is painted at a point beside an element: the stack there, from the top
  function stackAt(x, y) {
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return null;
    return collect(document.elementsFromPoint(x, y));
  }
  function chainOpacity(e) {
    let o = 1;
    for (let n = e; n && n.nodeType === 1; n = n.parentElement) o *= parseFloat(getComputedStyle(n).opacity || "1");
    return o;
  }
  function visible(e) {
    for (let n = e; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n);
      if (s.display === "none" || s.visibility === "hidden" || n.hidden) return false;
    }
    return chainOpacity(e) > 0.02;
  }
  function label(e, text) {
    const cls = (typeof e.className === "string" ? e.className : e.getAttribute("class") || "").trim().split(/\s+/).filter(Boolean).slice(0, 2).join(".");
    return e.localName + (e.id ? "#" + e.id : "") + (cls ? "." + cls : "") + (text ? ' "' + text.replace(/\s+/g, " ").trim().slice(0, 40) + '"' : "");
  }
  const SKIP = /^(script|style|noscript|option|template|title|head)$/;
  const out = { text: [], ui: [], focus: [], unknown: 0, measured: 0 };

  document.querySelectorAll("details").forEach((d) => { d.open = true; });

  // text
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const text = n.nodeValue.replace(/\s+/g, " ").trim();
    if (!text || !/[\p{L}\p{N}]/u.test(text)) continue;
    const e = n.parentElement;
    if (!e || SKIP.test(e.localName) || !visible(e)) continue;
    if (e.closest(":disabled,[aria-disabled=true],[disabled]")) continue;
    const r = document.createRange();
    r.selectNodeContents(n);
    const rectOf = () => Array.from(r.getClientRects()).find((q) => q.width > 1 && q.height > 1) || r.getBoundingClientRect();
    if (rectOf().width <= 1) continue;
    const s = getComputedStyle(e);
    const fg0 = parseColour(isSvg(e) ? s.fill : s.color);
    if (fg0[3] === 0) continue;
    fg0[3] *= chainOpacity(e) * parseFloat(isSvg(e) ? s.fillOpacity || "1" : 1);
    const st = stackFor(e, rectOf);
    const fg = over(fg0, st.c);
    const size = parseFloat(s.fontSize);
    const bold = parseInt(s.fontWeight, 10) >= 700 || s.fontWeight === "bold";
    const large = size >= 24 || (size >= 18.66 && bold);
    out.measured++;
    if (st.img) { out.unknown++; continue; }
    out.text.push({ el: label(e, text), fg: hex(fg), bg: hex(st.c), ratio: ratio(fg, st.c), need: large ? 3 : 4.5 });
  }

  // controls: text is rated above; here the boundary and the focus ring
  const CTRL = "button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=tab],a.btn,a.button";
  const seen = new Set();
  for (const e of document.querySelectorAll(CTRL)) {
    if (!visible(e) || e.closest(":disabled,[aria-disabled=true],[disabled]")) continue;
    const rect = e.getBoundingClientRect();
    if (rect.width < 6 || rect.height < 6) continue;
    const s = getComputedStyle(e);
    const fills = parseColour(s.backgroundColor);
    const bw = parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== "none" ? 1 : 0;
    const bd = parseColour(s.borderTopColor);
    const under = stackFor(e.parentElement || e, () => e.getBoundingClientRect()).c;
    const parts = [];
    // a control drawn with a border is held to 3:1 for its border or its fill; a fill alone is a tint, not an outline
    if (fills[3] > 0.05) parts.push(["fill", over(fills, under)]);
    if (bw && bd[3] > 0.05) parts.push(["border", over(bd, under)]);
    if (bw && bd[3] > 0.05) {
      const best = Math.max(...parts.map(([, c]) => ratio(c, under)));
      const key = label(e);
      if (!seen.has(key + hex(under))) {
        seen.add(key + hex(under));
        if (best < 3) out.ui.push({ el: label(e, e.textContent || e.value || ""), parts: parts.map(([k, c]) => k + " " + hex(c)).join(", "), bg: hex(under), ratio: best, need: 3 });
      }
    }
  }
  // focus ring: focus up to 12 distinct controls and rate the outline against the page
  const fseen = new Set();
  for (const e of document.querySelectorAll("button,a[href],input:not([type=hidden]),select,textarea,summary")) {
    if (fseen.size >= 12) break;
    if (!visible(e) || e.disabled) continue;
    const rect = e.getBoundingClientRect();
    if (rect.width < 6 || rect.height < 6) continue;
    const key = e.localName + "." + (e.className || "") + "|" + (e.getAttribute("type") || "");
    if (fseen.has(key)) continue;
    fseen.add(key);
    e.focus({ focusVisible: true });
    const s = getComputedStyle(e);
    let ring = null;
    if (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) ring = parseColour(s.outlineColor);
    else if (s.boxShadow && s.boxShadow !== "none") {
      const m = s.boxShadow.match(/(\w+\([^)]*\)|#[0-9a-f]+)/i);
      if (m) ring = parseColour(m[1]);
    }
    const st = stackFor(e.parentElement || e, () => e.getBoundingClientRect());
    if (st.img) { out.unknown++; e.blur(); continue; }
    if (!ring || ring[3] === 0) out.focus.push({ el: label(e, e.textContent || ""), ring: "none", bg: hex(st.c), ratio: 0, need: 3 });
    else {
      const rc = over(ring, st.c);
      out.focus.push({ el: label(e, e.textContent || ""), ring: hex(rc), bg: hex(st.c), ratio: ratio(rc, st.c), need: 3 });
    }
    e.blur();
  }
  return out;
})()
