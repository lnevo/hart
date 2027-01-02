function hartPaintLetters(got) {
  document.querySelectorAll("[data-card]").forEach(node => {
    const id = node.getAttribute("data-card");
    const put = (text, miss) => { node.textContent = text; node.classList.toggle("miss", miss); };
    if (!got.ok) { put(got.error, true); return; }
    if (!Array.isArray(got.data.cards)) { put("Missing cards", true); return; }
    const card = hartCard(got.data.cards, id);
    if (!card) { put("Missing card " + id, true); return; }
    const letter = hartLetter(card);
    put(letter || "Missing letter", !letter);
    // The date of the score goes under the name: the letter sits in a round stamp with no room for it.
    const name = node.previousElementSibling;
    if (!name || !(card.date || card.mark)) return;
    let note = name.querySelector("small");
    if (!note) { note = document.createElement("small"); name.append(" ", note); }
    const day = new Date(card.date + "T12:00:00-05:00").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "America/New_York" });
    note.textContent = [card.date ? day : "", card.mark].filter(Boolean).join(" · ");
  });
}

// Running today: one row per active project, its open lane count and when it is due.
function hartPaintRunning(running, now) {
  const rows = document.getElementById("running-rows");
  if (!running.length) { rows.replaceChildren(hartEl("p", "No active projects", { class: "sub" })); return; }
  rows.replaceChildren(...running.map(project => {
    const row = hartEl("a", null, { class: "row", href: "/admin/super/project.html?id=" + encodeURIComponent(project.id) });
    const lanes = Array.isArray(project.lanes) ? project.lanes.filter(l => l && !["done", "merged"].includes(l.status)).length : null;
    const due = hartProjectDue(project, now, "overdue");
    row.append(hartEl("span", hartField(project, "title"), { class: "ttl" }), hartEl("span", [lanes == null ? "Missing lanes" : hartNword(lanes, "open lane", "open lanes"), due].filter(Boolean).join(" · "), { class: "mark" }));
    return row;
  }));
}

function hartPaintWork(got, now) {
  const rows = document.getElementById("running-rows");
  const built = got.ok ? got.data.built : "";
  if (!got.ok) {
    hartSet("lane-total", "Superintendent · " + got.error);
    rows.replaceChildren(hartEl("p", got.error));
    hartSet("merges-today", got.error);
    hartSet("handoff-running", got.error);
    hartSet("wire-main", got.error);
    hartSet("wire-deploys", got.error);
    hartSet("wire-ages", got.error);
    hartSet("wire-handoff", got.error);
    hartSet("duty-handoff", got.error);
    return;
  }
  const work = got.data;
  const running = hartRunning(work);
  if (!running) {
    hartSet("lane-total", "Superintendent · Missing projects");
    rows.replaceChildren(hartEl("p", "Missing projects"));
  } else if (!running.length) {
    const total = hartLaneTotal(running);
    hartSet("lane-total", "Superintendent · " + hartNword(total, "lane", "lanes"));
    hartPaintRunning(running, now);
  } else {
    const total = hartLaneTotal(running);
    hartSet("lane-total", total == null ? "Superintendent · Missing lanes" : "Superintendent · " + hartNword(total, "lane", "lanes"));
    hartPaintRunning(running, now);
  }
  hartSet("merges-today", hartMergedToday(work));
  const projects = running || [];
  const hands = running ? hartHandoffs(projects, typeof built === "string" ? built : "") : null;
  const handText = !running ? "Missing projects" : hands == null ? "Missing built" : hartNword(hands, "hand-off due", "hand-offs due");
  hartSet("handoff-running", handText);
  hartSet("duty-handoff", handText === "Missing projects" || handText === "Missing built" ? handText : handText.replace(" due", " due ↗"));
  const over = hartOverContext(work);
  hartPaintContext(over);
  if (!("main" in work)) hartSet("wire-main", "Missing main");
  else hartSet("wire-main", hartMainText(work.main, "wire"));
  hartPaintDeploys(work, now);
}

