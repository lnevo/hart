// Signal supervisor timetable: the status page mesh (netdata.json mesh and train_ap) as a branching timetable.
// Rows and lanes come from www/admin/timetable-layout.js; this draws them. Wide pages only; on a narrow page the section stays hidden and nothing is drawn.
const hartWideMq = window.matchMedia("(min-width: 1331px)");
let hartLastNet = null;
let hartTimetableWatch = null;
function hartPaintTimetable(got) {
  if (got) hartLastNet = got;
  const box = document.getElementById("sig-sup-body");
  if (!box || !hartLastNet || !hartWideMq.matches) return;
  const net = hartLastNet;
  if (hartTimetableWatch) hartTimetableWatch.disconnect();
  while (box.firstChild) box.removeChild(box.firstChild);
  const d = net.ok && net.data ? net.data : null;
  const built = d ? HartTimetable.stops(d, Date.now()) : null;
  if (!built) { box.append(hartEl("p", "The mesh is not recorded.")); return; }
  const rows = HartTimetable.layout(built.tree);
  const lanes = rows.lane;
  box.classList.toggle("wide", lanes > 2);
  const ol = hartEl("ol", null);
  rows.rows.forEach(r => {
    const li = hartEl("li", null, { class: r.sub ? "sub" : r.radio ? "radio" : "" });
    r.label = hartEl(r.sub ? "span" : "b", r.name);
    li.append(r.label, hartEl("span", r.mid || "", { class: "t" }), hartEl("span", r.end || "", { class: "t" }));
    ol.append(li);
  });
  // Lane pitch shrinks from 16 px to 11 px (a dot's width) as lanes are added; the gutter grows with them.
  const pitch = Math.max(11, Math.min(16, 32 / Math.max(1, lanes)));
  box.style.setProperty("--gutter", (lanes <= 2 ? Math.max(34, 21 + lanes * pitch) : 20 + lanes * pitch) + "px");
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("aria-hidden", "true");
  box.append(ol, svg);
  const un = typeof d.mesh.unplaced === "number" ? d.mesh.unplaced : 0;
  const cl = x => (x && typeof x.clients === "number" ? x.clients : 0);
  const all = d.mesh.nodes.filter(n => n && typeof n === "object" && typeof n.name === "string");
  box.append(hartEl("p", (all.reduce((a, x) => a + cl(x), 0) + un) + ((all.reduce((a, x) => a + cl(x), 0) + un) === 1 ? " client" : " clients") + " on the house network" + (un > 0 ? " (" + un + " unplaced)" : "") + (built.old ? " · readings are stale" : "")));
  const rs = rows.rows;
  function draw() {
    const top = box.getBoundingClientRect().top;
    rs.forEach(r => { r.y = r.label.getBoundingClientRect().top - top + parseFloat(getComputedStyle(r.label).lineHeight) / 2; });
    // a satellite behind a satellite continues its parent's line, so the gutter grows to the widest dot
    const wide = HartTimetable.columns(rs, pitch);
    box.style.setProperty("--gutter", Math.max(parseFloat(box.style.getPropertyValue("--gutter")) || 0, wide + 14) + "px");
    let route = "";
    rs.forEach(r => {
      const p = r.parent;
      if (!p) return;
      // a branch is one straight line from its parent's dot to its own dot (no bends); a stop on its parent's lane is a straight drop
      route += "M" + p.x + " " + p.y + (r.x !== p.x ? " L" + r.x + " " + r.y : " V" + r.y);
    });
    // The left rail runs on to the last row when the last stop is on a side lane.
    if (rs[rs.length - 1].lane !== 0) {
      const end = rs.slice().reverse().find(r => r.lane === 0);
      route += "M" + end.x + " " + end.y + " V" + rs[rs.length - 1].y;
    }
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", route);
    svg.replaceChildren(path);
    rs.forEach(r => {
      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", r.x);
      dot.setAttribute("cy", r.y);
      // 11 px (stop) and 7 px (device) of fill inside the 2 px ring, the dot size the timetable had before it was drawn as a schematic
      dot.setAttribute("r", r.sub ? 4.5 : 6.5);
      dot.setAttribute("class", r.status);
      svg.append(dot);
    });
  }
  hartTimetableWatch = new ResizeObserver(draw);
  hartTimetableWatch.observe(ol);
  draw();
}
hartWideMq.addEventListener("change", () => { hartPaintTimetable(null); hartPaintGantt(null); });

