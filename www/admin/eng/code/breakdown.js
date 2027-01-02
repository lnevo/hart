"use strict";
// The breakdown: the ring, the kinds and the list.
function loadFiles(block) {
  if (!block) {
    $("explore").innerHTML = '<p class="cs-none">not recorded</p>';
    return;
  }
  const tone = block.kinds.map(key => KINDS.find(k => k[2] === key)[0]);
  files = Object.entries(block.areas).flatMap(([area, topics]) => Object.entries(topics).flatMap(([topic, rows]) => rows.map(([path, lines, kind]) => {
    const at = path.lastIndexOf("/");
    return { area, topic, path, lines, k: tone[kind], folder: at < 0 ? "Top folder" : path.slice(0, at), file: path.slice(at + 1) };
  })));
  topicOrder = Object.fromEntries(Object.keys(block.areas).map(area => {
    const size = Object.entries(block.areas[area]).map(([topic, rows]) => [topic, rows.reduce((t, r) => t + r[1], 0)]);
    return [area, size.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(t => t[0])];
  }));
  $("code-commit").textContent = "Files as of " + block.commit.slice(0, 8);
  drawExplore();
}

function stats(rows) {
  const o = { files: rows.length, lines: 0, rc: 0, rt: 0, fc: 0, ft: 0 };
  for (const f of rows) {
    o.lines += f.lines;
    o[f.k] += unit === "lines" ? f.lines : 1;
  }
  return o;
}

function groupsOf(rows, key) {
  const groups = new Map();
  for (const f of rows) groups.set(f[key], (groups.get(f[key]) || []).concat(f));
  return Array.from(groups, ([name, group]) => ({ name, ...stats(group) }))
    .sort((a, b) => b[unit] - a[unit] || b[other()] - a[other()] || a.name.localeCompare(b.name));
}

function view() {
  const base = files.filter(f => place.every((p, i) => p === f[LEVELS[i]]));
  const shown = only ? base.filter(f => f.k === only) : base, key = LEVELS[place.length];
  return { base, all: stats(base), total: stats(shown), groups: key ? groupsOf(shown, key) : [], key };
}

const both = s => `${count(s.lines, "lines")}, ${count(s.files, "files")}`;

function crumbs() {
  let out = ["All areas", ...place].map((s, i) => i < place.length
    ? `<button type="button" data-depth="${i}">${esc(s)}</button>`
    : `<strong tabindex="-1" id="position" aria-current="location">${i ? "" : icon("areas")}${esc(s)}</strong>`).join(icon("next"));
  if (only) out += `${icon("next")}<strong>${kindName(only)}</strong>`;
  if (back.length) out = `<button type="button" class="cx-plain cx-back" data-back>${icon("back")}Back</button>${out}`;
  return `<div class="cx-trail${place.length || only ? " cx-deep" : ""}"><div class="cx-crumbs" role="group" aria-label="Location">${out}</div><a class="cx-jump" href="#code-pane">${cap(unit)} per day ${icon("down")}</a></div>`;
}

const polar = (r, deg) => [180 + r * Math.sin(deg * Math.PI / 180), 162 - r * Math.cos(deg * Math.PI / 180)];

function sector(a, b, ink) {
  if (b - a < 1e-8) return "";
  if (b - a > 359.99999) return sector(a, a + 180, ink) + sector(a + 180, b, ink);
  const large = +(b - a > 180);
  return `<path fill="${ink}" d="M${polar(107, a)} A107 107 0 ${large} 1 ${polar(107, b)} L${polar(67, b)} A67 67 0 ${large} 0 ${polar(67, a)}Z"/>`;
}

/* All areas, or one area: a slice for each part in its own colour, code then tests. Further in: one slice for each kind. Slices with no name beside them carry the numbers of the list. */
function ring({ all, total, groups }) {
  const root = !place.length && !only, parts = place.length < 2;
  let numbered = -99, paths = total[unit] ? "" : sector(0, 360, "var(--surface-2)"), labels = "", leaders = "", start = root ? 7 : 0;
  if (parts) for (const [i, g] of groups.entries()) {
    const w = total[unit] ? 360 * g[unit] / total[unit] : 0, gap = Math.min(1.25, w * .17), open = `data-open="${esc(g.name)}"`;
    let a = start + gap / 2;
    paths += `<g ${open} class="cx-hue" style="--hue:${partHue(g.name)}">` + SHADES.map(ks => {
      const from = a;
      a += g[unit] ? (w - gap) * (g[ks[0]] + g[ks[1]]) / g[unit] : 0;
      return sector(from, a, kindInk(ks[0]));
    }).join("") + "</g>";
    if (!root && start + w / 2 - numbered >= 12 && start + w / 2 <= 354) {
      numbered = start + w / 2;
      const [x, y] = polar(117, numbered);
      labels += `<span class="cx-no" aria-hidden="true" style="left:${(x - 55) / 2.5}%;top:${(y - 37) / 2.5}%">${i + 1}</span>`;
    }
    if (root && SPOTS[g.name]) {
      const [x, y, tx, ty] = SPOTS[g.name], point = polar(109, start + w / 2);
      leaders += `<path d="M${point} L${tx} ${ty}" stroke="var(--border-strong)" stroke-width="1.15"/><circle cx="${point[0]}" cy="${point[1]}" r="1.8" fill="var(--text-soft)"/>`;
      labels += `<button type="button" class="cx-label" ${open} style="left:${x / 3.6}%;top:${y / 3.18}%">${esc(g.name)}<span>${esc(pct(g[unit], all[unit]))}</span></button>`;
    }
    start += w;
  } else if (all[unit]) for (const [k] of KINDS) {
    if (!all[k]) continue;
    const w = 360 * all[k] / all[unit], pad = w === 360 ? 0 : Math.min(.35, w * .03);
    paths += `<g data-kind="${k}" class="cx-hue" style="--hue:${partHue()}">${sector(start + pad, start + w - pad, only && only !== k ? "var(--border)" : kindInk(k))}</g>`;
    start += w;
  }
  const center = `<div class="cx-center"><b>${fmt(total[unit])}</b><span>${total[unit] === 1 ? unit.slice(0, -1) : unit}</span><small>${count(total[other()], other())}</small></div>`;
  return `<div class="cx-visual"><div class="cx-chart"><svg aria-hidden="true" viewBox="${root ? "0 0 360 318" : parts ? "55 37 250 250" : "71 53 218 218"}">${paths}${leaders}</svg>${center}${labels}</div></div>`;
}