function hartPaintContext(over) {
  const slot = document.getElementById("wire-handoff");
  if (!over) slot.textContent = "Missing sessions";
  else if (over.pct == null) slot.textContent = "no current reading ↗";
  else slot.replaceChildren(hartEl("b", over.name + " · " + over.pct + "% ↗"), hartEl("small", (over.over || "none") + " over 70% · last 2 h"));
}

function hartPaintDeploys(work, now) {
  if (!work || !("last_deploy" in work) || work.last_deploy == null || typeof work.last_deploy !== "object") {
    hartSet("wire-deploys", "Missing last_deploy");
    hartSet("wire-ages", "Missing last_deploy");
    return;
  }
  const dep = work.last_deploy;
  let clear = true;
  const ages = [];
  for (const [key, label] of HART_HOSTS) {
    if (!(key in dep)) {
      hartSet("wire-deploys", "Missing last_deploy." + key);
      hartSet("wire-ages", "Missing last_deploy." + key);
      return;
    }
    const event = dep[key];
    if (event == null) {
      clear = false;
      ages.push(label + " none");
      continue;
    }
    if (typeof event !== "object" || !("exit" in event) || event.exit == null) {
      hartSet("wire-deploys", "Missing exit");
      hartSet("wire-ages", "Missing exit");
      return;
    }
    if (event.exit !== 0) clear = false;
    const when = hartAges(event.at, now);
    ages.push(label + " " + (when ? when.short : "Missing at"));
  }
  hartSet("wire-deploys", clear ? "All clear" : "Not clear");
  hartSet("wire-ages", ages.join("　 "));
}

function hartPaintNet(got) {
  if (!got.ok) {
    hartSet("wire-wan", got.error);
    hartSet("wire-jmri", got.error);
    return;
  }
  const now = got.data.now;
  if (!now || typeof now !== "object") {
    hartSet("wire-wan", "Missing now");
    hartSet("wire-jmri", "Missing now");
    return;
  }
  const wan = hartUpDown(now.wan_ok);
  const jmri = hartUpDown(now.jmri_up);
  hartSet("wire-wan", wan || "Missing wan_ok");
  hartSet("wire-jmri", jmri || "Missing jmri_up");
}

function hartPaintLamps(got) {
  const node = document.getElementById("wire-lamps");
  if (!got.ok) { node.textContent = got.error; return; }
  const lamps = got.data.lamps;
  if (!lamps || typeof lamps !== "object") { node.textContent = "Missing lamps"; return; }
  const parts = [];
  for (const [key, label] of HART_LAMPS) {
    const state = key in lamps ? hartLamp(lamps[key]) : null;
    const lamp = document.createElement("span");
    // The lamp shows "● label"; its state is the colour, the tooltip, the aria-label and a hidden word. Unknown and missing are written out.
    lamp.setAttribute("data-lamp", state || "unknown");
    if (!state) lamp.textContent = label + " Missing";
    else {
      const said = label + ": " + state;
      lamp.title = said;
      lamp.setAttribute("aria-label", said);
      lamp.append("● " + label);
      lamp.append(Object.assign(document.createElement("span"), { className: state === "unknown" ? "" : "vh", textContent: state === "unknown" ? " unknown" : ": " + state }));
    }
    parts.push(lamp);
  }
  node.replaceChildren(...parts.flatMap((p, n) => (n ? [document.createTextNode("　"), p] : [p])));
}

function hartPaintNews(got) {
  const node = document.getElementById("news-preview");
  if (!got.ok) { node.textContent = got.error; return; }
  const entries = hartNewsEntries(got.data);
  if (!entries) { node.textContent = "Missing news"; return; }
  if (!entries.length) {
    node.textContent = "";
    node.append(document.createElement("br"));
    return;
  }
  const first = got.data.tagged.length ? got.data.tagged[0] : got.data.items[0];
  node.textContent = hartNewsLine(first);
}

