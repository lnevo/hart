"use strict";

/* ==========================================================================
   TIMELINE AND RANGE COMPARE
   ========================================================================== */
/* The wait kinds the feed's "waits" series holds: [kind, name, place, colour]. Only waits of WAIT_MIN seconds or more are in it. */
const WAIT_MIN = 30;
const WAIT_KINDS = [["capacity", "Waiting for the Mac to have room", "Mac", "var(--danger)"], ["load", "Waiting for the Mac to be less busy", "Mac", "var(--text-soft)"], ["ci-queue", "Waiting for a GitHub computer", "GitHub", "var(--ok)"]];
/* The stages of a change in order, none covering another, under the names of the stages table. The merge covers the PR's
   checks and the rest, so it is drawn as its parts, from each change's own landing parts: the final checks, the time before
   them and the time after them. [key, name, colour slot; its place in the list where none is given] */
const STACK = [["checks", "Checks before sending"], ["unit", "Tests and build comparison"], ["push", "Commit, push and open the PR"],
  ["github", "GitHub's checks on the PR"], ["fixes", "Before the merge: earlier tries and fixes", 7], ["waiting", "Before the merge: waiting after the checks", 4], ["main", "GitHub's checks on main", 5], ["deploy", "Build and upload the website", 6]];
const CHECK_PARTS = ["push", "plan", "schematic_warm", "wait", "group", "docs", "gate"];
/* The segments drawn: with the waiting left out, no waiting segment, and the one that cannot be split is marked. Each
   stage keeps its colour either way. */
const stack = () => STACK.map(([key, name, slot], i) => [key, !state.waits && key === "main" ? name + " (" + HAS_WAITS + ")" : name, slot == null ? i : slot]).filter(s => state.waits || (s[0] !== "waiting" && s[0] !== "fixes"));
const stageColor = i => `var(--stage-${i + 1})`;
const COMMA = n => Math.round(n).toLocaleString("en-US");
const DAY_MS = 86400000;
/* "1,232 s" */
const SEC = v => COMMA(v) + " s";
/* "19 min 39 s", "17 s": a length of time. */
const dur = v => { const r = Math.round(v); return r >= 60 ? Math.floor(r / 60) + " min " + (r % 60) + " s" : r + " s"; };

/* Buckets by timeframe: hours for 24 hours, days for 7 and 30, weeks (from Monday) for all. */
const HOUR_MS = 3600000;
const bucketSize = () => state.range === "24h" ? HOUR_MS : state.range === "all" ? 7 * DAY_MS : DAY_MS;
const bucketOf = (t, size) => { const anchor = size === 7 * DAY_MS ? 4 * DAY_MS : 0; return Math.floor((t - anchor) / size) * size + anchor; };
function buckets(id, from, to, size, kind) {
  const got = new Map();
  (BT.series(id) || { points: [] }).points.forEach(p => {
    const t = Date.parse(p[0]);
    if (typeof p[1] !== "number" || t < from || t > to || (kind && p[2] !== kind)) return;
    const k = bucketOf(t, size);
    if (!got.has(k)) got.set(k, []);
    got.get(k).push(p[1]);
  });
  return Array.from(got.keys()).sort((x, y) => x - y).map(k => Object.assign({ day: k }, BT.spread(got.get(k))));
}

