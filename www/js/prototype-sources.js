// All entries and navigation are ordinary HTML. Only the filters need script.
(() => {
  const list = document.querySelector(".source-list");
  const form = document.querySelector(".source-tools form");
  const terms = form.querySelector("#terms");
  const subject = form.querySelector("#subject");
  const status = form.querySelector('[role="status"]');
  const groups = document.querySelector("#groups");
  const jumps = [...groups.querySelectorAll("a")];
  const records = [...list.querySelectorAll(".record")];
  const folds = [...list.querySelectorAll("details.place, .topic")];
  const normalize = text => text.toLowerCase().normalize("NFD")
    .replace(/\bp\.\s*(\d+)\b/g, "page$1")
    .replace(/[\u0300-\u036f'’]/g, "").replace(/&|\band\b/g, "")
    .replace(/[^a-z0-9]+/g, " ").trim();

  // Include the citation and its surrounding sentence even when the link is short.
  const index = records.map(row => {
    const place = row.closest(".place");
    const name = place.querySelector(".fold-name, h3").textContent;
    const text = [name, place.dataset.host, row.textContent, row.dataset.index];
    if (place.dataset.host === "tumblr.com") text.push("Mark Connolly P&OV");
    if (place.dataset.host === "sec.gov") text.push("SEC EDGAR");
    return {row, place, words: normalize(text.join(" ")), tags: row.dataset.subject.split(" ")};
  });
  let previous;
  function filter() {
    const words = normalize(terms.value).split(" ").filter(Boolean);
    const active = Boolean(words.length || subject.value);
    if (active && !previous) previous = new Set(folds.filter(fold => fold.open));
    let total = 0;
    for (const {row, place, words: text, tags} of index) {
      row.hidden = (subject.value && !tags.includes(subject.value)) ||
        !words.every(word => word.startsWith("page") ? text.split(" ").includes(word) : text.includes(word));
      if (place.classList.contains("single")) place.hidden = row.hidden;
      if (!row.hidden) total++;
    }
    for (const fold of folds) {
      const count = fold.querySelectorAll(".record:not([hidden])").length;
      const amount = fold.querySelector(".amount");
      const unit = amount.dataset.unit;
      amount.textContent = count + " " + (count === 1 ? unit.slice(0, -1) : unit);
      fold.hidden = !count;
      // Don't push other sites below a hundred posts on a broad search.
      if (active) fold.open = count > 0 && count <= 12 && (total <= 24 || count <= 3);
      else if (previous) fold.open = previous.has(fold);
    }
    if (!active) previous = null;
    for (const jump of jumps) {
      const section = document.getElementById(jump.hash.slice(1));
      section.hidden = !section.querySelector(".record:not([hidden])");
      jump.parentElement.hidden = section.hidden;
    }
    groups.hidden = !total;
    document.getElementById("empty").hidden = total > 0;
    status.textContent = total + (total === 1 ? " source" : " sources");
  }
  function updateResults() {
    filter();
    // Filtering from the sticky column should show the first matching place.
    if (list.getBoundingClientRect().top < 0) list.scrollIntoView({block: "start"});
  }
  form.addEventListener("input", updateResults);
  form.addEventListener("submit", event => {
    event.preventDefault();
    filter();
  });
  form.addEventListener("reset", () => {
    requestAnimationFrame(() => {
      terms.focus();
      updateResults();
    });
  });
  window.addEventListener("pageshow", filter);
  groups.open = matchMedia("(min-width: 881px)").matches;
  filter();
  form.hidden = false;

  // Print the current selection, including unopened records, then restore the view.
  let closed;
  window.addEventListener("beforeprint", () => {
    if (closed) return;
    closed = list.querySelectorAll("details:not([open])");
    closed.forEach(item => { item.open = true; });
  });
  window.addEventListener("afterprint", () => {
    if (closed) closed.forEach(item => { item.open = false; });
    closed = null;
  });
})();

if (window.HARTOps) window.HARTOps.mountChrome("articles");
