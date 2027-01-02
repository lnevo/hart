// The Mesh tab: the status page's own drawing, from the same netdata.json
function hartPaintMeshNet() {
  const net = hartLive.net;
  const svg = document.getElementById("meshsvg");
  if (!svg) return;
  const D = net && net.ok && net.data ? net.data : null;
  if (!D || !D.mesh || !Array.isArray(D.mesh.nodes) || !D.now || !window.HARTMesh) {
    svg.textContent = hartNetErr(net || { ok: false }) || "The mesh is not recorded.";
    document.getElementById("meshlist").replaceChildren();
    return;
  }
  const pop = { dlg: document.getElementById("clientpop"), title: document.getElementById("poptitle"), sub: document.getElementById("popsub"), body: document.getElementById("popbody") };
  window.HARTMesh.draw(D, {
    svg,
    list: document.getElementById("meshlist"),
    when: document.getElementById("meshwhen"),
    cap: document.getElementById("meshcap"),
    ST: k => window.Portal.live(D.now.status[k], D.now.ts),
    WAN: (D.labels || {}).wan || "Internet",
    pop: key => window.HARTMesh.pop(D, key, pop)
  });
}
document.getElementById("popclose").onclick = () => document.getElementById("clientpop").close();
document.getElementById("clientpop").onclick = e => { if (e.target === e.currentTarget) document.getElementById("clientpop").close(); };