/* Per UTC day: [{day, landings, stages: {key: {median, n}}}], oldest first. A stage with no run that day is left out. */
function stackDays(from, to) {
  const at = (id, kind) => new Map(buckets(id, from, to, DAY_MS, kind).map(d => [d.day, d]));
  const got = { checks: at("ready-checks"), unit: at("ready-tests"), main: at("ci-main-all"), deploy: at("deploy-site") };
  const total = at("ready-total"), landings = new Map();
  (BT.series("landing") || { points: [] }).points.forEach(p => {
    const t = Date.parse(p[0]);
    if (typeof p[1] !== "number" || !p[3] || t < from || t > to) return;
    const k = bucketOf(t, DAY_MS), checks = CHECK_PARTS.reduce((a, key) => a + (p[3][key] || 0), 0);
    if (!landings.has(k)) landings.set(k, []);
    const work = BT.WORK_PARTS.reduce((a, key) => a + (p[3][key] || 0), 0);
    const rest = Math.max(0, p[1] - checks), fixes = Math.min(rest, p[3].before_push || 0);
    landings.get(k).push([state.waits ? checks : work, fixes, rest - fixes]);
  });
  got.github = new Map(); got.fixes = new Map(); got.waiting = new Map(); got.push = new Map();
  /* A day with no landing record takes the PR's checks from that day's check runs. */
  const runs = new Map();
  prRuns().forEach(p => {
    const t = Date.parse(p[0]), k = bucketOf(t, DAY_MS);
    if (t < from || t > to || landings.has(k)) return;
    if (!runs.has(k)) runs.set(k, []);
    runs.get(k).push(p);
  });
  runs.forEach((v, k) => got.github.set(k, Object.assign(BT.spread(v.map(p => p[1])), { fromRuns: true, waited: v.some(p => p[2]) })));
  landings.forEach((v, k) => ["github", "fixes", "waiting"].forEach((key, i) => got[key].set(k, BT.spread(v.map(x => x[i])))));
  if (!state.waits) { got.waiting.clear(); got.fixes.clear(); }
  total.forEach((d, k) => {
    const c = got.checks.get(k), u = got.unit.get(k);
    if (c && u) got.push.set(k, { n: d.n, median: Math.max(0, d.median - c.median - u.median) });
  });
  const days = new Set(STACK.flatMap(([key]) => Array.from(got[key].keys())));
  return Array.from(days).sort((x, y) => x - y).map(day => ({
    day, landings: landings.has(day) ? landings.get(day).length : 0,
    stages: Object.fromEntries(STACK.filter(([key]) => got[key].has(day)).map(([key]) => [key, got[key].get(day)]))
  }));
}
/* One bar a day, a segment a stage from the bottom up. Hollow: fewer than MIN_N changes merged that day. A star: a stage has
   no record that day, so the bar is short. */
