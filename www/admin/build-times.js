/* The one reader of the build-times feed (/admin/data/build-times.json, built by www/scripts/build_times_feed.py).
   Every build time on the admin pages comes through here; a series with no points in the range is "not recorded". */
(() => {
  "use strict";
  const RANGES = [["24h", "24 h", 86400], ["7d", "7 days", 604800], ["30d", "30 days", 2592000], ["all", "all", null]];
  /* Board and card rows: [row id, label, series id]. A series the feed lacks reads as not recorded. */
  const ROWS = [
    ["build-ready", "MAKE READY", "ready-total"],
    ["build-golden", "GOLDEN GATE", "ready-golden"],
    ["build-ci", "PR CHECKS", "ci-pr"],
    ["build-unit", "AFFECTED TESTS", "ready-tests"],
    ["build-checks", "LOCAL CHECKS", "ready-checks"],
    ["build-panels", "MAKE PANELS · WARM", "panels-warm"],
    ["build-static", "MAKE STATIC · WARM", "static-warm"]
  ];
  /* Fewer samples than this in a range are not enough to compare two ranges. */
  const MIN_N = 5;
  /* Clean start (owner, 2026-12-19): the top-row measures ignore every point before this. It is just after the last
     recorder fix of lane H2 (the golden-build seconds, PR 2852) merged at 16:51 EST; the golden-build seconds of the
     gates after it are the first right ones. Change it here only. */
  const CLEAN_START = "2026-12-20T07:13:16Z";
  const CLEAN_MS = Date.parse(CLEAN_START);
  /* "20 Dec": the clean start as the pages print it (UTC date, so it reads the same everywhere). */
  const CLEAN_LABEL = new Date(CLEAN_MS).getUTCDate() + " " + ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][new Date(CLEAN_MS).getUTCMonth()];
  /* How many of the latest samples a top-row value averages, and the arrow compares. */
  const SAMPLE = 5;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const state = { feed: null, listeners: [] };

  function load() {
    return fetch("/admin/data/build-times.json", { cache: "no-cache", credentials: "same-origin" })
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(feed => { state.feed = feed && Array.isArray(feed.series) ? feed : null; })
      .catch(() => { state.feed = null; })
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

  function series(id) {
    const list = state.feed ? state.feed.series : [];
    return list.find(s => s.id === id) || null;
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

  /* Seconds, mean, median and p90 of the points in a window. */
  function summary(pts) {
    const v = pts.map(p => p[1]).filter(x => typeof x === "number").sort((x, y) => x - y);
    return v.length ? { n: v.length, mean: v.reduce((a, b) => a + b, 0) / v.length, median: median(v), p90: p90Of(v) } : null;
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

  /* {median, p90, n, low, high, last, prior} over the range, or null when the series has no point there.
     prior is {median, p90, n} over the window of equal length before a relative range, else null.
     A point may carry [time, seconds, tests run, load]: perTest is the median seconds per test and nPerTest its
     sample count, load the median 1-minute load average; points from before those were recorded add to neither. */
  function stat(id, range, now) {
    const s = series(id);
    const at = now == null ? Date.now() : now;
    const b = bounds(range, at);
    if (!s || !b) return null;
    const pts = inside(s, b);
    if (!pts.length) return null;
    const v = pts.map(p => p[1]).sort((x, y) => x - y);
    const rates = pts.filter(p => p[2] > 0).map(p => p[1] / p[2]);
    const loads = pts.filter(p => typeof p[3] === "number").map(p => p[3]);
    const pb = priorBounds(range, b);
    return {
      median: median(v), p90: p90Of(v),
      n: v.length, low: v[0], high: v[v.length - 1], last: pts[pts.length - 1][0],
      perTest: rates.length ? median(rates) : null, nPerTest: rates.length,
      load: loads.length ? median(loads) : null,
      prior: pb ? summary(inside(s, pb)) : null
    };
  }

  /* Direction of a change from the samples before: "up", "down" or "same" (within 5%), "" when either side has
     fewer than MIN_N samples. */
  function trend(now, before, nNow, nBefore) {
    if (nNow < MIN_N || nBefore < MIN_N || now == null || before == null) return "";
    const base = Math.abs(before) || 1;
    const change = (now - before) / base;
    return Math.abs(change) < 0.05 ? "same" : change > 0 ? "up" : "down";
  }

  /* The four top-row measures, each the average of the most recent samples (up to SAMPLE) since CLEAN_START, so a
     value shows from the first sample with its n. The arrow compares them with the SAMPLE before them and stays empty
     until both sides hold MIN_N samples. kind "time" shows seconds, kind "rate" a share of runs. */
  function measures(now) {
    const at = now == null ? Date.now() : now;
    const cut = CLEAN_MS;
    const t = p => Date.parse(p[0]);
    /* The points of a series since the clean start, oldest first. */
    const take = (id, fn) => {
      const s = series(id);
      return (s ? s.points : []).filter(p => t(p) >= cut && t(p) <= at && (!fn || fn(p))).sort((x, y) => t(x) - t(y));
    };
    /* [latest SAMPLE items, the SAMPLE before them] of a chronological list. */
    const split = list => [list.slice(-SAMPLE), list.slice(-2 * SAMPLE, -SAMPLE)];
    const timed = pts => summary(pts.filter(p => typeof p[1] === "number"));
    const arrow = (a, b, key) => (a && b ? trend(a[key], b[key], a.n, b.n) : "");
    const out = [];

    /* 1. Time to land: first real make ready start to main green; a stopped land has no seconds. */
    const land = split(take("land-time", p => p[2] === "ok" && typeof p[1] === "number")).map(timed);
    out.push({ id: "land", label: "Time to land", kind: "time", now: land[0], before: land[1], trend: arrow(land[0], land[1], "mean"), watch: "mean" });

    /* 2. First-try pass rate: of the changes that reached pr ok, the share whose first ready run did.
       A failed run carries no PR, so a change that never passed is not counted. attempts is per change; the latest
       SAMPLE changes (by the time of their first ok row) are the sample. */
    const byPr = new Map();
    take("ready-attempts", p => p[2] === "ok" && p[3] != null && typeof p[4] === "number").forEach(p => {
      /* at is the time of the row with the fewest tries (the first ok one), so the place in the sample is stable. */
      const c = byPr.get(p[3]);
      if (!c || p[4] < c.tries) byPr.set(p[3], { at: t(p), tries: p[4] });
    });
    const changes = Array.from(byPr.values()).sort((x, y) => x.at - y.at);
    const firsts = split(changes).map(list => {
      const tries = list.map(c => c.tries).sort((x, y) => x - y);
      return tries.length ? {
        n: tries.length, rate: tries.filter(x => x === 1).length / tries.length,
        median: median(tries), p90: p90Of(tries)
      } : null;
    });
    out.push({ id: "first", label: "First-try pass rate", kind: "rate", now: firsts[0], before: firsts[1], trend: arrow(firsts[0], firsts[1], "rate"), watch: "rate" });

    /* 3. PR checks: CI wall from run created, with the slowest shard and the queue wait beside it. */
    const part = id => split(take(id)).map(timed);
    const wall = part("ci-pr-wall"), shard = part("ci-pr-slowest-shard"), queue = part("ci-pr-queue-wait");
    out.push({
      id: "checks", label: "PR checks", kind: "time", now: wall[0], before: wall[1],
      trend: arrow(wall[0], wall[1], "mean"), watch: "mean", shard: shard[0], queue: queue[0]
    });

    /* 4. Golden build rate: the share of gates that built, and the seconds of those that did. */
    const gates = split(take("ready-golden-build")).map(pts => {
      const built = pts.filter(p => p[2] === "built");
      return pts.length ? { n: pts.length, rate: built.length / pts.length, secs: timed(built) } : null;
    });
    out.push({ id: "golden", label: "Golden build rate", kind: "rate", now: gates[0], before: gates[1], trend: arrow(gates[0], gates[1], "rate"), watch: "rate" });
    out.forEach(m => { m.enough = !!m.now; m.thin = !!m.now && m.now.n < 3; m.since = CLEAN_START; });
    return out;
  }

  /* The outcomes the card no longer shows, over the last 7 days and since CLEAN_START: the CI failure rate of pull request runs and
     the stopped lands by cause. */
  function outcomes(now) {
    const at = now == null ? Date.now() : now;
    const b = [Math.max(at - 604800000, CLEAN_MS), at];
    const runs = series("ci-pr-runs"), lands = series("land-time");
    const r = runs ? inside(runs, b) : [];
    const stopped = (lands ? inside(lands, b) : []).filter(p => p[2] === "failed");
    const causes = {};
    stopped.forEach(p => { const c = p[4] || "other"; causes[c] = (causes[c] || 0) + 1; });
    const all = lands ? inside(lands, b).length : 0;
    return {
      ciRuns: r.length, ciFailed: r.filter(p => p[2] === "failure").length,
      lands: all, stopped: stopped.length, causes
    };
  }

  /* Seconds as a short wall time for a tile: "45 s", "12 min", "1.5 h". */
  function wall(seconds) {
    if (seconds >= 7200) return (Math.round(seconds / 360) / 10) + " h";
    if (seconds >= 120) return Math.round(seconds / 60) + " min";
    return Math.round(seconds) + " s";
  }

  /* What a top-row tile says for one measure (the headquarters Build times card and the top of Engineering both draw it):
     {label, main, lines, trend}. The headline is the average of the latest up to 5 samples, its n on a line; a measure
     with no sample since CLEAN_START says "no data yet". */
  function tile(m) {
    const pct = x => Math.round(x * 100) + " %";
    const arrow = { up: "▲ up", down: "▼ down", same: "▶ flat" }[m.trend] || "";
    if (!m.enough) {
      return { label: m.label, main: "no data yet", lines: ["none since " + CLEAN_START.slice(0, 10)], trend: "" };
    }
    const x = m.now, was = m.before;
    let lines, main, wasText = "";
    if (m.id === "first") {
      main = pct(x.rate);
      lines = ["attempts per change: median " + x.median + ", p90 " + x.p90, "avg of " + x.n + " changes", "counts only changes that reached pr ok; abandoned ones are not recorded yet"];
      if (was) wasText = pct(was.rate);
    } else if (m.id === "golden") {
      main = pct(x.rate) + " built";
      lines = x.secs ? ["when built: median " + wall(x.secs.median) + ", p90 " + wall(x.secs.p90)] : ["no build seconds recorded"];
      lines.push("avg of " + x.n + " gates");
      if (was) wasText = pct(was.rate);
    } else {
      main = wall(x.mean);
      lines = ["avg of " + x.n + " · median " + wall(x.median) + ", p90 " + wall(x.p90)];
      if (m.id === "checks") {
        const part = (name, st) => name + (st ? " avg " + wall(st.mean) + " of " + st.n : " not recorded");
        lines.push(part("slowest shard", m.shard), part("queue wait", m.queue));
      }
      if (was) wasText = "avg " + wall(was.mean);
    }
    return { label: m.label, main, lines, trend: arrow ? arrow + " vs " + was.n + " before (was " + wasText + ")" : "" };
  }

  /* One line per measure for the headquarters card: {label, value, arrow}. The value is the average of the latest up to
     5 samples with its n ("6 min · avg of 3"); with none since CLEAN_START it is "no data yet". */
  function line(m) {
    const arrow = { up: "▲", down: "▼", same: "▶" }[m.trend] || "";
    if (!m.enough) return { label: m.label, value: "no data yet", arrow: "" };
    const x = m.now;
    const pct = r => Math.round(r * 100) + " %";
    const value = (m.id === "first" ? pct(x.rate)
      : m.id === "golden" ? pct(x.rate) + " built"
      : wall(x.mean)) + " · avg of " + x.n;
    return { label: m.id === "checks" ? "PR checks" : m.label, value, arrow };
  }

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

  /* The event a "before:<PR>" or "after:<PR>" range is cut at, else null. */
  function rangeEvent(range) {
    const [kind, pr] = String(range).split(":");
    return kind === "before" || kind === "after" ? event(pr) : null;
  }

  /* True when a change of that source can move this series: a CI change moves the CI series only. */
  function affects(e, s) {
    return !e || !e.affects || !s || String(e.affects).toLowerCase() === String(s.source).toLowerCase();
  }

  /* Median per series in range A and range B, the change in seconds and in percent. A series that depends on what the
     change touched (scope "affected") is compared in seconds per test. A pair of ranges is "not comparable", with the
     reason and no change figures, when an event range is a change that cannot move the series, when either range has
     fewer than MIN_N samples (per test for an affected series) or when the affected series has no test counts. */
  function compare(ids, a, b) {
    return ids.map(id => {
      const s = series(id);
      const x = stat(id, a), y = stat(id, b);
      const perTest = !!s && s.scope === "affected";
      const val = st => (st ? (perTest ? st.perTest : st.median) : null);
      const num = st => (st ? (perTest ? st.nPerTest : st.n) : 0);
      let reason = "";
      const wrong = [a, b].map(rangeEvent).find(e => !affects(e, s));
      if (wrong) reason = "#" + wrong.pr + " is a " + wrong.affects + " change; it cannot change this series";
      else if (x && y && perTest && (!num(x) || !num(y))) reason = "no test counts recorded in " + (num(x) ? "the second" : "the first") + " range";
      else if (x && y && (num(x) < MIN_N || num(y) < MIN_N)) reason = "fewer than " + MIN_N + " samples" + (perTest ? " with test counts" : "");
      const delta = x && y && !reason ? val(y) - val(x) : null;
      return {
        id, label: s ? s.label : id, source: s ? s.source : "", perTest, a: x, b: y, delta, reason,
        pct: delta != null && val(x) ? (delta / val(x)) * 100 : null
      };
    });
  }

  window.HartBuildTimes = {
    RANGES, ROWS, MIN_N, SAMPLE, CLEAN_START, CLEAN_LABEL, load, series, stat, measures, tile, line, wall, recorded, outcomes, rows, compare, event, fmt, dateLabel,
    feed: () => state.feed,
    onLoad: fn => { state.listeners.push(fn); },
    ready: load()
  };
})();
