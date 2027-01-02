"use strict";

/* Build Times: the runs, the task and check names, and the panel build's tasks. */
/* Every figure on this page is read from the build-times feed (admin/build-times.js); a run the feed has no point for says "not recorded". */
const BT = window.HartBuildTimes;

/* The five runs: the feed series each one reads. */
const RUN_DEFS = [
  { id: "panels-cold", station: "panels", cache: "cold",   label: "Build the panels, no cache", series: "panels-cold" },
  { id: "panels-warm", station: "panels", cache: "warm",   label: "Build the panels, cache used", series: "panels-warm" },
  { id: "static-warm", station: "static", cache: "single", label: "Quick file checks", series: "static-warm" },
  { id: "unit",        station: "unit",   cache: "single", label: "Tests and build comparison",   series: "ready-tests" },
  { id: "checks",      station: "checks", cache: "single", label: "Checks before sending", series: "ready-checks" }
];
/* Lane label-cold: the cold runs logged on 22 Dec before 15:00 UTC (lane T5) ran with SCHEMATIC_CACHE= (cache off); the 20 Dec cold run and the runs from 16:11 UTC (timing window) had an empty cache dir with the cache on. Only a history row tells them apart. */
const COLD_CACHE_OFF_FROM = "2026-12-22T00:00:00Z";
const COLD_CACHE_OFF_TO = "2026-12-22T15:00:00Z";
/* "3 s – 5 s · 4 runs", or "3 s every run · 4 runs" when both ends print the same. */
const secs = v => v == null ? "not recorded" : (Math.round(v * 10) / 10) + " s";

/* The measured runs for the chosen range: median seconds (null when not recorded), n, latest date. */
function runs() {
  return RUN_DEFS.map(d => {
    const st = BT.stat(d.series, state.range);
    const sub = st
      ? `${st.n} ${st.n === 1 ? "run" : "runs"}, the latest ${BT.dateLabel(st.last)}, from ${secs(st.low)} to ${secs(st.high)}`
      : "not recorded in this time span";
    return Object.assign({}, d, { secs: st ? st.median : null, st, sub });
  });
}
/* #2958 split the checks step in two populations: before it a median of about 50 s, since it 13 to 17 s. The date is in
   build-times.js (CHECKS_CHANGE), so the next such change is one edit. */
const CC = BT.CHECKS_CHANGE, CC_MS = Date.parse(CC.ts);
const CC_DAY = new Date(CC_MS).getUTCDate() + " " + ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][new Date(CC_MS).getUTCMonth()];
const runById = id => runs().find(r => r.id === id);

/* What each panels step does. The seconds come from the feed. */
const STEP_INFO = {
  "permanent-numbers": ["Keeps each switch, mast and block on the same permanent number it had in the last plan.", "step"],
  "hands": ["Records which way each switch points on the plan.", "step"],
  "station-sets": ["Lists every level's stations and control points.", "step"],
  "staging-sets": ["The old name of station-sets.", "step"],
  "main-route": ["Works out the main line's route and mile order.", "step"],
  "device-map": ["Names every turnout, block, sensor and signal on every level.", "step"],
  "new-numbers": ["Gives numbers to the blocks and masts that are new in the plan.", "step"],
  "plan-lengths": ["Checks the block lengths against the AnyRail plan.", "guard"],
  "masts": ["Lists every level's signal masts and heads.", "step"],
  "panel-items": ["Adds the panel's status lamps and items to the device list.", "step"],
  "signals": ["Writes the signals the schematic draws.", "step"],
  "head-plan": ["Plans the signal heads, which the CATS desks read.", "step"],
  "schematic": ["Draws the track schematic and the station pages.", "step"],
  "sml-current": ["Checks that JMRI's signal logic still fits the masts, turnouts, blocks and track.", "guard"],
  "tables": ["Writes the JMRI tables file, with the Layout Editor panel and the signal logic.", "step"],
  "signals-sync": ["Retired step, shown only while there are still runs with it. It checked that the signal files agree.", "guard"],
  "device-master": ["Checks the device list against the tables file and the schematic.", "guard"],
  "cats": ["Builds the CATS dispatcher desks.", "step"],
  "approved-desks": ["Checks the CATS desks still match the ones you approved.", "guard"],
  "approved-live": ["Checks the Layout Editor panel still matches the one you approved.", "guard"]
};
const SITE_BUILDS = "Every build of the site, trial copies included.";
/* What each file check does, by its name in the scripts. */
const CHECK_INFO = {
  "archive-catalogue": "The history archive's list has a row for every item and logo.",
  "crew-json": "The crew list on the website matches the crew file.",
  "data-schemas": "Every data file has the columns and values its description allows.",
  "fleet-gallery": "The rolling stock gallery matches the car and loco files.",
  "hart-trains": "The CATS train list matches the train file.",
  "hartlib-not-installed": "The shared code library is read from the repo, not from an installed copy.",
  "jmri-additions": "The counts on the \"How JMRI runs the layout\" page are right.",
  "layout-docs": "The layout documentation page matches the layout's data.",
  "layout-index": "The website's layout index matches the layout's data.",
  "layout-index-cats": "The clickable spots on the CATS desks match the devices.",
  "layout-runner": "The panels, signal logic, wiring and layout facts agree.",
  "levels-page": "The track plan page matches the plan.",
  "loco-refs": "Every loco named in a roster or train is in the loco file.",
  "operations-settings": "Operations Pro still has the settings it needs.",
  "repo-guide": "The repository guide's lists and counts are right.",
  "roster-locos": "The DecoderPro roster matches the loco file.",
  "speedmatch-routes": "The speed-matching routes match the blocks, switches and JMRI tables.",
  "tables-browser": "The page that shows the JMRI tables matches the tables file.",
  "track-lengths": "The track length list matches the block lengths in the JMRI tables.",
  "train-symbols": "Every train named anywhere is in the train file.",
  "wiring-frozen": "Main and upper level wiring changed only through the step that freezes it.",
  "wiring-json": "The wiring viewer on the website matches the wiring data.",
  "wiring-v86": "The wiring inventory spreadsheet matches the wiring data.",
  "private-hosts": "No server details are in the files being sent.",
  "public-text": "No private name or email address would be published.",
  "ux-changed-pages": "Checks the web pages the change touches against the page rules.",
  "plan-checks": "Checks that need the AnyRail plan file, which GitHub does not have."
};
/* [name, description, kind, warm [median, low, high, n], cold [median, low, high, n]]; cold is not recorded in the feed. */
function psteps() {
  const feed = BT.feed();
  const list = feed && feed.panel_steps ? feed.panel_steps.steps : [];
  return list.map(s => {
    const info = STEP_INFO[s.id] || ["", "step"];
    const w = s.warm ? [s.warm.median, s.warm.low, s.warm.high, s.warm.n] : [null, null, null, 0];
    return [s.id, info[0], info[1], w, [null, null, null, 0]];
  });
}
