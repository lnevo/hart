/* The one reader of the build-times feed (/admin/data/build-times.json, built by www/scripts/build_times_feed.py).
   Every build time on the admin pages comes through here; a series with no points in the range is "not recorded". */
(() => {
  "use strict";
  const RANGES = [["24h", "24 h", 86400], ["7d", "7 days", 604800], ["30d", "30 days", 2592000], ["all", "all", null]];
  /* Board and card rows: [row id, label, series id]. A series the feed lacks reads as not recorded. */
  const ROWS = [
    ["build-ready", "MAKE READY", "ready-total"],
    ["build-golden", "GOLDEN GATE", "ready-golden"],
    ["build-ci", "PR CHECKS · FULL PATH", "ci-pr-full"],
    ["build-unit", "TESTS STEP", "ready-tests"],
    ["build-checks", "LOCAL CHECKS", "ready-checks"],
    ["build-panels", "MAKE PANELS · WARM", "panels-warm"],
    ["build-static", "MAKE STATIC · WARM", "static-warm"]
  ];
  /* Fewer samples than this in a range are not enough to compare two ranges. */
  const MIN_N = 5;
  /* Clean start (owner, moved 2026-12-20): the top-row measures ignore every point before this. It is the merge of
     JOB19-5 (PR 2902), the later of JOB19-4 (PR 2901) and JOB19-5. Change it here only. */
  const CLEAN_START = "2026-12-20T07:13:16Z";
  const CLEAN_MS = Date.parse(CLEAN_START);
  /* "20 Dec": the clean start as the pages print it (UTC date, so it reads the same everywhere). */
  /* THE CUT LIST (owner order 2026-12-22): every figure counts only the runs since the latest change that moved its time, so
     a slowdown that was fixed is not reported again. One row per change and series: {series, pr, ts, why}. series is a feed
     series id, "<id>:<kind>" for one kind of point (waits:land), or "station:<name>" for a step table; null means the change
     moved no recorded time (kept so the guard test finds a row for every timings change). ts is the minute the change first
     reached the runs (its merge, or the first run after it when that was later). The newest row of a series that is not in the
     future is the cut. Earlier periods stay in the history, the stringline and the fixed comparisons. The next such change is
     one row here; test_timing_cuts.py fails when a timings lane or MARKS change has none. */
  const CUTS = [
    { series: "ready-checks", pr: 2958, ts: "2026-12-21T18:46:00Z", why: "ratchets and make static's checks moved to CI: 50 s to 13-17 s" },
    { series: "station:checks", pr: 2958, ts: "2026-12-21T18:46:00Z", why: "the steps of that checks step" },
    { series: "station:static", pr: 2958, ts: "2026-12-21T18:46:00Z", why: "make static's checks run in CI, not here" },
    { series: "static-warm", pr: 2958, ts: "2026-12-21T18:46:00Z", why: "make static's whole run, 25 s to 10 s" },
    { series: "land-total", pr: 2958, ts: "2026-12-21T18:36:56Z", why: "make land reruns the merged-tree guards only if main moved" },
    { series: "waits:land", pr: 2958, ts: "2026-12-21T18:36:56Z", why: "same change, the land wait" },
    { series: "ci-main", pr: 2935, ts: "2026-12-21T14:26:19Z", why: "a main push reuses the PR's pass by tree" },
    { series: "ci-pr-full", pr: 2927, ts: "2026-12-21T00:26:12Z", why: "unit-portal queued with the slow jobs: slowest shard 230 s to 193 s" },
    { series: "ci-pr-wall", pr: 2927, ts: "2026-12-21T00:26:12Z", why: "same change" },
    { series: "ci-pr-slowest-shard", pr: 2927, ts: "2026-12-21T00:26:12Z", why: "same change" },
    { series: "ci-shard-2", pr: 2927, ts: "2026-12-21T00:26:12Z", why: "same change" },
    { series: "ci-time", pr: 2927, ts: "2026-12-21T00:26:12Z", why: "same change, CI time per landed PR" },
    { series: "panels-warm", pr: 2969, ts: "2026-12-21T19:44:32Z", why: "make panels draws once and skips an unchanged redraw: warm 55 s to 23 s" },
    { series: "panels-cold", pr: 2977, ts: "2026-12-21T21:13:41Z", why: "schematic plugin 0.1.56: cold panels draw faster" },
    { series: "ready-total", pr: 3027, ts: "2026-12-22T03:14:48Z", why: "golden gate builds use the main checkout's cache: about 100 s to 25 s" },
    { series: "ready-tests", pr: 3027, ts: "2026-12-22T03:14:48Z", why: "same change; the gate runs inside the tests step" },
    { series: "ready-golden-build", pr: 3027, ts: "2026-12-22T03:14:48Z", why: "same change; the build itself" },
    { series: "golden-warm", pr: 3027, ts: "2026-12-22T03:14:48Z", why: "same change; the warm after a landing" },
    { series: "station:unit", pr: 3027, ts: "2026-12-22T03:14:48Z", why: "same change; the parts of the tests step" },
    { series: "static-cold", pr: 3060, ts: "2026-12-22T16:11:00Z", why: "true cold runs (empty cache dir, cache on); the 3 earlier cold points ran with the cache off" },
    { series: "panels-cold", pr: 3060, ts: "2026-12-22T16:11:00Z", why: "same change: true cold panels runs, 53 to 55 s; the 3 earlier cold points ran with the cache off" },
    { series: null, pr: 3043, ts: "2026-12-22T13:39:08Z", why: "site check logs one step-timings row per part; no time moved" },
    { series: null, pr: 3044, ts: "2026-12-22T13:43:45Z", why: "host word in every row, tests off the real log; no time moved" },
    { series: null, pr: 3045, ts: "2026-12-22T13:47:35Z", why: "deploy phases logged; no time moved" },
    { series: null, pr: 3046, ts: "2026-12-22T14:36:51Z", why: "golden gate build steps logged; no time moved" },
    { series: null, pr: 3052, ts: "2026-12-22T14:48:19Z", why: "land phases, whole test runs and merge-main logged; no time moved" },
    { series: null, pr: 3048, ts: "2026-12-22T14:52:03Z", why: "cache-off cold runs and site-check series added; no time moved" },
    { series: null, pr: 3053, ts: "2026-12-22T15:34:39Z", why: "golden check follows the fingerprint's inputs; no recorded time moved" },
    { series: null, pr: 3050, ts: "2026-12-22T15:50:24Z", why: "job-timings check counts deploy_phase; no time moved" },
    { series: null, pr: 3055, ts: "2026-12-22T15:53:07Z", why: "page label for the cache-off cold series; no time moved" },
    { series: null, pr: 3058, ts: "2026-12-22T16:40:08Z", why: "R82 ruling in the docs; no time moved" },
    { series: null, pr: 3057, ts: "2026-12-22T16:43:13Z", why: "timings log stays in the main checkout; cold or warm read from the real cache; no time moved" },
    { series: null, pr: 3061, ts: "2026-12-22T17:20:23Z", why: "make static logs cold or warm from its own scan caches; no time moved" },
    { series: "pr-journey", pr: 3078, ts: "2026-12-22T19:23:15Z", why: "the speed page measures from the first make ready to the merge. A new try is counted only after a failed run or check" },
    { series: "panels-cold", pr: 3054, ts: "2026-12-22T15:58:26Z", why: "make panels draws the three-level panel once: cold 192 s to 54 s" },
    /* The older changes the fixed comparisons cut at (MARKS); a newer row of the same series is the cut. */
    { series: "ci-pr-full", pr: 2607, ts: "2026-12-14T18:41:24Z", why: "CI caches installed packages and warms the report cards cache" },
    { series: "ci-pr-slowest-shard", pr: 2626, ts: "2026-12-14T19:50:19Z", why: "CI shard weights from measured times" },
    { series: "ci-pr-full", pr: 2726, ts: "2026-12-18T08:30:29Z", why: "seven duplicate CI checks removed" },
    { series: "ci-pr-full", pr: 2773, ts: "2026-12-19T04:54:56Z", why: "check.sh: smaller nested test pool" },
    { series: "ci-pr-full", pr: 2782, ts: "2026-12-19T06:20:39Z", why: "CI cache key holds the Python version" },
    { series: "ci-pr-full", pr: 3120, ts: "2026-12-23T01:11:43Z", why: "ci-trim done: 20 lanes cut CI tests and jobs" },
    { series: "ci-pr-slowest-shard", pr: 3120, ts: "2026-12-23T01:11:43Z", why: "ci-trim done: shards rebalanced, heavy tests cut" },
    { series: "ci-pr-full", pr: 2887, ts: "2026-12-20T05:29:35Z", why: "schematic-warm job solves the schematic once per run" },
    { series: "ready-tests", pr: 2941, ts: "2026-12-21T16:39:48Z", why: "make ready runs no unit tests" },
    { series: null, pr: 3040, ts: "2026-12-22T13:16:25Z", why: "platform filter on the page; no time moved" },
    { series: null, pr: 3041, ts: "2026-12-22T13:51:44Z", why: "T2 filled gaps in the feed; no time moved" },
    { series: null, pr: 3047, ts: "2026-12-22T14:00:00Z", why: "T7 added this list; no time moved" }
  ];
  /* The cut of a series (or "id:kind", or "station:name") at a time: its newest row not later than then, or null. */
  function cutFor(id, kind, at) {
    const now = at == null ? Date.now() : at;
    /* A cold or warm split of ci-pr-full counts from the cuts of ci-pr-full. */
    const base = id.replace(/^(ci-pr-full)-(warm|cold)$/, "$1");
    const keys = kind ? [id + ":" + kind, id] : base === id ? [id] : [id, base];
    for (const key of keys) {
      const hit = CUTS.filter(c => c.series === key && Date.parse(c.ts) <= now).sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts))[0];
      if (hit) return hit;
    }
    return null;
  }
  /* The checks step's row, for the page code that names it (#2958 split the step into two populations). */
  const CHECKS_CHANGE = CUTS.find(c => c.series === "ready-checks");
  const CLEAN_LABEL = new Date(CLEAN_MS).getUTCDate() + " " + ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][new Date(CLEAN_MS).getUTCMonth()];
  /* How many of the latest samples a top-row value averages, and the arrow compares. */
  const SAMPLE = 5;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  /* The CI baseline (owner, 2026-12-21): 7 to 10 Dec, before the optimising, for PR runs (path-tagged from 7 Dec, when the
     slowest-shard points start) and for main pushes alike. "Now" is CLEAN_START onward. */
  const BASE_FROM = Date.parse("2026-12-07T00:00:00Z");
  const BASE_TO = Date.parse("2026-12-10T23:59:59Z");
  const BASE_LABEL = "7 to 10 Dec";
  /* When the changes the fixed comparisons cut at merged (UTC). */
  const MARKS = {
    2607: "2026-12-14T18:41:24Z", 2626: "2026-12-14T19:50:19Z", 2726: "2026-12-18T08:30:29Z", 2773: "2026-12-19T04:54:56Z",
    2782: "2026-12-19T06:20:39Z", 2887: "2026-12-20T05:29:35Z", 2935: "2026-12-21T14:26:18Z", 2941: "2026-12-21T16:39:48Z",
    3120: "2026-12-23T01:11:43Z"
  };
  /* From #2935 on, main pushes mix runs that ran the checks with runs that reused an earlier pass (76 to 147 s), so a main
     point after it joins a figure only when the feed tags it "ran" (third value). Until the tag exists the series stops at #2935. */
  /* "#2935": a change number as the pages print it. */
  const PRN = n => "#" + n;
  const MAIN_MIXED = Date.parse(MARKS[2935]);
  /* Platform filter (owner, 2026-12-22): the page shows one platform's points, or all of them. No conversion between
     platforms and no combined series. A point names its platform as a "mac", "windows" or "cloud" value after the
     time and seconds (feed field "host", from build_times_feed.py); a point with none belongs to "All" only. */
  const PLATFORMS = [["all", "All"], ["mac", "Mac"], ["windows", "Windows"], ["cloud", "Cloud"]];
  const HOSTS = PLATFORMS.slice(1).map(x => x[0]);
  const state = { feed: null, listeners: [], split: null, platform: "all" };

  function hostOf(p) {
    for (let i = 2; i < p.length; i++) if (HOSTS.includes(p[i])) return p[i];
    return null;
  }

  function setPlatform(id) {
    state.platform = PLATFORMS.some(x => x[0] === id) ? id : "all";
    state.split = null;
  }

  function platformLabel() {
    return PLATFORMS.find(x => x[0] === state.platform)[1];
  }

  /* What an empty figure says: on a chosen platform it names the platform; never a zero. */
  function noData(range) {
    return state.platform === "all" ? "not recorded" + (range ? " in this range" : "") : "no data on " + platformLabel();
  }

  function load() {
    return fetch("/admin/data/build-times.json", { cache: "no-cache", credentials: "same-origin" })
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(feed => { state.feed = feed && Array.isArray(feed.series) ? feed : null; state.split = null; })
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

  function rawSeries(id) {
    const list = state.feed ? state.feed.series : [];
    const raw = list.find(s => s.id === id) || null;
    if (!raw || state.platform === "all") return raw;
    return Object.assign({}, raw, { points: raw.points.filter(p => hostOf(p) === state.platform) });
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

  /* A series id, or one of the two path series made from ci-pr: ci-pr-full and ci-pr-docs (docs and light). */
  function series(id) {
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
  /* The bounds cut to a window [from, to] in ms (either may be null), for a figure taken on one side of a change. */
  function clip(b, cut) {
    return b && cut ? [Math.max(b[0], cut[0] == null ? -Infinity : cut[0]), Math.min(b[1], cut[1] == null ? Infinity : cut[1])] : b;
  }

  /* cut: a [from, to] window in ms for a figure taken on one side of a change; false for none; otherwise the series' own cut
     (CUTS), and the result's since is that change's number. */
  function stat(id, range, now, cut) {
    const s = series(id);
    const at = now == null ? Date.now() : now;
    const own = Array.isArray(cut) || cut === false ? null : cutFor(id, null, at);
    const b = clip(bounds(range, at), Array.isArray(cut) ? cut : own ? [Date.parse(own.ts), null] : null);
    if (!s || !b) return null;
    const pts = inside(s, b);
    if (!pts.length) return null;
    const v = pts.map(p => p[1]).sort((x, y) => x - y);
    const rates = pts.filter(p => p[2] > 0).map(p => p[1] / p[2]);
    const loads = pts.filter(p => typeof p[3] === "number").map(p => p[3]);
    const pb = own ? null : priorBounds(range, b);
    return {
      since: own ? own.pr : null,
      median: median(v), p90: p90Of(v),
      n: v.length, low: v[0], high: v[v.length - 1], first: pts[0][0], last: pts[pts.length - 1][0],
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

  /* "14 Dec": a time as the pages print a day (UTC). */
  function utcDay(ms) { const d = new Date(ms); return d.getUTCDate() + " " + MONTHS[d.getUTCMonth()]; }

  /* The four top-row measures. Each figure is one population: one path, one place, one cache state, a median with its n,
     over the points since CLEAN_START. Nothing is blended: two populations in a tile are two labelled figures. The first-try
     rate keeps the latest SAMPLE changes and the SAMPLE before for its arrow. */
  function measures(now) {
    const at = now == null ? Date.now() : now;
    const t = p => Date.parse(p[0]);
    /* A figure starts at the clean start or at its series' own cut, whichever is later. */
    const startOf = id => { const c = cutFor(id, null, at); return Math.max(CLEAN_MS, c ? Date.parse(c.ts) : -Infinity); };
    /* The points of a series since its start, oldest first. */
    const take = (id, fn) => {
      const s = series(id);
      return (s ? s.points : []).filter(p => t(p) >= startOf(id) && t(p) <= at && (!fn || fn(p))).sort((x, y) => t(x) - t(y));
    };
    /* Summary of points, with the change number the figure counts from (null when it has no cut). */
    const timedFor = (id, pts) => { const x = summary(pts.filter(p => typeof p[1] === "number")); const c = cutFor(id, null, at); if (x && c) x.since = c.pr; return x; };
    const timed = pts => summary(pts.filter(p => typeof p[1] === "number"));
    /* Summary of a series between two times, or null. */
    const between = (id, from, to) => {
      const s = series(id);
      return timed(s ? s.points.filter(p => t(p) >= from && t(p) <= to) : []);
    };
    const now_ = id => timedFor(id, take(id));
    const out = [];

    /* 1. CI time: full and docs/light, cold and warm, Mac and GitHub. GitHub has no cold/warm tag and the Mac log no path
       tag yet (JOB 23), so only the GitHub figure by path exists; the 2x2 cells say "not recorded yet". */
    const ghFull = now_("ci-pr-full"), ghDocs = now_("ci-pr-docs");
    /* One population per row: its median since the clean start, the median of its baseline day, and its daily medians
       from the baseline day on (the trend line). Main has no docs series, so that row is not recorded. */
    const was_ = id => between(id, BASE_FROM, BASE_TO);
    const pop = id => ({ now: id ? now_(id) : null, was: id ? was_(id) : null, days: id ? daily(series(id), BASE_FROM, at) : [] });
    const ci = {
      full: { pr: pop("ci-pr-full"), main: pop("ci-main") },
      docs: { pr: pop("ci-pr-docs"), main: pop(null) }
    };
    out.push({ id: "ci", label: "CI time · GitHub · median seconds", short: "CI time", kind: "grid", ghFull, ghDocs, ci, enough: !!(ghFull || ghDocs) });

    /* 2. First-try pass rate: of the changes that reached pr ok, the share whose first ready run did.
       A failed run carries no PR, so a change that never passed is not counted. attempts is per change; the latest
       SAMPLE changes (by the time of their first ok row) are the sample. */
    const split = list => [list.slice(-SAMPLE), list.slice(-2 * SAMPLE, -SAMPLE)];
    const arrow = (a, b, key) => (a && b ? trend(a[key], b[key], a.n, b.n) : "");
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
    out.push({ id: "first", label: "Make ready on the Mac · passed first try", short: "First-try pass", kind: "rate", enough: !!firsts[0], now: firsts[0], before: firsts[1], trend: arrow(firsts[0], firsts[1], "rate"), watch: "rate" });

    /* 3. GitHub checks: PR full path and main pushes side by side, docs/light beside them, never a difference. The
       before figures are the same populations over the baseline window. */
    const was = id => between(id, BASE_FROM, BASE_TO);
    out.push({
      id: "checks", label: "GitHub checks · PR full path and main · median seconds", short: "GitHub checks", kind: "time",
      full: ghFull, main: now_("ci-main"), docs: ghDocs,
      fullWas: was("ci-pr-full"), mainWas: was("ci-main"), docsWas: was("ci-pr-docs"),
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
      gate: gates.length ? { n: gates.length, built: built.length, secs: timedFor("ready-golden-build", built) } : null,
      enough: !!total
    });
    out.forEach(m => { m.thin = !!m.enough && !m.grid && ((m.now && m.now.n < 3) || (m.total && m.total.n < 3) || (m.full && m.full.n < 3)); m.since = CLEAN_START; });
    return out;
  }

  /* The CI failure count of pull request runs, over the last 7 days and since CLEAN_START. A failed run has no path
     tag yet, so the count is of all PR runs. */
  function outcomes(now) {
    const at = now == null ? Date.now() : now;
    const b = [Math.max(at - 604800000, CLEAN_MS), at];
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

  /* What a top-row tile says for one measure (the headquarters Build times card and the top of Engineering both draw it):
     {label, main, lines, trend, grid}. Every figure is a median with its n; a figure with no data says "not recorded yet". */
  function tile(m) {
    const pct = x => Math.round(x * 100) + " %";
    /* A figure's n, with "few runs" under MIN_N and the change it counts from. */
    const nOf = st => "n " + st.n + (st.n < MIN_N ? ", few runs" : "") + (st.since ? ", since #" + st.since : "");
    const fig = (name, st) => name + " " + (st ? sec(st.median) + " (" + nOf(st) + ")" : "not recorded yet");
    const was = (name, st) => (st ? name + " " + sec(st.median) + " (n " + st.n + ")" : "");
    const arrow = { up: "▲ up", down: "▼ down", same: "▶ flat" }[m.trend] || "";
    if (m.id === "ci") {
      /* Branch matrix: two halves, full run (code) above docs only; PR and main side by side in each. One population per
         figure, never added. The PR docs figures are logged runs; main docs has no series. */
      const row = (name, p) => {
        const days = p.days.map(d => d[1]);
        const change = p.now && p.was ? sec(p.was.median) + " → " + sec(p.now.median) : "";
        return {
          name, n: p.now ? "n=" + p.now.n + (p.now.n === 1 ? " run" : " runs") + (p.now.n < MIN_N ? ", too few for the step chart" : "") + (p.now.since ? " · since #" + p.now.since : "") : "", value: p.now ? sec(p.now.median) : "not recorded yet",
          days, compare: p.now && p.was ? BASE_LABEL + " → " + CLEAN_LABEL : "", change
        };
      };
      return {
        label: "CI time", main: "", trend: "", lines: [],
        matrix: {
          since: "Median since " + CLEAN_LABEL + " · GitHub",
          halves: [
            { tag: "Full run · Code", sample: false, rows: [row("PR", m.ci.full.pr), row("Main", m.ci.full.main)] },
            { tag: "Docs only", sample: false, rows: [row("PR", m.ci.docs.pr), row("Main", m.ci.docs.main)] }
          ],
          foot: "Daily medians · independent scales", note: "Main docs not recorded yet"
        }
      };
    }
    if (m.id === "checks") {
      const lines = [fig("main push (full path" + (mainStopped() ? ", to " + PRN(2935) : ", pushes that ran the checks") + "):", m.main), fig("PR docs/light:", m.docs)];
      const before = [was("PR full", m.fullWas), was("main", m.mainWas), was("PR docs/light", m.docsWas)].filter(Boolean);
      lines.push("slowest shard " + (m.shard ? sec(m.shard.median) + " (n " + m.shard.n + ")" : "not recorded yet") +
        " · queue wait, all paths, " + (m.queue ? sec(m.queue.median) + " (n " + m.queue.n + ")" : "not recorded yet"));
      lines.push(before.length ? "before (" + BASE_LABEL + "): " + before.join(" · ") : "before: not recorded yet");
      if (m.unsplit) lines.push("not split: " + m.unsplit + " PR runs before 7 Dec, path not recorded");
      return { label: m.label, main: m.full ? "PR full " + sec(m.full.median) : "PR full not recorded yet", lines: [m.full ? nOf(m.full) + (m.full.since ? "" : ", since " + CLEAN_LABEL) : "none since " + CLEAN_LABEL].concat(lines), trend: "" };
    }
    if (m.id === "where") {
      const part = fig;
      const g = m.gate;
      return {
        label: m.label, main: m.total ? "whole run " + sec(m.total.median) : "not recorded yet", trend: "",
        lines: [
          m.total ? nOf(m.total) + (m.total.since ? "" : ", since " + CLEAN_LABEL) : "none since " + CLEAN_LABEL,
          part("tests step, with the golden gate in it:", m.tests), part("checks step:", m.checksSince),
          g ? "golden gate built in " + g.built + " of " + g.n + " runs" + (g.secs ? "; when built, median " + sec(g.secs.median) + " (" + nOf(g.secs) + ")" : "") : "golden gate: not recorded yet",
          "parts are not added; not split by path"
        ]
      };
    }
    if (!m.now) return { label: m.label, main: "not recorded yet", lines: ["none since " + CLEAN_START.slice(0, 10)], trend: "" };
    const x = m.now, prev = m.before;
    return {
      label: m.label, main: pct(x.rate),
      lines: ["attempts per change: median " + x.median + ", p90 " + x.p90, "latest " + x.n + " changes", "all changes, path not recorded; docs/light: not recorded yet", "counts only changes that reached pr ok; abandoned ones are not recorded yet"],
      trend: arrow ? arrow + " vs " + prev.n + " before (was " + pct(prev.rate) + ")" : ""
    };
  }

  /* One line per measure for the headquarters card: {label, value, arrow}. */
  function line(m) {
    const arrow = { up: "▲", down: "▼", same: "▶" }[m.trend] || "";
    const none = { label: m.short, value: "not recorded yet", arrow: "" };
    const pick = { ci: m.ghFull, checks: m.full, where: m.total, first: m.now }[m.id];
    if (!pick) return none;
    const value = m.id === "first" ? Math.round(pick.rate * 100) + " % · latest " + pick.n
      : (m.id === "where" ? "whole run " : "full path ") + sec(pick.median) + " · n " + pick.n + (pick.since ? " · since #" + pick.since : "");
    return { label: m.short, value, arrow };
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
      /* A series with a cut is read since that change, and says so. */
      const st = stat(r[2], range || "24h");
      const cut = cutFor(r[2]);
      return {
        id: r[0], label: cut ? r[1] + " · SINCE #" + cut.pr : r[1], series: r[2], seconds: st ? st.median : null, n: st ? st.n : 0,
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

  /* One population as a figure counts it: since the clean start or the series' own cut (CUTS), whichever is later, to now.
     Like span(), plus since: the change number the figure counts from, or null with no cut. */
  function figure(id, kind, now) {
    const at = now == null ? Date.now() : now;
    const c = cutFor(id, kind, at);
    const x = span(id, Math.max(CLEAN_MS, c ? Date.parse(c.ts) : -Infinity), Infinity, kind);
    return x ? Object.assign(x, { since: c ? c.pr : null }) : null;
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

  /* A landing is a pull request from opened to merged, on GitHub's clock, over the last 7 days (feed series "landing",
     www/scripts/build_times_landing.py). The parts below add up to one landing, so the figure is the middle landing (the
     lower of two), and the parts shown are that landing's own. Medians of the parts would not add up to it.
     [feed key, name, what it is, true when the feed writes 0 for a job that did not run] */
  const LANDING_PARTS = [
    ["before_push", "Before the last push", "From the pull request opened to the last push: earlier tries and the fixes between them."],
    ["push", "Push", "From the last push's checks being asked for to their start."],
    ["plan", "Plan job", "The job that says what kind of change it is."],
    ["schematic_warm", "Schematic warm job", "The job that draws the schematic ahead of the tests.", true],
    ["wait", "Wait for machines", "The time in the checks when no job of the run was counted, added into one."],
    ["group", "Slowest test group", "The longest of the test jobs, which run at the same time.", true],
    ["docs", "Docs job", "The short job a documents change runs in place of the test groups.", true],
    ["gate", "Gate job", "The last job, which passes only when the others pass."],
    ["merge", "Merge after green", "From the checks passing to the merge. A review still open is inside it."]
  ];
  function landing(now) {
    const s = series("landing"), b = bounds("7d", now == null ? Date.now() : now);
    const pts = s ? inside(s, b).filter(p => typeof p[1] === "number").sort((x, y) => x[1] - y[1] || x[0].localeCompare(y[0])) : [];
    if (!pts.length) return null;
    const mid = pts[(pts.length - 1) >> 1], split = mid[3] || {};
    const num = v => (typeof v === "number" ? v : null);
    return {
      n: pts.length, median: mid[1], low: pts[0][1], high: pts[pts.length - 1][1], pr: mid[2],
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
     path and place, each run's own wall time, a median with its n. Nothing is blended and no window is chosen on the page.
     Returns [{id, title, what, a, b, rows: [{name, note, a, b}]}]; a and b are windows {label, from, to}. */
  function comparisons(now) {
    const built = state.feed ? Date.parse(state.feed.built) : NaN;
    const at = Math.max(now == null ? Date.now() : now, Number.isNaN(built) ? 0 : built);
    const m = pr => Date.parse(MARKS[pr]);
    const win = (label, from, to) => ({ label, from, to });
    const W = {
      base: win(BASE_LABEL + ", before optimising", BASE_FROM, BASE_TO),
      peak: win("11 Dec to " + PRN(2607) + " (14 Dec), the peak", Date.parse("2026-12-11T00:00:00Z"), m(2607) - 1),
      now: win("since " + CLEAN_LABEL, CLEAN_MS, at),
      fixed: win("" + PRN(2607) + " to " + PRN(2726) + " (14 to 18 Dec)", m(2607), m(2726) - 1),
      fault: win("" + PRN(2726) + " to " + PRN(2773) + " (18 to 19 Dec)", m(2726), m(2773) - 1),
      fixed2: win("" + PRN(2782) + " to " + PRN(2887) + " (19 to 20 Dec)", m(2782), m(2887) - 1),
      macChecks: win(CLEAN_LABEL + " to #" + CHECKS_CHANGE.pr, CLEAN_MS, Date.parse(CHECKS_CHANGE.ts) - 1),
      macChecksNow: win("since #" + CHECKS_CHANGE.pr, Date.parse(CHECKS_CHANGE.ts), at),
      macTotal: win(CLEAN_LABEL + " to " + PRN(2941) + "", CLEAN_MS, m(2941) - 1),
      macTotalNow: win("" + PRN(2941) + " to #" + CHECKS_CHANGE.pr, m(2941), Date.parse(CHECKS_CHANGE.ts) - 1)
    };
    const gh = [
      { name: "PR checks, full path", id: "ci-pr-full" },
      { name: "Main push", id: "ci-main", note: "main" },
      { name: "Slowest shard of a PR run", id: "ci-pr-slowest-shard" }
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
        if (r.main && mainStopped() && b.to > MAIN_MIXED) r.note = "Main stops at " + PRN(2935) + ": later pushes mix ran and reused passes, and the feed has no tag for them yet.";
        return r;
      })
    });
    const GH = "GitHub · wall time of each run · median seconds";
    return [
      make("base-now", "Before optimising and now", GH, W.base, W.now, gh),
      make("peak-now", "The peak and now", GH, W.peak, W.now, gh),
      make("2607", "" + PRN(2607) + " and " + PRN(2626) + ", merged 14 Dec", GH, W.peak, W.fixed, gh),
      make("2782", "" + PRN(2782) + ", merged 19 Dec", GH, W.fault, W.fixed2, gh),
      make("2958", "" + PRN(2958) + ", local checks on the Mac", "Mac · the checks step of make ready · median seconds", W.macChecks, W.macChecksNow,
        [{ name: "Local checks step", id: "ready-checks", note: "Path not split: the local log has no path tag in the feed." }]),
      make("2941", "" + PRN(2941) + ", whole make ready on the Mac", "Mac · make ready, net of waits · median seconds", W.macTotal, W.macTotalNow,
        [{ name: "Whole make ready", id: "ready-total", note: "Path not split: the local log has no path tag in the feed." }])
    ];
  }

  /* The steps inside a station (static, checks, unit) over a range, from the feed's station_steps: [{id, median, low, high, n, last}],
     slowest median first; a step with no point in the range is left out. */
  function steps(station, range, now, cut) {
    const all = state.feed && state.feed.station_steps ? state.feed.station_steps[station] : null;
    const at = now == null ? Date.now() : now;
    const own = Array.isArray(cut) || cut === false ? null : cutFor("station:" + station, null, at);
    const b = clip(bounds(range, at), Array.isArray(cut) ? cut : own ? [Date.parse(own.ts), null] : null);
    if (!all || !b) return [];
    return Object.keys(all).map(id => {
      const pts = inside({ points: all[id] }, b);
      if (!pts.length) return null;
      const v = pts.map(p => p[1]).sort((x, y) => x - y);
      return { id, since: own ? own.pr : null, median: median(v), low: v[0], high: v[v.length - 1], n: v.length, last: pts[pts.length - 1][0] };
    }).filter(Boolean).sort((x, y) => y.median - x.median);
  }

  /* The golden gate's build steps in build order, [step, words]: the feed's golden-step-<step> series (lane T6a of
     wiki/projects/timings.md; www/scripts/build_times_golden.py GOLDEN_STEPS holds the same list). */
  const GOLDEN_STEPS = [["publications", "publications"], ["site-data", "site data"], ["site", "the full site"],
    ["wiring-deck", "wiring deck"], ["lcos-signal-plan", "LCOS signal plan"], ["card-template", "card template"]];
  /* Each golden gate build step over a range: {id, step, label, median, low, high, n}; median, low and high are null and
     n is 0 when the feed has no point of it in the range. */
  function goldenSteps(range, now) {
    return GOLDEN_STEPS.map(([step, words]) => {
      const id = "golden-step-" + step, st = stat(id, range, now);
      return { id, step, label: "Golden gate build, " + words, median: st ? st.median : null, low: st ? st.low : null, high: st ? st.high : null, n: st ? st.n : 0 };
    });
  }

  window.HartBuildTimes = {
    GOLDEN_STEPS, goldenSteps, PLATFORMS, setPlatform, platformLabel, noData, hostOf, platform: () => state.platform, RANGES, ROWS, MIN_N, SAMPLE, CLEAN_START, CHECKS_CHANGE, CLEAN_LABEL, load, series, stat, steps, cpuStat, measures, tile, line, wall, sec, prSplit, recorded, outcomes, rows, event, fmt, dateLabel,
    MARKS, CUTS, cutFor, figure, landMerges, landing, BASE_LABEL, MAIN_MIXED, mainStopped, span, spread, dailySpread, comparisons,
    feed: () => state.feed,
    onLoad: fn => { state.listeners.push(fn); },
    ready: load()
  };
})();
