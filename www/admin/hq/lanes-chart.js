// Lanes by project: the status page's Gantt (/admin/gantt.js) in its compact form, from the same work.json.
let hartLastWork = null;
function hartPaintGantt(got) {
  if (got) hartLastWork = got;
  const box = document.getElementById("gm-gantt-chart");
  const key = document.getElementById("gm-gantt-key");
  if (!box || !key || !hartLastWork || !hartWideMq.matches) return;
  if (!window.Gantt || !window.Portal) { box.replaceChildren(hartEl("p", "The lane chart did not load.")); return; }
  if (!hartLastWork.ok || !hartLastWork.data || !Array.isArray(hartLastWork.data.projects)) { box.replaceChildren(hartEl("p", "Could not read work-light.json")); return; }
  const running = hartLastWork.data.projects.filter(p => p.status === "running");  // the picker, the chart and the count share it
  hartGanttFilter.projects(running.map(p => ({ id: p.id, title: p.title })));
  const keep = window.HartFilters.projects({ projects: running }, hartGanttFilter.choice());
  hartGanttFilter.count(keep.length, running.length, "projects");
  window.Gantt.draw(box, key, { ...hartLastWork.data, projects: keep }, { compact: true });
}
// The Project, State and Sort bar (admin/filters.js, shared with the Superintendent page); its choices are kept per page.
const hartGanttFilter = window.HartFilters.mount(document.getElementById("gm-gantt-filters"), "gm", () => hartPaintGantt(null));
if (window.Gantt) window.Gantt.bind(document.getElementById("gm-gantt-chart"), () => hartPaintGantt(null));

