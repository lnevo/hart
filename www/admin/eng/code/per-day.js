"use strict";
/* Code and test lines or files, for the part picked in the breakdown and by the same switch: up to four headline figures, stacked columns with the picked day beside them, and the daily table. The last row is Current. */
const CODE_KEYS = ["factory_code", "factory_tests", "railroad_code", "railroad_tests"];
const CODE_STACK = [["rc", "railroad_code"], ["rt", "railroad_tests"], ["fc", "factory_code"], ["ft", "factory_tests"]];
const codeExact = v => v.toLocaleString("en-US");
/* The days are kept by area and topic, so a folder or file shows its topic. */
const codeWhole = () => !place.length && !only;
const codeNum = v => codeExact(unit === "lines" && codeWhole() ? Math.round(v / 100) * 100 : v);
const codeDate = iso => new Date(iso + "T00:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const codeName = r => r.day ? codeDate(r.day) : "Current";
const codePlot = document.getElementById("code-plot");
let codeRows = [], codePick = null, codeGeo = null; // codePick is a day, or null for Current

const codeIndex = () => {
  const i = codeRows.findIndex(r => r.day === codePick);
  return i < 0 ? codeRows.length - 1 : i;
};

function codeChange(now, first) {
  if (!first) return "";
  const p = (now / first - 1) * 100;
  if (!p) return "0%";
  return `${p < 0 ? "\u2212" : "+"}${Math.abs(p) < .5 ? "&lt;1" : Math.round(Math.abs(p))}%`;
}

function renderCodeMetrics() {
  const first = codeRows[0], last = codeRows[codeRows.length - 1];
  const fields = [[`Total ${unit}`, "total"]].concat(codeWhole() ? [["Factory", "factory"], ["Railroad", "railroad"], ["Factory share", "share"]]
    : only ? [] : [["Code", "code"], ["Tests", "tests"], ["Tests share", "share"]]);
  document.getElementById("code-metrics").innerHTML = fields.map(([label, key]) => {
    const share = key === "share";
    const show = v => share ? `${Math.round(v)}%` : codeNum(v);
    const change = share ? last.share - first.share : (last[key] / (first[key] || 1) - 1) * 100;
    const size = Math.round(Math.abs(change));
    const way = !size ? "flat" : change < 0 ? "down" : "up";
    const unit = share ? (size === 1 ? " pt" : " pts") : "%";
    const said = size ? `${way} ${size}${share ? " percentage points" : " percent"}` : "unchanged";
    const arrow = { down: "\u2193 ", up: "\u2191 ", flat: "" }[way];
    const chip = share ? first.total && last.total : first[key];
    return `<div class="cs-metric"><div>${label}</div>
      <div class="cs-line"><b>${show(last[key])}</b>${chip ? `<span class="cs-change ${way}" role="img" aria-label="${said}">${arrow}${size}${unit}</span>` : ""}</div>
      <small>${show(first[key])} on ${codeName(first)}</small></div>`;
  }).join("");
}

/* Columns, or joined steps once a day is only a few pixels wide. */
function drawCodeChart() {
  const w = codePlot.clientWidth, h = codePlot.clientHeight, n = codeRows.length;
  if (!w || !h || !n) return;
  const active = codeIndex(), small = w < 470;
  const left = small ? 35 : 46, right = small ? 3 : 7, top = small ? 22 : 28, bottom = h - (small ? 35 : 42);
  const slot = (w - left - right) / n;
  const rough = Math.max(1, Math.max(...codeRows.map(r => r.total)) / 4), mag = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map(v => v * mag).find(v => v >= rough);
  const max = Math.ceil(Math.max(1, ...codeRows.map(r => r.total)) / step) * step;
  const y = v => bottom - v / max * (bottom - top);
  const mid = i => left + (i + .5) * slot;
  const dense = slot < 7, bar = Math.min(slot * (slot > 55 ? .69 : .78), 94);
  const sameMonth = n > 1 && codeRows[0].day.slice(0, 7) === codeRows[n - 2].day.slice(0, 7);
  const dayOnly = slot < 56 && slot >= 27 && n <= 12 && sameMonth;
  const label = i => dayOnly && codeRows[i].day ? String(Number(codeRows[i].day.slice(8))) : codeName(codeRows[i]);
  let svg = `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true">`;
  if (!dense) {
    const band = Math.max(4, slot * .92);
    svg += `<rect x="${mid(active) - band / 2}" y="1" width="${band}" height="${bottom + 3}" rx="${Math.min(7, band / 5)}" fill="var(--chart-active-band)"/>`;
  }
  for (let v = 0; v <= max + .1; v += step) {
    svg += `<line x1="${left}" x2="${w - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(${v ? "--chart-grid" : "--chart-grid-major"})"${v ? ' stroke-dasharray="3 4"' : ""}/>` +
      `<text class="cs-axis" x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${v >= 1000 ? `${Number((v / 1000).toFixed(1))}k` : v}</text>`;
  }
  if (dense) {
    const bases = codeRows.map(() => 0);
    CODE_STACK.forEach(([tone, key], k) => {
      const lower = bases.slice(), upper = codeRows.map((r, i) => bases[i] += r[key]);
      const along = line => line.map((v, i) => `V ${y(v)} H ${left + (i + 1) * slot}`).join(" ");
      let back = "";
      for (let i = n - 1; i >= 0; i--) back += ` V ${y(lower[i])} H ${left + i * slot}`;
      svg += `<path d="M ${left} ${y(upper[0])} ${along(upper)}${back} Z" fill="var(--cs-${tone})"/>`;
      if (k) svg += `<path d="M ${left} ${y(lower[0])} ${along(lower)}" fill="none" stroke="var(--surface-card)" stroke-width=".9"/>`;
    });
  } else {
    codeRows.forEach((r, i) => {
      let base = 0;
      CODE_STACK.forEach(([tone, key], k) => {
        const low = y(base), high = y(base += r[key]);
        const seam = k ? Math.min(slot > 25 ? 1.5 : .85, (low - high) / 3) : 0;
        const tall = Math.max(0, low - high - seam);
        if (tall) svg += `<rect x="${mid(i) - bar / 2}" y="${high}" width="${bar}" height="${tall}" fill="var(--cs-${tone})"/>`;
      });
    });
  }
  if (slot < 23) {
    const x = mid(active), ty = y(codeRows[active].total);
    svg += `<line x1="${x}" x2="${x}" y1="${ty - 6}" y2="${bottom + 3}" stroke="var(--surface-card)" stroke-width="4"/>` +
      `<line x1="${x}" x2="${x}" y1="${ty - 6}" y2="${bottom + 3}" stroke="var(--brand)" stroke-width="1.8"/>` +
      `<path d="M ${x - 4} ${ty - 9} H ${x + 4} L ${x} ${ty - 3} Z" fill="var(--brand)"/>`;
  }
  if (slot >= 66) codeRows.forEach((r, i) => {
    svg += `<text class="cs-total${i === active ? " active" : ""}" x="${mid(i)}" y="${y(r.total) - 9}" text-anchor="middle">${codeNum(r.total)}</text>`;
  });
  const labelY = bottom + (small ? 22 : 26);
  const pill = label(active).length > 2 ? (small ? 46 : 58) : Math.min(31, slot - 3);
  const clamp = (v, half) => Math.max(left + half, Math.min(w - right - half, v));
  const pillX = clamp(mid(active), pill / 2 - 8);
  const shown = [[active, pillX]];
  const gap = slot >= 56 || dayOnly ? 0 : small ? 50 : 63;
  const tryLabel = i => {
    const x = gap ? clamp(mid(i), 20) : mid(i);
    if (i !== active && !shown.some(([j, at]) => j === i || Math.abs(at - x) < gap)) shown.push([i, x]);
  };
  if (gap) {
    const count = Math.max(2, Math.floor((w - left - right) / (gap + 4)));
    tryLabel(n - 1);
    for (let j = 0; j < count - 1; j++) tryLabel(Math.round(j * (n - 1) / (count - 1)));
  } else codeRows.forEach((r, i) => tryLabel(i));
  if (dayOnly) svg += `<text class="cs-axis" x="${left - 8}" y="${labelY + 4}" text-anchor="end">${codeName(codeRows[0]).split(" ")[0]}</text>`;
  svg += `<rect x="${pillX - pill / 2}" y="${labelY - 12}" width="${pill}" height="24" rx="5" fill="var(--brand)"/>` +
    shown.map(([i, x]) => `<text class="cs-date${i === active ? " active" : ""}" x="${x}" y="${labelY + 4}" text-anchor="middle">${label(i)}</text>`).join("");
  if (!dense) codeRows.forEach((r, i) => {
    if (i !== active) svg += `<rect class="cs-hit" x="${left + i * slot}" y="0" width="${slot}" height="${bottom + 2}"/>`;
  });
  codePlot.innerHTML = svg + "</svg>";
  codeGeo = { left, slot };
}

function pickCodeDay(i, say) {
  i = Math.max(0, Math.min(codeRows.length - 1, i));
  const r = codeRows[i], first = codeRows[0], now = i === codeRows.length - 1;
  codePick = now ? null : r.day;
  document.getElementById("code-day").textContent = codeName(r);
  const line = (label, key, cls, tone) => `<div class="cs-row ${cls}"><span>${tone ? `<i class="cs-${tone}" aria-hidden="true"></i>` : ""}${label}</span><span>${codeExact(r[key])}</span><span class="cs-delta">${codeChange(r[key], first[key])}</span></div>`;
  const group = (name, key, tone) => `<div class="cs-group">${line(name, key, "cs-family")}${line("Tests", `${key}_tests`, "cs-part", `${tone}t`)}${line("Code", `${key}_code`, "cs-part", `${tone}c`)}</div>`;
  document.getElementById("code-detail").innerHTML = `<div class="cs-row cs-head"><span></span><span>${unit === "lines" ? "Exact lines" : "Files"}</span><span>vs ${codeName(first)}</span></div>` +
    group("Factory", "factory", "f") + group("Railroad", "railroad", "r") + line("Total", "total", "cs-sum");
  document.getElementById("code-prev").disabled = i === 0;
  document.getElementById("code-next").disabled = now;
  const said = `${codeName(r)}. Factory code ${codeExact(r.factory_code)}, Factory tests ${codeExact(r.factory_tests)}, Railroad code ${codeExact(r.railroad_code)}, Railroad tests ${codeExact(r.railroad_tests)}. Total ${codeExact(r.total)} ${unit}.`;
  codePlot.setAttribute("aria-valuenow", i + 1);
  codePlot.setAttribute("aria-valuetext", said);
  if (say && document.activeElement !== codePlot) document.getElementById("code-live").textContent = said;
  drawCodeChart();
}

/* One row per end of day, then Current. The percent is each row's total against the first day's. */
function renderCodeTable() {
  const days = codeRows.slice(0, -1), first = days[0], since = first.day.slice(5);
  const against = r => {
    const p = Math.round((r.total / (first.total || 1) - 1) * 100);
    return r === first || !first.total ? "" : p ? `${p < 0 ? "down" : "up"} ${Math.abs(p)}%` : "no change";
  };
  const row = (name, r, cls) => `<tr${cls}><td>${name}</td>${CODE_KEYS.map(k => `<td class="num">${codeNum(r[k])}</td>`).join("")}<td class="num">${codeNum(r.total)}</td><td class="num">${against(r)}</td></tr>`;
  const heads = ["Factory code", "Factory tests", "Railroad code", "Railroad tests", "Total", `Against ${since}`];
  document.getElementById("code-table").innerHTML = `<table class="ledger code-size"><thead><tr><th scope="col">End of day</th>${heads.map(h => `<th scope="col" class="num">${h}</th>`).join("")}</tr></thead><tbody>${days.map(d => row(d.day.slice(5), d, "")).join("")}${row("Current", codeRows.at(-1), ' class="sum-row"')}</tbody></table>`;
}

function renderCodeSize() {
  const size = BT.feed() && BT.feed().code_size, inFiles = unit === "files";
  const all = size ? [...size.days, { ...size.current, day: null }] : [];
  const [area, topic] = place, whole = codeWhole();
  const has = all.length > 1 && (!inFiles || all.every(r => r.files)) && (whole || all.every(r => r.parts));
  const part = [area, topic, only ? kindName(only) : ""].filter(Boolean).join(" › ");
  $("code-title").textContent = whole ? `Code and test ${unit} per day` : `${part}: ${unit} per day`;
  $("code-what").textContent = `${inFiles ? "Number" : "Lines"} of Python, shell, JavaScript, PHP and make files in the main copy at the end of each day${inFiles || !whole ? "" : ", to the nearest 100"}.${whole ? "" : ` Only ${part}, as picked above.`}${place.length > 2 ? " Folders and files are not kept by day, so this is their whole topic." : ""}`;
  codePlot.setAttribute("aria-label", `${whole ? "Stacked" : part + ","} ${unit} per day. Pick a day`);
  document.getElementById("code-none").hidden = has;
  document.getElementById("code-report").hidden = !has;
  if (!has) return;
  codeRows = all.map(d => {
    const r = { day: d.day };
    const picked = whole ? [] : Object.entries(d.parts).filter(a => !area || a[0] === area)
      .flatMap(a => Object.entries(a[1])).filter(t => !topic || t[0] === topic).map(t => t[1]);
    CODE_KEYS.forEach((key, i) => {
      if (only && KINDS.find(k => k[0] === only)[2] !== key) r[key] = 0;
      else if (whole) r[key] = (inFiles ? d.files : d)[key];
      else r[key] = picked.reduce((t, p) => t + p[i + (inFiles ? 4 : 0)], 0);
    });
    const code = r.factory_code + r.railroad_code, tests = r.factory_tests + r.railroad_tests;
    const factory = r.factory_code + r.factory_tests, railroad = r.railroad_code + r.railroad_tests, total = factory + railroad;
    return { ...r, factory, railroad, total, code, tests, share: total ? (whole ? factory : tests) / total * 100 : 0 };
  });
  renderCodeMetrics();
  renderCodeTable();
  pickCodeDay(codeIndex());
}

(() => {
  let held = null; // the pointer that went down on the chart
  const at = e => Math.floor((e.clientX - codePlot.getBoundingClientRect().left - codeGeo.left) / codeGeo.slot);
  codePlot.addEventListener("pointerdown", e => {
    if (!codeGeo || e.button !== 0) return;
    held = e.pointerId;
    codePlot.setPointerCapture(held);
    if (e.pointerType === "mouse") pickCodeDay(at(e));
  });
  codePlot.addEventListener("pointermove", e => { if (held === e.pointerId) pickCodeDay(at(e)); });
  codePlot.addEventListener("pointerup", e => { if (held === e.pointerId) { held = null; pickCodeDay(at(e), true); } });
  codePlot.addEventListener("pointercancel", () => { held = null; });
  codePlot.addEventListener("keydown", e => {
    const i = codeIndex();
    const to = { ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1, Home: 0, End: codeRows.length - 1, PageUp: i + 7, PageDown: i - 7 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    pickCodeDay(to, true);
  });
  document.getElementById("code-prev").addEventListener("click", () => pickCodeDay(codeIndex() - 1, true));
  document.getElementById("code-next").addEventListener("click", () => pickCodeDay(codeIndex() + 1, true));
  new ResizeObserver(drawCodeChart).observe(codePlot);
})();
