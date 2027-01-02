function hartPaintLetterNode(node, got, id) {
  if (!got.ok) { node.textContent = got.error; return; }
  if (!Array.isArray(got.data.cards)) { node.textContent = "Missing cards"; return; }
  const card = hartCard(got.data.cards, id);
  if (!card) { node.textContent = "Missing card " + id; return; }
  node.textContent = hartLetter(card) || "Missing letter";
}

// The date beside a letter in the strip, from summary.json: "Dec 26", with "old" or "late" when so.
function hartCardDay(card) {
  if (!card || typeof card.date !== "string") return "";
  if (!card.date) return card.mark || "";
  const day = new Date(card.date + "T12:00:00-05:00").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "America/New_York" });
  return card.mark ? day + " " + card.mark : day;
}

function hartPaintWhen(link, got, id) {
  const card = got.ok && Array.isArray(got.data.cards) ? hartCard(got.data.cards, id) : undefined;
  let note = link.querySelector("small.when");
  if (!note) { note = document.createElement("small"); note.className = "when"; link.append(" ", note); }
  note.textContent = hartCardDay(card);
}

function hartPaintSuperLetters(got) {
  // The chips in #report-cards are links holding one <b>; keep this selector in step with that markup.
  document.querySelectorAll("#report-cards a[href^='#card-']").forEach(link => {
    const id = HART_HREF[link.getAttribute("href")];
    const mark = link.querySelector("b");
    if (id && mark) { hartPaintLetterNode(mark, got, id); hartPaintWhen(link, got, id); }
  });
  document.querySelectorAll(".tiles a[href^='#card-']").forEach(link => {
    const id = HART_HREF[link.getAttribute("href")];
    const mark = link.querySelector("strong");
    if (id && mark) hartPaintLetterNode(mark, got, id);
  });
  const heads = [
    ["#cards", "Overall", "project"],
    ["#card-overall", "Overall", "project"],
    ["#card-agent", "Agent experience", "ax"],
    ["#card-code", "Code quality", "code"],
    ["#card-data", "Data", "data"],
    ["#card-ux", "Website UX", "ux"]
  ];
  heads.forEach(([sel, label, id]) => {
    const root = document.querySelector(sel);
    if (!root) return;
    root.querySelectorAll("h2").forEach(heading => {
      if (!heading.textContent.trim().startsWith(label + " ·")) return;
      if (!got.ok) { heading.textContent = label + " · " + got.error; return; }
      if (!Array.isArray(got.data.cards)) { heading.textContent = label + " · Missing cards"; return; }
      const card = hartCard(got.data.cards, id);
      const letter = card ? hartLetter(card) : null;
      heading.textContent = label + " · " + (letter || (card ? "Missing letter" : "Missing card " + id));
    });
  });
}