function renderStack(now, from) {
  const shown = stack();
  const svg = document.getElementById("timeline-svg"), tip = document.getElementById("timeline-tip");
  /* A day with no Mac checks recorded is not a change's trip, so it is not drawn. */
  const days = stackDays(from, now).filter(d => d.stages.checks), words = "in " + inWords();
  const whole = d => shown.reduce((t, [key]) => t + (d.stages[key] ? d.stages[key].median : 0), 0);
  const short = d => shown.some(([key]) => !d.stages[key]);
  const thin = d => (d.landings || (d.stages.checks || { n: 0 }).n) < BT.MIN_N;
  /* The line: each day's typical whole change, working time only, so it is not drawn over bars that hold waiting. */
  const line = state.waits || !days.length ? [] : BT.dailySpread("change-whole", Math.max(from, days[0].day), now), lineOf = new Map(line.map(d => [d.day, d]));
  const lacking = shown.filter(([key]) => days.some(d => !d.stages[key])).map(x => x[1]);
  document.getElementById("timeline-sub").textContent = `One bar a day (UTC), ${words}. Each colour is one stage of a change, in order from the bottom. ${line.length ? "The line is the whole change. Lower" : "A lower bar"} is faster.`;
  /* What the days from before the landing record are drawn from. */
  const first = (BT.series("landing") || { points: [] }).points[0], since = first ? dayLabel(Date.parse(first[0])) : "";
  const older = days.filter(d => d.stages.github && d.stages.github.fromRuns);
  const early = (older.length ? ` ${since ? "Before " + since : "Here"}, GitHub's checks on the PR is the typical time of each day's successful check runs on GitHub.` : "")
    + (older.some(d => d.stages.github.waited) ? " The oldest of those include the wait for a GitHub computer, which was not yet recorded." : "")
    + (state.waits && since && days.some(d => !d.landings) ? ` The time before and after those checks, up to the merge, was first recorded on ${since}.` : "")
    + (state.waits ? ` "Earlier tries and fixes" runs from the PR being opened to the last push. "Waiting after the checks" is the rest of the merge, a review still open included.` : "");
  document.getElementById("timeline-how").textContent = `A bar is one try at sending a change, from the checks on the Mac to the website upload. It adds up each stage's typical time that day.${line.length ? ` The line is the typical whole change that day. It also has the file checks, panel builds, tests and earlier tries, and main's comparison copies. It is recorded from ${dayLabel(BT.wholeSince())}.` : ""}${state.waits ? "" : " Waiting is left out."} A hollow bar is a day with fewer than ${BT.MIN_N} changes merged. Today's bar is not complete. Days with no record of the checks on the Mac are left out.`
    + (lacking.length ? ` A faded bar, starred where there is room, has no record of a stage that day (${lacking.join(", ")}), so it is short.` : "") + early;
  document.getElementById("timeline-key").innerHTML = shown.map(([, name, i]) => `<li><i style="background:${stageColor(i)}"></i>${name}</li>`).join("") + (line.length ? '<li><i class="key-line"></i>Whole change, typical that day</li>' : "");
  document.getElementById("timeline-table").innerHTML = `<table class="ledger"><thead><tr><th>Day</th>${shown.map(x => `<th>${x[1]}</th>`).join("")}<th>Added</th>${line.length ? "<th>Whole change</th>" : ""}</tr></thead><tbody>${days.map(d => `<tr><td>${dayLabel(d.day)}${short(d) ? " *" : ""}</td>${shown.map(([key]) => `<td>${d.stages[key] ? dur(d.stages[key].median) : "no record"}</td>`).join("")}<td>${dur(whole(d))}</td>${line.length ? `<td>${lineOf.has(d.day) ? dur(lineOf.get(d.day).median) : "no record"}</td>` : ""}</tr>`).join("")}</tbody></table>`;
  svg.style.minWidth = "0";
  if (!days.length) {
    tip.textContent = "";
    svg.setAttribute("viewBox", "0 0 340 60");
    svg.innerHTML = '<text x="8" y="30" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="13">No runs in this time span</text>';
    return;
  }
  const d0 = days[0].day, N = Math.round((bucketOf(now, DAY_MS) - d0) / DAY_MS) + 1;
  const W = Math.max(320, Math.round(svg.parentElement.clientWidth - 36)), L = 52, R = W - 4, step = (R - L) / N, TOP = 22, PLOT = 240;
  const max = Math.max(1, ...days.map(whole), ...line.map(d => d.median));
  const tick = [10, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400].find(x => max / x <= 5) || 28800;
  const topV = Math.ceil(max / tick) * tick, yT = v => TOP + PLOT - (v / topV) * PLOT;
  const FONT = 'font-family="var(--font-mono)" font-size="11.5" fill="var(--text-muted)"';
  let out = "";
  for (let v = 0; v <= topV; v += tick) out += `<line x1="${L}" y1="${yT(v)}" x2="${R}" y2="${yT(v)}" stroke="var(--chart-grid)"/><text x="${L - 6}" y="${yT(v) + 4}" text-anchor="end" ${FONT}>${tick >= 60 ? v / 60 + " min" : v + " s"}</text>`;
  const wide = Math.min(64, step * 0.72), every = Math.max(1, Math.ceil(46 / step));
  for (let i = N - 1; i >= 0; i -= every) out += `<text x="${Math.min(W - 22, L + (i + 0.5) * step).toFixed(1)}" y="${TOP + PLOT + 18}" text-anchor="middle" ${FONT}>${dayLabel(d0 + i * DAY_MS)}</text>`;
  const said = [];
  days.forEach(d => {
    const x = L + (Math.round((d.day - d0) / DAY_MS) + 0.5) * step - wide / 2, hollow = thin(d);
    let base = 0;
    shown.forEach(([key, name, i]) => {
      const v = d.stages[key];
      if (!v || !v.median) return;
      const y = yT(base + v.median), h = yT(base) - y, gap = h > 3 ? 1.5 : 0;
      base += v.median;
      const words_ = `${dayLabel(d.day)} · ${name}: typical ${dur(v.median)}, ${v.n} ${v.n === 1 ? "run" : "runs"}. Whole bar ${dur(whole(d))}.`;
      said.push(words_);
      out += `<rect class="stack-seg" data-i="${said.length - 1}" tabindex="0" x="${x.toFixed(1)}" y="${(y + gap / 2).toFixed(1)}" width="${wide.toFixed(1)}" height="${Math.max(0.5, h - gap).toFixed(1)}" fill="${hollow ? "var(--surface-card)" : stageColor(i)}" stroke="${hollow ? stageColor(i) : "none"}" stroke-width="${hollow ? 1.5 : 0}" opacity="${short(d) ? 0.5 : 1}" aria-label="${esc(words_)}"><title>${esc(words_)}</title></rect>`;
    });
    const label = (step >= 44 && !lineOf.has(d.day) ? mss(base) : "") + (short(d) && step >= 22 ? "*" : "");
    if (label) out += `<text x="${(x + wide / 2).toFixed(1)}" y="${(yT(base) - 6).toFixed(1)}" text-anchor="middle" ${FONT}>${label}</text>`;
  });
  const spot = d => [(L + (Math.round((d.day - d0) / DAY_MS) + 0.5) * step).toFixed(1), yT(d.median).toFixed(1)];
  if (line.length) out += `<polyline points="${line.map(d => spot(d).join(",")).join(" ")}" fill="none" stroke="var(--text)" stroke-width="2"/>`;
  line.forEach(d => {
    const [x, y] = spot(d), words_ = `${dayLabel(d.day)} · Whole change: typical ${dur(d.median)}, ${d.n} ${d.n === 1 ? "change" : "changes"}.`;
    said.push(words_);
    out += `<circle class="stack-seg" data-i="${said.length - 1}" tabindex="0" cx="${x}" cy="${y}" r="5" fill="${d.n < BT.MIN_N ? "var(--surface-card)" : "var(--text)"}" stroke="var(--text)" stroke-width="1.5" aria-label="${esc(words_)}"><title>${esc(words_)}</title></circle>`;
    if (step >= 44) out += `<text x="${x}" y="${(y - 11).toFixed(1)}" text-anchor="middle" ${FONT}>${mss(d.median)}</text>`;
  });
  svg.setAttribute("viewBox", `0 0 ${W} ${TOP + PLOT + 26}`);
  svg.innerHTML = out;
  tip.textContent = line.length ? "Point at or tap a colour in a bar, or a dot on the line, for its time." : "Point at or tap a colour in a bar for its time.";
  svg.querySelectorAll(".stack-seg").forEach(el => ["pointerenter", "click", "focus"].forEach(type => el.addEventListener(type, () => { tip.textContent = said[Number(el.dataset.i)]; })));
}

/* Two charts on one time axis. Top: the median per bucket of the chosen total or stage with the band from its 25th to its
   75th percentile and a diamond at its best run, a hollow dot when the bucket has fewer than MIN_N runs. In the waiting pane: one row per
   wait kind, each with its own scale: a bar for the bucket's median, a tick for its 90th percentile, hollow under MIN_N. */
function renderTimeline() {
  const MIN = BT.MIN_N;
  const built = BT.feed() ? Date.parse(BT.feed().built) : NaN;
  const now = Math.max(Date.now(), Number.isNaN(built) ? 0 : built);
  const from = BT.windowOf(now)[0], size = bucketSize(), words = "in " + inWords();
  const unit = size === HOUR_MS ? "hour" : size === DAY_MS ? "day" : "week";
  const label = t => size === HOUR_MS ? hhmm(t) : dayLabel(t);
  renderStack(now, from);
  const waits = WAIT_KINDS.map(([kind, name, place, col]) => ({ kind, name, place, col, days: buckets("waits", from, now, size, kind), all: BT.span("waits", from, now, kind) }));
  const held = waits.filter(w => w.all), holds = held.reduce((t, w) => t + w.all.n, 0);
  const heldSecs = (BT.series("waits") || { points: [] }).points.reduce((t, p) => { const at = Date.parse(p[0]); return typeof p[1] === "number" && at >= from && at <= now && WAIT_KINDS.some(k => k[0] === p[2]) ? t + p[1] : t; }, 0);
  document.getElementById("waits-summary").textContent = holds ? `${COMMA(holds)} ${holds === 1 ? "wait" : "waits"} of ${WAIT_MIN} seconds or more ${words}, ${heldSecs < 3600 ? dur(heldSecs) : Math.floor(Math.round(heldSecs / 60) / 60) + " h " + Math.round(heldSecs / 60) % 60 + " min"} added together.` : `No waits of ${WAIT_MIN} seconds or more ${words}.`;
  document.getElementById("waits-best").innerHTML = waits.map(w => esc(w.all ? `${w.name}: ${COMMA(w.all.n)} times, typically ${dur(w.all.median)}.` : `${w.name}: none ${words}.`)).join("<br>")
    + `<br><small>Each bar is a typical wait that ${unit}, on the computers. Waiting for a review or for you is inside PR opened to merged. Nine waits in ten were shorter than the black line. A hollow bar is fewer than ${MIN} waits.</small>`;
  const waitsSvg = document.getElementById("waits-svg");
  waitsSvg.style.minWidth = "0";
  waitsSvg.setAttribute("viewBox", "0 0 340 1");
  waitsSvg.innerHTML = "";
  const firsts = waits.filter(x => x.days.length).map(x => x.days[0].day);
  if (!firsts.length) return;
  const d0 = from === -Infinity ? Math.min(...firsts) : bucketOf(from, size), d1 = bucketOf(now, size), N = Math.round((d1 - d0) / size) + 1;
  const W = Math.max(320, Math.round(waitsSvg.parentElement.clientWidth - 36)), L = 60, R = W - 8, step = (R - L) / N;
  const cx = d => L + ((d - d0) / size + 0.5) * step;
  const FONT = 'font-family="var(--font-mono)" font-size="11.5"';
  const showN = step >= 22, every = Math.max(1, Math.ceil(50 / step));
  const axis = (top, y) => {
    let lines = "";
    for (let i = 0; i < N; i += every) {
      const d = d0 + i * size, x = cx(d);
      lines += `<line x1="${x.toFixed(1)}" y1="${top}" x2="${x.toFixed(1)}" y2="${y - 14}" stroke="var(--chart-grid)" stroke-opacity="0.35"/><text x="${x.toFixed(1)}" y="${y + 4}" text-anchor="middle" fill="var(--text-muted)" ${FONT}>${esc(label(d))}</text>`;
    }
    return lines;
  };
  /* The waits chart: one row per wait kind. */
  let y = 12, rows = "";
  const ROW = 44, TITLE = 18;
  waits.forEach(w => {
    const mx = Math.max(1, ...w.days.map(d => d.p90));
    const head = w.all ? w.name : `${w.name} · none`;
    rows += `<text x="${L - 44}" y="${y + 8}" fill="var(--text)" font-family="var(--font-body)" font-weight="700" font-size="12.5">${esc(head)}</text>`;
    const base = y + TITLE + ROW, yW = v => base - (v / mx) * ROW;
    rows += `<line x1="${L}" y1="${base}" x2="${R}" y2="${base}" stroke="var(--chart-line)"/><text x="${L - 8}" y="${base + 3}" text-anchor="end" fill="var(--text-muted)" ${FONT}>0</text><text x="${L - 8}" y="${base - ROW + 9}" text-anchor="end" fill="var(--text-muted)" ${FONT}>${esc(mx >= 120 ? Math.round(mx / 60) + " min" : Math.round(mx) + " s")}</text>`;
    w.days.forEach(d => {
      const thin = d.n < MIN, bw = Math.max(3, step * 0.56), x = cx(d.day) - bw / 2, h = Math.max(1.5, base - yW(d.median));
      rows += `<rect x="${x.toFixed(1)}" y="${(base - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${thin ? "none" : w.col}" fill-opacity="0.85" stroke="${w.col}" stroke-width="${thin ? 1.6 : 0}"><title>${esc(w.name)} · ${esc(label(d.day))} · typical ${dur(d.median)}, 9 in 10 under ${dur(d.p90)}, ${d.n} waits</title></rect>`;
      rows += `<line x1="${(cx(d.day) - bw / 2 - 2).toFixed(1)}" y1="${yW(d.p90).toFixed(1)}" x2="${(cx(d.day) + bw / 2 + 2).toFixed(1)}" y2="${yW(d.p90).toFixed(1)}" stroke="var(--text)" stroke-width="2"/>`;
    });
    y += TITLE + ROW + 22;
  });
  waitsSvg.setAttribute("viewBox", `0 0 ${W} ${y + 14}`);
  waitsSvg.innerHTML = rows + axis(8, y);
}


/* GitHub's clock on a run holds any wait for a computer, and these rows have no split. */
