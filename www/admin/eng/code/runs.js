"use strict";
const span = s => {
  if (s < 60) return s < 1 ? "<1 s" : `${s} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
};

/* One line for each program, by its running time; its code opens in the breakdown above. */
function drawRuns(block) {
  if (!block) {
    $("runs-body").innerHTML = '<p class="cs-none">not recorded</p>';
    return;
  }
  $("runs-sub").textContent = `Running time in the last ${block.hours} hours. Not recorded here: checks on GitHub, the Mac's other scheduled jobs, the small scripts inside agent sessions, and programs on the Pi and Windows.`;
  const max = block.rows[0].total || 1;
  const since = r => r.since ? ` Recorded since ${new Date(r.since).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}.` : "";
  $("runs-body").innerHTML = `<div class="rn-list"><div class="rn-row rn-head"><span>Program</span><span class="rn-bar" style="background:none"></span><span>Runs</span><span>Typical</span><span>Total</span></div>${block.rows.map(r => {
    const lines = files.filter(f => f.area === r.area && f.topic === r.topic).reduce((t, f) => t + f.lines, 0);
    const code = lines ? `<button type="button" data-area="${esc(r.area)}" data-topic="${esc(r.topic)}">${esc(r.area)} › ${esc(r.topic)}, ${count(lines, "lines")}</button>` : "";
    const none = r.since === null ? "not recorded" : "none";
    return `<div class="rn-row"><span class="rn-name"><b>${esc(r.name)}</b><small>${esc(r.what)}.${since(r)}</small>${code}</span><span class="rn-bar" aria-hidden="true"><i style="width:${100 * r.total / max}%;background:${areaHue(r.area)}"></i></span><span>${r.runs ? fmt(r.runs) : "0"}</span><span>${r.runs ? esc(span(r.typical)) : "—"}</span><span class="rn-total">${r.runs ? span(r.total) : none}</span></div>`;
  }).join("")}</div>`;
}

$("runs-body").addEventListener("click", e => {
  const b = e.target.closest("[data-topic]");
  if (!b) return;
  place = [b.dataset.area, b.dataset.topic];
  only = "";
  back = stepsTo(place);
  drawExplore();
  $("position").focus({ preventScroll: true });
  $("explore").scrollIntoView({ block: "start" });
});

/* The way back to a view reached by the location line: one step for each level above it. */
const stepsTo = path => path.map((open, i) => ({ place: path.slice(0, i), only: "", open }));

function go(d) {
  let from = null;
  if ("back" in d) {
    from = back.pop();
    ({ place, only } = from);
  } else if ("depth" in d || "clear" in d || (d.kind && d.kind === only)) {
    if ("depth" in d) place = place.slice(0, +d.depth);
    only = "";
    back = stepsTo(place);
  } else {
    back.push({ place, only, open: d.open, kind: d.kind });
    if ("open" in d) place = place.concat(d.open);
    else only = d.kind;
  }
  drawExplore();
  const target = from && Array.from($("explore").querySelectorAll("button")).find(el => from.open ? el.dataset.open === from.open : el.dataset.kind === from.kind);
  (target || $("position")).focus({ preventScroll: true });
  if (target) target.scrollIntoView({ block: "nearest" });
  else $("explore").scrollIntoView({ block: "start" });
}

$("explore").addEventListener("click", e => {
  const b = e.target.closest("button,g[data-open],g[data-kind]");
  if (b && !b.disabled) go(b.dataset);
});
document.querySelector(".cx-mode").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b || b.dataset.unit === unit) return;
  unit = b.dataset.unit;
  document.querySelectorAll(".cx-mode button").forEach(x => x.setAttribute("aria-pressed", x === b));
  if (files.length) drawExplore();
  else renderCodeSize();
});
/* A slice, its name and its row light up together. */
function lightUp(e) {
  const el = e.type === "focusin" || e.type === "pointerover" ? e.target.closest("[data-open]") : null;
  $("explore").querySelectorAll("[data-open]").forEach(n => n.classList.toggle("cx-matched", !!el && n.dataset.open === el.dataset.open));
}
for (const type of ["focusin", "focusout", "pointerover", "pointerleave"]) $("explore").addEventListener(type, lightUp);

