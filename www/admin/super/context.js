// Session context: one 20-block bar per open session, 5% a block. The one step is factory/agent/context_monitor.py HANDOFF.
const HQ_LADDER = [[70, "Hand off now, launch nothing new"]];
function hqPaintContext(work, now) {
  const rows = document.getElementById("ctx-rows");
  const sub = document.getElementById("ctx-sub");
  const legend = document.getElementById("ctx-legend");
  rows.replaceChildren();
  legend.replaceChildren();
  if (!work || !work.ok || !Array.isArray(work.data.sessions)) {
    sub.textContent = "";
    rows.append(hartEl("p", work && !work.ok ? work.error : "Missing sessions"));
    return;
  }
  const list = work.data.sessions;
  const read = list.filter(s => typeof s.context === "number").length;
  sub.textContent = list.length + " open · " + read + " readings · 5% per block";
  if (!list.length) rows.append(hartEl("p", "No open sessions"));
  list.forEach((s, n) => {
    const name = s.name || HQ_NR;
    const pct = typeof s.context === "number" ? s.context : null;
    const row = hartEl("div", null, { class: "session" });
    const bar = hartEl("div", null, { class: "blocks", role: "img", "aria-label": name + (pct == null ? " no reading" : " " + pct + "% of context") });
    bar.style.setProperty("--c", "var(--s" + (n % 6 + 1) + ")");
    for (let i = 1; i <= 20; i++) {
      const cell = hartEl("i", null, { title: name + " · " + i * 5 + "% block" });
      if (pct == null) cell.className = "missing";
      else if (i <= Math.ceil(pct / 5)) cell.className = "used" + (i * 5 > 50 && pct > 50 ? " tint" : "") + (i * 5 > 70 && pct > 70 ? " hot" : "");
      if (HQ_LADDER.some(r => r[0] === i * 5)) cell.classList.add("tick");
      bar.append(cell);
    }
    const when = hartEl("time", pct == null ? "" : hqWhen(s.at, now));
    row.append(hartEl("strong", name), hartEl("span", s.model || ""), bar, hartEl("b", pct == null ? "no reading" : pct + "%"), when);
    rows.append(row);
  });
  const under = hartEl("span", null);
  under.append(hartEl("b", "Under " + HQ_LADDER[0][0] + "%"), " · Continue");
  legend.append(under);
  HQ_LADDER.forEach(([at, text]) => {
    const item = hartEl("span", null);
    item.append(hartEl("b", at + "%"), " · " + text);
    legend.append(item);
  });
  legend.append(hartEl("span", "Tint past 50%, red outline past 70%"));
}

