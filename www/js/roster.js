// The device viewer's search and filters: the page holds every row, and this hides the ones that do not match.
(function () {
  function filter() {
    var kind = document.querySelector("#kind-filter").value;
    var cp = document.querySelector("#cp-filter").value;
    var q = (document.querySelector("#roster-search").value || "").trim().toLowerCase();
    var shown = 0;
    document.querySelectorAll("#roster-body tr").forEach(function (row) {
      row.hidden =
        (kind !== "all" && row.dataset.kind !== kind) ||
        (cp !== "all" && (row.dataset.cp || "").split(";").indexOf(cp) < 0) ||
        row.dataset.find.indexOf(q) < 0;
      if (!row.hidden) shown++;
    });
    document.querySelector("#roster-count").textContent = shown + " shown";
  }

  document.addEventListener("DOMContentLoaded", function () {
    ["#kind-filter", "#cp-filter", "#roster-search"].forEach(function (sel) {
      var el = document.querySelector(sel);
      el.addEventListener("input", filter);
      el.addEventListener("change", filter);
    });
    filter(); // a browser may keep the fields' values over a reload
    if (location.hash) {
      var el = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (el) el.scrollIntoView({ block: "center" });
    }
    window.HARTA11y.scroller(document.querySelector("main .table-wrap"));
  });
})();
