function hartBuildTime(seconds) {
  if (seconds < 100) return Math.round(seconds) + " S";
  const m = Math.floor(seconds / 60);
  return m + " MIN " + String(Math.round(seconds - m * 60)).padStart(2, "0") + " S";
}

function hartSameDay(iso, built) {
  const a = Date.parse(iso);
  const b = Date.parse(built);
  if (Number.isNaN(a) || Number.isNaN(b)) return false;
  const da = new Date(a);
  const db = new Date(b);
  return da.getFullYear() === db.getFullYear() && da.getMonth() === db.getMonth() && da.getDate() === db.getDate();
}

function hartSpanLabel(prefix, ms) {
  const mins = Math.max(1, Math.round(ms / 60000));
  if (mins < 60) return prefix + " " + mins + " MIN";
  if (mins < 60 * 48) return prefix + " " + Math.floor(mins / 60) + " H";
  return prefix + " " + Math.floor(mins / (60 * 24)) + " D";
}

function hartDueLabel(eta, instant, now) {
  const mins = Math.round((instant - now) / 60000);
  if (mins <= 60) return "IN " + Math.max(1, mins) + " MIN";
  return "DUE " + hartEtaLabel(instant, now).toUpperCase();
}

function hartBoardItem(text) {
  return String(text || "").replace(/\s+/g, " ").trim().toUpperCase();
}

// A lane id does not break at its hyphen on a narrow board.
function hartBoardId(id) {
  return hartBoardItem(id).replace(/-/g, "\u2011");
}

