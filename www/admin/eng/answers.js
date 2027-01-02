"use strict";

/* ==========================================================================
   BAND 1: THE ANSWERS
   ========================================================================== */
/* The middle value of a list of times (the lower of two), or null. */
const middle = v => (v.length ? v.slice().sort((a, b) => a - b)[(v.length - 1) >> 1] : null);
/* The chosen time span and the one of the same length before it, in ms; no earlier one for all runs. */
function spans() {
  const now = Date.now(), from = BT.windowOf(now)[0];
  return { now: [from, Infinity], was: from === -Infinity ? null : [from - (now - from), from - 1] };
}
const beforeWords = () => "the " + BT.RANGE_WORDS[state.range].replace("last ", "") + " before";
/* One card figure from a series: {secs, n} over a window, or null. */
function seriesFigure(id, win) {
  const v = win ? (BT.series(id) || { points: [] }).points.filter(p => { const t = Date.parse(p[0]); return typeof p[1] === "number" && t >= win[0] && t <= win[1]; }).map(p => p[1]) : [];
  return v.length ? { secs: middle(v), n: v.length } : null;
}
/* "1 min 30 s faster than the 7 days before (was 4 min 4 s)". */
function changeLine(now, was) {
  if (!now || state.range === "all") return "";
  if (!was || now.n < BT.MIN_N || was.n < BT.MIN_N) return `<p class="ans-change">Not enough earlier runs to compare with ${beforeWords()}</p>`;
  const d = now.secs - was.secs;
  const same = Math.abs(d) < 0.05 * was.secs || Math.round(Math.abs(d)) === 0;
  const text = same ? "About the same as " + beforeWords() : `${dur(Math.abs(d))} ${d < 0 ? "faster" : "slower"} than ${beforeWords()}`;
  return `<p class="ans-change ${same ? "" : d < 0 ? "d-fast" : "d-slow"}">${text} (was ${dur(was.secs)})</p>`;
}
function answerCard(title, now, was, counted, lines) {
  return `<article class="inst-card">
    <div class="inst-head"><span class="inst-label">${esc(title)}</span></div>
    <div class="inst-readout"><span class="inst-val">${now ? dur(now.secs) : "not recorded in this time span"}</span></div>
    ${changeLine(now, was)}
    <p class="inst-sub">${now ? `typical of ${COMMA(now.n)} ${counted}, ${esc(BT.RANGE_WORDS[state.range])}` : ""}</p>
    ${lines.map(l => `<p class="inst-sub">${esc(l)}</p>`).join("")}
  </article>`;
}

/* The card for the whole of one change: every step and every try, as its own total, and what a panel build adds. */
function wholeCard(w) {
  const now = BT.whole(w.now), since = BT.wholeSince();
  /* An earlier span that the record does not cover is nothing to compare with. */
  const was = w.was && since != null && w.was[0] >= since ? BT.whole(w.was) : null;
  const kind = x => `${dur(x.secs)} (${x.n} ${x.n === 1 ? "change" : "changes"})`;
  const split = !now ? "" : !now.panels || now.panels.n < BT.MIN_N ? `${now.panels ? "Too few" : "No"} changes with a panel build to give a time for them.`
    : `With a panel build: ${kind(now.panels)}.${now.without ? ` Without: ${kind(now.without)}.` : ""}`;
  return answerCard("Computer working time for one change", now, was, "changes", [
    split,
    "Every run on the Mac for the change: file checks, panel builds, tests and every try at sending. Then GitHub's checks on the PR and on main, main's comparison copies, and the website build and upload. Waiting is left out, except inside GitHub's checks on main.",
    state.waits && now && now.live ? `From the first try at sending to the website live, waiting included: ${dur(now.live.secs)}.` : "",
    now && since != null && w.now[0] < since ? `Whole changes are recorded from ${dayLabel(since)}.` : ""
  ].filter(Boolean));
}

function renderInstruments() {
  const el = document.getElementById("instruments"), retries = document.getElementById("retries");
  if (!BT.feed()) {
    el.innerHTML = '<article class="inst-card"><div class="inst-head"><span class="inst-label">Times</span></div><p class="inst-sub">The times could not be read.</p></article>';
    retries.textContent = "";
    return;
  }
  const w = spans();
  el.classList.toggle("two", !state.waits);
  if (!state.waits) {
    const update = win => win && seriesFigure("deploy-site", win);
    const hosts = [["Pi computer", "deploy-pi"], ["Windows computer", "deploy-windows"], ["Pi and Windows together", "deploy-pi-win"]]
      .map(([name, id]) => [name, seriesFigure(id, w.now)]).filter(x => x[1]).map(([name, x]) => `${name}: ${dur(x.secs)} (${x.n} ${x.n === 1 ? "update" : "updates"})`);
    el.innerHTML = wholeCard(w) + answerCard("Build and upload the website", update(w.now), update(w.was), "website updates", [
      "From the start of the build to the end of the upload. The pause after the merge is left out.", ...hosts
    ]);
    renderRetries(retries);
    return;
  }
  const merged = win => {
    const x = win && seriesFigure("landing", win);
    return x || null;
  };
  const live = win => (win ? mergedToLive(win[0], win[1]) : []);
  const hostsNow = live(w.now), hostsWas = live(w.was);
  const host = list => { const h = list[0]; return h && h.n ? { secs: h.median, n: h.n } : null; };
  const others = hostsNow.slice(1).map(h => `${h.name} computer: ${h.n ? dur(h.median) + " (" + h.n + (h.n === 1 ? " update)" : " updates)") : "none"}`);
  const ready = seriesFigure("ready-total", w.now);
  el.innerHTML = answerCard("PR opened to merged", merged(w.now), merged(w.was), "changes", [
    "From the PR being opened, including waiting for a review, for another change and for you.",
    ready ? `Before that, the Mac's work to send it takes about ${dur(ready.secs)}.` : ""
  ].filter(Boolean)) +
    answerCard("Merged to website live", host(hostsNow), host(hostsWas), "website updates", [
      "Counts website updates that started within an hour of a merge.", ...others
    ]) +
    wholeCard(w);
  renderRetries(retries);
}

/* Did it pass first time: of the changes that got through, and of all GitHub check runs. */
function renderRetries(retries) {
  const first = BT.measures().find(m => m.id === "first"), o = BT.outcomes();
  const per100 = r => Math.round(r * 100);
  retries.textContent = [
    first.now ? `${per100(first.now.rate)} of every 100 changes got through the Mac's checks and tests on the first try${first.before ? ` (${per100(first.before.rate)} in ${beforeWords()})` : ""}. Changes that never got through are left out.` : "",
    o.ciRuns ? `${COMMA(o.ciFailed)} of ${COMMA(o.ciRuns)} check runs on GitHub failed (${per100(o.ciFailed / o.ciRuns)} in 100).` : ""
  ].filter(Boolean).join(" ");
}
