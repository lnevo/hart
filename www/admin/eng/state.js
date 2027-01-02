"use strict";

/* Build Times: what the page is set to, what the feed lacks, and how a time is written. */
function gaps() {
  const out = [];
  RUN_DEFS.forEach(d => { if (!BT.series(d.series)) out.push(`${d.label} has no recorded times.`); });
  const feed = BT.feed();
  const steps = feed && feed.panel_steps && feed.panel_steps.measured;
  const split = BT.prSplit();
  if (split.unsplit.length) out.push(`${COMMA(split.unsplit.length)} older GitHub runs do not say whether the change was code or documents only. They count only in the older days and periods, where every check run is counted together.`);
  out.push("GitHub runs record whether the cache was used only for code changes, and the oldest runs do not record it.");
  out.push("The Mac's record does not say whether a change was code or documents only, so Mac times mix the two.");
  out.push("A failed GitHub run does not say what kind of change it was.");
  out.push("On GitHub the checks run as one part (three test groups before 30 Dec). Since #" + CC.pr + " (" + CC_DAY + ") the Mac runs only a few of the checks before sending, and GitHub runs the rest.");
  out.push("Tests and build comparison runs only the tests a change touches, so its time depends on the change and on how busy the Mac is.");
  if (steps) out.push(`The panel build's tasks are timed only on runs with the cache used. The latest is from ${BT.dateLabel(steps)}.`);
  out.push("Times from the Mac cover only runs made on that Mac, from when each thing started being recorded.");
  out.push("GitHub times are from runs that passed. Failed and cancelled runs are only in the failed count.");
  out.push("The time from PR opened to merged is read from GitHub. A change counts when its checks passed and could be read.");
  out.push("CPU times come from the Mac. Runs from before they were recorded have none, and GitHub runs have none.");
  out.push("The waiting figures count waits of " + WAIT_MIN + " seconds or longer. What is waiting at this moment is not recorded.");
  return out;
}

const state = {
  panelMode: "both",
  panelSortCold: false,
  range: "7d",
  waits: false
};
BT.setRange(state.range);
/* "Include waiting" is remembered in this browser; off unless it was ticked. */
const WAITS_KEY = "hart-build-waits";
try { state.waits = localStorage.getItem(WAITS_KEY) === "1"; } catch (e) { /* storage blocked */ }
/* The mark on a figure the feed cannot split into waiting and work, shown while waiting is left out. */
const HAS_WAITS = "includes waiting";

const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function fmt(s) {
  if (s == null) return "–";
  if (s >= 120) return (s / 60).toFixed(1).replace(/\.0$/, "") + " min";
  return (Math.round(s * 10) / 10).toString().replace(/\.0$/, "") + " s";
}
