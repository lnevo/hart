// Multi-choice drop-downs for the wiring viewer's filters (js/wiring.js): a button that opens a panel with a
// checkbox per choice. Not a native <select multiple>, so it works on a phone and with the keyboard.
// Keys: Enter or Space on the button opens it; ArrowDown opens it too; arrows move through the boxes, Space ticks,
// Escape closes and returns to the button; Tab out or a tap outside closes. Tests: scripts/tests/wiring_view_test.js.
(function () {
  var esc = HARTOps.esc;

  // A filter value as a list: an array or a comma-separated string (old links hold one value).
  function list(v) {
    return (Array.isArray(v) ? v : String(v || "").split(",")).map((x) => String(x).trim()).filter((x, i, all) => x && all.indexOf(x) === i);
  }

  // What a closed drop-down shows: its label with the choices made ("Zones: West, North"), or "All zones".
  function summary(label, all, on) {
    return on.length ? label + ": " + (on.length > 3 ? on.length + " chosen" : on.join(", ")) : all;
  }

  // One drop-down: g = {key, label, all, opts: [{value, label}], on: [values], open}.
  function html(g) {
    var k = g.key;
    return (
      '<div class="wr-filter wr-dd' + (g.open ? " is-open" : "") + '" data-dd="' + k + '">' +
      '<span class="wr-dd-label" id="wr-lbl-' + k + '">' + esc(g.label) + "</span>" +
      '<button type="button" class="wr-dd-btn" id="wr-btn-' + k + '" data-dd-btn="' + k + '" aria-expanded="' + (g.open ? "true" : "false") +
      '" aria-controls="wr-panel-' + k + '">' + esc(summary(g.label, g.all, g.on)) + "</button>" +
      '<div class="wr-dd-panel" id="wr-panel-' + k + '" role="group" aria-labelledby="wr-lbl-' + k + '"' + (g.open ? "" : " hidden") + ">" +
      g.opts.map((o) => '<label class="wr-dd-opt"><input type="checkbox" id="wr-' + k + "-" + o.value.replace(/[^A-Za-z0-9]+/g, "_") +
        '" name="wr-' + k + '" value="' + esc(o.value) + '"' + (g.on.indexOf(o.value) !== -1 ? " checked" : "") +
        "><span>" + esc(o.label) + "</span></label>").join("") +
      "</div></div>"
    );
  }

  // Run draw() (which rebuilds box.innerHTML), keeping the focused control and the open panel's scroll position.
  function redraw(box, draw) {
    var cur = document.activeElement && box.contains(document.activeElement) ? document.activeElement.id : "";
    var panel = box.querySelector(".wr-dd-panel:not([hidden])");
    var top = panel ? panel.scrollTop : 0;
    draw();
    var open = box.querySelector(".wr-dd-panel:not([hidden])");
    if (open) open.scrollTop = top;
    if (cur && document.getElementById(cur)) document.getElementById(cur).focus();
  }

  // Wire the drop-downs in box. api: {get() the open key or "", set(key), draw() the filters redrawn alone}.
  function mount(box, api) {
    var close = () => { api.set(""); redraw(box, api.draw); };
    // Pressing on an option's text would move focus to the page (main can take focus), and focusout below would close
    // the panel before the click lands: keep focus where it is. A press on the checkbox itself focuses it, inside.
    box.addEventListener("mousedown", function (e) {
      if (e.target.closest(".wr-dd-opt") && !e.target.matches("input")) e.preventDefault();   // option rows only
    });
    box.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-dd-btn]");
      if (!btn) return;
      var k = btn.getAttribute("data-dd-btn");
      api.set(api.get() === k ? "" : k);
      redraw(box, api.draw);
    });
    box.addEventListener("keydown", function (e) {
      var dd = e.target.closest && e.target.closest("[data-dd]");
      if (!dd) return;
      var k = dd.getAttribute("data-dd");
      if (e.key === "Escape" && api.get() === k) {
        close();
        document.getElementById("wr-btn-" + k).focus();
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      if (api.get() !== k) {
        if (e.key === "ArrowUp") return;
        api.set(k);
        redraw(box, api.draw);
      }
      var boxes = Array.from(document.getElementById("wr-panel-" + k).querySelectorAll("input"));
      var at = boxes.indexOf(document.activeElement);
      var to = boxes[at === -1 ? 0 : Math.max(0, Math.min(boxes.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))];
      if (to) to.focus();
    });
    // Focus moving out of the open drop-down (Tab, Shift+Tab) closes it.
    box.addEventListener("focusout", function (e) {
      var k = api.get(), to = e.relatedTarget;
      if (k && to && !(to.closest && to.closest('[data-dd="' + k + '"]'))) close();
    });
    // A tap outside the drop-downs closes the open one.
    document.addEventListener("click", function (e) {
      if (api.get() && !(e.target.closest && e.target.closest(".wr-dd"))) close();
    });
  }

  window.HARTWiringDropdown = { list: list, summary: summary, html: html, redraw: redraw, mount: mount };
})();
