/* Age window of the GM page's duty board (www/admin/index.html).
   A row with `pastAt` (epoch ms) is past-dated: arrived, merged, a deploy, a started lane. The window hides the ones older
   than it. A row without `pastAt` (due, late, decisions, alerts, build times) is never hidden by age.
   windows(rows, now) builds the options from the rows on the board: only windows that change what is shown, each with the
   number of rows it shows, and the 24 h window (id all) last, the most the board reaches back. pick(saved, options) maps a remembered id to an offered one (the nearest larger).
   deptKey and popoutUrl serve the department colours and the pop-out button.
   Tested by www/scripts/tests/admin_board_window_test.js. */
(function (root) {
  "use strict";
  var MIN = 60000;
  var STEPS = [
    { id: "15m", label: "Last 15 min", ms: 15 * MIN },
    { id: "30m", label: "Last 30 min", ms: 30 * MIN },
    { id: "1h", label: "Last 1 h", ms: 60 * MIN },
    { id: "2h", label: "Last 2 h", ms: 120 * MIN },
    { id: "4h", label: "Last 4 h", ms: 240 * MIN },
    { id: "today", label: "Today", ms: null },
    { id: "all", label: "Last 24 h", ms: 24 * 60 * MIN }
  ];

  function shown(rows, ms, now) {
    var n = 0;
    for (var i = 0; i < rows.length; i++) {
      var at = rows[i].pastAt;
      if (at == null || now - at <= ms) n += 1;
    }
    return n;
  }

  function windows(rows, now) {
    var d = new Date(now);
    d.setHours(0, 0, 0, 0);
    var sinceMidnight = now - d.getTime();
    var cands = [];
    STEPS.forEach(function (s) {
      var ms = s.id === "today" ? sinceMidnight : s.ms;
      // why: a "today" shorter than the 4 h step before it would sit out of order, and 4 h already covers it
      if (s.id === "today" && ms <= 240 * MIN) return;
      cands.push({ id: s.id, label: s.label, ms: ms });
    });
    cands.forEach(function (c) { c.count = shown(rows, c.ms, now); });
    var out = [];
    cands.forEach(function (c, i) {
      var next = cands[i + 1];
      if (c.id !== "all" && next && next.count === c.count) return;
      out.push({ id: c.id, label: c.label + " (" + c.count + ")", ms: c.ms, count: c.count });
    });
    return out;
  }

  // startAge(saved, version): the board's first age window: the saved one, else Last 4 h. Before age version 2 a saved
  // "all" reached back without limit, so that one choice counts as unset; the page then saves the result and the version.
  function startAge(saved, version) {
    if (!saved || (version !== "2" && saved === "all")) return "4h";
    return saved;
  }

  function rank(id) {
    for (var i = 0; i < STEPS.length; i++) if (STEPS[i].id === id) return i;
    return STEPS.length - 1;
  }

  function pick(saved, options) {
    var want = rank(saved);
    for (var i = 0; i < options.length; i++) if (rank(options[i].id) >= want) return options[i].id;
    return "all";
  }

  function visible(rows, id, options, now) {
    var o = options.filter(function (x) { return x.id === id; })[0];
    if (!o || o.ms === Infinity) return rows.slice();
    return rows.filter(function (r) { return r.pastAt == null || now - r.pastAt <= o.ms; });
  }

  // deptKey("GENERAL OFFICE") -> "general-office": the key the board's CSS colours a department by ("" for none)
  function deptKey(name) {
    return String(name == null ? "" : name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  }

  // projectSlot("headquarters") -> "0".."6": the board's stripe colour for a project, the same every time ("" for none)
  function projectSlot(id) {
    var s = String(id == null ? "" : id).toLowerCase();
    if (!s) return "";
    var h = 0;
    for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
    return String(h % 7);
  }

  // popoutUrl(href): the page's own address with ?board=pop, which shows only the board, every row, in large type
  function popoutUrl(href) {
    var u = String(href).split("#")[0].replace(/[?].*$/, "");
    return u + "?board=pop";
  }

  // rowText(row): a row's full text, "item, dept, status": the tooltip shows it and the row's aria-label starts with it
  function rowText(row) {
    return [row.item, row.dept, row.status].filter(Boolean).join(", ");
  }

  // tipTimer(o): when the board's one tooltip shows. o.show(key) and o.hide() draw it (show returns false when it drew nothing); o.delay is the hover wait in ms;
  // o.set and o.clear stand in for setTimeout and clearTimeout (the test passes fake ones).
  //   hover(key): shows after the delay; moving to another row restarts the wait; hover(null) is leave
  //   focus(key): shows at once, no wait (keyboard focus); blur() and hide() hide at once
  function tipTimer(o) {
    var set = o.set || setTimeout, clear = o.clear || clearTimeout;
    var timer = null, pending = null, shown = null;
    function stop() { if (timer !== null) { clear(timer); timer = null; pending = null; } }
    function hide() {
      stop();
      if (shown !== null) { shown = null; o.hide(); }
    }
    return {
      hover: function (key) {
        if (key == null) return hide();
        if (key === shown || key === pending) return;
        hide();
        pending = key;
        timer = set(function () {
          timer = null; pending = null; shown = key;
          if (o.show(key) === false) shown = null;
        }, o.delay);
      },
      focus: function (key) {
        hide();
        shown = key;
        if (o.show(key) === false) shown = null;
      },
      // refresh(): the shown row's content changed under the pointer; draw it again in place, no wait
      refresh: function () {
        if (shown !== null && o.show(shown) === false) hide();
      },
      blur: hide,
      hide: hide,
      shown: function () { return shown; }
    };
  }

  // tipPlace(row, tip, view): top-left for a tooltip of size tip under the row rect, or above it when the view's bottom
  // is too close; left aligned with the row and pulled in so it stays inside the view (8 px margin, 4 px gap)
  function tipPlace(row, tip, view) {
    var m = 8, gap = 4;
    var top = row.bottom + gap;
    if (top + tip.h > view.h - m && row.top - gap - tip.h >= m) top = row.top - gap - tip.h;
    top = Math.max(m, Math.min(top, view.h - m - tip.h));
    var left = Math.max(m, Math.min(row.left, view.w - m - tip.w));
    return { left: left, top: top };
  }

  var api = { startAge: startAge, windows: windows, pick: pick, visible: visible, deptKey: deptKey, projectSlot: projectSlot, popoutUrl: popoutUrl,
    rowText: rowText, tipTimer: tipTimer, tipPlace: tipPlace };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.HARTBoardWindow = api;
})(this);
