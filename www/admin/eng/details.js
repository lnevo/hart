"use strict";

/* ==========================================================================
   DETAILS: PROCESSOR USE AND SOURCES
   ========================================================================== */
function renderDeck() {
  /* CPU time against wall time from the step-timings log's CPU column (feed series "cpu" points), for the range chosen above. */
  const cards = runs().map(j => ({ j, c: BT.cpuStat(j.series, state.range) }));
  const have = cards.filter(x => x.c);
  const top = Math.max(2, Math.ceil(Math.max(0, ...have.map(x => x.c.cores || 0))));
  const gauge = (j, c) => {
    if (!c || c.cores == null) return `<svg width="96" height="76" viewBox="0 0 96 76" role="img" aria-label="${esc(j.label)} CPU dial: not recorded in this time span">
            <path d="M 10 52 A 38 38 0 0 1 86 52" fill="none" stroke="var(--border-strong)" stroke-width="6" stroke-dasharray="5 4"/>
            <circle cx="48" cy="52" r="4" fill="var(--text-muted)"/>
            <text x="48" y="72" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="12">No data</text>
          </svg>`;
    const a = Math.PI * (1 - Math.min(1, c.cores / top));
    return `<svg width="96" height="76" viewBox="0 0 96 76" role="img" aria-label="${esc(j.label)}: ${c.cores.toFixed(1)} cores busy on average, on a scale of ${top}">
            <path d="M 10 52 A 38 38 0 0 1 86 52" fill="none" stroke="var(--border-strong)" stroke-width="6"/>
            <line x1="48" y1="52" x2="${(48 + 34 * Math.cos(a)).toFixed(1)}" y2="${(52 - 34 * Math.sin(a)).toFixed(1)}" stroke="var(--brand)" stroke-width="2.5"/>
            <circle cx="48" cy="52" r="4" fill="var(--brand)"/>
            <text x="48" y="73" text-anchor="middle" fill="var(--text)" font-family="var(--font-mono)" font-size="14" font-weight="700">${c.cores.toFixed(1)} cores</text>
          </svg>`;
  };
  document.getElementById("cpu-sub").textContent = `"Clock time" is how long the run took. "CPU time" is the work of all the Mac's cores added together, so it is more than the clock time when several cores work at once. The dial shows how many cores were busy on average, from 0 to ${top}. Typical values over the time span.`;
  document.getElementById("panel-cpu").innerHTML = `
    <div class="cpu-bay-grid">
      ${cards.map(({ j, c }) => `
        <article class="cpu-gauge-card">
          ${gauge(j, c)}
          <div>
            <h3>${esc(j.label)}</h3>
            <p>${esc(j.sub)}</p>
            <div class="cpu-meta">
              <span>Clock time: <strong>${secs(j.secs)}</strong></span>
              <span>CPU time: ${c ? `<strong>${secs(c.median)}</strong> (${c.n} runs)` : "<em>not recorded in this time span</em>"}</span>
            </div>
          </div>
        </article>
      `).join("")}
    </div>
  `;

  document.getElementById("panel-gaps").innerHTML = `
    <p class="insp-blurb" style="margin-bottom:12px">The times come from two places: GitHub's history of its check runs, and a record the scripts keep on your Mac. This is what they do not hold:</p>
    <ul class="gaps-grid">${gaps().map(g => `<li>${esc(g)}</li>`).join("")}</ul>
  `;
}

/* ==========================================================================
   WIRING
   ========================================================================== */
/* Picks a stage: marks its row and shows its tasks in the second table. */
function selectStage(id) {
  traceState.station = traceState.shown = id;
  traceState.hist = false;
  document.querySelectorAll("#trace-chart .ec-row[data-step]").forEach(el => {
    const on = el.dataset.step === id;
    el.classList.toggle("on", on);
    el.setAttribute("aria-selected", on);
  });
  renderInside();
}
