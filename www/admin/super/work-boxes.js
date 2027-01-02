// The Superintendent page's boxes after each view's own: all projects, what waits and what agents are handling, the
// lane chart, host load over time, merges and milestones, deploys, other PRs and the news in full. From work.json,
// summary.json, news.json and cards.json. Loads after office.js, timeline.js and gantt.js.
(function () {
  "use strict";
  const { short, dayLabel, hm, ms, when, ageText, REPO } = window.Portal;
  const W = window.Work;
  const $ = id => document.getElementById(id);
  const S = { work: null, allProjects: false, days: 3, cards: null };
  const PROJECTS_SHOWN = 5, RECENT_DAYS = 3, MERGED_SHOWN = 5;
  const page = id => "/admin/super/project.html?id=" + encodeURIComponent(id);
  const out = (href, ...kids) => hqH("a", { href, target: "_blank", rel: "noopener" }, ...kids);
  const pr = n => out(REPO + "/pull/" + Number(n), "#" + Number(n));
  const warn = text => hqH("span", { class: "warn-t" }, text);
  const stamp = t => (t ? short(t.slice(0, 10)) + " " + hm(t) : "");
  const fill = (id, ...nodes) => { const el = $(id); if (el) el.replaceChildren(...nodes.filter(n => n != null && n !== false)); return el; };
  // why: .wscroll, not .scroll, which the Projects view turns into one block per row on a phone
  const table = (heads, rows) => hqH("div", { class: "wscroll" }, hqH("table", null,
    heads ? hqH("thead", null, hqH("tr", null, ...heads.map(h => hqH("th", null, h)))) : null,
    hqH("tbody", null, ...rows.map(r => hqH("tr", null, ...r.map(c => hqH("td", null, c)))))));

  // ---- the ribbon ----
  function ribbon(w, summary) {
    const gh = $("ribbon-gh");
    gh.hidden = w.github !== false;
    const lanes = (w.projects || []).filter(p => p.status === "running").flatMap(p => p.lanes || []);
    const blocked = lanes.filter(l => l.status === "blocked").map(l => l.id);
    const T = summary && summary.totals;
    fill("ribbon-counts", T ? `${T.running} running · ${T.review} in review · ${T.blocked} blocked${blocked.length ? ": " + blocked.join(", ") : ""}` : "");
    const last = (w.deploys || [])[0];
    fill("ribbon-deploy", last ? `Last deploy ${ageText((ms(w.built) - ms(last.at)) / 60000)} ago · ${last.host} · ${+last.exit === 0 ? "ok" : "exit " + last.exit}` : "No deploys logged");
    const m = summary && summary.main, link = $("ribbon-check");
    link.hidden = !(m && m.at);
    if (m && m.at) {
      link.textContent = "Last check run " + when(m.at.slice(0, 16)) + (m.running ? " · a newer run is going" : "");
      link.href = m.url || REPO + "/actions";
    }
  }

  // ---- projects ----
  function projects(w, summary) {
    const built = w.built, recent = ms(built) - RECENT_DAYS * 864e5;
    const counts = Object.fromEntries(((summary && summary.projects) || []).map(p => [p.id, p]));
    const listed = (w.projects || []).filter(W.listed).map(p => ({ ...p, ...W.runSummary(p, built) }));
    const now = listed.filter(p => p.status === "running" || (p.timeline.length && ms(p.z) >= recent));
    const P = S.allProjects ? listed : now;
    const shown = S.allProjects ? P : P.slice(0, PROJECTS_SHOWN);
    const running = listed.filter(p => p.status === "running").length, finished = now.length - running;
    const eta = p => {
      if (p.status !== "running") return "";
      if (p.lanes && !p.open) return "lanes done";
      if (!p.eta) return warn("no ETA");
      return ms(p.eta) < ms(built) ? warn(hm(p.eta) + " passed") : hm(p.eta);
    };
    const rows = shown.map(p => {
      const c = counts[p.id], n = v => (c ? String(v || "–") : "–");
      const gauge = hqH("span");
      if (p.status === "running") gauge.innerHTML = W.contextGauge(p, built);
      return [
        hqH("span", null, hqH("a", { href: page(p.id) }, p.title), " ", gauge),
        hqCap(p.status), p.lanes ? p.done + " of " + p.lanes : "none logged",
        n(c && c.running), n(c && c.review), n(c && c.blocked), n(c && c.merged_today.length), String(p.merges),
        p.timeline.length ? W.dur(p.min) : "—", eta(p)
      ];
    });
    fill("plist-note", `${running} running · ${finished} finished in the last ${RECENT_DAYS} days`);
    fill("plist-rows", rows.length ? table(["Project", "Status", "Lanes done", "Running", "Review", "Blocked", "Merged today", "Merges", "Time", "ETA"], rows) : hqNote("Nothing running."));
    $("plist-more").hidden = S.allProjects || listed.length <= shown.length;
  }
  function waiting(summary) {
    const Q = (summary && summary.waiting) || [], H = (summary && summary.handling) || [];
    $("waiting-box").hidden = !Q.length;
    fill("waiting-rows", ...Q.map(q => hqH("p", null, hqH("b", null, q.title + ": "), q.text)));
    $("handling-box").hidden = !H.length;
    fill("handling-rows", ...H.map(a => hqH("p", null, a.url ? out(a.url, a.text) : a.text)));
  }

  // ---- the lane chart and host load ----
  function gantt() {
    if (S.work) window.Gantt.draw($("lane-chart"), $("lane-key"), S.work);
  }
  function load(w) {
    const R = W.loadRows(w.samples || []), x1 = ms(w.built), x0 = x1 - 864e5;
    const hosts = [{ key: "mac", color: "var(--s1)", label: "Mac" }, { key: "win", color: "var(--s2)", label: "Windows" }];
    const loads = R.filter(r => r.mac != null || r.win != null);
    const shared = { unit: "%", axis: "% of cores", top: W.LOAD_TOP, mark: { at: 100, label: "full" }, kind: "line", gap: 15 * 60e3, empty: "No samples yet.", tip: r => W.loadTip(R, r) };
    window.Portal.chart($("day-load"), { ...shared, rows: loads, x0, x1, label: "Mac and Windows load, last 24 hours", series: hosts });
    window.Portal.chart($("day-claude"), { rows: R, x0, x1, unit: "count", kind: "line", gap: 15 * 60e3, label: "Claude sessions and subagents, last 24 hours", empty: "No samples yet.",
      series: [{ key: "sessions", color: "var(--s3)", label: "Sessions" }, { key: "subagents", color: "var(--s4)", label: "Subagents" }],
      tip: r => `${when(r.t)} · <b>${r.sessions ?? "—"}</b> sessions · <b>${r.subagents ?? "—"}</b> subagents` });
    // why: Windows is sampled every few minutes, so its reading stands for up to 10 and the average does not drop to the Mac's alone
    let last = null;
    const hour = loads.filter(r => ms(r.t) >= x1 - 3600e3).map(r => {
      if (r.win != null) last = { v: r.win, t: ms(r.t) };
      const win = r.win ?? (last && ms(r.t) - last.t <= 600e3 ? last.v : null);
      return { ...r, win, avg: r.mac != null && win != null ? Math.round((r.mac + win) / 2) : r.mac ?? win };
    });
    const latest = k => { for (let i = hour.length - 1; i >= 0; i--) if (hour[i][k] != null) return hour[i][k] + "%"; return "—"; };
    fill("hour-note", `Average ${latest("avg")} · Mac ${latest("mac")} · Windows ${latest("win")}`);
    window.Portal.chart($("hour-load"), { ...shared, rows: hour, x0: x1 - 3600e3, x1, label: "Mac, Windows and average load, last hour",
      series: [...hosts, { key: "avg", color: "var(--ink)", label: "Average" }],
      tip: r => `${when(r.t)} · average <b>${r.avg ?? "—"}%</b> · Mac <b>${r.mac ?? "—"}%</b> · Windows <b>${r.win ?? "—"}%</b>` });
  }

  // ---- merges and milestones ----
  function merges(w) {
    const now = ms(w.built);
    const days = [...Array(14)].map((_, i) => { const d = new Date(now - (13 - i) * 864e5); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(x => String(x).padStart(2, "0")).join("-"); });
    const rows = days.map(d => ({ t: d, n: (w.merged || []).filter(m => m.at.slice(0, 10) === d).length }));
    fill("merges-note", `${(w.merged || []).length} in 14 days`);
    window.Portal.chart($("merges-chart"), { rows, x0: ms(days[0]), x1: ms(days[13]) + 864e5, step: 864e5, unit: "PRs", kind: "bars", label: "Merged PRs a day, last 14 days",
      empty: "No merges in 14 days.", series: [{ key: "n", color: "var(--blue)" }], tip: r => `${dayLabel(r.t)} · <b>${r.n}</b> merged` });
  }
  function milestones() {
    const w = S.work;
    if (!w) return;
    const E = [];
    (w.projects || []).filter(p => p.timeline.length).forEach(p => {
      const r = W.runSummary(p, w.built);
      if (p.status !== "running") E.push({ t: r.z, k: "ended", name: p.title, href: page(p.id), text: `${W.dur(r.min)} · ${r.done}/${r.lanes} lanes` });
      else E.push({ t: r.a, k: "started", name: p.title, href: page(p.id), text: "running" });
      const per = {};
      p.timeline.filter(e => e.kind === "merge").forEach(e => (per[e.at.slice(0, 10)] ??= []).push(e));
      Object.values(per).forEach(m => E.push({ t: m[m.length - 1].at, k: "merges", name: p.title, href: page(p.id), text: `${m.length} merge${m.length > 1 ? "s" : ""}`, tip: m.map(e => e.text || "").join("\n") }));
    });
    ((S.cards && S.cards.categories) || []).forEach(c => c.scores.forEach((s, i) => {
      const prev = i && c.scores[i - 1].line === s.line ? c.scores[i - 1] : null;
      E.push({ t: s.date, k: "score", name: c.title + " card", href: "#card-" + (HQ_CARD_VIEW[c.id] || "cards").replace("card-", ""), text: `${s.value}${prev ? ` (was ${prev.value})` : ""}` });
    }));
    const by = {};
    E.forEach(e => (by[e.t.slice(0, 10)] ??= []).push(e));
    const days = Object.keys(by).sort().reverse();
    fill("miles-rows", ...days.slice(0, S.days).flatMap(d => [hqH("h3", null, dayLabel(d)),
      table(null, by[d].sort((a, b) => (a.t < b.t ? 1 : -1)).map(e => {
        const what = hqH("span", e.tip ? { title: e.tip } : null, e.text);
        return [e.t.length > 10 ? hm(e.t) : "", e.k, hqH("a", { href: e.href }, e.name), what];
      }))]));
    $("miles-more").hidden = days.length <= S.days;
  }

  // ---- deploys and pull requests ----
  function deploys(w) {
    const last = w.last_deploy || {}, now = ms(w.built);
    const rows = [["pi", "Pi"], ["win", "Windows"], ["website", "Site"]].map(([k, name]) => {
      const d = last[k];
      return d ? [name, ageText((now - ms(d.at)) / 60000) + " ago", +d.exit === 0 ? "ok" : warn("exit " + d.exit), d.text || ""] : [name, "—", "", "no deploy recorded yet"];
    });
    const m = w.main;
    fill("deploy-last", table(["Machine", "Last deploy", "Result", "What"], rows),
      hqH("p", { class: "sub" }, "Main: ", m ? out(m.url || REPO + "/actions", `${m.status === "completed" ? m.conclusion : "running"} · ${m.commits_today} commits today · last run ${hm(m.at)} ${m.sha.slice(0, 7)}${m.median_min == null ? "" : " · median " + Math.round(m.median_min) + " min"}`) : "GitHub not read"));
  }
  function otherPrs(w) {
    const unread = w.github === false, loose = new Set(w.unowned || []);
    const open = unread ? [] : (w.open_prs || []).filter(p => loose.has(p.number));
    const row = (p, state) => [pr(p.number), state, p.title + (p.checks === "fail" ? " (check failed)" : "") + (p.warned && p.warned.length ? ` (${p.warned.join(", ")} failed)` : ""), stamp(p.at)];
    fill("other-prs", unread ? hqNote("Could not read open PRs") : null,
      open.length ? hqH("h3", null, "Other open PRs: no lane takes these") : null,
      open.length ? table(["PR", "State", "Title", "Opened"], open.map(p => row(p, p.draft ? "Draft" : "Review"))) : null,
      hqH("h3", null, "Last merged"),
      table(["PR", "State", "Title", "Merged"], (w.merged || []).slice(0, MERGED_SHOWN).map(p => row(p, "Merged"))),
      hqH("p", { class: "sub" }, out(REPO + "/pulls?q=is%3Apr", "All on GitHub")));
  }

  // ---- news in full ----
  function news(N) {
    const T = N.tagged || [], F = N.facts || [], I = N.items || [];
    fill("news-at", N.built ? "Updated " + when(N.built) + (N.tags_fetched ? " · GitHub lines from " + when(N.tags_fetched) : "") : "");
    const line = (i, ...extra) => hqH("p", { class: "sub" }, `${short(i.date)} ${hm(i.at)} · ${i.kind}`, ...extra);
    fill("news-full",
      F.length ? table(["Facts", "24 h", "7 days"], F.map(f => [f.what, String(f.day ?? "—"), String(f.week ?? "—")])) : null,
      ...(T.length ? T.map(i => hqH("article", null, line(i, " · agent-written · " + (i.author || "")), hqH("p", null, i.url ? out(i.url, i.title) : i.title))) : [hqNote("No Brief: or Decision: lines in the last 7 days.")]),
      ...(I.length ? I.map(i => hqH("article", null, line(i, i.project ? " · " + i.project : ""), hqH("p", null, hqH("b", null, i.title)),
        i.decided ? hqH("p", null, "Decided: " + i.decided) : null, i.why ? hqH("p", { class: "sub" }, "Why: " + i.why) : null)) : [hqNote("No decisions or lessons yet.")]));
  }

  // A part that cannot be drawn says so in its own box and the rest still draw.
  function part(id, draw) {
    try { draw(); } catch (e) { console.error(id, e); fill(id, hqNote("This could not be shown: " + e.message)); }
  }
  window.hartPaintWorkBoxes = function (work, summary, newsFeed, cards) {
    const X = summary.ok ? summary.data : null;
    S.cards = cards.ok ? cards.data : null;
    part("waiting-rows", () => waiting(X));
    part("news-full", () => newsFeed.ok ? news(newsFeed.data) : fill("news-full", hqNote(newsFeed.error)));
    if (!work.ok) {
      ["plist-rows", "lane-chart", "day-load", "merges-chart", "miles-rows", "deploy-last", "other-prs"].forEach(id => fill(id, hqNote(work.error)));
      return;
    }
    const w = S.work = work.data;
    part("ribbon-counts", () => ribbon(w, X));
    part("plist-rows", () => projects(w, X));
    part("lane-chart", gantt);
    part("day-load", () => load(w));
    part("merges-chart", () => merges(w));
    part("miles-rows", milestones);
    part("deploy-last", () => deploys(w));
    part("other-prs", () => otherPrs(w));
    $("plist-more").onclick = () => { S.allProjects = true; projects(w, X); };
  };
  $("miles-more").onclick = () => { S.days += 5; milestones(); };
  window.Gantt.bind($("lane-chart"), gantt);
})();
