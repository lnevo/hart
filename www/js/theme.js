// Light or dark for the whole site. Load it synchronously in <head>, before the first paint, with no defer.
//
// Light is the default (owner, 2026-12-05): dark never comes from the device alone. A visitor's choice is kept in
// localStorage under "hart-theme": "light", "dark", or "device" (follow the device's setting, the prefers-color-scheme
// rules in css/ops.css). It sets data-theme on <html>, which css/ops.css obeys. The header button in js/nav.js switches
// light and dark; the menu's Colours row offers all three.
//
// LIVE is the one switch for visitors. While it is false any stored choice is ignored and the header button and the
// Colours row are not drawn. ?theme=dark, ?theme=light or ?theme=device (kept for the browser tab only) still turns it
// on for testing.
//
// A page can default to dark with <html data-theme-default="dark"> (the approved LCOS mast sheets). It is dark unless the
// visitor chose otherwise, keeps the choice in localStorage and draws the header button even while LIVE is false.
(function () {
  var LIVE = false;
  var KEY = "hart-theme";
  var CHOICES = { light: 1, dark: 1, device: 1 };
  var root = document.documentElement;
  var listeners = [];
  var DARK_PAGE = root.getAttribute("data-theme-default") === "dark";
  var KEEP = LIVE || DARK_PAGE;
  var store = function () {
    return KEEP ? localStorage : sessionStorage;
  };

  function stored() {
    try {
      var v = store().getItem(KEY);
      return CHOICES[v] ? v : "";
    } catch (e) {
      return "";
    }
  }

  // The visitor's choice, else the page's default.
  function choice() {
    return stored() || (DARK_PAGE ? "dark" : "light");
  }

  function apply() {
    root.setAttribute("data-theme", choice());
  }

  function deviceDark() {
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  // The theme being drawn right now.
  function effective() {
    var c = choice();
    if (c === "device") return deviceDark() ? "dark" : "light";
    return c;
  }

  function notify() {
    for (var i = 0; i < listeners.length; i++) listeners[i](choice(), effective());
  }

  if (!LIVE) {
    try {
      var asked = /[?&]theme=(light|dark|device)\b/.exec(location.search);
      if (asked) store().setItem(KEY, asked[1]);
    } catch (e) {
      /* storage blocked: no test override */
    }
  }
  apply();

  window.HARTTheme = {
    live: LIVE,
    shown: KEEP,
    // "light", "dark" or "device"
    choice: choice,
    effective: effective,
    set: function (c) {
      try {
        if (CHOICES[c]) store().setItem(KEY, c);
        else store().removeItem(KEY);
      } catch (e) {
        /* storage blocked: the choice lasts for this page only */
      }
      apply();
      notify();
    },
    onChange: function (fn) {
      listeners.push(fn);
    },
  };

  // The device setting changing while the page is open matters only to a visitor who chose "device".
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var onDevice = function () {
      if (choice() === "device") notify();
    };
    if (mq.addEventListener) mq.addEventListener("change", onDevice);
    else if (mq.addListener) mq.addListener(onDevice);
  }

  // Another tab changed the choice.
  window.addEventListener("storage", function (e) {
    if (KEEP && e.key === KEY) {
      apply();
      notify();
    }
  });
})();
