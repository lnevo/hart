// Lanes by project: the shared Project / State / Sort bar (/admin/filters.js, the page's "super" choices) above the table.
let hqLanes = null;
const hqLanesHost = hqH("div", { id: "lanes-filters" });
const hqLanesTable = hqH("div");
hqLanesHost.append(hqLanesTable);
const hqLanesFilter = window.HartFilters.mount(hqLanesHost, "super-lanes", () => { hartPaintNext(); hartPaintUpNext(); hqPaintLanes(); });
function hqPaintLanes() {
  if (!hqLanes) return;
  const { projects, now } = hqLanes;
  hqLanesFilter.projects(projects.map(p => ({ id: p.id, title: p.title })));
  const c = hqLanesFilter.choice();
  const all = [];
  projects.forEach(p => (p.lanes || []).forEach(l => all.push({ p, l, project: p.title || p.id || "", prio: l.prio, eta_at: l.eta_at,
    state: hartState(l), start: l.started || l.planned_start, who: hartWho(l), lane: l.id })));
  // done and merged lanes are hidden unless the bar's box is checked or "Merged today" is picked
  const keep = all.filter(r => (c.project === "all" || r.p.id === c.project) && (c.state === "all" || window.HartFilters.stateOf(r.state) === c.state))
    .filter(r => c.done || c.state === "merged" || window.HartFilters.stateOf(r.state) !== "merged")
    .sort(window.HartFilters.compare(c.sort));
  hqLanesFilter.count(keep.length, all.length, "lanes");
  const rows = keep.map(({ p, l }) => {
    const words = hqLaneWords(l);
    const due = hartLaneInstant(l.eta_at, now);
    const late = window.HartFilters.stateOf(hartState(l)) === "merged" ? "" : hartLateText(due, now);
    const began = hartLaneInstant(l.started, now);
    return [
      p.title || p.id || HQ_NR,
      (l.id || HQ_NR) + (hartWho(l) ? " · " + hartWho(l) : "") + (words ? " · " + words : ""),
      hqLaneBar(l, now),
      hqCap(hartState(l)),
      (l.prs || []).length ? (l.prs || []).map(n => "#" + n).join(" ") : "—",
      l.blocker || l.waits || "—",
      began == null ? "—" : hartEtaLabel(began, now),
      due == null ? "—" : hartEtaLabel(due, now) + (late ? " · " + late : "")
    ];
  });
  hqLanesTable.replaceChildren(rows.length || !all.length ? hqTable(["Project", "Lane", hqLaneScale(now), "State", "PR", "Waits on", "Started", "ETA / end"], rows) : hqNote("No lane matches these filters."));
}
function hqPaintOffice(work, news) {
  hqClearSampleHeadings();
  const claude = document.getElementById("hl-claude");
  const hosts = document.getElementById("hl-hosts");
  const ctxLink = document.getElementById("hl-ctx");
  if (!work || !work.ok) {
    const err = work && work.error ? work.error : "Could not read work-light.json";
    if (claude) claude.textContent = err;
    if (hosts) hosts.textContent = err;
    if (ctxLink) ctxLink.textContent = err;
    hqFill("hl-load", "Sample · Host load", "Host load", [hqNote(err)]);
    hqFill("hl-claude-box", "Sample · Claude", "Claude", [hqNote(err)]);
    return;
  }
  const w = work.data, now = Date.parse(w.built) || Date.now();
  const projects = Array.isArray(w.projects) ? w.projects : [];
  const byId = {};
  projects.forEach(p => { byId[p.id] = p; });
  const prs = Array.isArray(w.open_prs) ? w.open_prs : [];
  const events = Array.isArray(w.events) ? w.events : [];
  const samples = Array.isArray(w.samples) ? w.samples : [];
  const sessions = Array.isArray(w.sessions) ? w.sessions : [];
  const prLink = document.getElementById("ribbon-prs");
  if (prLink && w.github !== false) prLink.textContent = prs.length + (prs.length === 1 ? " open PR" : " open PRs");
  const last = samples.length ? samples[samples.length - 1] : null;
  const winLast = samples.filter(s => typeof s.win_load1 === "number" && s.win_cpus > 0).pop();
  if (claude) claude.textContent = (Array.isArray(w.sessions) ? w.sessions.length : HQ_NR) + " sessions · " + (last && typeof last.subagents === "number" ? last.subagents : HQ_NR) + " subagents";
  if (hosts) hosts.textContent = (last && last.mac_cpus > 0 ? "Mac " + Math.round(last.mac_load1 / last.mac_cpus * 100) + "%" : "Mac " + HQ_NR) + " · " + (winLast ? "Windows " + Math.round(winLast.win_load1 / winLast.win_cpus * 100) + "%" : "Windows " + HQ_NR);
  const ctx = sessions.filter(s => typeof s.context === "number");
  if (ctxLink) ctxLink.textContent = ctx.length ? "Average context " + Math.round(ctx.reduce((a, s) => a + s.context, 0) / ctx.length) + "% →" : "Average context " + HQ_NR + " →";
  hqFill("hl-load", "Sample · Host load", "Host load", [hqChart("Mac · % of cores", hqMacPts(samples), "%"), hqChart("Windows · % of cores", hqWinPts(samples), "%")]);
  hqFill("hl-claude-box", "Sample · Claude", "Claude", [hqChart("Sessions", hqCountPts(samples, "sessions"), ""), hqChart("Subagents", hqCountPts(samples, "subagents"), "")]);
  hqFill("hl-updates", "Sample · Updates", "Updates · all projects", [hqTable(["ET", "Project", "Update"], hqEventRows(events.filter(e => e.project), now, 25, true, byId))]);
  hqLanes = { projects: projects.filter(p => p.status === "running"), now };
  hqFill("lanes", "Sample · Lanes", "Lanes by project", [hqH("p", null, "Running projects · start to ETA or merge · dashed line is now · amber indicates a block."), hqLanesHost]);
  hqPaintLanes();
  hqFill("events", "Sample · Events", "Events", [hqTable(["Time ET", "Source", "Event"], hqEventRows(events, now, 60, false, byId))]);
  hqFill("lw", "Sample · Latest work", "Latest work", [
    hqTable(["ET", "Project", "Update"], hqEventRows(events.filter(e => e.project), now, 6, true, byId)),
    hqH("p", null, hqH("a", { href: "#events" }, "Event feed →"))
  ]);
  const lessons = document.getElementById("news-lessons");
  if (lessons) {
    const h3 = lessons.querySelector("h3");
    if (h3) h3.textContent = "Decisions and lessons";
    while (h3 && h3.nextSibling) lessons.removeChild(h3.nextSibling);
    const list = news && news.ok && news.data && Array.isArray(news.data.items) ? news.data.items.filter(item => item && item.kind === "decision") : null;
    if (!news || !news.ok) lessons.append(hqNote(news && news.error ? news.error : "Could not read news.json"));
    else if (!list) lessons.append(hqNote("Missing news"));
    else if (!list.length) lessons.append(hqNote("None"));
    else list.slice(0, 6).forEach(item => lessons.append(hqH("p", null, [item.date || hqDay(item.at), item.title || HQ_NR].filter(Boolean).join(" · "))));
  }
}

