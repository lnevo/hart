// super/project.html?id=: one project and its host load from projects/<id>.json; reloaded every minute.
// A part that cannot be drawn says so in its own box and the rest still draw.
(function () {
  "use strict";
  const { esc, short, hm, ms, when, REPO } = window.Portal;
  const W = window.Work;
  const $ = id => document.getElementById(id);
  const ID = new URLSearchParams(location.search).get("id") || "";
  // why: the id names a file; the shape factory/status/work_views.py writes
  const SAFE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(ID);

  function header(p, D) {
    document.title = p.title + " · HART Railroad";
    document.querySelector("header:not(.mast) h1").textContent = p.title;
    const a = (p.timeline[0] && p.timeline[0].at) || p.started, last = p.timeline[p.timeline.length - 1];
    const z = p.status === "running" ? D.built : p.ended || (last && last.at);
    const span = a ? `${esc(when(a.slice(0, 16)))} → ${p.status === "running" ? "now" : esc(when((z || "").slice(0, 16)))} · ${W.dur((ms(z || a) - ms(a)) / 60000)}` : "no events logged";
    const page = p.page ? ` · <a href="${esc(REPO + "/blob/main/" + p.page)}" target="_blank" rel="noopener">wiki page</a>` : "";
    $("meta").innerHTML = W.pill(p.status) + " " + span + (p.coordinator ? " · Lead: " + esc(p.coordinator) : "") + " " + (p.status === "running" ? W.contextGauge(p, D.built) : "") + page;
    $("summary").innerHTML = p.goal ? esc(p.goal) : `No goal yet: add a Goal: line to ${p.page ? esc(p.page) : "its wiki page"}.`;
    $("statusline").innerHTML = W.statusLine(p, D.built || p.ended || p.started);
  }
  function openNow(p, D) {
    const n = p.lanes.filter(l => W.OPEN.includes(l.status)).length;
    $("opennote").textContent = n ? `${n} of ${p.lanes.length} lanes · what each waits on` : "";
    $("opentable").innerHTML = W.openTable(p, D.built || p.ended || p.started);
  }
  function tiles(p) {
    const L = p.lanes, n = s => L.filter(l => s.includes(l.status)).length, prs = new Set(L.flatMap(l => l.prs));
    const merges = p.timeline.filter(e => e.kind === "merge").length, S = p.samples;
    const peak = S.length ? Math.max(...S.map(s => (s.sessions || 0) + (s.subagents || 0))) : null;
    const blocked = L.filter(l => ["blocked", "failed"].includes(l.status)).map(l => l.name || l.id);
    const T = [
      ["Lanes", L.length, `${n(["done", "merged"])} done · ${n(["running", "review", "ci", "remote"])} going · ${n(["queued"])} queued${n(["closed"]) ? ` · ${n(["closed"])} closed` : ""}`],
      ["Blocked", blocked.length, blocked.join(", ") || "none"],
      ["Merges", merges, prs.size ? prs.size + " PRs on lanes" : "no PRs on lanes"],
      ["Peak Claude", peak ?? "—", S.length ? `at once, ${S.length} samples` : "no samples logged"]
    ];
    $("tiles").innerHTML = T.map(([k, v, sub]) => `<span>${k} <b>${esc(v)}</b> · ${esc(sub)}</span>`).join("");
  }
  function charts(p, D) {
    const S = W.loadRows(p.samples);
    const a = (p.timeline[0] && p.timeline[0].at) || p.started, x0 = ms(a), x1 = Math.max(p.status === "running" ? ms(D.built) : ms(p.ended || a), x0 + 3600e3);
    window.Portal.chart($("c-load"), { rows: S.filter(r => r.mac != null || r.win != null), x0, x1, unit: "%", axis: "% of cores", top: W.LOAD_TOP, mark: { at: 100, label: "full" }, kind: "line", height: 220, gap: 15 * 60e3,
      label: "Mac and Windows load during " + p.title, empty: "No samples logged for this project.",
      series: [{ key: "mac", color: "var(--s1)", label: "Mac" }, { key: "win", color: "var(--s2)", label: "Windows" }], tip: r => W.loadTip(S, r) });
    window.Portal.chart($("c-claude"), { rows: S, x0, x1, unit: "count", kind: "line", gap: 15 * 60e3, height: 220, label: "Claude sessions and subagents during " + p.title,
      empty: "No samples logged for this project.", series: [{ key: "sessions", color: "var(--s3)", label: "Sessions" }, { key: "subagents", color: "var(--s4)", label: "Subagents" }],
      tip: r => `${esc(when(r.t))} · <b>${r.sessions ?? "—"}</b> sessions · <b>${r.subagents ?? "—"}</b> subagents` });
  }
  function feed(p) {
    $("feed").innerHTML = p.timeline.slice().reverse().filter(e => e.kind !== "worktree" || e.text).map(e =>
      `<li><span class="t">${esc(short(e.at.slice(0, 10)))} ${esc(hm(e.at))}</span><span class="k">${esc(e.kind)}</span><span>${e.lane ? `<span class="mute">${esc(e.lane)}</span> ` : ""}${esc(e.text || "")}${e.pr && e.kind !== "merge" ? " " + W.prLink(e.pr) : ""}</span></li>`).join("") || "<li>No updates.</li>";
  }

  function part(id, draw) {
    try { draw(); } catch (e) { console.error(id, e); $(id).textContent = "This could not be shown: " + e.message; }
  }
  function say(text) {
    $("meta").textContent = text;
  }
  function none() {
    say(ID ? `No project "${ID}" in the work data.` : "No project named: open one from All projects.");
    window.HARTHqFrame.dataTaken();
  }
  function refresh() {
    if (!SAFE) return Promise.resolve(none());
    return hartLoad("projects/" + ID + ".json").then(got => {
      if (got.missing) { none(); return; }
      hartPaintTaken(got.ok ? [got.data.built] : [], !got.ok);
      if (!got.ok) { say(got.error); return; }
      const D = got.data, p = D.project;
      p.samples = D.samples;
      part("meta", () => header(p, D));
      part("opentable", () => openNow(p, D));
      part("tiles", () => tiles(p));
      part("chron", () => W.chronologyBlock($("chron"), p, ms(D.built || p.ended || p.started)));
      part("c-load", () => charts(p, D));
      part("feed", () => feed(p));
      part("lanetable", () => {
        $("lanenote").textContent = p.lanes.length + " lanes";
        $("lanetable").innerHTML = W.lanesTable(p, D.built) || "<p>No lanes logged.</p>";
      });
    });
  }
  refresh();
  window.HARTEvery(60000, refresh);
})();
