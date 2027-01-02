// Who is doing what: work.doing (factory/status/doing.py), the columns of the /status/ table; no row or job is folded.
const HART_WHO_HEADS = ["Who", "Now", "Job", "ETA", "Last result", "Context"];
function hartWhoPrs(list) {
  return (Array.isArray(list) ? list : []).filter(n => Number.isInteger(n) && n > 0)
    .map(n => hartEl("a", "#" + n, { href: "https://github.com/lnevo/hart/pull/" + n }));
}
// parts are text or nodes, a space between each
function hartWhoCell(label, parts, attrs) {
  const td = hartEl("td", null, { ...attrs, "data-label": label });
  parts.filter(Boolean).forEach((p, i) => { if (i) td.append(" "); td.append(p); });
  return td;
}
function hartWhoBlock(r, titles, now) {
  const at = v => hartText(v) && hqWhen(v, now);
  const note = v => v && hartEl("small", v);
  const mark = (v, warn) => v && hartEl("span", v, warn ? { class: "warn" } : {});
  const state = hartText(r.state) || "not sure", since = at(r.since);
  const jobs = (Array.isArray(r.jobs) ? r.jobs : []).filter(t => t && typeof t === "object");
  const rows = jobs.length || 1, span = { rowspan: String(rows) };
  const projects = (Array.isArray(r.projects) ? r.projects : []).map(id =>
    hartEl("a", titles.get(id) || hartText(id), { href: "/status/work/project.html?id=" + encodeURIComponent(id), "data-local-only": "" }));
  const job = t => t ? [
    hartWhoCell("Job", [hartText(t.job), hartText(t.text) || "no title to show", ...hartWhoPrs(t.prs)]),
    hartWhoCell("ETA", [at(t.eta) || "–", mark(t.late === true && "late", true),
      mark(hartText(t.blocked) && "blocked: " + hartText(t.blocked), true), mark(hartText(t.stage))])
  ] : [hartWhoCell("Job", ["–"]), hartWhoCell("ETA", ["–"])];
  const x = r.result && typeof r.result === "object" ? r.result : null;
  const last = x ? [hartText(x.job), hartText(x.text), ...hartWhoPrs(x.prs), note(at(x.at))] : ["–"];
  const pct = Number.isInteger(r.context) ? r.context : null;
  const context = pct == null ? ["–"] : [mark(pct + "%" + (pct > 70 ? " · Hand off" : ""), pct > 70), note(at(r.at))];
  const first = hartEl("tr");
  first.append(
    hartWhoCell("Who", [hartEl("b", hartText(r.name) || "untitled"), ...projects], span),
    hartWhoCell("Now", [mark(state, state !== "busy" && state !== "idle"), note([since && "since " + since, hartText(r.why)].filter(Boolean).join(" · "))], span),
    ...job(jobs[0]),
    hartWhoCell("Last result", last, span),
    hartWhoCell("Context", context, span));
  const body = hartEl("tbody");
  body.append(first, ...jobs.slice(1).map(t => { const tr = hartEl("tr"); tr.append(...job(t)); return tr; }));
  return body;
}
// A session in work.sessions with no row in doing gets one. Rows are matched by the reading, then by name, one each.
function hartWhoRows(doing, sessions) {
  const held = v => v && typeof v === "object";
  const rows = doing.filter(held).map(r => ({ ...r })), taken = new Set();
  let rest = (Array.isArray(sessions) ? sessions : []).filter(held);
  const reading = (r, s) => hartText(s.at) && r.at === s.at && r.context === s.context;
  const name = (r, s) => (hartText(r.name) || "untitled") === (hartText(s.name) || "untitled");
  for (const same of [reading, name]) {
    rest = rest.filter(s => {
      const r = rows.find(x => !taken.has(x) && same(x, s));
      if (!r) return true;
      taken.add(r);
      if (!Number.isInteger(r.context)) Object.assign(r, { context: s.context, at: s.at, projects: s.projects });
      return false;
    });
  }
  return rows.concat(rest.map(s => ({ name: s.name, projects: s.projects, context: s.context, at: s.at })));
}
function hartPaintWho(got) {
  const slot = document.getElementById("who-rows");
  const say = text => slot.replaceChildren(hartEl("p", text));
  if (!got.ok) return say(got.error);
  const work = got.data;
  if (!Array.isArray(work.doing)) return say("work.json has no list of who is doing what");
  const list = hartWhoRows(work.doing, work.sessions);
  if (!list.length) return say("nobody is listed");
  const titles = new Map((Array.isArray(work.projects) ? work.projects : []).filter(p => p && typeof p === "object").map(p => [p.id, hartText(p.title)]));
  const now = Date.parse(work.built) || Date.now();
  const head = hartEl("tr"), thead = hartEl("thead"), table = hartEl("table");
  head.append(...HART_WHO_HEADS.map(t => hartEl("th", t)));
  thead.append(head);
  table.append(thead, ...list.map(r => hartWhoBlock(r, titles, now)));
  slot.replaceChildren(table);
}

