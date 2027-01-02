// Report cards: tiles, score history, area table and unscored cards from cards.json (scores.json plus the grade cutoffs).
const HQ_CARD_ORDER = ["project", "ax", "code", "data", "ux"];
const HQ_CARD_VIEW = { project: "card-overall", ax: "card-agent", code: "card-code", data: "card-data", ux: "card-ux" };
function hqCardNow(c) {
  const last = c.scores[c.scores.length - 1];
  return c.current && (typeof c.current.value === "number" || c.current.value === null) ? c.current : { value: last.value, date: last.date, measured: false };
}
function hqCardLetter(G, v, scale) {
  const cut = G.cutoffs[String(scale)];
  if (!cut || v === null) return "";
  const i = cut.findIndex(x => v >= x - 1e-9);
  return i < 0 ? "F" : G.letters[i];
}
function hqCardNum(c, v) { return v === null ? "no score yet" : c.scale === 4 ? Number(v).toFixed(2) : v + " / " + c.scale; }
function hqCardPrev(c, now) {
  const prev = c.scores.filter(s => s.date < now.date).pop();
  return prev && prev.line === now.line ? prev : undefined;
}
// The date of a card's score, with "old" (no nightly result) or "late" (the newest is over two days old).
function hqCardWhen(now) {
  if (!now.date) return "no nightly run yet";
  return hqDay(now.date + "T12:00:00-05:00") + (now.mark ? " · " + now.mark : "");
}
// One line for each comparable run of points, so no line joins two labels.
function hqCardRuns(s) {
  const runs = [];
  s.forEach((q, i) => { if (!i || q.line !== s[i - 1].line) runs.push([]); runs[runs.length - 1].push(i); });
  return runs.map(r => r.length > 1 ? r : [r[0], r[0]]); // a run of one point draws as a dot
}
function hqCardTile(G, c, active) {
  const now = hqCardNow(c), prev = hqCardPrev(c, now);
  const s = c.scores, vs = s.map(x => x.value), lo = Math.min(...vs), hi = Math.max(...vs);
  const x = i => s.length < 2 ? 64 : 4 + i * 120 / (s.length - 1);
  const y = v => hi === lo ? 13 : 24 - (v - lo) / (hi - lo) * 20;
  const svg = hqSvg("svg", { viewBox: "0 0 128 26", width: "100%", height: "32", "aria-hidden": "true" });
  hqCardRuns(s).forEach(run => svg.append(hqSvg("polyline", { points: run.map(i => x(i) + "," + y(s[i].value)).join(" "), stroke: "currentColor", "stroke-width": "2", "stroke-linecap": "round", fill: "none" })));
  const a = hqH("a", { href: "#card-" + HQ_CARD_VIEW[c.id].slice(5) }, hqH("span", null, c.title),
    hqH("strong", null, hqCardLetter(G, now.value, c.scale) || hqCardNum(c, now.value)), svg,
    hqH("small", null, (now.value === null ? "" : hqCardNum(c, now.value) + (prev ? " · was " + prev.value : "") + " · ") + hqCardWhen(now)),
    ...(c.notes || []).filter(n => /owed/i.test(n)).map(n => hqH("small", { class: "warn-t" }, n)));
  if (active) a.setAttribute("aria-current", "page");
  return a;
}
function hqCardHistory(G, c) {
  const s = c.scores;
  const vs = s.map(x => x.value), hi = Math.max(...vs), lo = Math.min(...vs);
  const x = i => s.length === 1 ? 50 : 2 + i * 96 / (s.length - 1);
  const y = v => 5 + (hi === lo ? 32 : (hi - v) / (hi - lo) * 64);
  const svg = hqSvg("svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", role: "img", tabindex: "0" });
  const readings = s.map(q => hqDay(q.date + "T12:00:00-05:00") + " · " + q.value);
  svg.setAttribute("data-readings", readings.join("|"));
  svg.setAttribute("aria-label", "Score history · " + vs.join(", "));
  hqCardRuns(s).forEach(run => svg.append(hqSvg("polyline", { fill: "none", stroke: "var(--ok)", "stroke-width": "3", "vector-effect": "non-scaling-stroke", points: run.map(i => x(i) + "," + y(s[i].value)).join(" ") })));
  s.forEach((q, i) => {
    // a rebaselined point was re-measured when a measure's method changed: a hollow mark
    const r = hqSvg("rect", { x: x(i) - (q.rebaseline ? 0.9 : 0.45), y: y(q.value) - 3, width: q.rebaseline ? "1.8" : ".9", height: "6",
      ...(q.rebaseline ? { fill: "var(--sheet)", stroke: "var(--brand)", "stroke-width": "1.5", "vector-effect": "non-scaling-stroke" } : { fill: "var(--brand)" }) });
    r.append(hqSvg("title", {}));
    r.firstChild.textContent = String(q.value) + (q.rebaseline ? " · rebaselined from " + q.rebaseline.from + ", not a change" : "");
    svg.append(r);
  });
  const fig = hqH("figure", null,
    hqH("figcaption", null, hqH("b", null, "Score history · 0–" + c.scale), hqH("span", null, "Peak " + hi + (hqCardNow(c).value === null ? " · Old scoring, last " : " · Latest ") + vs[vs.length - 1])),
    svg,
    hqH("div", { class: "scale" }, hqH("span", null, readings[0].split(" · ")[0]), hqH("output", null, readings[readings.length - 1]), hqH("span", null, readings[readings.length - 1].split(" · ")[0])));
  if (window.hartBindReader) window.hartBindReader(svg);
  return fig;
}
function hqCardTableNode(c) {
  const t = c.table;
  if (!t || !Array.isArray(t.columns) || !Array.isArray(t.rows) || !t.rows.length) return hqNote("Area scores " + HQ_NR);
  return hqTable(t.columns, t.rows.map(r => r.map(v => String(v))));
}
const HQ_WIKI = "https://github.com/lnevo/hart/blob/main/";
function hqCardDir(c, now) {
  const prev = hqCardPrev(c, now);
  return !prev ? "" : now.value > prev.value ? " ↑" : now.value < prev.value ? " ↓" : " →";
}
function hqCardLinks(c) {
  const wiki = c.wiki, claude = c.link;
  const bits = [];
  if (wiki) bits.push(hqH("a", { href: HQ_WIKI + wiki, rel: "noopener" }, "Wiki page"));
  if (claude) bits.push(hqH("a", { href: claude, rel: "noopener" }, "Scorecard on claude.ai"));
  bits.push(hqH("a", { href: "#cards" }, "Back to report cards"));
  const p = hqH("p", { class: "sub" });
  bits.forEach((b, i) => { if (i) p.append(" · "); p.append(b); });
  return p;
}
function hqCardOverview(G, cats) {
  const rows = cats.map(c => {
    const now = hqCardNow(c), prev = hqCardPrev(c, now);
    const link = hqH("a", { href: "#" + HQ_CARD_VIEW[c.id] }, c.title);
    return [link, hqCardLetter(G, now.value, c.scale) || "—", hqCardNum(c, now.value), hqCardWhen(now),
      now.value === null ? "—" : (prev ? "was " + prev.value : "first score") + hqCardDir(c, now)];
  });
  const box = hqH("section", { class: "box full" }, hqH("h2", null, "Report cards"), hqTable(["Card", "Grade", "Score", "Date", "Trend"], rows));
  return box;
}
function hqNum(x) { return typeof x === "number" ? String(Math.round(x * 100) / 100) : "—"; }
function hqCardAreas(c, d, G) {
  const b = d && d.breakdown;
  if (!b || !Array.isArray(b.areas) || !b.areas.length) return [hqH("section", { class: "box" }, hqH("h2", null, "Area scores"),
    hqCardTableNode(c), d && d.why ? hqH("p", { class: "sub" }, "Measure detail: " + d.why) : null)];
  const weighted = b.areas.some(a => typeof a.weight === "number");
  const out = [hqH("section", { class: "box" }, hqH("h2", null, "Area scores"),
    b.date ? hqH("p", { class: "sub" }, "Nightly run of " + hqDay(b.date + "T12:00:00-05:00")) : null,
    hqTable(weighted ? ["Area", "Weight", "Score", "Grade"] : ["Area", "Score", "Grade"], b.areas.map(a => [a.area, ...(weighted ? [hqNum(a.weight)] : []), hqNum(a.score), a.grade || "—"])),
    b.lift ? hqH("p", { class: "sub" }, "Card lift " + hqNum(b.lift) + ": added to the weighted mean of the areas (raw " + hqNum(b.raw) + ").") : null,
    b.incomplete && b.incomplete.length ? hqH("p", { class: "sub" }, "Not measured: " + b.incomplete.join(", ")) : null)];
  b.areas.forEach(a => {
    out.push(hqH("section", { class: "box" }, hqH("h2", null, a.area + " · " + (a.grade || "—")),
      hqH("p", { class: "sub" }, (weighted ? "Weight " + hqNum(a.weight) + " · score " : "Score ") + hqNum(a.score) + " / 10"),
      hqTable(["Measure", "Value", "Target", "Points"], a.measures.map(m => [m.name, m.shown == null ? "not measured" : m.shown, m.target == null ? "—" : m.target, hqNum(m.points)]))));
  });
  return out;
}
// The Lean factory counts, with no score, and the Agent experience numbers.
function hqCardCounts(C) {
  return (C.counts || []).map(k => hqH("section", { class: "box full" }, hqH("h2", null, k.title),
    hqH("p", { class: "sub" }, (k.head || "Counts, not scored") + " · " + hqDay(k.date + "T12:00:00-05:00") + (k.late ? " · late" : "")),
    hqTable(["Count", "Value"], k.rows.map(r => [r.name, r.shown == null ? "not measured" : r.shown]))));
}
function hqCardUnscored(C) {
  const un = (C.unscored || []).filter(u => u && u.title);
  if (!un.length) return [];
  const box = hqH("section", { class: "box" }, hqH("h2", null, "Scorecards without a score"));
  un.forEach(u => {
    const day = hqDay(u.date + "T12:00:00-05:00");
    const title = u.link ? hqH("a", { href: u.link, target: "_blank", rel: "noopener" }, u.title) : u.title;
    box.append(hqH("p", null, day + " · ", title, u.text ? ". " + u.text : ""));
  });
  return [box];
}
function hqPaintCards(got, detail) {
  const wait = document.getElementById("cards-wait");
  const root = document.getElementById("cards");
  if (!root) return;
  const failed = text => { root.replaceChildren(hqNote(text)); };
  if (!got || !got.ok) { failed(got && got.error ? got.error : "Could not read cards.json"); return; }
  const C = got.data;
  if (!C.grades || !C.grades.cutoffs || !Array.isArray(C.categories)) { failed("Missing cards"); return; }
  const cats = HQ_CARD_ORDER.map(id => C.categories.find(c => c && c.id === id)).filter(c => c && Array.isArray(c.scores) && c.scores.length);
  const G = C.grades;
  const D = (detail && detail.ok && detail.data && detail.data.cards) || {};
  const tiles = active => hqH("div", { class: "tiles full" }, ...cats.map(c => hqCardTile(G, c, active === c.id)));
  root.replaceChildren(tiles(""), hqCardOverview(G, cats), ...hqCardCounts(C), ...hqCardUnscored(C));
  cats.forEach(c => {
    const view = document.getElementById(HQ_CARD_VIEW[c.id]);
    if (!view) return;
    const now = hqCardNow(c), prev = hqCardPrev(c, now);
    const dir = hqCardDir(c, now);
    const hist = hqTable(["Date", "Score", "Grade", "Note"], c.scores.slice().reverse().map(q => [hqDay(q.date + "T12:00:00-05:00"), String(q.value), hqCardLetter(G, q.value, c.scale), (q.label || "") + (q.rebaseline ? " · rebaselined from " + q.rebaseline.from : "")]));
    const notes = (c.notes || []).map(n => hqH("p", { class: "sub" }, n));
    const links = hqCardLinks(c);
    view.replaceChildren(tiles(c.id),
      hqH("section", { class: "box" }, hqH("h2", null, c.title + " · " + (hqCardLetter(G, now.value, c.scale) || hqCardNum(c, now.value)) + dir),
        hqH("p", { class: "sub" }, c.what || ""), hqCardHistory(G, c), hist,
        hqH("p", { class: "sub" }, hqCardNum(c, now.value) + " · " + (now.value === null ? "" : now.measured ? "measured " : "scored ") + hqCardWhen(now) + (now.unscored ? " · no score on " + hqDay(now.unscored + "T12:00:00-05:00") : ""))),
      ...hqCardAreas(c, D[c.id], G), hqH("section", { class: "box" }, ...notes, links));
  });
}
