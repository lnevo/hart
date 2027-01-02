function hartActiveRow(project, now, built) {
  const row = document.createElement("tr");
  const name = document.createElement("td");
  const link = hartEl("a", hartField(project, "title"), { href: "/admin/super/project.html?id=" + encodeURIComponent(project.id) });
  name.append(link, hartEl("small", hartField(project, "id")));
  const status = document.createElement("td");
  const statusWord = hartField(project, "status");
  status.textContent = statusWord.startsWith("Missing") ? statusWord : statusWord.charAt(0).toUpperCase() + statusWord.slice(1);
  const lanes = document.createElement("td");
  lanes.textContent = Array.isArray(project.lanes) ? String(project.total ?? project.lanes.length) : "Missing lanes";
  const context = document.createElement("td");
  if (typeof built !== "string" || !built) context.textContent = "Missing built";
  else {
    const pct = hartShownPercent(project, built);
    context.textContent = pct == null ? "" : pct + "%";
  }
  const next = document.createElement("td");
  next.textContent = hartProjectDue(project, now, "Overdue");
  row.append(name, status, lanes, context, next);
  return row;
}

// Open lanes only, unless the State picker asks for the merged ones.
function hartNextRow(project, now, built, state) {
  const row = hartEl("div", null, { class: "row" });
  const span = document.createElement("span");
  span.append(hartEl("a", hartField(project, "title"), { href: "/admin/super/project.html?id=" + encodeURIComponent(project.id) }));
  const lanes = Array.isArray(project.lanes) ? project.lanes : null;
  const bits = [hartField(project, "id")];
  if (typeof built !== "string" || !built) bits.push("Missing built");
  else {
    const pct = hartShownPercent(project, built);
    if (pct != null) bits.push(pct + "%");
  }
  if (!lanes) bits.push("Missing lanes");
  else lanes.forEach(lane => {
    if (!lane || typeof lane !== "object") {
      bits.push("Missing lane");
      return;
    }
    if (state !== "merged" && window.HartFilters.stateOf(hartState(lane)) === "merged") return;
    const piece = [hartField(lane, "id"), hartState(lane) || (lane.status == null ? "Missing status" : ""), hartWho(lane), hartLaneWords(lane)];
    const t = hartLaneInstant(lane.eta_at, now);
    if (t != null) piece.push(hartEtaLabel(t, now));
    else if ("eta" in lane) piece.push("Missing eta");
    if (hartOverdue(lane, now)) piece.push(hartLateText(t, now));
    bits.push(piece.filter(Boolean).join(" · "));
  });
  span.append(hartEl("small", bits.join(" · ")));
  const pct = typeof built === "string" && built ? hartShownPercent(project, built) : null;
  if (pct != null) {
    const meter = hartEl("div", null, { class: "meter", "aria-label": "Lead context" });
    const bar = document.createElement("i");
    bar.style.width = pct + "%";
    meter.append(bar);
    span.append(meter);
  }
  const mark = document.createElement("b");
  mark.textContent = hartProjectDue(project, now, "overdue");
  row.append(span, mark);
  return row;
}

// Next up (a box of projects) and Up next (every open lane, work.up_next): one filter bar each, from /admin/filters.js, sharing the page's saved choices.
let hartNextState = null;
const hartNextFilter = window.HartFilters.mount(document.getElementById("next-filters"), "super", () => { hartPaintNext(); hartPaintUpNext(); hqPaintLanes(); });
const hartUpFilter = window.HartFilters.mount(document.getElementById("upnext-filters"), "super", () => { hartPaintNext(); hartPaintUpNext(); hqPaintLanes(); });

function hartPaintNext() {
  const st = hartNextState;
  if (!st || !st.running.length) return;
  const next = document.getElementById("next-rows");
  hartNextFilter.projects(st.running.map(p => ({ id: p.id, title: p.title })));
  const keep = window.HartFilters.projects({ projects: st.running }, hartNextFilter.choice());
  hartNextFilter.count(keep.length, st.running.length, "projects");
  next.replaceChildren();
  if (!keep.length) next.append(hartEl("p", "No project matches these filters."));
  keep.forEach(project => next.append(hartNextRow(project, st.now, st.built, hartNextFilter.choice().state)));
}

function hartPaintUpNext() {
  const st = hartNextState;
  const rows = document.getElementById("upnext-rows");
  if (!st) return;
  const all = Array.isArray(st.work.up_next) ? st.work.up_next.filter(r => r && typeof r === "object") : null;
  if (!all) { rows.replaceChildren(hartEl("p", "Missing up_next")); return; }
  hartUpFilter.projects(st.running.map(p => ({ id: p.id, title: p.title })));
  const c = hartUpFilter.choice();
  const laneOf = r => hartRowLane(st.running, r);
  const stateOf = r => hartRowState(st.running, r);
  const item = r => ({ project: r.project, order: r.order, prio: r.prio, eta_at: r.eta_at, state: stateOf(r), start: r.start_at, who: hartWho(laneOf(r)), lane: r.lane });
  const keep = all.filter(r => (c.project === "all" || r.project === c.project) && (c.state === "all" || window.HartFilters.stateOf(stateOf(r)) === c.state))
    .sort((a, b) => window.HartFilters.compare(c.sort)(item(a), item(b)));
  hartUpFilter.count(keep.length, all.length, "lanes");
  rows.replaceChildren();
  if (!keep.length) rows.append(hartEl("p", all.length ? "No lane matches these filters." : "nothing queued"));
  keep.forEach(r => {
    const t = hartLaneInstant(r.eta_at, st.now);
    const late = hartLateText(t, st.now);
    const row = hartEl("div", null, { class: "row" });
    const href = typeof r.url === "string" && r.url ? r.url : "#projects";
    const link = hartEl("a", (r.lane ? r.lane + " · " : "") + String(r.title || r.lane || ""), { href: href.startsWith("/admin/super/#") ? href.slice(href.indexOf("#")) : href });
    if (href.startsWith("/") && !href.startsWith("/admin/super/#")) link.setAttribute("data-local-only", "");
    const bits = [r.project, r.prio == null ? "no PRIO" : "PRIO " + r.prio, hartWho(laneOf(r)), hartStartText(r, st.now)].filter(Boolean);
    const span = document.createElement("span");
    span.append(link, hartEl("small", bits.join(" · ")));
    row.append(span, hartEl("b", [t == null ? "no ETA" : hartEtaLabel(t, st.now), stateOf(r), late].filter(Boolean).join(" · ")));
    rows.append(row);
  });
}

