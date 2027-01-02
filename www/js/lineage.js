// The Plants and Railroads pages (astro/src/components/lineage/): one timeline over the lines. Every owner stays in
// place; the chosen year lights the owner of that year. The page holds all the text, in its data attributes.
(function () {
  "use strict";
  const $ = id => document.getElementById(id), all = (r, s) => Array.from(r.querySelectorAll(s));
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
  const page = $("main"), range = $("year"), stories = $("stories");
  const min = +range.min, max = +range.max;
  const lines = all(page, ".line").map(node => ({
    node, name: node.querySelector("h2").textContent, steps: node.querySelector(".steps"),
    owners: all(node, ".own[data-to]").map(o => ({ o, from: o.dataset.from === "" ? -Infinity : +o.dataset.from, to: +o.dataset.to, maybe: (o.dataset.maybe || "").split("-").map(Number) }))
  }));
  let year = null, events = new Map(), cells = new Map();

  function gather() {
    const found = new Map();
    for (const c of all(page, "[data-change]")) {
      const line = c.closest(".line");
      if (line && "off" in line.dataset) continue;
      const at = +c.dataset.at;
      if (!found.has(at)) found.set(at, []);
      found.get(at).push({ c, line, name: c.dataset.name, text: c.dataset.change, more: c.dataset.more, about: "about" in c.dataset });
    }
    events = new Map([...found].sort((a, b) => a[0] - b[0]));
    cells = new Map();
    all(stories, ".story:not(.rest)").forEach(s => s.remove());
    for (const [at, list] of events) {
      const s = el("div", "", "story"), when = el("div", "", "when"), ul = el("ul");
      when.append(el("small", list.some(e => e.about) ? "About" : "What changed in"), String(at));
      for (const e of list) {
        const li = el("li");
        li.append(el("small", e.line ? e.line.querySelector("h2").textContent : "The whole plant"), el("b", e.name), el("p", e.text));
        if (e.more) li.append(el("p", e.more));
        ul.append(li);
      }
      s.append(when, ul); stories.append(s); cells.set(at, s);
    }
    const dots = $("dots"); dots.replaceChildren();
    for (const at of events.keys()) { const i = el("i"); i.style.setProperty("--p", (at - min) / (max - min)); dots.append(i); }
  }

  function paint() {
    const keys = [...events.keys()], at = year === null ? undefined : keys.filter(k => k <= year).pop();
    range.value = year === null ? min : year;
    range.style.setProperty("--at", 100 * (range.value - min) / (max - min) + "%");
    range.setAttribute("aria-valuetext", year === null ? "All years" : String(year));
    $("lines").classList.toggle("dated", year !== null);
    $("all-years").disabled = year === null;
    $("earlier").disabled = year === null || !keys.some(k => k < year);
    $("later").disabled = year !== null && !keys.some(k => k > year);
    $("later").textContent = year === null ? "Start" : "Next ›";
    const broke = page.querySelector(".broke");
    if (broke) broke.hidden = year !== null && (year < +broke.dataset.from || year > +broke.dataset.to);
    let maybe = false;
    for (const l of lines) {
      let lit = null;
      for (const w of l.owners) {
        const on = year !== null && w.from <= year && year <= w.to, m = !on && year !== null && w.maybe[0] <= year && year <= w.maybe[1];
        w.o.classList.toggle("on", on); w.o.classList.toggle("maybe", m);
        if (on || m) lit = w.o;
        if (m) maybe = true;
      }
      const changed = year !== null && (events.get(year) || []).some(e => e.line === l.node);
      l.node.classList.toggle("changed", changed);
      // With a year chosen, only the lines that were running that year show.
      l.node.hidden = "off" in l.node.dataset || (year !== null && !lit && !changed);
      if (l.steps.scrollWidth > l.steps.clientWidth) l.steps.scrollLeft = lit ? lit.parentElement.offsetLeft - l.steps.offsetLeft - 12 : 0;
    }
    if ($("key")) $("key").hidden = !maybe;
    for (const s of stories.children) s.classList.toggle("now", s === (at === undefined ? $("rest") : cells.get(at)));
    for (const s of stories.children) s.setAttribute("aria-hidden", String(!s.classList.contains("now")));
    if (at !== undefined) cells.get(at).querySelector("small").textContent = at !== year ? year + ". Last change in" : events.get(at).some(e => e.about) ? "About" : "What changed in";
    for (const b of all($("miles"), "button")) b.setAttribute("aria-pressed", String(+b.dataset.year === year));
    for (const r of all($("year-table"), "tbody tr")) r.classList.toggle("on", year !== null && +r.dataset.from <= year && year <= +r.dataset.to);
    $("say").textContent = at === undefined ? "" : cells.get(at).innerText;
    try { const u = new URL(location.href); year === null ? u.searchParams.delete("year") : u.searchParams.set("year", year); history.replaceState(null, "", u); } catch (_) { /* file preview */ }
  }
  function go(y) { year = y; paint(); }
  range.addEventListener("input", () => go(+range.value));
  $("earlier").addEventListener("click", () => go([...events.keys()].filter(k => k < year).pop()));
  $("later").addEventListener("click", () => {
    const starting = year === null;
    go([...events.keys()].find(k => starting || k > year));
    if (starting) $("timeline").scrollIntoView({ block: "start", behavior: "instant" });
  });
  $("all-years").addEventListener("click", () => go(null));
  for (const b of all($("miles"), "button")) b.addEventListener("click", () => go(+b.dataset.year));

  const opens = all(page, ".own .open"), everything = $("details-toggle");
  const show = (b, on) => b.setAttribute("aria-expanded", String(on));
  const label = () => { everything.textContent = opens.every(b => b.getAttribute("aria-expanded") === "true") ? "Hide details" : "Show all details"; };
  for (const b of opens) b.addEventListener("click", () => { show(b, b.getAttribute("aria-expanded") !== "true"); label(); });
  everything.addEventListener("click", () => { const on = everything.textContent === "Show all details"; opens.forEach(b => show(b, on)); label(); });

  for (const box of all(page, ".pick input")) box.addEventListener("change", () => {
    const ticked = new Set(all(page, ".pick input:checked").map(i => i.value));
    for (const l of lines) l.node.toggleAttribute("data-off", !l.node.dataset.line.split(" ").some(k => ticked.has(k)));
    gather(); paint();
  });
  document.addEventListener("click", e => { const p = page.querySelector(".pick"); if (p && !p.contains(e.target)) p.open = false; });

  const asked = Number(new URLSearchParams(location.search).get("year"));
  if (Number.isInteger(asked) && asked >= min && asked <= max && asked) year = asked;
  gather(); paint();
})();
