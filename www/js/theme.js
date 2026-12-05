// Light or dark for the whole site. Load it synchronously in <head>, before the first paint, with no defer.
//
// With no stored choice the page follows the device (the prefers-color-scheme rules in css/ops.css). A stored choice
// ("light" or "dark" under the localStorage key "hart-theme") sets data-theme on <html>, which those rules obey.
// The header button in js/nav.js changes the choice through HARTTheme.
//
// LIVE is the one switch for visitors. While it is false the site stays light: the device setting and any stored
// choice are ignored and the header button and Colours row are not drawn. ?theme=dark or ?theme=light (kept for the
// browser tab only) still turns dark on for testing. Set LIVE to true once the pages are migrated to the tokens.
//
// A page can opt in with <html data-theme-default="dark"> (the LCOS mast sheets). While LIVE is false such a page is dark
// unless the visitor chose light, keeps the choice in localStorage and draws the header button. Once LIVE is true the
// attribute is ignored.
(function () {
  var LIVE = false;
  var KEY = "hart-theme";
  var root = document.documentElement;
  var listeners = [];
  var OPT = !LIVE && root.getAttribute("data-theme-default") === "dark";
  var store = function () {
    return LIVE || OPT ? localStorage : sessionStorage;
  };

  function stored() {
    try {
      var v = store().getItem(KEY);
      return v === "light" || v === "dark" ? v : "";
    } catch (e) {
      return "";
    }
  }

  function apply(choice) {
    if (choice === "light" || choice === "dark") root.setAttribute("data-theme", choice);
    else root.removeAttribute("data-theme");
  }

  // The theme being drawn right now: the choice, else what the device says.
  function effective() {
    var c = stored();
    if (c) return c;
    if (!LIVE) return OPT ? "dark" : "light";
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function notify() {
    for (var i = 0; i < listeners.length; i++) listeners[i](stored(), effective());
  }

  if (LIVE) root.setAttribute("data-theme-live", "");
  else {
    try {
      var asked = /[?&]theme=(light|dark)\b/.exec(location.search);
      if (asked) store().setItem(KEY, asked[1]);
    } catch (e) {
      /* storage blocked: no test override */
    }
  }
  apply(stored() || (OPT ? "dark" : ""));

  window.HARTTheme = {
    live: LIVE,
    shown: LIVE || OPT,
    // "light", "dark" or "" (follow the device)
    choice: stored,
    effective: effective,
    set: function (choice) {
      try {
        if (choice === "light" || choice === "dark") store().setItem(KEY, choice);
        else store().removeItem(KEY);
      } catch (e) {
        /* storage blocked: the choice lasts for this page only */
      }
      apply(choice || (OPT ? "dark" : ""));
      notify();
    },
    onChange: function (fn) {
      listeners.push(fn);
    },
  };

  // The device setting changing while the page is open matters only when there is no stored choice.
  if (LIVE && window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var onDevice = function () {
      if (!stored()) notify();
    };
    if (mq.addEventListener) mq.addEventListener("change", onDevice);
    else if (mq.addListener) mq.addListener(onDevice);
  }

  // Another tab changed the choice.
  window.addEventListener("storage", function (e) {
    if ((LIVE || OPT) && e.key === KEY) {
      apply(stored() || (OPT ? "dark" : ""));
      notify();
    }
  });
})();