function kindKey({ all, base }) {
  return `<div class="cx-key" role="group" aria-label="Choose a kind in ${esc(place.length ? place.at(-1) : "All areas")}">` + KINDS.map(([k, name]) => {
    const s = stats(base.filter(f => f.k === k));
    return `<button type="button" data-kind="${k}" aria-pressed="${only === k}" aria-label="${name}, ${both(s)}"${s.files ? "" : " disabled"}>${dot(k, place.length > 1 ? partHue() : NEUTRAL)}<span class="cx-what">${name}</span><span class="cx-number"><b>${fmt(all[k])}</b> ${all[k] === 1 ? unit.slice(0, -1) : unit}</span>${s.files ? icon(only === k ? "close" : "next") : ""}</button>`;
  }).join("") + '<p class="cx-shades">Darker is code, lighter is tests.</p></div>';
}

function fileDetails(f, total) {
  return `<div class="cx-file"><h3>File details</h3><p class="cx-filepath">${esc(f.path)}</p><p>${dot(f.k, partHue())}${kindName(f.k)} · ${both(total)}</p><p>${esc(f.area)} › ${esc(f.topic)}</p><button type="button" class="cx-plain" data-depth="3">${icon("back")}Back to file list</button></div>`;
}

function listRow(g, { key, total, base }, max, no) {
  const file = key === "file", tests = pct(g.rt + g.ft, g[unit]), share = pct(g[unit], total[unit]);
  const said = `${g.name}, ${both(g)}, ${share} of this selection. Tests ${tests}. ${cap(unit)} by kind: ${KINDS.map(([k, n]) => `${n} ${fmt(g[k])}`).join(", ")}`;
  const note = key === "area" ? HOLDS[g.name] || "Not in a known area" : count(g[other()], other()) + (only && !file ? "" : ` · ${share}`);
  const last = file ? (base.find(f => f.file === g.name).k[1] === "t" ? "Tests" : "Code") : only ? share : tests;
  return `<button type="button" class="cx-row" data-open="${esc(g.name)}" aria-label="${esc(said)}"><span class="cx-name"><strong>${no}${esc(g.name)}</strong><small>${esc(note)}</small></span><span class="cx-bar cx-hue" style="--hue:${partHue(g.name)}" aria-hidden="true">${SHADES.map(ks => `<i style="width:${100 * (g[ks[0]] + g[ks[1]]) / max}%;background:${kindInk(ks[0])}"></i>`).join("")}</span><span class="cx-amount">${fmt(g[unit])}</span><span class="cx-test">${esc(last)}</span>${icon("next")}</button>`;
}

function list(now) {
  const { all, total, groups, key, base } = now;
  let s = `<div class="cx-list${key === "folder" || key === "file" ? " cx-path" : ""}">`;
  if (only) s += `<div class="cx-only"><strong>${kindName(only)} · ${esc(pct(total[unit], all[unit]))}</strong><button type="button" data-clear>All kinds</button></div>`;
  if (!key) return s + fileDetails(base[0], total) + "</div>";
  if (place.length || only) {
    s += `<div class="cx-title"><h3>${cap(key)}s</h3><span>${count(groups.length, key + "s")} · ${esc(pct(total[unit], stats(files)[unit]))} of all ${unit}</span></div>`;
    if (place.length === 1 && !only) s += `<p class="cx-caption">${esc(HOLDS[place[0]] || "Not in a known area")}</p>`;
    if (place.length === 3) s += `<p class="cx-caption">Only files in ${esc(place[1])}${only ? " · " + kindName(only) : ""}</p>`;
  }
  s += `<div class="cx-row cx-head"><span>${cap(key)}</span><span class="cx-blank"></span><span class="cx-amount">${cap(unit)}</span><span class="cx-test">${key === "file" ? "Kind" : only ? "Share" : "Tests"}</span><span></span></div>`;
  const max = groups[0][unit] || 1, factory = groups.find(g => g.name === "Factory");
  s += groups.map((g, i) => listRow(g, now, max, place.length > 1 ? "" : `<i class="cx-dot" style="background:${partHue(g.name)}"></i>${place.length || only ? `<i class="cx-rank">${i + 1}</i>` : ""}`)).join("");
  if (!place.length && !only && factory && factory.rc + factory.rt) s += `<p class="cx-mix">The Factory area includes ${count(factory.rc + factory.rt, unit)} counted as railroad code.</p>`;
  return s + "</div>";
}

function drawExplore() {
  const now = view(), el = $("explore");
  el.className = "pane" + (place.length || only ? " cx-sub" : "");
  el.innerHTML = `${crumbs()}<div class="cx-pair">${ring(now)}${kindKey(now)}${list(now)}</div>`;
  $("explore-said").textContent = [...place, only ? kindName(only) : "", both(now.total)].filter(Boolean).join(", ");
  renderCodeSize();
}

