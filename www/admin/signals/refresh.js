// Reads the feeds every minute and draws what changed.
let hartDrawn = "";
function hartRefresh() {
  return Promise.all(["netdata.json", "layout.json", "work-light.json", "headquarters.json"].map(hartLoad)).then(([net, layout, work, hq]) => {
    // Draw once per build: a refresh whose feeds carry the same build stamps leaves the graphs, tiles and map alone.
    const stamp = [net.ok && net.data ? net.data.now && net.data.now.ts : "x", layout.ok && layout.data ? layout.data.built : "x"].join("|");
    if (stamp !== hartDrawn) {
      hartDrawn = stamp;
      hartPaintNetwork(net, layout);
      hartPaintNetFigures(net);
      hartPaintLatency(net);
      hartPaintUsage(net);
      hartPaintMap(net, layout);
      hartPaintRadios(net);
      hartPaintDays(net);
      hartPaintTests(net);
      hartPaintOpen(net);
      hartPaintTools(net);
      hartPaintFoot(net);
      hartPaintAlerts(net);
    }
    hartPaintNodes(net, layout, work, hq);
    const isos = [];
    if (net.ok && net.data && net.data.now) isos.push(net.data.now.ts);
    if (layout.ok && layout.data) isos.push(layout.data.built);
    hartPaintTaken(isos, !net.ok || !layout.ok);
  });
}

hartRefresh();
HARTEvery(60000, hartRefresh);

