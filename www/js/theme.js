// Light or dark for the whole site. Load it synchronously in <head>, before the first paint, with no defer.
//
// With no stored choice the page follows the device (the prefers-color-scheme rules in css/ops.css). A stored choice
// ("light" or "dark" under the localStorage key "hart-theme") sets data-theme on <html>, which those rules obey.
// The header button in js/nav.js changes the choice through HARTTheme.
//
// ?palette=b shows the alternative dark palette (data-palette="b" on <html>) for comparing the two; ?palette=a puts
// it back. The pick lasts for the browser tab (sessionStorage) and is not kept. Remove it once the owner has chosen.
(function () {
  var KEY = "hart-theme";
  var root = document.documentElement;
  var listeners = [];

  function stored() {
    try {
      var v = localStorage.getItem(KEY);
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
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function notify() {
    for (var i = 0; i < listeners.length; i++) listeners[i](stored(), effective());
  }

  try {
    var m = /[?&]palette=([a-z])/.exec(location.search);
    if (m) sessionStorage.setItem("hart-palette", m[1]);
    if (sessionStorage.getItem("hart-palette") === "b") root.setAttribute("data-palette", "b");
  } catch (e) {
    /* storage blocked: the default palette */
  }

  apply(stored());

  window.HARTTheme = {
    // "light", "dark" or "" (follow the device)
    choice: stored,
    effective: effective,
    set: function (choice) {
      try {
        if (choice === "light" || choice === "dark") localStorage.setItem(KEY, choice);
        else localStorage.removeItem(KEY);
      } catch (e) {
        /* storage blocked: the choice lasts for this page only */
      }
      apply(choice);
      notify();
    },
    onChange: function (fn) {
      listeners.push(fn);
    },
  };

  // The device setting changing while the page is open matters only when there is no stored choice.
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var onDevice = function () {
      if (!stored()) notify();
    };
    if (mq.addEventListener) mq.addEventListener("change", onDevice);
    else if (mq.addListener) mq.addListener(onDevice);
  }

  // Another tab changed the choice.
  window.addEventListener("storage", function (e) {
    if (e.key === KEY) {
      apply(stored());
      notify();
    }
  });
})();
