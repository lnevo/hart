/* The one reader of the build-times feed (/admin/data/build-times.json, built by www/scripts/build_times_feed.py). A page
   that needs part of it names its file in the script tag's data-feed (www/scripts/build_times_views.py).
   Every build time on the admin pages comes through here; a series with no points in the range is "not recorded". */
(() => {
  "use strict";
  const FILE = (document.currentScript && document.currentScript.dataset.feed) || "build-times.json";
  const RANGES = [["24h", "24 h", 86400], ["7d", "7 days", 604800], ["30d", "30 days", 2592000], ["all", "all", null]];
  /* Board and card rows: [row id, label, series id]. A series the feed lacks reads as not recorded. */
  const ROWS = [
    ["build-ready", "MAKE READY", "ready-total"],
    ["build-golden", "GOLDEN GATE", "ready-golden"],
    ["build-ci", "PR CHECKS · FULL PATH", "ci-pr-full"],
    ["build-unit", "TESTS STEP", "ready-tests"],
    ["build-checks", "LOCAL CHECKS", "ready-checks"],
    ["build-panels", "MAKE PANELS · WARM", "panels-warm"],
    ["build-static", "MAKE STATIC", "static-warm"]
  ];
  /* Fewer samples than this in a range are not enough to compare two ranges. */
  const MIN_N = 5;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  /* The one timeframe of the page's figures and charts: a rolling window that needs no upkeep. */
  const DEFAULT_RANGE = "24h";
  const RANGE_WORDS = { "24h": "last 24 hours", "7d": "last 7 days", "30d": "last 30 days", all: "all recorded runs" };
  /* The fixed baseline of the before-and-after tables (owner, 2026-12-21): 7 to 10 Dec, before the optimising. */
  const BASE_FROM = Date.parse("2026-12-07T00:00:00Z");
  const BASE_TO = Date.parse("2026-12-10T23:59:59Z");
  const BASE_LABEL = "7 to 10 Dec";
  /* When the changes the fixed comparisons cut at merged (UTC). 2902 is JOB19-5, the earlier clean start. 2958 is not its
     merge (18:36:56Z) but the first run after it. */
  const MARKS = {
    2607: "2026-12-14T18:41:24Z", 2626: "2026-12-14T19:50:19Z", 2726: "2026-12-18T08:30:29Z", 2773: "2026-12-19T04:54:56Z",
    2782: "2026-12-19T06:20:39Z", 2887: "2026-12-20T05:29:35Z", 2902: "2026-12-20T07:13:16Z", 2935: "2026-12-21T14:26:18Z", 2941: "2026-12-21T16:39:48Z",
    2958: "2026-12-21T18:46:00Z", 3120: "2026-12-23T01:11:43Z", 3758: "2026-12-31T02:27:45Z"
  };
  /* #2958 split the checks step into two populations; the page code names it. */
  const CHECKS_CHANGE = { pr: 2958, ts: MARKS[2958] };
  /* From #2935 on, main pushes mix runs that ran the checks with runs that reused an earlier pass (76 to 147 s), so a main
     point after it joins a figure only when the feed tags it "ran" (third value). Until the tag exists the series stops at #2935. */
  /* "#2935": a change number as the pages print it. */
  const PRN = n => "#" + n;
  const MAIN_MIXED = Date.parse(MARKS[2935]);
  const state = { feed: null, listeners: [], split: null, range: DEFAULT_RANGE };

  function setRange(id) {
    state.range = RANGES.some(x => x[0] === id) ? id : DEFAULT_RANGE;
  }

  /* The chosen window as [from, to] in ms; "all" starts at -Infinity. */
  function windowOf(now) {
    return bounds(state.range, now == null ? Date.now() : now);
  }

  function load() {
    return fetch("/admin/data/" + FILE, { cache: "no-cache", credentials: "same-origin" })
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(feed => { state.feed = feed && Array.isArray(feed.series) ? feed : null; state.split = null; })
      .catch(() => { state.feed = null; })
      /* The feed can arrive before the page's last scripts have run; they sign up with onLoad, so wait for them. */
      .then(() => document.readyState === "loading" && new Promise(go => { document.addEventListener("DOMContentLoaded", go, { once: true }); }))
      .then(() => { state.listeners.forEach(fn => fn()); return state.feed; });
  }

  function event(pr) {
    const list = state.feed && Array.isArray(state.feed.events) ? state.feed.events : [];
    return list.find(e => String(e.pr) === String(pr)) || null;
  }

  /* A range is "24h", "7d", "30d", "all", "before:<PR>" or "after:<PR>" (the time that PR merged). */
  function bounds(range, now) {
    const [kind, pr] = String(range).split(":");
    const built = state.feed ? Date.parse(state.feed.built) : NaN;
    const cap = Math.max(now, Number.isNaN(built) ? 0 : built);
    if (kind === "before" || kind === "after") {
      const e = event(pr);
      if (!e) return null;
      const t = Date.parse(e.ts);
      /* A point at the merge time belongs to "after" only. */
      return kind === "before" ? [-Infinity, t - 1] : [t, cap];
    }
    const found = RANGES.find(r => r[0] === kind);
    if (!found) return null;
    return found[2] == null ? [-Infinity, cap] : [now - found[2] * 1000, cap];
  }

  function rawSeries(id) {
    const list = state.feed ? state.feed.series : [];
    return list.find(s => s.id === id) || null;
  }

  /* PR runs by path. Until the CI jobs tag each run (JOB 23), a successful PR run is full path when it has a
     ci-pr-slowest-shard point at the same time (the shard jobs ran). After the first such point, one without it is docs or
     light. Before it the path is not recorded: those runs join no figure. ci-pr is never read as one series. */
  function prSplit() {
    if (state.split) return state.split;
    const pr = rawSeries("ci-pr"), shard = rawSeries("ci-pr-slowest-shard");
    const marked = new Set(shard ? shard.points.map(p => p[0]) : []);
    const first = shard && shard.points.length ? Math.min(...shard.points.map(p => Date.parse(p[0]))) : Infinity;
    const out = { full: [], docs: [], unsplit: [] };
    (pr ? pr.points : []).forEach(p => {
      /* A run the CI tagged goes by its tag (docs and light share a series); an untagged run goes by the shard rule. */
      const tag = typeof p[2] === "string" ? p[2] : null;
      const to = tag === "full" ? out.full : tag === "docs" || tag === "light" ? out.docs
        : marked.has(p[0]) ? out.full : Date.parse(p[0]) >= first ? out.docs : out.unsplit;
      to.push(p);
    });
    state.split = out;
    return out;
  }

  /* The parts of a landing in which a GitHub computer is working on the change; the others are waiting. */
  const WORK_PARTS = ["plan", "schematic_warm", "group", "docs", "gate"];

  /* GitHub's working time on a landed change that took the full path, also by cache state: [time, seconds, path, cache],
     from the working parts of its landing. A change with no landing split is left out. */
  function workSeries(id) {
    const found = /^ci-pr-work(?:-(warm|cold))?$/.exec(id);
    const ci = found && rawSeries("ci-time"), landed = found && rawSeries("landing");
    if (!ci || !landed) return null;
    const github = new Map();
    landed.points.forEach(p => {
      const parts = WORK_PARTS.map(k => (p[3] || {})[k]).filter(v => typeof v === "number");
      if (parts.length) github.set(p[2], parts.reduce((a, b) => a + b, 0));
    });
    const points = ci.points.filter(p => github.has(p[6]) && p[2] === "full" && (!found[1] || p[3] === found[1]))
      .map(p => [p[0], github.get(p[6]), p[2], p[3]]);
    return { id, source: ci.source, label: "PR checks, working time (GitHub)", points };
  }

  /* A series id, or one of the two path series made from ci-pr: ci-pr-full and ci-pr-docs (docs and light). */
  function series(id) {
    if (/^ci-pr-work\b/.test(id)) return workSeries(id);
    /* ci-pr-full by the cache state its run was tagged with (point value 4): "ci-pr-full-warm" and "ci-pr-full-cold". */
    const mode = /^ci-pr-full-(warm|cold)$/.exec(id);
    if (mode) {
      const full = series("ci-pr-full");
      return full ? Object.assign({}, full, { id, points: full.points.filter(p => p[3] === mode[1]) }) : null;
    }
    if (id === "ci-pr-full" || id === "ci-pr-docs") {
      if (!rawSeries("ci-pr")) return null;
      const full = id === "ci-pr-full";
      return {
        id, source: "CI", points: prSplit()[full ? "full" : "docs"],
        label: full ? "PR checks, full path (GitHub)" : "PR checks, docs and light path (GitHub)"
      };
    }
    /* The timeline draws the runs with no recorded path as their own series; no figure reads them. */
    if (id === "ci-pr-unsplit") {
      return rawSeries("ci-pr") ? { id, source: "CI", points: prSplit().unsplit, label: "PR checks, path not recorded (GitHub)" } : null;
    }
    /* The main pushes that reused an earlier pass (tagged "reused" from #2935 on): their own population, never in the main figure. */
    if (id === "ci-main-reused") {
      const raw = rawSeries("ci-main");
      return raw ? Object.assign({}, raw, { id, points: raw.points.filter(p => p[2] === "reused") }) : null;
    }
    /* Every tagged main push, whether it ran the checks or reused a pass: what a merge typically waits for. */
    if (id === "ci-main-all") {
      const raw = rawSeries("ci-main");
      return raw ? Object.assign({}, raw, { id, points: raw.points.filter(p => Date.parse(p[0]) < MAIN_MIXED || p[2] === "ran" || p[2] === "reused") }) : null;
    }
    if (id === "ci-main") {
      const raw = rawSeries(id);
      return raw ? Object.assign({}, raw, { points: raw.points.filter(p => Date.parse(p[0]) < MAIN_MIXED || p[2] === "ran") }) : null;
    }
    /* No other reader gets the unsplit PR series. */
    return id === "ci-pr" ? null : rawSeries(id);
  }

  /* True while some main pushes after #2935 carry no ran/reused tag, so the series stops short of them. */
  function mainStopped() {
    const raw = rawSeries("ci-main");
    return !!raw && raw.points.some(p => Date.parse(p[0]) >= MAIN_MIXED && p[2] !== "ran" && p[2] !== "reused");
  }

  function median(v) {
    const w = v.slice().sort((x, y) => x - y);
    const mid = w.length >> 1;
    return w.length % 2 ? w[mid] : (w[mid - 1] + w[mid]) / 2;
  }

  /* Nearest-rank 90th percentile of a sorted list. */
  function p90Of(sorted) {
    return sorted[Math.max(0, Math.ceil(sorted.length * 0.9) - 1)];
  }

  /* The lowest run of the points: {secs, ts}, or null. */
  function bestOf(pts) {
    const low = pts.filter(p => typeof p[1] === "number").reduce((a, p) => (!a || p[1] < a[1] ? p : a), null);
    return low ? { secs: low[1], ts: low[0] } : null;
  }

  /* Seconds, mean, median, p90 and best run of the points in a window. */
  function summary(pts) {
    const v = pts.map(p => p[1]).filter(x => typeof x === "number").sort((x, y) => x - y);
    return v.length ? { n: v.length, mean: v.reduce((a, b) => a + b, 0) / v.length, median: median(v), p90: p90Of(v), best: bestOf(pts) } : null;
  }

  function inside(s, b) {
    return s.points.filter(p => { const t = Date.parse(p[0]); return t >= b[0] && t <= b[1]; });
  }

  /* The window of equal length just before a relative range (24h, 7d, 30d); null for "all" and for event ranges. */
  function priorBounds(range, b) {
    const found = RANGES.find(r => r[0] === range);
    if (!found || found[2] == null) return null;
    return [b[0] - found[2] * 1000, b[0] - 1];
  }

  /* {median, p90, n, low, high, first, last, prior} over the range, or null when the series has no point there.
     prior is {median, p90, n} over the window of equal length before a relative range, else null.
     A point may carry [time, seconds, tests run, load]: perTest is the median seconds per test and nPerTest its
     sample count, load the median 1-minute load average; points from before those were recorded add to neither. */
  /* The bounds cut to a window [from, to] in ms (either may be null), for a figure taken on one side of a change. */
  function clip(b, cut) {
    return b && cut ? [Math.max(b[0], cut[0] == null ? -Infinity : cut[0]), Math.min(b[1], cut[1] == null ? Infinity : cut[1])] : b;
  }

  /* cut: a [from, to] window in ms for a figure taken on one side of a change. */
  function stat(id, range, now, cut) {
    const s = series(id);
    const whole = bounds(range, now == null ? Date.now() : now);
    const b = clip(whole, cut);
    if (!s || !b) return null;
    const pts = inside(s, b);
    if (!pts.length) return null;
    const v = pts.map(p => p[1]).sort((x, y) => x - y);
    const rates = pts.filter(p => p[2] > 0).map(p => p[1] / p[2]);
    const loads = pts.filter(p => typeof p[3] === "number").map(p => p[3]);
    const pb = clip(priorBounds(range, whole), cut);
    return {
      median: median(v), p90: p90Of(v),
      n: v.length, low: v[0], high: v[v.length - 1], best: bestOf(pts), first: pts[0][0], last: pts[pts.length - 1][0],
      perTest: rates.length ? median(rates) : null, nPerTest: rates.length,
      load: loads.length ? median(loads) : null,
      prior: pb ? summary(inside(s, pb)) : null
    };
  }

  /* CPU seconds of a series over a range, from the cpu points the feed keeps beside its wall points (the step-timings log's
     CPU column): {median, n, cores, nCores}, or null with none. cores is the median of CPU seconds over wall seconds,
     taken where both were logged at the same time: how many cores were busy on average. */
  function cpuStat(id, range, now) {
    const s = series(id);
    const b = bounds(range, now == null ? Date.now() : now);
    if (!s || !b || !Array.isArray(s.cpu)) return null;
    const pts = inside({ points: s.cpu }, b);
    if (!pts.length) return null;
    const wall = new Map(s.points.map(p => [p[0], p[1]]));
    const cores = pts.filter(p => wall.get(p[0]) > 0).map(p => p[1] / wall.get(p[0]));
    return { median: median(pts.map(p => p[1])), n: pts.length, cores: cores.length ? median(cores) : null, nCores: cores.length };
  }

  /* Direction of a change from the samples before: "up", "down" or "same" (within 5%), "" when either side has
     fewer than MIN_N samples. */
  function trend(now, before, nNow, nBefore) {
    if (nNow < MIN_N || nBefore < MIN_N || now == null || before == null) return "";
    const base = Math.abs(before) || 1;
    const change = (now - before) / base;
    return Math.abs(change) < 0.05 ? "same" : change > 0 ? "up" : "down";
  }

  /* Median per UTC day of a series' points from one time to another, oldest first: [[ms of the day, median seconds, n]]. */
  function daily(s, from, to) {
    const days = new Map();
    (s ? s.points : []).forEach(p => {
      const t = Date.parse(p[0]);
      if (typeof p[1] !== "number" || t < from || t > to) return;
      const k = Math.floor(t / 86400000) * 86400000;
      if (!days.has(k)) days.set(k, []);
      days.get(k).push(p[1]);
    });
    return Array.from(days.keys()).sort((x, y) => x - y).map(k => [k, median(days.get(k)), days.get(k).length]);
  }

  /* The four top-row measures. Each figure is one population: one path, one place, one cache state, a median with its n
     and best run, over the chosen timeframe; "before" is the window of equal length before it (none for "all").
     Nothing is blended: two populations in a tile are two labelled figures. */
  function measures(now) {
    const at = now == null ? Date.now() : now;
    const t = p => Date.parse(p[0]);
    const [from, to] = windowOf(at);
    const prior = priorBounds(state.range, [from, to]);
    /* The points of a series in a window, oldest first. */
    const take = (id, fn, win) => {
      const s = series(id), w = win || [from, to];
      return (s ? s.points : []).filter(p => t(p) >= w[0] && t(p) <= w[1] && (!fn || fn(p))).sort((x, y) => t(x) - t(y));
    };
    const timed = pts => summary(pts.filter(p => typeof p[1] === "number"));
    const now_ = id => timed(take(id));
    const was_ = id => (prior ? timed(take(id, null, prior)) : null);
    const out = [];

    /* 1. CI time: full and docs/light, cold and warm, Mac and GitHub. GitHub has no cold/warm tag and the Mac log no path
       tag yet (JOB 23), so only the GitHub figure by path exists; the 2x2 cells say "not recorded yet". */
    const ghFull = now_("ci-pr-full"), ghDocs = now_("ci-pr-docs");
    /* One population per row: its median in the timeframe, the median of the window before, and its daily medians in the
       timeframe (the trend line). Main has no docs series, so that row is not recorded. */
    const pop = id => ({ now: id ? now_(id) : null, was: id ? was_(id) : null, days: id ? daily(series(id), from, to) : [] });
    const ci = {
      full: { pr: pop("ci-pr-full"), main: pop("ci-main") },
      docs: { pr: pop("ci-pr-docs"), main: pop(null) }
    };
    out.push({ id: "ci", label: "CI time · GitHub · median seconds", short: "CI time", kind: "grid", ghFull, ghDocs, ci, enough: !!(ghFull || ghDocs) });

    /* 2. First-try pass rate: of the changes that reached pr ok, the share whose first ready run did.
       A failed run carries no PR, so a change that never passed is not counted. attempts is per change; a change is
       placed by the time of its first ok row. */
    const arrow = (a, b, key) => (a && b ? trend(a[key], b[key], a.n, b.n) : "");
    const byPr = new Map();
    take("ready-attempts", p => p[2] === "ok" && p[3] != null && typeof p[4] === "number", [-Infinity, to]).forEach(p => {
      /* at is the time of the row with the fewest tries (the first ok one), so the place in the sample is stable. */
      const c = byPr.get(p[3]);
      if (!c || p[4] < c.tries) byPr.set(p[3], { at: t(p), tries: p[4] });
    });
    const changes = Array.from(byPr.values()).sort((x, y) => x.at - y.at);
    const firsts = [[from, to], prior].map(w => {
      const list = w ? changes.filter(c => c.at >= w[0] && c.at <= w[1]) : [];
      const tries = list.map(c => c.tries).sort((x, y) => x - y);
      return tries.length ? {
        n: tries.length, rate: tries.filter(x => x === 1).length / tries.length,
        median: median(tries), p90: p90Of(tries)
      } : null;
    });
    out.push({ id: "first", label: "Make ready on the Mac · passed first try", short: "First-try pass", kind: "rate", enough: !!firsts[0], now: firsts[0], before: firsts[1], trend: arrow(firsts[0], firsts[1], "rate"), watch: "rate" });

    /* 3. GitHub checks: PR full path and main pushes side by side, docs/light beside them, never a difference. */
    out.push({
      id: "checks", label: "GitHub checks · PR full path and main · median seconds", short: "GitHub checks", kind: "time",
      full: ghFull, main: now_("ci-main"), docs: ghDocs,
      fullWas: was_("ci-pr-full"), mainWas: was_("ci-main"), docsWas: was_("ci-pr-docs"),
      unsplit: prSplit().unsplit.length, shard: now_("ci-pr-slowest-shard"), queue: now_("ci-pr-queue-wait"),
      enough: !!(ghFull || ghDocs || now_("ci-main"))
    });

    /* 4. Where the time goes in make ready on the Mac: each part with its own n; parts are not added. No path tag in the
       local log yet, so none is split by path. The golden gate is built in k of n runs. */
    const gates = take("ready-golden-build");
    const built = gates.filter(p => p[2] === "built");
    const total = now_("ready-total");
    out.push({
      id: "where", label: "Make ready on the Mac · where the time goes · median seconds", short: "Make ready", kind: "time",
      total, tests: now_("ready-tests"), checks: now_("ready-checks"),
      checksSince: now_("ready-checks"),
      gate: gates.length ? { n: gates.length, built: built.length, secs: timed(built) } : null,
      enough: !!total
    });
    out.forEach(m => { m.thin = !!m.enough && !m.grid && ((m.now && m.now.n < 3) || (m.total && m.total.n < 3) || (m.full && m.full.n < 3)); });
    return out;
  }

  /* The CI failure count of pull request runs in the timeframe. A failed run has no path tag yet, so the count is of
     all PR runs. */
  function outcomes(now) {
    const at = now == null ? Date.now() : now;
    const b = windowOf(at);
    const runs = series("ci-pr-runs");
    const r = runs ? inside(runs, b) : [];
    return { ciRuns: r.length, ciFailed: r.filter(p => p[2] === "failure").length };
  }

  /* Seconds as a short wall time for a tile: "45 s", "12 min", "1.5 h". */
  function wall(seconds) {
    if (seconds >= 7200) return (Math.round(seconds / 360) / 10) + " h";
    if (seconds >= 120) return Math.round(seconds / 60) + " min";
    return Math.round(seconds) + " s";
  }

  /* "330 s": seconds, rounded, the unit the page headers name. */
  function sec(x) { return Math.round(x) + " s"; }

  /* One line per measure for the headquarters card: {label, value, arrow}. */
  function line(m) {
    const arrow = { up: "▲", down: "▼", same: "▶" }[m.trend] || "";
    const none = { label: m.short, value: "not recorded yet", arrow: "" };
    const pick = { ci: m.ghFull, checks: m.full, where: m.total, first: m.now }[m.id];
    if (!pick) return none;
    const value = m.id === "first" ? Math.round(pick.rate * 100) + " % · n " + pick.n
      : (m.id === "where" ? "whole run " : "full path ") + sec(pick.median) + " · n " + pick.n;
    return { label: m.short, value, arrow };
  }

  /* The parts of a whole change (feed series "change-whole", www/scripts/build_times_whole.py), by the stages table's groups. */
  const WHOLE_GROUPS = { making: ["static", "panels", "tests"], send: ["send"], github: ["github"], after: ["main", "golden", "site"] };
  /* What one change took in all over a [from, to] window in ms, or its newest changes: {secs, n, panels, without, live, groups},
     each a {secs, n} or null with no change there. secs is the middle change's own total (the lower of two). making counts only
     the changes that ran something in it; the other groups count every change. */
  function whole(win, last) {
    const s = series("change-whole");
    const pts = !s || !win ? [] : last ? newestOf(s.points, last) : inside(s, win);
    const mid = v => (v.length ? { secs: v.sort((a, b) => a - b)[(v.length - 1) >> 1], n: v.length } : null);
    const all = mid(pts.map(p => p[1]));
    if (!all) return null;
    const sums = keys => pts.map(p => keys.filter(k => k in p[3]).reduce((t, k) => t + p[3][k], 0));
    const groups = Object.fromEntries(Object.entries(WHOLE_GROUPS).map(([id, keys]) => [id, mid(id === "making" ? sums(keys).filter(x => x > 0) : sums(keys))]));
    return Object.assign(all, {
      groups, panels: mid(pts.filter(p => "panels" in p[3]).map(p => p[1])), without: mid(pts.filter(p => !("panels" in p[3])).map(p => p[1])),
      live: mid(pts.filter(p => "live" in p[3]).map(p => p[3].live))
    });
  }
  /* When the record of whole changes begins (ms), or null. */
  const wholeSince = () => { const s = series("change-whole"); return s ? Date.parse(s.points[0][0]) : null; };

  /* Splits series ids into those with at least one point in the range and those with none. */
  function recorded(ids, rangeId, now) {
    const have = [], missing = [];
    ids.forEach(id => { (stat(id, rangeId, now) ? have : missing).push(id); });
    return { have, missing };
  }

  function dateLabel(iso) {
    const d = new Date(Date.parse(iso));
    return Number.isNaN(d.getTime()) ? "" : d.getDate() + " " + MONTHS[d.getMonth()];
  }

  function fmt(seconds) {
    if (seconds == null) return "not recorded";
    if (seconds >= 120) return (Math.round(seconds / 6) / 10) + " min";
    return (Math.round(seconds * 10) / 10) + " s";
  }

  /* One row per id: seconds (null when not recorded), n, source and the date of its latest point. */
  function rows(ids, range) {
    return ROWS.filter(r => !ids || ids.includes(r[0])).map(r => {
      const s = series(r[2]);
      const st = stat(r[2], range || "24h");
      return {
        id: r[0], label: r[1], series: r[2], seconds: st ? st.median : null, n: st ? st.n : 0,
        source: s ? s.source : "", date: st ? dateLabel(st.last) : ""
      };
    });
  }

  /* Nearest-rank quantile of a sorted list. */
  function rank(sorted, q) {
    return sorted[Math.max(0, Math.ceil(sorted.length * q) - 1)];
  }

  /* {n, median, q1, q3, p90} of a list of seconds, or null when empty. */
  function spread(v) {
    const w = v.filter(x => typeof x === "number").sort((x, y) => x - y);
    return w.length ? { n: w.length, median: median(w), q1: rank(w, 0.25), q3: rank(w, 0.75), p90: rank(w, 0.9), low: w[0], high: w[w.length - 1] } : null;
  }

  /* One population between two times (ms): {n, median, q1, q3, p90, low, high}, or null with no point there. A kind picks one
     wait kind out of the "waits" series. */
  function span(id, from, to, kind) {
    const s = series(id);
    return spread((s ? s.points : []).filter(p => { const t = Date.parse(p[0]); return t >= from && t <= to && (!kind || p[2] === kind); }).map(p => p[1]));
  }

  /* One population as a figure counts it: the chosen timeframe, to now. */
  function figure(id, kind) {
    return span(id, windowOf()[0], Infinity, kind);
  }

  /* One merge per pull request, as [{pr, at}] (at in ms), oldest first. A land-total point is stamped when the make land job
     ended, after its post-merge phase (main's run watched, housekeeping, the site deploy), so the merge is that time less the
     PR's land-post-merge seconds (none recorded: the end itself). A PR with several land-total points keeps the latest. */
  function landMerges() {
    const land = series("land-total"), post = series("land-post-merge");
    const byPr = new Map();
    (land ? land.points : []).forEach(m => {
      const end = Date.parse(m[0]), pr = m[2];
      if (typeof pr !== "number" || Number.isNaN(end)) return;
      if (!byPr.has(pr) || end > byPr.get(pr)) byPr.set(pr, end);
    });
    const out = [];
    byPr.forEach((end, pr) => {
      const after = (post ? post.points : []).filter(p => p[2] === pr && typeof p[1] === "number" && Date.parse(p[0]) <= end + 60000);
      const secs = after.length ? after[after.length - 1][1] : 0;
      out.push({ pr, at: end - secs * 1000 });
    });
    return out.sort((x, y) => x.at - y.at);
  }

  /* A landing is a pull request from opened to merged, on GitHub's clock, over the chosen timeframe (feed series "landing",
     www/scripts/build_times_landing.py). The parts below add up to one landing, so the figure is the middle landing (the
     lower of two), and the parts shown are that landing's own. Medians of the parts would not add up to it.
     [feed key, name, what it is, true when the feed writes 0 for a job that did not run] */
  const LANDING_PARTS = [
    ["before_push", "Earlier tries and fixes", "From the PR being opened to the last push. Earlier tries and the fixes between them."],
    ["push", "GitHub starting the checks", "From the last send to the checks starting."],
    ["plan", "Choosing the checks", "Decides which checks this change needs."],
    ["schematic_warm", "Drawing the schematic for the cache", "Draws it and keeps it when the cache is missing.", true],
    ["wait", "Waiting for a GitHub computer", "The time in the checks when no part of them was running, added together."],
    ["group", "Repo checks", "Whether the panels, tables, data and site still match their sources. Before 30 Dec, the slowest of three groups.", true],
    ["docs", "Light checks (documents only)", "The short check a documents change gets in place of the tests.", true],
    ["gate", "Final pass or fail", "Passes only when the other parts have passed."],
    ["merge", "Merge after checks passed", "From the checks passing to the merge. A review still open is inside it."]
  ];
  /* last: the newest that many landings in place of the timeframe's; one is the newest that did not take the docs path. */
  /* win: a [from, to] window in ms in place of the chosen time span. */
  function landing(now, last, win) {
    const s = series("landing"), b = win || windowOf(now);
    const taken = !s ? [] : !last ? inside(s, b) : newestOf(last === 1 ? s.points.filter(p => !(p[3] || {}).docs) : s.points, last);
    const pts = s ? taken.filter(p => typeof p[1] === "number").sort((x, y) => x[1] - y[1] || x[0].localeCompare(y[0])) : [];
    if (!pts.length) return null;
    const mid = pts[(pts.length - 1) >> 1], split = mid[3] || {};
    const num = v => (typeof v === "number" ? v : null);
    return {
      n: pts.length, median: mid[1], ts: mid[0], low: pts[0][1], high: pts[pts.length - 1][1], pr: mid[2],
      parts: LANDING_PARTS.map(([key, name, what, optional]) => ({ key, name, what, optional: !!optional, secs: num(split[key]) })),
      main: num(split.main), mainTag: split.main_tag || null, mains: spread(pts.map(p => (p[3] || {}).main))
    };
  }

  /* Per UTC day of one population: [{day (ms), n, median, q1, q3, p90}], oldest first, over the points from one time to another.
     A wait kind picks the points of the "waits" series by their third value. */
  function dailySpread(id, from, to, kind) {
    const s = series(id);
    const days = new Map();
    (s ? s.points : []).forEach(p => {
      const t = Date.parse(p[0]);
      if (typeof p[1] !== "number" || t < from || t > to || (kind && p[2] !== kind)) return;
      const k = Math.floor(t / 86400000) * 86400000;
      if (!days.has(k)) days.set(k, []);
      days.get(k).push(p[1]);
    });
    return Array.from(days.keys()).sort((x, y) => x - y).map(k => Object.assign({ day: k }, spread(days.get(k))));
  }

  /* The fixed before-and-after comparisons (owner, 2026-12-21). Each side is one window of one population: the same event,
     path and place, each run's own wall time, a median with its n. Nothing is blended; only the "now" side of the first
     two tables follows the chosen timeframe.
     Returns [{id, title, what, a, b, rows: [{name, note, a, b}]}]; a and b are windows {label, from, to}. */
  function comparisons(now) {
    const built = state.feed ? Date.parse(state.feed.built) : NaN;
    const at = Math.max(now == null ? Date.now() : now, Number.isNaN(built) ? 0 : built);
    const m = pr => Date.parse(MARKS[pr]);
    const win = (label, from, to) => ({ label, from, to });
    const W = {
      base: win(BASE_LABEL + ", before the speed-ups", BASE_FROM, BASE_TO),
      peak: win("11 to 14 Dec, the slowest days", Date.parse("2026-12-11T00:00:00Z"), m(2607) - 1),
      now: win("the " + RANGE_WORDS[state.range], windowOf(at)[0], at),
      fixed: win("" + PRN(2607) + " to " + PRN(2726) + " (14 to 18 Dec)", m(2607), m(2726) - 1),
      fault: win("" + PRN(2726) + " to " + PRN(2773) + " (18 to 19 Dec)", m(2726), m(2773) - 1),
      fixed2: win("" + PRN(2782) + " to " + PRN(2887) + " (19 to 20 Dec)", m(2782), m(2887) - 1),
      macChecks: win("20 Dec to #" + CHECKS_CHANGE.pr, m(2902), Date.parse(CHECKS_CHANGE.ts) - 1),
      macChecksNow: win("since #" + CHECKS_CHANGE.pr, Date.parse(CHECKS_CHANGE.ts), at),
      macTotal: win("20 Dec to " + PRN(2941), m(2902), m(2941) - 1),
      macTotalNow: win("" + PRN(2941) + " to #" + CHECKS_CHANGE.pr, m(2941), Date.parse(CHECKS_CHANGE.ts) - 1)
    };
    const gh = [
      { name: "Checks on a code change", id: "ci-pr-full" },
      { name: "GitHub's checks on main", id: "ci-main", note: "main" },
      { name: "The part that runs the tests", id: "ci-pr-slowest-shard" }
    ];
    const fill = rows => rows.map(r => ({
      name: r.name, note: r.note === "main" ? "" : r.note || "", main: r.note === "main", id: r.id,
      a: null, b: null
    }));
    const make = (id, title, what, a, b, rows) => ({
      id, title, what, a, b,
      rows: fill(rows).map(r => {
        r.a = span(r.id, a.from, a.to); r.b = span(r.id, b.from, b.to);
        /* Main stops at #2935 until the feed tags ran and reused passes (series("ci-main")). */
        if (r.main && mainStopped() && b.to > MAIN_MIXED) r.note = "Some runs after " + PRN(2935) + " do not say whether they ran the checks, and are left out.";
        return r;
      })
    });
    const GH = "Checks on GitHub, the typical time of one run";
    const mixed = "Code and document changes are counted together.";
    return [
      make("base-now", "Before the speed-ups and now", GH, W.base, W.now, gh),
      make("peak-now", "The slowest days and now", GH, W.peak, W.now, gh),
      make("2607", "Changes " + PRN(2607) + " and " + PRN(2626) + ", merged 14 Dec", GH, W.peak, W.fixed, gh),
      make("2782", "Change " + PRN(2782) + ", merged 19 Dec", GH, W.fault, W.fixed2, gh),
      make("2958", "Change " + PRN(2958) + ": most checks moved from the Mac to GitHub", "Checks on the Mac before sending, the typical time", W.macChecks, W.macChecksNow,
        [{ name: "Checks before sending", id: "ready-checks", note: mixed }]),
      make("2941", "Change " + PRN(2941) + ": the whole run on the Mac", "All checks on the Mac, waiting not counted, the typical time", W.macTotal, W.macTotalNow,
        [{ name: "All checks on the Mac", id: "ready-total", note: mixed }])
    ];
  }

  /* The newest n points, oldest first. */
  function newestOf(points, n) {
    return points.slice().sort((x, y) => Date.parse(x[0]) - Date.parse(y[0])).slice(-n);
  }

  /* The steps inside a station (static, checks, unit) over a range, from the feed's station_steps: [{id, median, low, high, n, last}],
     slowest median first; a step with no point in the range is left out, with last too, so a retired step does not show. */
  function steps(station, range, now, cut, last) {
    const all = state.feed && state.feed.station_steps ? state.feed.station_steps[station] : null;
    const b = clip(bounds(range, now == null ? Date.now() : now), cut);
    if (!all || !b) return [];
    return Object.keys(all).map(id => {
      if (last && !inside({ points: all[id] }, b).length) return null;
      const pts = last ? newestOf(all[id], last) : inside({ points: all[id] }, b);
      if (!pts.length) return null;
      const v = pts.map(p => p[1]).sort((x, y) => x - y);
      return { id, median: median(v), low: v[0], high: v[v.length - 1], n: v.length, last: pts[pts.length - 1][0] };
    }).filter(Boolean).sort((x, y) => y.median - x.median);
  }

  /* The golden gate's build steps in build order, [step, words]: the feed's golden-step-<step> series (lane T6a of
     archive/history/wiki/projects/timings.md; www/scripts/build_times_series.csv holds the same list). */
  const GOLDEN_STEPS = [["publications", "publications"], ["site-data", "site data"], ["site", "the full site"],
    ["wiring-deck", "wiring deck"], ["lcos-signal-plan", "LCOS signal plan"], ["card-template", "card template"]];
  /* The page calls the golden gate the build comparison. */
  /* Each golden gate build step over a range: {id, step, label, median, low, high, n}; median, low and high are null and
     n is 0 when the feed has no point of it in the range. */
  function goldenSteps(range, now) {
    return GOLDEN_STEPS.map(([step, words]) => {
      const id = "golden-step-" + step, st = stat(id, range, now);
      return { id, step, label: "Building the " + words.replace(/^the /, ""), median: st ? st.median : null, low: st ? st.low : null, high: st ? st.high : null, n: st ? st.n : 0 };
    });
  }

  window.HartBuildTimes = {
    GOLDEN_STEPS, goldenSteps, RANGES, RANGE_WORDS, DEFAULT_RANGE, ROWS, MIN_N, CHECKS_CHANGE, setRange, range: () => state.range, windowOf, bestOf, load, series, stat, steps, newestOf, cpuStat, measures, line, wall, sec, prSplit, recorded, outcomes, rows, event, fmt, dateLabel,
    MARKS, WORK_PARTS, figure, landMerges, landing, whole, wholeSince, BASE_LABEL, MAIN_MIXED, mainStopped, span, spread, dailySpread, comparisons,
    feed: () => state.feed,
    onLoad: fn => { state.listeners.push(fn); },
    ready: load()
  };
})();
