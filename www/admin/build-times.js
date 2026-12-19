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

  /* {median, n, low, high, last} over the range, or null when the series has no point there.
     A point may carry [time, seconds, tests run, load]: perTest is the median seconds per test and nPerTest its
     sample count, load the median 1-minute load average; points from before those were recorded add to neither. */
  function stat(id, range, now) {
    const s = series(id);
    const b = bounds(range, now == null ? Date.now() : now);
    if (!s || !b) return null;
    const pts = s.points.filter(p => { const t = Date.parse(p[0]); return t >= b[0] && t <= b[1]; });
    if (!pts.length) return null;
    const v = pts.map(p => p[1]).sort((x, y) => x - y);
    const rates = pts.filter(p => p[2] > 0).map(p => p[1] / p[2]);
    const loads = pts.filter(p => typeof p[3] === "number").map(p => p[3]);
    return {
      median: median(v),
      n: v.length, low: v[0], high: v[v.length - 1], last: pts[pts.length - 1][0],
      perTest: rates.length ? median(rates) : null, nPerTest: rates.length,
      load: loads.length ? median(loads) : null
    };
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
    RANGES, ROWS, MIN_N, load, series, stat, rows, compare, event, fmt, dateLabel,
    feed: () => state.feed,
    onLoad: fn => { state.listeners.push(fn); },
    ready: load()
  };
})();
