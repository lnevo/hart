"use strict";

/* Build Times: the headline times and the stages on one clock. */
const FACTORY_IS = "The last send is the typical run on the Mac that sent a change, plus GitHub's typical checks on the PR. Waiting is left out where it was recorded.";
function factoryTime(view, last) {
  const parts = [["Mac", view.factory.mac], ["GitHub", view.factory.github]];
  const got = parts.filter(p => p[1]), gone = parts.filter(p => !p[1]).map(p => p[0]);
  const why = last ? "no runs recorded" : "fewer than " + BT.MIN_N + " runs";
  if (!got.length) return `<small>Last send and GitHub's checks</small><small>${why} on the Mac or on GitHub</small>`;
  return `<small>Last send and GitHub's checks</small><b>${mss(got.reduce((t, p) => t + Math.round(p[1].median), 0))}</b>` +
    `<small>${got.map(p => `${p[0]} ${mss(p[1].median)} (${p[1].n} ${p[1].n === 1 ? "run" : "runs"})`).join(" + ")}</small>` +
    (gone.length ? `<small class="trace-partial">${gone[0]} not counted: ${why}</small>` : "");
}
function headlineTimes(view) {
  const { last, current } = pickedPeriod();
  if (!state.waits) return factoryTime(view, last);
  const live = mergedToLive(view.from, view.to, last).map(h => `<small>${esc(h.name)}: ${h.n ? `typical ${mss(h.median)}, fastest ${mss(h.best)} · ${h.n} ${h.n === 1 ? "update" : "updates"}` : "no runs recorded"}</small>`).join("");
  return factoryTime(view, last) +
    `<small class="trace-gap">Merged to live (${last ? (last === 1 ? "the newest update of each" : "the newest " + last + " updates of each") : current ? "updates, " + esc(BT.RANGE_WORDS[state.range]) : "updates since " + esc(dayLabel(view.from))})</small>${live}`;
}

