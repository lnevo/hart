/* Keyboard helpers shared by pages: tab sets and wide tables.
 *
 * HARTA11y.tabs(list): the WAI-ARIA tabs pattern on a role="tablist" element whose
 * page already selects a tab on click. Only the selected tab is in the Tab order
 * (roving tabindex); ArrowLeft/ArrowRight (with wrap), Home and End move focus and
 * select the tab by clicking it, so the page's own click code does the switching.
 * Tabs drawn later or redrawn by the page are picked up, since the keys are read on
 * the list and the tabindex follows aria-selected. Every role="tablist" in the
 * markup is wired when the page loads; a page may also call it, which does nothing more.
 * A tab set whose tabs all redraw one shared view names it in data-tabpanel="<id>": that
 * element gets role="tabpanel", labelled by the selected tab, and each tab gets an id and
 * aria-controls pointing at it.
 *
 * HARTA11y.scroller(wrap): a .table-wrap that scrolls sideways shows the
 * .scroll-hint just before it only while its table is wider than the box.
 *
 * Scrollable regions: any box that scrolls and holds nothing focusable gets tabindex="0",
 * role="region" and an aria-label (its table's caption, else the nearest heading before it),
 * so a keyboard user can scroll it. Checked when the page loads, on resize and when content
 * is added; a region that already has a tabindex or a label keeps it. */
(function () {
  "use strict";

  var KEYS = { ArrowRight: 1, ArrowLeft: -1, Home: "first", End: "last" };

  function tabsOf(list) {
    return Array.prototype.filter.call(list.querySelectorAll('[role="tab"]'), function (t) {
      return !t.hidden && !t.disabled;
    });
  }

  function syncTabindex(list) {
    var tabs = tabsOf(list);
    var sel = tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0] || tabs[0];
    tabs.forEach(function (t) { t.tabIndex = t === sel ? 0 : -1; });
    var panel = list.dataset.tabpanel && document.getElementById(list.dataset.tabpanel);
    if (!panel) return;
    tabs.forEach(function (t, i) {
      if (!t.id) t.id = (list.id || panel.id) + "-tab-" + (t.dataset.tab || t.dataset.id || i);
      t.setAttribute("aria-controls", panel.id);
    });
    panel.setAttribute("role", "tabpanel");
    if (sel) panel.setAttribute("aria-labelledby", sel.id);
  }

  function tabs(list) {
    if (!list || list.dataset.a11yTabs) return;
    list.dataset.a11yTabs = "1";
    list.addEventListener("keydown", function (e) {
      var step = KEYS[e.key];
      var tab = e.target.closest('[role="tab"]');
      if (!step || !tab || e.altKey || e.ctrlKey || e.metaKey) return;
      var all = tabsOf(list);
      var i = all.indexOf(tab);
      var next = step === "first" ? all[0] : step === "last" ? all[all.length - 1] : all[(i + step + all.length) % all.length];
      e.preventDefault();
      e.stopPropagation();
      if (!next || next === tab) return;
      next.focus();
      next.click();
      syncTabindex(list);
      // A page that redraws its tabs on click drops the focused button: focus the new selected tab.
      if (!list.contains(document.activeElement)) {
        var sel = list.querySelector('[role="tab"][aria-selected="true"]');
        if (sel) sel.focus();
      }
    });
    syncTabindex(list);
    new MutationObserver(function () { syncTabindex(list); })
      .observe(list, { subtree: true, childList: true, attributes: true, attributeFilter: ["aria-selected", "hidden"] });
  }

  function scroller(wrap) {
    if (!wrap || wrap.dataset.a11yScroll) return;
    wrap.dataset.a11yScroll = "1";
    var hint = wrap.previousElementSibling;
    if (!hint || !hint.classList.contains("scroll-hint")) return;
    function check() {
      // A hidden panel measures 0 wide: leave the hint as it is until the panel shows.
      if (!wrap.clientWidth) return;
      hint.hidden = wrap.scrollWidth <= wrap.clientWidth + 1;
    }
    if (window.ResizeObserver) {
      var ro = new ResizeObserver(check);
      ro.observe(wrap);
      if (wrap.firstElementChild) ro.observe(wrap.firstElementChild);
    } else {
      window.addEventListener("resize", check);
    }
    check();
  }

  var FOCUSABLE = 'a[href], button, input, select, textarea, summary, [tabindex]:not([tabindex="-1"])';

  function textOf(n) { return n ? n.textContent.replace(/\s+/g, " ").trim() : ""; }

  // A caption in the box, else the heading nearest before it in the page.
  function regionName(box) {
    var cap = box.querySelector("caption");
    if (textOf(cap)) return textOf(cap);
    var heads = document.querySelectorAll("h1, h2, h3, h4, h5, h6");
    var found = null;
    for (var i = 0; i < heads.length; i++) {
      if (heads[i].compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING) found = heads[i];
      else break;
    }
    return textOf(found) || "Scrollable content";
  }

  function scrollRegions() {
    var all = document.body ? document.body.querySelectorAll("*") : [];
    Array.prototype.forEach.call(all, function (el) {
      if (el.hasAttribute("tabindex") || el.closest("svg")) return;
      if (el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1) return;
      var cs = getComputedStyle(el);
      var sideways = el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(cs.overflowX);
      var down = el.scrollHeight > el.clientHeight + 1 && /auto|scroll/.test(cs.overflowY);
      if (!sideways && !down) return;
      if (el.querySelector(FOCUSABLE)) return;
      el.tabIndex = 0;
      if (!el.getAttribute("role")) el.setAttribute("role", "region");
      if (!el.hasAttribute("aria-label") && !el.hasAttribute("aria-labelledby")) el.setAttribute("aria-label", regionName(el));
    });
  }

  var scrollTimer = 0;
  function scrollSoon() {
    clearTimeout(scrollTimer);
    scrollTimer = setTimeout(scrollRegions, 250);
  }

  window.HARTA11y = { tabs: tabs, scroller: scroller, scrollRegions: scrollRegions };

  // Every tab set in the page's markup gets the keys; tabs drawn into it later are covered too.
  function wireAll() {
    Array.prototype.forEach.call(document.querySelectorAll('[role="tablist"]'), tabs);
    scrollSoon();
    window.addEventListener("load", scrollSoon);
    window.addEventListener("resize", scrollSoon);
    new MutationObserver(scrollSoon).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wireAll);
  else wireAll();
})();
