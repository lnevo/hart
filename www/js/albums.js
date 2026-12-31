// Keep the built captions available to browser Find and printing.
function setCaptions(panel, reading) {
  var records = panel.querySelector(".photo-records");
  if (!records) return;
  var button = panel.querySelector(".caption-switch");
  panel.classList.toggle("reading-captions", reading);
  if (reading) records.removeAttribute("hidden");
  else records.setAttribute("hidden", "until-found");
  button.setAttribute("aria-expanded", String(reading));
  button.textContent = reading ? "Back to viewer" : "All captions and credits";
}

function prepareAlbums() {
  document.querySelector(".album").classList.add("enhanced");
  document.getElementById("page-jump").hidden = true;
  document.querySelector(".photo-tabs").hidden = false;
  document.querySelectorAll(".photo-cat").forEach(function (panel) {
    var cat = panel.id.slice(4);
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", "tab-" + cat);
    panel.tabIndex = 0;
    var records = panel.querySelector(".photo-records");
    if (!records) return;

    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-ghost caption-switch";
    button.setAttribute("aria-controls", records.id);
    button.hidden = true;
    panel.querySelector("p.muted").after(button);
    button.addEventListener("click", function () {
      var reading = records.hasAttribute("hidden");
      setCaptions(panel, reading);
      setHash(reading ? records.id : cat, "");
    });
    setCaptions(panel, false);

    panel.addEventListener("beforematch", function () {
      selectCategory(cat);
      setCaptions(panel, true);
      setHash(records.id, "");
      mountCat(cat);
    });
  });
  selectCategory(fromHash().cat);
}
