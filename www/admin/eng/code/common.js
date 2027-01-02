"use strict";

/* Every figure on this page is read from the build-times feed (admin/build-times.js); what the feed lacks says "not recorded". */
const BT = window.HartBuildTimes;

const $ = id => document.getElementById(id);
const esc = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const fmt = n => n.toLocaleString("en-US");
const KINDS = [["rc", "Railroad code", "railroad_code"], ["rt", "Railroad tests", "railroad_tests"], ["fc", "Factory code", "factory_code"], ["ft", "Factory tests", "factory_tests"]];
const LEVELS = ["area", "topic", "folder", "file"];
const HOLDS = {
  Layout: "Panels, signals, dispatcher desks",
  Factory: "Agents, checks, shipping",
  Site: "Public and admin sites",
  Operations: "Car cards, crews, trains",
  Control: "Computers, deploys, messages",
  Documents: "Wiring and benchwork",
  Core: "Shared library"
};
/* Where each area's name stands beside the ring, clear of the others: name x, y, then the end of its line. An area not here is in the list only. */
const SPOTS = {
  Layout: [329, 111, 306, 132], Factory: [258, 290, 228, 281], Site: [32, 216, 61, 204], Operations: [40, 79, 77, 96],
  Control: [68, 26, 95, 42], Documents: [159, 23, 164, 45], Core: [243, 24, 219, 42]
};
const ICONS = {
  next: "M9 5l7 7-7 7", back: "M20 12H4m7-7-7 7 7 7", down: "M12 3v18m-7-7 7 7 7-7", close: "M6 6l12 12M6 18 18 6",
  areas: "M3 3h7v7H3ZM14 3h7v7h-7ZM3 14h7v7H3ZM14 14h7v7h-7Z"
};
const icon = name => `<svg class="cx-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name]}"/></svg>`;
const dot = (k, hue) => `<i aria-hidden="true" class="cx-dot cx-hue" style="--hue:${hue};background:${kindInk(k)}"></i>`;
/* The colour of a part goes with its name: an area by this list, a topic by its size within its area, whatever is picked. Darker is code, lighter is tests. */
const AREA_ORDER = ["Layout", "Factory", "Site", "Operations", "Control", "Documents", "Core", "Other"];
let topicOrder = {};
const NEUTRAL = "var(--text-muted)";
const hueAt = i => i >= 0 && i < 10 ? `var(--part-${i + 1})` : NEUTRAL;
const areaHue = area => hueAt(AREA_ORDER.indexOf(area));
const hueOf = (area, topic) => topic === undefined ? areaHue(area) : hueAt(topicOrder[area].indexOf(topic));
/* The colour of a row or slice in the present view: its own for an area or a topic, its topic's further in. */
const partHue = name => place.length > 1 ? hueOf(place[0], place[1]) : place.length ? hueOf(place[0], name) : hueOf(name);
const kindInk = k => k[1] === "c" ? "var(--code)" : "var(--tests)";
const SHADES = [["rc", "fc"], ["rt", "ft"]];
const cap = s => s[0].toUpperCase() + s.slice(1);

/* place is the path of picks (area, topic, folder, file), only is a kind, back holds the earlier views. */
let files = [], unit = "lines", place = [], only = "", back = [];
const other = () => unit === "lines" ? "files" : "lines";
const kindName = k => KINDS.find(a => a[0] === k)[1];
const count = (n, u) => `${fmt(n)} ${n === 1 ? u.slice(0, -1) : u}`;

function pct(n, d) {
  if (!d) return "—";
  const x = n * 100 / d;
  if (!n) return "0%";
  if (n === d) return "100%";
  return x < .1 ? "<0.1%" : x >= 99.95 ? ">99.9%" : Number(x.toFixed(x < 1 ? 2 : 1)) + "%";
}

