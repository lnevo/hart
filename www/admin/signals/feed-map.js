// The map's lines and lamps.
function hartPaintMap(net, layout) {
  hartLive.net = net;
  hartPaintMeshNet();
  hartLive.layout = layout;
  const err = hartNetErr(net);
  const btn = document.querySelector("#mesh .head button");
  const foots = document.querySelectorAll("#mesh .foot span");
  const foot = foots[foots.length - 1];
  const mesh = !err && net.data.mesh && typeof net.data.mesh === "object" ? net.data.mesh : null;
  if (btn) {
    btn.removeAttribute("onclick");
    btn.onclick = null;
    if (err) { btn.textContent = err; btn.classList.add("red"); }
    else if (!mesh || !Array.isArray(mesh.nodes)) { btn.textContent = "Missing mesh"; btn.classList.add("red"); }
    else {
      const sats = mesh.nodes.filter(n => n && typeof n.hops === "number" && n.hops > 0);
      const good = sats.filter(n => n.backhaul === "Good" && typeof n.loss === "number" && n.loss < 100).length;
      const bad = sats.length - good;
      btn.textContent = good + " / " + sats.length + " satellites good" + (bad > 0 ? " · " + bad + " degraded" : "");
      btn.classList.toggle("red", bad > 0);
    }
  }
  if (foot) {
    if (err) foot.textContent = err;
    else if (!mesh || !Array.isArray(mesh.nodes)) foot.textContent = "Missing mesh";
    else {
      const total = mesh.nodes.reduce((s, n) => s + (n && typeof n.clients === "number" ? n.clients : 0), 0);
      const parts = [total + " mesh clients"];
      if (typeof mesh.unplaced === "number" && mesh.unplaced > 0) parts.push(mesh.unplaced + " unplaced");
      const tc = net.data.train_clients;
      if (tc && tc.label === "live" && Array.isArray(tc.clients)) parts.push(tc.clients.length + " train clients");
      else parts.push("train clients unread");
      foot.textContent = parts.join(" \u00a0·\u00a0 ");
    }
  }
}

let hartNodesDrawn = "";
function hartPaintNodes(net, layout, work, hq) {
  Object.assign(hartLive, { net, layout, work, hq });
  const infos = HART_NODE_NAMES.map((name, i) => hartNodeInfo(i));
  const drawn = JSON.stringify(infos);
  if (drawn === hartNodesDrawn) return; // a refresh that changes nothing leaves the open detail alone
  hartNodesDrawn = drawn;
  const states = ["warn", "bad", "none"];
  document.querySelectorAll("#map .node").forEach(n => {
    const info = infos[hartNodeIndex(n)];
    if (!info) return;
    states.forEach(c => n.classList.toggle(c, info.state === c));
    n.querySelector("span").textContent = info.value;
  });
  // Lines share a stretch near their start: the worst state is drawn last, on top, and no reading first
  const order = ["none", "ok", "warn", "bad"], state = p => infos[Number(p.dataset.node)].state;
  Array.from(document.querySelectorAll("#map path[data-node]")).sort((p, q) => order.indexOf(state(p)) - order.indexOf(state(q))).forEach(p => {
    states.forEach(c => p.classList.toggle(c, state(p) === c));
    p.parentNode.append(p);
  });
  selectNode(hartSelected);
}

