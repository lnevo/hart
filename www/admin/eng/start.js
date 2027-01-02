"use strict";

/* Build Times: the controls, and the first draw once the feed is read. Loads after the other files. */
function renderRange() {
  const feed = BT.feed();
  document.getElementById("range-select").value = state.range;
  document.getElementById("feed-built").textContent = feed && typeof feed.built === "string" ? feed.built.replace("T", " ").replace("Z", " UTC") : "not recorded";
  document.getElementById("range-note").textContent = feed ? "" : "The times could not be read.";
  document.getElementById("waits-check").checked = state.waits;
  document.getElementById("waits-said").textContent = state.waits ? "Waiting is included, so these are the times you wait." : "Waiting is left out, so these are the times the computers spend working.";
  renderTimeline();
  renderCompare();
}

document.getElementById("range-select").addEventListener("change", e => {
  state.range = e.target.value;
  BT.setRange(state.range);
  renderAll();
});

const waitsPane = document.getElementById("waits-pane");
waitsPane.open = state.waits;
/* The waits chart is drawn to the pane's width, which it has only once open. */
waitsPane.addEventListener("toggle", () => { if (waitsPane.open) renderTimeline(); });
document.getElementById("waits-check").addEventListener("change", e => {
  state.waits = waitsPane.open = e.target.checked;
  try { localStorage.setItem(WAITS_KEY, state.waits ? "1" : "0"); } catch (err) { /* storage blocked */ }
  renderAll();
});

function renderAll() {
  renderRange();
  renderInstruments();
  renderTrace();
  renderDeck();
}

BT.onLoad(renderAll);

// Draw the plot again when its pane changes width.
let plotW = 0;
function fitStringline() {
  const w = document.getElementById("trace-wrap").clientWidth;
  if (w && w !== plotW) { plotW = w; renderTimeline(); }
}
new ResizeObserver(fitStringline).observe(document.getElementById("trace-wrap"));
fitStringline();
