// HART theme for Crew Call: the site's header, nav and footer, drawn by the site's own nav.js.
(function () {
  "use strict";
  var header = document.querySelector("[data-cc-header]");
  var footer = document.querySelector("[data-cc-footer]");
  if (header) { header.className = "site-header"; header.setAttribute("data-ops-header", ""); }
  if (footer) { footer.className = "site-footer"; footer.setAttribute("data-ops-footer", ""); }
  var s = document.createElement("script");
  s.src = "/js/nav.js";
  s.onload = function () {
    if (window.HARTOps) window.HARTOps.mountChrome("operators").catch(function (err) { console.error(err); });
  };
  document.head.appendChild(s);
})();