function renderTrace() {
  const chart = document.getElementById("trace-chart"), head = document.getElementById("trace-head");
  const note = document.getElementById("trace-note"), pick = document.getElementById("trace-period");
  const periods = tracePeriods();
  /* A milestone's choice says what a whole change took then. */
  const optionText = p => {
    const x = p.last || p.current ? null : wholeOf(p);
    return p.name + (p.last || p.current ? "" : ` (${p.info.replace("runs from ", "")})${x ? " · " + dur(x.secs) + " a change" : ""}`);
  };
  if (pick.options.length) periods.forEach((p, i) => { pick.options[i].textContent = optionText(p); });
  else {
    pick.innerHTML = periods.map((p, i) => `<option value="p${i}">${esc(optionText(p))}</option>`).join("");
    pick.addEventListener("change", () => { traceState.pick = pick.value; renderTrace(); });
    document.getElementById("trace-cache").addEventListener("change", e => { traceState.cache = e.target.value; renderTrace(); });
  }
  document.getElementById("trace-cache").value = traceState.cache;
  pick.value = traceState.pick;
  const per = periods[Number(traceState.pick.slice(1))], cmp = comparator(periods);
  const view = periodRows(per), rows = view.rows;
  const ovView = cmp ? cmp.view : null;
  /* The thin overlay: the rows of now, by station, on the same clock. */
  const ovOf = id => (!cmp ? [] : ovView.rows.filter(r => r.step === id && r.x).map(r => ({ s0: r.s0, l: r.x.median, name: r.name })));
  const one = per.last === 1;
  const saved = traceState.cache === "cold" ? "with no cache" : "with the cache used";
  document.getElementById("trace-period-info").textContent = (cmp
    ? `Dark bars: ${per.name} (${per.info.replace("runs from ", "")}). Grey bars: now, the runs in ${inWords()}.${state.waits && per.to !== Infinity ? " PR opened to merged has no figure for earlier days." : ""}`
    : per.current ? `The runs in ${inWords()}.`
    : one ? "The newest run of each stage. They are not all from the same change." : `The newest ${per.last} runs of each stage.`)
    + ` Build the panels and GitHub's checks on the PR count only runs ${saved}. The cache is work kept from an earlier run so it need not be done again.`;
  document.getElementById("trace-title").textContent = per.current ? "Where the time goes" : "Where the time goes · " + per.name;
  document.getElementById("trace-sub").textContent = "A change goes through these stages from top to bottom. Each bar is " + (one ? "the newest run" : "the typical time") + " of one stage. " + (state.waits ? "PR opened to merged is the whole time on GitHub, so GitHub's checks and the review happen inside it. " : "") + "Pick a stage to see its tasks below.";
  const len = r => r.l;
  /* One whole change in this period, and for an earlier one the same now. */
  const told = wholeOf(per), toldNow = cmp ? wholeOf(currentPeriod()) : null;
  /* Where the time went: the three longest steps. */
  const timed = rows.filter(r => r.l != null && r.kind !== "gap" && r.kind !== "none" && !r.side && !r.out && r.step !== "land");
  const top = timed.slice().sort((p, q) => len(q) - len(p)).slice(0, 3).filter(r => len(r) >= 1);
  const why = top.length ? "The longest stages: " + top.map(r => `${esc(r.name.replace(/\s+·\s+run 1$/, ""))} <b>${mss(len(r))}</b>`).join(", ") + "." : "";
  const partial = view.missing.length ? `No time shown, ${per.last ? "no runs recorded" : "fewer than " + BT.MIN_N + " runs"}: ${esc(view.missing.join(", "))}` : "";
  const fewNote = view.fewCold ? `<small class="trace-partial">${esc(view.fewCold)}</small>` : "";
  const gaps_ = (partial ? `<small class="trace-partial">${partial}</small>` : "") + fewNote;
  const side = (told ? `<small>Whole change</small><b>${mss(told.secs)}</b><small class="trace-whole">${toldNow ? "now " + mss(toldNow.secs) : ""}</small>` : "") + headlineTimes(view) + gaps_;
  head.innerHTML = `<div class="trace-top"><div><p class="trace-why">${why}</p></div>${side ? `<div class="trace-total">${side}</div>` : ""}</div><p class="trace-vs">${per.past ? pastNote(per.past) + " " : ""}${FACTORY_IS}</p>`;
  const longest = timed.filter(r => r.step !== "wait").sort((p, q) => len(q) - len(p))[0];
  if (!state.waits && WAIT_STOPS.includes(traceState.station)) traceState.station = null;
  traceState.shown = traceState.station || (longest ? longest.step : "checks");
  /* The chart. The axis reaches the longer of the journey and the overlay, in 5-minute steps. */
  const limit = Math.ceil(Math.max(view.reach, ovView ? ovView.reach : 0, 1) / 300) * 300;
  const pct = s => (100 * s / limit).toFixed(2) + "%";
  const ticks = Array.from({ length: limit / 300 + 1 }, (_, i) => i * 300);
  const cols = per ? " per" : "";
  const cell = (c, t) => `<span class="ec-c ${c}" role="cell">${t}</span>`;
  const place = (r, endS) => endS > limit * 0.62 ? `right:calc(${pct(limit - r.s0)} + 9px)` : `left:calc(${pct(endS)} + 9px)`;
  let html = `<div class="ec-row ec-head${cols}" role="row"><span class="ec-c" role="columnheader">Where</span><span class="ec-c" role="columnheader">Stage</span><span class="ec-c ec-num" role="columnheader">Starts</span><span class="ec-c ec-num" role="columnheader">${one ? "Time" : "Typical"}</span>${per ? `<span class="ec-c ec-num" role="columnheader">Runs</span><span class="ec-c ec-num" role="columnheader">${cmp ? "Now" : ""}</span>` : ""}<div class="ec-track" role="columnheader">${ticks.map(t => `<span class="ec-axis" style="left:${pct(t)}">${t / 60}${t ? "" : " min"}</span>`).join("")}</div></div>`;
  /* Each group's working time in one change, and the whole change under the last stage: from each change's own record. */
  const groupSum = id => {
    const x = told && told.groups[id], y = toldNow && toldNow.groups[id];
    if (!x) return "";
    return `<span class="ec-sum" role="cell">${id === "making" ? `<b>${mss(x.secs)}</b> in the ${x.n} of ${told.n} changes that ran these` : `<b>${mss(x.secs)}</b> in one change${id === "send" ? ", every try" : id === "after" ? ", added together" : ""}`}${y ? `, now ${mss(y.secs)}` : ""}</span>`;
  };
  rows.forEach(r => {
    const mine = per ? ovOf(r.step) : [];
    let bars = "", num = "";
    if (per) { const cs = mine.reduce((t, o) => t + len(o), 0); num = cell("ec-num", r.x ? r.x.n : "") + cell("ec-num", mine.length ? mss(cs) + (r.x ? ` <small>${r.x.median === cs ? "same" : mss(Math.abs(r.x.median - cs)) + (r.x.median > cs ? " faster" : " slower")}</small>` : "") : ""); }
    if (r.kind === "none") bars = per ? "" : `<span class="ec-tag" style="left:9px">${esc(r.note)}</span>`;
    else {
      bars = `<i class="ec-bar ${r.kind}" style="left:${pct(r.s0)};width:${pct(r.l)}" title="${esc(r.name)}: ${mss(r.s0)} to ${mss(r.s0 + r.l)}${r.x ? (r.x.whole ? ". PR opened to merged, " + landingRuns(r.x.n, per.last) : r.x.worked ? "" : per.last ? ". " + lastWords(r.x, per.last) : ". Typical of " + r.x.n + " runs") : ""}"></i>`;
      const endS = r.s0 + r.l;
      if (r.note) bars += `<span class="ec-tag" style="${place(r, endS)}">${esc(r.note)}</span>`;
    }
    mine.forEach(o => { bars += `<i class="ec-bar ec-ov" style="left:${pct(o.s0)};width:${pct(o.l)}" title="Now, ${esc(o.name)}: ${mss(o.s0)} to ${mss(o.s0 + o.l)}"></i>`; });
    const none = r.kind === "none";
    const on = r.step === traceState.shown;
    if (r.group) html += `<div class="ec-group" role="row"><span role="cell">${esc(r.group)}</span>${groupSum(r.sum)}</div>`;
    html += `<div class="ec-row ${r.kind}${r.par ? " parallel" : ""}${r.first ? " first" : ""}${cols}${on ? " on" : ""}" role="row" data-step="${r.step}" tabindex="0" aria-selected="${on}">${cell("ec-mp", esc(r.mp))}<b class="ec-c ec-name" role="cell">${esc(r.name)}<small>${esc(r.does)}</small></b>${cell("ec-num", r.s0 == null ? "" : mss(r.s0))}${cell("ec-num", r.l == null ? (per && none ? `<span class="ec-only">${r.few ? "too few runs" : (r.step === "github" && coldGap(per.to)) || NO_RUNS(r.step)}</span>` : "") : mss(r.l))}${num}<div class="ec-track" role="cell">${bars}</div></div>`;
  });
  html += `<div class="ec-group ec-whole" role="row"><span role="cell">Whole change, every step and every try</span><span class="ec-sum" role="cell">${told ? `<b>${mss(told.secs)}</b> ${told.n === 1 ? "the newest change" : `typical of ${COMMA(told.n)} changes`}${toldNow ? `, now ${mss(toldNow.secs)}` : ""}` : "not recorded for these runs"}</span></div>`;
  chart.style.setProperty("--ec-step", pct(300));
  chart.innerHTML = html;
  document.querySelectorAll("#trace-chart .ec-row[data-step]").forEach(el => {
    el.addEventListener("click", () => selectStage(el.dataset.step));
    el.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectStage(el.dataset.step); } });
  });
  chart.setAttribute("aria-label", `Typical time of each stage${partial ? ", " + partial : ""}, one row a stage${cmp ? ", with now on the same clock" : ""}`);
  /* The key and the notes under the chart. */
  note.innerHTML = `<ul class="ec-key"><li><i class="ec-bar"></i>${cmp ? esc(per.name) : one ? "Newest run" : "Typical time"}</li>${cmp ? '<li><i class="ec-bar ec-ov"></i>Now</li>' : ""}<li><i class="ec-bar ec-key-par"></i>After the merge</li><li>Times are minutes:seconds</li></ul>` +
    `<p class="trace-key">The times beside the headings and the whole change are working time, taken from each change's own total. The typical times of the stages do not add up to them exactly, because most changes skip some stages and some take more than one try at sending.</p><p class="trace-key">The website is built in three of these stages: as a trial copy in Tests and build comparison, from main in Build main's comparison copies, and for upload in Build and upload the website.${state.waits ? " An update of the layout computers waits for the shaded stages at the bottom." : ""} ${per.last ? "" : `A stage needs at least ${BT.MIN_N} runs to show a time. `}Commit, push and open the PR is not timed on its own: it is the whole run on the Mac less the checks and tests before it.</p>`;
  renderInside();
}
