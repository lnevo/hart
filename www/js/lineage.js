// The build writes each card and table cell once (portal_nojs_pages.py).
// The controls filter those elements in place.
(function () {
  "use strict";

  const byId = id => document.getElementById(id);
  const all = (root, selector) => Array.from(root.querySelectorAll(selector));

  function match(el) {
    const { from, to, maybe } = el.dataset;
    const [first, last] = (maybe || "").split("-").map(Number);
    return year => {
      if (year === null) return "";
      if (from !== "" && +from <= year && year <= +to) return "on";
      return first <= year && year <= last ? "maybe" : "";
    };
  }

  function button(label, className) {
    const control = document.createElement("button");
    control.type = "button";
    control.className = className;
    control.setAttribute("aria-label", label);
    return control;
  }

  function disclosure(el, content, id, label, handoff) {
    const control = button(label, "disclose");
    content.id = id;
    control.setAttribute("aria-controls", id);
    el.appendChild(control);

    function open(expanded, showHandoff = expanded) {
      content.hidden = !expanded;
      if (handoff) handoff.hidden = !showHandoff;
      control.setAttribute("aria-expanded", String(expanded));
    }

    control.addEventListener("click", () => open(content.hidden, content.hidden && !el.closest(".slice")));
    return { control, open };
  }

  function prepareGroup(el, index) {
    const title = el.querySelector("h2").textContent;
    const list = el.querySelector(".lane-steps");
    const cards = all(list, ".lin-card").map((card, i) => {
      const name = card.querySelector("h3").textContent;
      const dates = card.querySelector(".yrs").textContent;
      const item = card.parentElement;
      const next = item.nextElementSibling;
      // The "Today" label belongs to the end state, after the final company.
      const handoff = next?.classList.contains("handoff") && next.textContent !== "Today" ? next : null;
      const action = disclosure(card, card.querySelector(".details"), "info-" + index + "-" + i, name + ", " + dates, handoff);
      return { el: card, item, name, dates, match: match(card), ...action };
    });

    const end = list.querySelector(".lane-end");
    let terminus;
    if (end) {
      const note = end.querySelector(".end-note");
      const label = title + ", " + end.querySelector("b").textContent;
      terminus = {
        item: end.parentElement,
        ...disclosure(end, note, "end-" + index, label, end.parentElement.previousElementSibling)
      };
    }
    return { el, list, title, cards, terminus, id: el.dataset.lane };
  }

  function mount(pageId) {
    const header = document.querySelector(".site-header");
    const chrome = HARTOps.mountChrome(pageId);
    const page = byId("main"), chart = byId("chart");
    const panel = byId("panel-lineage"), yearsPanel = byId("panel-years"), table = byId("year-table");
    if (!table.tBodies.length) return;

    const picker = page.querySelector(".year-pick"), range = byId("year"), clear = byId("year-clear");
    const min = +range.min, max = +range.max;
    const tablist = page.querySelector('[role="tablist"]'), tabs = all(tablist, '[role="tab"]');
    const jump = byId("page-jump"), lineToggle = byId("line-toggle"), filters = byId("filters");
    const details = byId("details-toggle"), directions = panel.querySelector(".directions"), empty = panel.querySelector(".empty");
    const wrap = page.querySelector(".table-wrap"), key = byId("possible"), split = byId("split-label");
    const earlier = byId("earlier"), later = byId("later"), play = byId("play");
    const changes = byId("changes"), changesList = byId("changes-list");
    const narrow = window.matchMedia("(max-width: 760px)");
    const groups = all(panel, ".trunk, .lane, .merge").map(prepareGroup);
    const lanes = groups.filter(g => g.id);
    const inputs = lanes.filter(g => g.el.classList.contains("merges"));
    const merge = groups.find(g => g.el.id === "merge");
    const tableRows = all(table, "tr");
    const rows = all(table, "tbody tr").map(el => ({ el, match: match(el) }));
    const selected = new Set();
    const params = new URLSearchParams(location.search);

    let year = Number(params.get("year"));
    if (!Number.isInteger(year) || year < min || year > max) year = null;
    let years = location.hash === "#years";
    let inspect = null, full = false;
    let stops = [], previous, next;
    let events = new Map(), timer = null;

    function save(update) {
      const url = new URL(location.href);
      update(url);
      try {
        history.replaceState(null, "", url);
      } catch (_) { /* A file preview can still use the controls. */ }
    }

    function visible(g) {
      if (g === merge) return inputs.some(visible);
      return !g.id || !selected.size || selected.has(g.id);
    }

    function targetGroup() {
      return groups.find(g => location.hash === (g === merge ? "#merge" : g.id && "#lane-" + g.id));
    }

    function includeTarget(target) {
      if (!target || visible(target)) return;
      if (target === merge) inputs.forEach(g => selected.add(g.id));
      else selected.add(target.id);
    }

    function updateFilter() {
      if (!lineToggle) return;
      if (selected.size === lanes.length) selected.clear();
      for (const g of lanes) g.filter.setAttribute("aria-pressed", String(selected.has(g.id)));
      byId("all-lines").setAttribute("aria-pressed", String(selected.size === 0));
      const shown = lanes.filter(visible);
      byId("line-count").textContent = shown.length + "/" + lanes.length;
      for (const row of tableRows) {
        groups.forEach((g, i) => { row.children[i + 1].hidden = !visible(g); });
      }
      table.style.setProperty("--table-width", (7 + 8 * groups.filter(visible).length) + "rem");
      save(url => {
        if (selected.size) url.searchParams.set("lines", shown.map(g => g.id).join(","));
        else url.searchParams.delete("lines");
        const target = targetGroup();
        if (target && !visible(target)) url.hash = "";
      });
    }

    // A stop is a change in the marks, including overlaps and a change to or
    // from an uncertain match. The table uses the starts of its supplied rows.
    function updateStops() {
      if (years) {
        stops = rows.map(row => +row.el.dataset.from);
      } else {
        const changed = new Set([min]);
        for (const g of groups.filter(visible)) {
          for (const c of g.cards) {
            for (let y = min + 1; y <= max; y++) {
              if (c.match(y) !== c.match(y - 1)) changed.add(y);
            }
          }
        }
        stops = Array.from(changed).sort((a, b) => a - b);
      }
      updateEvents();
    }

    // What changed in a year, in the chart's own words: a company starts, the first company is broken up, a line
    // ends. Starts with no recorded year are left out. Map of year -> [{ group, name, text }], in year order.
    function updateEvents() {
      const found = [];
      const add = (at, group, name, text) => {
        // "1936 · renamed" says the year twice; "30 Oct 1866 · foreclosure" says more than the year.
        const words = text.replace(/^\d{4} · /, "");
        found.push([at, { group, name, text: words === name ? "" : words.replace(/^[a-z](?!\.)/, first => first.toUpperCase()) }]);
      };
      for (const g of groups.filter(visible)) {
        for (const c of g.cards) {
          const before = c.item.previousElementSibling;
          const note = before?.classList.contains("handoff") ? before.textContent : "";
          if (!c.el.dataset.from || (note && !/\d{4}/.test(note))) continue;
          add(+c.el.dataset.from, g, c.name, note || c.el.querySelector(".details p:not(.under)")?.textContent || "");
        }
        const end = g.list.querySelector(".lane-end:not(.is-open) .end-note");
        const to = +g.cards.at(-1).el.dataset.to;
        if (end && to <= max) add(to, g, "Ended", end.textContent);
      }
      const broken = split?.textContent.match(/\d{4}/);
      if (broken) add(+broken[0], groups[0], groups[0].cards.at(-1).name, split.textContent);
      events = new Map();
      for (const [at, event] of found.sort((a, b) => a[0] - b[0])) {
        if (!events.has(at)) events.set(at, []);
        events.get(at).push(event);
      }
    }

    function changeItem({ group, name, text }) {
      const item = document.createElement("li");
      item.style.setProperty("--lane", getComputedStyle(group.el).getPropertyValue("--lane"));
      for (const [tag, words] of [["span", group.title], ["b", name], ["p", text]]) {
        if (!words) continue;
        const part = document.createElement(tag);
        part.textContent = words;
        item.append(part);
      }
      return item;
    }

    // The chosen year's changes, or the last ones before it.
    function paintChanges() {
      const at = year === null ? undefined : Array.from(events.keys()).findLast(stop => stop <= year);
      changes.hidden = at === undefined;
      if (at === undefined) return;
      byId("changes-year").textContent = at === year ? String(at) : "Last change, " + at;
      changesList.replaceChildren(...events.get(at).map(changeItem));
    }

    function stop() {
      clearTimeout(timer);
      timer = null;
      play.classList.remove("playing");
      play.querySelector("span").textContent = "Play";
    }

    // One change after another, each up long enough to read. Touching any other control stops it.
    function step() {
      const at = Array.from(events.keys()).find(stop => year === null || stop > year);
      if (at === undefined) return stop();
      setYear(at, true);
      const words = changesList.textContent.split(/\s+/).length;
      timer = setTimeout(step, Math.min(9000, 2200 + 260 * words));
    }

    play.addEventListener("click", () => {
      if (timer !== null) return stop();
      play.classList.add("playing");
      play.querySelector("span").textContent = "Pause";
      if (year !== null && year >= Math.max(...events.keys())) year = null;
      step();
    });

    function updateArrows() {
      previous = year === null ? min : stops.findLast(stop => stop < year);
      next = year === null ? stops.at(-1) : stops.find(stop => stop > year);
      for (const [control, stop, label] of [
        [earlier, previous, year === null ? "First year" : "Previous change"],
        [later, next, year === null ? "Last change" : "Next change"]
      ]) {
        if (stop == null && document.activeElement === control) range.focus({ preventScroll: true });
        control.disabled = stop == null;
        control.dataset.stop = stop ?? "—";
        control.title = stop == null ? label : label + ", " + stop;
        control.setAttribute("aria-label", control.title);
      }
    }

    function paint() {
      const filtered = year !== null;
      page.classList.toggle("has-year", filtered);
      panel.classList.toggle("slice", filtered);
      clear.disabled = !filtered;
      const label = filtered ? String(year) : "All years";
      byId("year-out").textContent = label;
      byId("year-question").textContent = filtered ? "Who ran it in" : "Who ran it?";
      if (filtered) range.value = year;
      range.setAttribute("aria-valuetext", label);
      range.style.setProperty("--position", 100 * (range.value - min) / (max - min) + "%");
      details.hidden = years;
      details.textContent = full ? "Collapse details" : "Show all details";
      details.setAttribute("aria-pressed", String(full));
      panel.hidden = years;
      yearsPanel.hidden = !years;
      for (const tab of tabs) {
        const current = (tab.id === "tab-years") === years;
        tab.setAttribute("aria-selected", String(current));
        tab.tabIndex = current ? 0 : -1;
      }

      let markedRow;
      for (const row of rows) {
        const hit = Boolean(row.match(year));
        row.el.classList.toggle("on", hit);
        if (hit) {
          row.el.setAttribute("aria-current", "true");
          markedRow = row.el;
        } else {
          row.el.removeAttribute("aria-current");
        }
      }
      const matches = [];
      let possible = false;
      for (const g of groups) {
        const shown = visible(g);
        const states = g.cards.map(c => shown ? c.match(year) : "");
        const reveal = inspect === g && !states.some(Boolean);
        let owners = 0;
        for (const [i, c] of g.cards.entries()) {
          const state = states[i];
          c.el.classList.toggle("on", state === "on");
          c.el.classList.toggle("maybe", state === "maybe");
          c.item.hidden = filtered && !state && !reveal;
          if (!c.item.hidden) owners++;
          c.open(full || reveal || (!narrow.matches && Boolean(state)), !filtered && full);
          c.control.setAttribute("aria-label", c.name + ", " + c.dates +
            (state === "maybe" ? ", may have run it in " + year : state ? ", marked for " + year : ""));
          if (state) matches.push(g.title + ", " + c.name + (state === "maybe" ? ", possible" : ""));
          if (state === "maybe") possible = true;
        }
        g.el.hidden = !shown || owners === 0;
        g.list.style.setProperty("--owners", owners);
        if (g.terminus) {
          g.terminus.item.hidden = filtered && !reveal;
          g.terminus.open(full || reveal, !filtered && full);
        }
      }

      if (split) split.hidden = filtered;
      directions.hidden = filtered || full;
      empty.hidden = !filtered || matches.length > 0 || inspect !== null;
      if (key) key.hidden = years || !possible;
      byId("year-status").textContent = !filtered ? "" : years ?
        (markedRow?.querySelector("th").textContent || "") : matches.join(". ") || "No marks";
      if (years && markedRow) wrap.scrollTop = markedRow.offsetTop - (wrap.clientHeight - markedRow.offsetHeight) / 2;
      updateArrows();
      paintChanges();
    }

    function setYear(value, playing = false) {
      if (!playing) stop();
      // Keep a pinned picker in view when replacing a long chart with a short one.
      const top = (years ? yearsPanel : panel).getBoundingClientRect().top;
      const delta = top - picker.getBoundingClientRect().bottom;
      if (delta < -1) window.scrollBy({ top: delta, behavior: "instant" });
      if (value === null) range.focus({ preventScroll: true });
      year = value;
      inspect = null;
      full = false;
      paint();
      save(url => {
        if (year === null) url.searchParams.delete("year");
        else url.searchParams.set("year", year);
        if (targetGroup()) url.hash = "";
      });
    }

    range.addEventListener("input", () => setYear(+range.value));
    range.addEventListener("click", () => { if (year === null) setYear(+range.value); });
    clear.addEventListener("click", () => setYear(null));
    earlier.addEventListener("click", () => { if (previous != null) setYear(previous); });
    later.addEventListener("click", () => { if (next != null) setYear(next); });
    details.addEventListener("click", () => {
      stop();
      full = !full;
      paint();
    });
    narrow.addEventListener("change", paint);

    if (lineToggle) {
      lineToggle.hidden = false;
      lineToggle.addEventListener("click", () => {
        filters.hidden = !filters.hidden;
        lineToggle.setAttribute("aria-expanded", String(!filters.hidden));
      });
      function filterChanged() {
        inspect = null;
        updateFilter();
        updateStops();
        paint();
      }
      for (const g of lanes) {
        if ((params.get("lines") || "").split(",").includes(g.id)) selected.add(g.id);
        const chip = button(g.title, "line-choice");
        chip.dataset.line = g.id;
        chip.style.setProperty("--lane", g.el.style.getPropertyValue("--lane"));
        chip.textContent = g.title;
        chip.addEventListener("click", () => {
          if (selected.has(g.id)) selected.delete(g.id);
          else selected.add(g.id);
          filterChanged();
        });
        filters.appendChild(chip);
        g.filter = chip;
      }
      const allLines = button("All lines", "line-filter-all");
      allLines.id = "all-lines";
      allLines.textContent = "All";
      allLines.addEventListener("click", () => { selected.clear(); filterChanged(); });
      filters.appendChild(allLines);
    }

    HARTA11y.tabs(tablist);
    HARTA11y.scroller(wrap);
    panel.setAttribute("role", "tabpanel");
    panel.removeAttribute("aria-label");
    panel.setAttribute("aria-labelledby", "tab-lineage");
    yearsPanel.setAttribute("role", "tabpanel");
    yearsPanel.setAttribute("aria-labelledby", "tab-years");
    byId("years").hidden = true;
    tablist.hidden = false;
    picker.hidden = false;
    page.classList.add("enhanced");

    for (const tab of tabs) tab.addEventListener("click", () => {
      years = tab.id === "tab-years";
      inspect = null;
      updateStops();
      paint();
      save(url => { url.hash = years ? "years" : ""; });
    });

    function followHash() {
      const target = targetGroup();
      if (target || location.hash === "#years" || location.hash === "") {
        years = location.hash === "#years";
        inspect = target || null;
        includeTarget(target);
        updateFilter();
        updateStops();
        paint();
        if (target) {
          const heading = byId(location.hash.slice(1));
          heading.focus({ preventScroll: true });
          target.el.scrollIntoView({ block: "start" });
        } else if (years) {
          chart.scrollIntoView({ block: "start" });
        }
      }
    }

    document.addEventListener("click", event => {
      const link = event.target.closest("a");
      if (link && jump.contains(link) && link.hash === location.hash) followHash();
      if (!jump.contains(event.target) || link) jump.open = false;
    });
    jump.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !jump.open) return;
      jump.open = false;
      jump.querySelector("summary").focus();
    });
    window.addEventListener("hashchange", followHash);

    function measure() {
      const height = header.offsetHeight + "px";
      page.style.setProperty("--mast", height);
      document.documentElement.style.setProperty("--lineage-mast", height);
      page.style.setProperty("--controls", picker.offsetHeight + "px");
    }
    measure();
    if (window.ResizeObserver) {
      const observer = new ResizeObserver(measure);
      observer.observe(header);
      observer.observe(picker);
    }
    includeTarget(targetGroup());
    inspect = targetGroup() || null;
    updateFilter();
    updateStops();
    paint();
    if (location.hash) {
      // The shared header may change height after mounting. Land below it.
      chrome.then(() => {
        measure();
        followHash();
        if (location.hash === "#history") byId("history").scrollIntoView({ block: "start" });
      });
    }
  }

  window.HARTLineage = { mount };
})();