function hartBoardRows(work, summary, net, now) {
  const rows = [];
  const data = work && work.ok ? work.data : null;
  const built = data && typeof data.built === "string" ? data.built : "";
  if (data && Array.isArray(data.projects)) {
    data.projects.forEach(project => {
      if (!project || project.status !== "running" || !Array.isArray(project.lanes)) return;
      const item = hartBoardItem(project.title || project.id || "Work");
      if (!item) return;
      project.lanes.forEach((lane, index) => {
        if (!lane || lane.status === "done" || lane.status === "merged") return;
        // the lane's own ETA instant when the data has one, else its clock time
        const etaAt = typeof lane.eta_at === "string" ? Date.parse(lane.eta_at) : NaN;
        const instant = Number.isNaN(etaAt) ? hartLaneInstant(lane.eta, now) : etaAt;
        const laneKey = lane.id != null && String(lane.id) !== "" ? String(lane.id) : "lane" + index;
        const key = String(project.id || item) + "-" + laneKey;
        // who is on what, when the data says: "PROJECT · LANE · WHO"
        const who = hartWho(lane) ? " · " + hartBoardId(lane.id) + " · " + hartBoardItem(hartWho(lane)) : "";
        if (instant == null) {
          // no ETA: a lane that is under way still shows, with the time it started
          const began = typeof lane.started === "string" ? Date.parse(lane.started) : NaN;
          if (Number.isNaN(began) || began > now || !["running", "remote", "review", "ci"].includes(lane.status)) return;
          rows.push({
            id: "started-" + key,
            type: "started",
            at: began,
            pastAt: began,
            priority: 5,
            severity: "info",
            item: item + (who || (lane.id != null && String(lane.id) !== "" && project.lanes.length > 1 ? " · " + hartBoardId(lane.id) : "")),
            dept: "SUPERINTEND",
            project: String(project.id || ""),
            value: "STARTED " + hartEtaLabel(began, now).toUpperCase(),
            href: "/admin/super/#projects"
          });
          return;
        }
        if (instant < now) {
          rows.push({
            id: "late-" + key,
            type: "late",
            at: instant,
            priority: 2,
            severity: "warn",
            item: item + who,
            dept: "SUPERINTEND",
            project: String(project.id || ""),
            value: hartLateText(instant, now).toUpperCase(),
            href: "/admin/super/#projects"
          });
          return;
        }
        const value = hartDueLabel(String(lane.eta), instant, now);
        if (!value) return;
        rows.push({
          id: "lane-" + key,
          type: "due",
          at: instant,
          priority: 3,
          severity: "active",
          item: item + who,
          dept: "SUPERINTEND",
          project: String(project.id || ""),
          value: value,
          href: "/admin/super/#projects"
        });
      });
    });
  }
  if (data && built && Array.isArray(data.merged)) {
    data.merged.forEach(merge => {
      if (!merge || typeof merge.at !== "string" || !hartSameDay(merge.at, built)) return;
      const clock = hartClock(merge.at);
      if (!/^\d{2}:\d{2}$/.test(clock)) return;
      const item = hartBoardItem(merge.title || "Merge");
      if (!item) return;
      rows.push({
        id: "arrive-merge-" + String(merge.number != null ? merge.number : merge.at),
        type: "merge",
        at: Date.parse(merge.at),
        pastAt: Date.parse(merge.at),
        priority: 4,
        severity: "ok",
        item: item,
        dept: "SUPERINTEND",
        project: typeof merge.project === "string" ? merge.project : "",
        value: "ARRIVED " + clock,
        href: "/admin/super/#activity"
      });
    });
  }
  if (data && built && data.last_deploy && typeof data.last_deploy === "object") {
    [["pi", "PI DEPLOY"], ["win", "WINDOWS DEPLOY"], ["website", "SITE DEPLOY"]].forEach(pair => {
      const event = data.last_deploy[pair[0]];
      if (!event || typeof event !== "object" || event.exit !== 0 || typeof event.at !== "string") return;
      if (!hartSameDay(event.at, built)) return;
      const clock = hartClock(event.at);
      if (!/^\d{2}:\d{2}$/.test(clock)) return;
      rows.push({
        id: "arrive-deploy-" + pair[0],
        type: "deploy",
        at: Date.parse(event.at),
        pastAt: Date.parse(event.at),
        priority: 5,
        severity: "ok",
        item: pair[1],
        dept: "ENGINEERING",
        value: "ARRIVED " + clock,
        href: "/admin/super/#deploys"
      });
    });
  }
  // the alert kinds (network errors, stopped merges, open decisions) come from the shared bell code
  window.HARTAlerts.alertRows(summary, net, now, "").forEach(row => rows.push(row));
  HartBuildTimes.rows(["build-panels", "build-static", "build-unit", "build-checks"], "24h").forEach(row => {
    rows.push({
      id: row.id,
      type: "build",
      priority: 6,
      severity: "info",
      item: row.seconds == null ? row.label : row.label + " · " + row.source + " " + row.date,
      dept: "ENGINEERING",
      value: row.seconds == null ? "NOT RECORDED" : "MEDIAN " + hartBuildTime(row.seconds),
      href: "/admin/eng/#builds"
    });
  });
  return rows;
}

function hartBoardAsOf(work, summary, net, layout) {
  const isos = [];
  if (work && work.ok && work.data) isos.push(work.data.built);
  if (summary && summary.ok && summary.data) isos.push(summary.data.built);
  if (layout && layout.ok && layout.data) isos.push(layout.data.built);
  if (net && net.ok && net.data && net.data.now) isos.push(net.data.now.ts);
  return hartOldest(isos);
}

function hartPaintBoard(work, summary, net, layout) {
  if (typeof window.updateStationBoard !== "function") return;
  const failed = !work || !work.ok || !summary || !summary.ok || !net || !net.ok || !layout || !layout.ok;
  const asOf = hartBoardAsOf(work, summary, net, layout);
  const feed = {
    sample: false,
    rows: hartBoardRows(work, summary, net, Date.now())
  };
  if (!asOf) {
    feed.stale = true;
    feed.asOfLabel = "…";
    feed.staleLabel = "feed unread";
  } else if (failed) {
    feed.stale = true;
    feed.asOf = asOf;
    feed.staleLabel = "feed unread";
  } else {
    feed.asOf = asOf;
  }
  window.updateStationBoard(feed);
}


