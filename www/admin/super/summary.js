function hartPaintSuperWork(got, summary, now) {
  const body = document.getElementById("active-body");
  const next = document.getElementById("next-rows");
  const heading = document.getElementById("next-heading");
  if (!got.ok) {
    hartSet("ribbon-main", got.error);
    hartSet("ribbon-active", got.error);
    hartSet("ribbon-merges", got.error);
    hartSet("ribbon-lanes", got.error);
    hartSet("ribbon-handoff", got.error);
    hartSet("ribbon-prs", got.error);
    body.replaceChildren(hartEl("tr", null));
    body.firstChild.append(hartEl("td", got.error, { colspan: "5" }));
    heading.textContent = got.error;
    next.replaceChildren(hartEl("p", got.error));
    return;
  }
  const work = got.data;
  const built = typeof work.built === "string" ? work.built : "";
  const running = hartRunning(work);
  if (!("main" in work)) hartSet("ribbon-main", "Missing main");
  else hartSet("ribbon-main", hartMainText(work.main, "ribbon"));
  hartSet("ribbon-merges", hartMergedToday(work));
  if (work.github === false) hartSet("ribbon-prs", "Could not read open PRs");
  else if (!Array.isArray(work.open_prs)) hartSet("ribbon-prs", "Missing open_prs");
  else hartSet("ribbon-prs", hartNword(work.open_prs.length, "open PR", "open PRs"));
  body.replaceChildren();
  if (!running) {
    hartSet("ribbon-active", "Missing projects");
    hartSet("ribbon-lanes", "Missing projects");
    hartSet("ribbon-handoff", "Missing projects");
    const missingRow = document.createElement("tr");
    missingRow.append(hartEl("td", "Missing projects", { colspan: "5" }));
    body.append(missingRow);
    heading.textContent = "Missing projects";
    next.replaceChildren(hartEl("p", "Missing projects"));
  } else {
    hartSet("ribbon-active", hartNword(running.length, "active project", "active projects"));
    const total = hartLaneTotal(running);
    hartSet("ribbon-lanes", total == null ? "Missing lanes" : hartNword(total, "project lane", "project lanes"));
    const hands = hartHandoffs(running, built);
    hartSet("ribbon-handoff", hands == null ? "Missing built" : hartNword(hands, "hand-off due", "hand-offs due"));
    if (!running.length) {
      const blank = document.createElement("tr");
      const cell = hartEl("td", null, { colspan: "5" });
      cell.append(document.createElement("br"));
      blank.append(cell);
      body.append(blank);
      next.replaceChildren(hartEmpty());
    } else {
      running.forEach(project => body.append(hartActiveRow(project, now, built)));
    }
    hartNextState = { work, running, now, built };
    hartPaintNext();
    hartPaintUpNext();
    const late = hartOverdueCount(running, now);
    let head = late == null ? "Missing lanes" : "Next up · " + hartNword(late, "overdue", "overdue");
    if (!summary.ok) head += " · " + summary.error;
    else if (!summary.data || !("next_eta" in summary.data) || summary.data.next_eta == null) head += " · Missing next_eta";
    else if (summary.data.next_eta) {
      const t = hartLaneInstant(summary.data.next_eta, now);
      head += " · " + (t == null ? summary.data.next_eta : hartEtaLabel(t, now));
    }
    heading.textContent = head;
  }
}

function hartPaintOwner(got) {
  const band = document.getElementById("owner-wait");
  const chip = document.getElementById("ribbon-wait");
  band.replaceChildren();
  band.hidden = true;
  chip.classList.remove("busy");
  chip.hidden = false;
  const list = got.ok ? got.data.decisions : null;
  if (!got.ok || !Array.isArray(list)) {
    chip.textContent = got.ok ? "Missing decisions" : got.error;
    return;
  }
  if (!list.length) { chip.hidden = true; return; }
  chip.textContent = list.length + " waiting";
  chip.classList.add("busy");
  band.hidden = false;
  band.append(hartEl("b", "Needs attention"));
  list.forEach((item, i) => band.append(hartEl("a", (i + 1) + ". " + hartField(item, "text"), { href: "/admin/#decisions" })));
}

