/* Network timetable layout for the GM page's Signal supervisor box (www/admin/index.html).
   stops(data, clock) turns netdata.json (mesh.nodes, train_ap, train_clients, now) into the stop tree; layout(tree) orders
   the rows and picks a lane for each, following the seven rules in the approved design (Railroad org/jobs/hq-mesh-branch/notes.md):
   deepest path on the left rail, satellites in mesh order (a satellite's own satellites right after it), devices on their host's line, fewest lanes, then the smallest and most even row gaps.
   It is pure: same tree in, same rows out, whatever the input order or readings. Drawing stays in index.html.
   The search tries at most BUDGET row orders, in a fixed order, and keeps the best; a larger mesh gets the best of those, so the
   page never stalls. Today's mesh (four nodes) is searched in full.
   Tested by www/scripts/tests/admin_timetable_layout_test.js. */
(function (root) {
  "use strict";
  // Megabytes as MB under 1 GB (whole numbers) and GB from 1 GB (two decimals, 1024 MB to the GB, as the Usage today card does).
  function size(mb) { return mb >= 1024 ? (mb / 1024).toFixed(2) + " GB" : Math.round(mb) + " MB"; }
  function usage(now) {
    var ok = function (v) { return typeof v === "number" && Number.isFinite(v) && v >= 0; };
    return ok(now.today_down_mb) && ok(now.today_up_mb) ? size(now.today_down_mb) + " down \u00b7 " + size(now.today_up_mb) + " up" : "not recorded";
  }
  // Stop tree from the status data. Returns null when the mesh holds no nodes.
  function stops(d, clock) {
    var nodes = d && d.mesh && Array.isArray(d.mesh.nodes) ? d.mesh.nodes.filter(function (x) { return x && typeof x === "object" && typeof x.name === "string"; }) : [];
    if (!nodes.length) return null;
    var now = d.now && typeof d.now === "object" ? d.now : {};
    var ts = typeof now.ts === "string" ? Date.parse(now.ts) : NaN;
    var old = Number.isNaN(ts) || clock - ts > 15 * 60 * 1000;
    var state = function (k) { return old || !now.status || !now.status[k] ? "idle" : now.status[k]; };
    var link = function (x) { return old ? "idle" : (x.loss >= 100 || (x.backhaul && x.backhaul !== "Good" && x.backhaul !== "—")) ? "bad" : x.loss > 0 ? "warn" : "good"; };
    var cl = function (x) { return typeof x.clients === "number" ? x.clients : 0; };
    var clients = function (n) { return n + (n === 1 ? " client" : " clients"); };
    var ms = function (v) { return typeof v === "number" && Number.isFinite(v) ? Math.round(v * 10) / 10 + " ms" : ""; };
    // IP addresses never reach the page.
    var txt = function (v) { return typeof v === "string" || typeof v === "number" ? String(v).replace(/\b\d{1,3}(?:\.\d{1,3}){3}\b/g, "[hidden]") : ""; };
    var stop = function (name, status, mid, end) { return { name: name, status: status, mid: mid, end: end, children: [], devices: [] }; };
    var inet = stop("Internet", state("inet"), ms(now.inet_ms), now.wan_ok === true ? "up" : now.wan_ok === false ? "down" : "");
    var rootNode = nodes.find(function (x) { return x.parent == null; }) || nodes[0];
    var map = new Map(), gateway = null;
    nodes.forEach(function (x) {
      var n = stop(txt(x.name), x === rootNode ? "good" : link(x), clients(cl(x)),
        x === rootNode ? "router" : [txt(x.backhaul), ms(x.ms)].filter(Boolean).join(" · "));
      map.set(x.name, n);
      (Array.isArray(x.keys) ? x.keys : []).forEach(function (k) {
        if (!k) return;
        if (k.key === "mt300n") gateway = n;
        else n.devices.push(Object.assign(stop(txt(k.label), "idle", txt(k.how), ""), { key: txt(k.key) }));
      });
    });
    // Bandwidth used today, the reading the Signals page's Usage today card shows (now.today_down_mb and today_up_mb), as a row under Internet.
    inet.devices.push(stop("Used today", "idle", usage(now), ""));
    inet.children.push(map.get(rootNode.name));
    nodes.forEach(function (x) { if (x !== rootNode && map.get(x.parent)) map.get(x.parent).children.push(map.get(x.name)); });
    var ap = d.train_ap && typeof d.train_ap === "object" ? d.train_ap : null;
    if (ap) {
      var tc = d.train_clients || {};
      var count = tc.label === "live" && Array.isArray(tc.clients) ? tc.clients.length : "?";
      var train = stop("MT3000", state("mt300n"), clients(count), txt(ap.radio));
      train.radio = true;
      (gateway || map.get(rootNode.name)).children.push(train);
      if (String(now.pi_ap || "").includes("RPi-JMRI")) train.children.push(stop("RPi-JMRI", state("pi"), ms(now.pi_ms),
        now.jmri_up === true ? "JMRI running" : now.jmri_up === false ? "JMRI down" : ""));
    }
    return { tree: inet, old: old };
  }

// All ranking and routing state belongs to this call. Input order and readings
// are deliberately absent from the comparison keys.
const BUDGET=4000;
function layout(input,budget=BUDGET){
  const names=new Intl.Collator('en',{numeric:true});
  const compare=(a,b)=>names.compare(a.name,b.name) ||
    (a.name<b.name?-1:a.name>b.name?1:0) || names.compare(a.key||'',b.key||'');
  const groups=[];
  let train=[];
  function copy(source,parent){
    const {children,devices,...fields}=source;
    const row={...fields,parent};
    const kids=children.slice().sort(compare).map(child=>copy(child,row));
    if(devices.length)groups.push(devices.slice().sort(compare).map(d=>({
      name:d.name,status:d.status,mid:d.mid,end:d.end,parent:row,sub:true
    })));
    if(row.radio)train=[row,...kids.map(k=>k.row)];
    kids.sort((a,b)=>b.depth-a.depth || Number(!!b.row.radio)-Number(!!a.row.radio) || compare(a.row,b.row));
    return {row,kids,depth:1+(kids[0]?.depth||0)};
  }
  const root=copy(input,null),router=root.kids[0].row;
  // Satellites run down the mesh: a satellite's own satellites follow it, deepest branch first, then by name.
  const satellites=[];
  (function walk({kids}){kids.forEach(k=>{if(k.row.radio)return;satellites.push(k.row);walk(k);});})(root.kids[0]);
  groups.sort((a,b)=>compare(a[0].parent,b[0].parent));
  // Internet's own row (bandwidth used) sits right below it.
  const top=groups.find(g=>g[0].parent===root.row)||[];
  const fixed=[root.row,...top,router,...satellites];
  const direct=groups.find(g=>g[0].parent===router)||[];
  const queues=groups.filter(g=>g!==direct && g!==top);
  const prefix=fixed.concat(direct);
  const position=new Map(prefix.concat(train).map((r,i)=>[r,i]));
  const lines=[];
  function branch(origin,stops=[]){
    const line={origin,stops};
    lines.push(line);
    return line;
  }
  const trunk=branch(null);
  const choices=[];
  const routesByRow=new Map();
  function prepare({row,kids},main){
    const devices=groups.find(g=>g[0].parent===row)||[];
    const ap=kids.find(k=>k.row.radio);
    // Devices can precede the train on their host's track. Never route
    // them through a different satellite just to fill a gap.
    const routes=kids.map(k=>({kid:k,devices:k===ap||(!row.parent&&k===kids[0])?devices:[]}));
    if(devices.length && !ap && routes.every(r=>!r.devices.length))routes.push({devices});
    if(!main && routes.length>1)choices.push(routes);
    kids.forEach((k,i)=>prepare(k,main && i===0));
    routesByRow.set(row,routes);
  }
  prepare(root,true);
  function trace(row,line){
    line.stops.push(row);
    const routes=routesByRow.get(row);
    for(const route of routes){
      const next=route.kid?.row;
      const forward=!next || position.get(next)>position.get(row);
      const track=route===routes[routes.straight||0] && forward?line:branch(row);
      track.stops.push(...route.devices);
      if(next)trace(next,track);
    }
  }
  // Intervals include the turnout row. A fork cannot pass through a
  // live vertical, and a lane is free only after its last stop.
  function conflicts(a,b){
    if(a.lane===b.lane)return a.lo<=b.hi && b.lo<=a.hi;
    function cuts(f,v){
      return f.origin && f.origin.lane<v.lane && v.lane<f.lane &&
        v.lo<=f.start && f.start<=v.hi &&
        !(v.origin===f.origin && v.start===f.start);
    }
    return cuts(a,b)||cuts(b,a);
  }
  function route(rows){
    const index=new Map(rows.map((r,i)=>[r,i]));
    for(const l of lines){
      l.stops.sort((a,b)=>index.get(a)-index.get(b));
      l.start=index.get(l.origin??l.stops[0]);
      l.first=index.get(l.stops[0]);
      l.lo=Math.min(l.start,l.first);
      l.hi=l===trunk?rows.length-1:Math.max(l.start,index.get(l.stops.at(-1)));
      const points=(l.origin?[l.origin]:[]).concat(l.stops).map(r=>index.get(r));
      l.gaps=points.slice(1).map((p,i)=>Math.abs(p-points[i]));
    }
    // Place parent lines before their branches, later first stops inside.
    const order=[trunk],pending=lines.slice(1);
    while(pending.length){
      const ready=pending.filter(l=>order.some(p=>p.stops.includes(l.origin)));
      ready.sort((a,b)=>a.start-b.start || b.first-a.first);
      order.push(ready[0]);
      pending.splice(pending.indexOf(ready[0]),1);
    }
    function place(i,limit){
      if(i===order.length)return true;
      const l=order[i];
      for(let x=l.origin?l.origin.lane+1:0;x<limit;x++){
        l.lane=x;
        if(order.slice(0,i).some(other=>conflicts(l,other)))continue;
        for(const r of l.stops)r.lane=x;
        if(place(i+1,limit))return true;
        if(!l.origin)break;
      }
      return false;
    }
    const peak=Math.max(...rows.map((_,i)=>lines.filter(l=>l.lo<=i && i<=l.hi).length));
    for(let count=peak;count<=lines.length;count++){
      if(place(0,count))return count;
    }
    return Infinity;
  }
  let best;
  let spent=0;
  const exhausted=()=>spent>=budget && !!best;
  function evaluate(rows){
    spent++;
    const count=route(rows);
    if(!Number.isFinite(count))return;
    const gaps=lines.flatMap(l=>l.gaps);
    const variance=lines.reduce((sum,{gaps:g})=>{
      const mean=g.reduce((a,b)=>a+b,0)/Math.max(1,g.length);
      return sum+g.reduce((s,x)=>s+(x-mean)**2,0);
    },0);
    const score=[count,Math.max(...gaps),gaps.reduce((s,x)=>s+x*x,0),variance];
    const diff=best && score.findIndex((x,i)=>x!==best.score[i]);
    if(best && (diff<0 || score[diff]>best.score[diff]))return;
    const crossings=[];
    lines.forEach((l,i)=>lines.slice(0,i).forEach(p=>{
      if(conflicts(l,p))crossings.push([l.lane,p.lane]);
    }));
    best={score,rows,lane:count-1,crossings,lanes:rows.map(r=>r.lane),
      lines:lines.map(l=>({lane:l.lane,gaps:l.gaps,first:l.stops[0].name}))
        .sort((a,b)=>a.lane-b.lane)};
  }
  // Only interleave different hosts. Permuting a single host's labels
  // cannot improve the distance between its dots.
  const used=queues.map(()=>0);
  function weave(){
    let done=true;
    queues.forEach((q,i)=>{
      if(exhausted() || used[i]===q.length)return;
      done=false;
      prefix.push(q[used[i]++]);
      weave();
      prefix.pop();
      used[i]--;
    });
    if(done && !exhausted())evaluate(prefix.concat(train));
  }
  function choose(i){
    if(i===choices.length){
      lines.length=1;
      trunk.stops=[];
      trace(root.row,trunk);
      weave();
      return;
    }
    const routes=choices[i];
    for(let j=0;j<routes.length && !exhausted();j++){
      routes.straight=j;
      choose(i+1);
    }
  }
  choose(0);
  if(!best)throw Error('No planar lane assignment');
  best.rows.forEach((r,i)=>r.lane=best.lanes[i]);
  return best;
}
  // x of each row's dot (rows carry lane, y and parent). A branch is one straight line from its parent's dot, so a satellite on its
  // parent's lane (a satellite behind a satellite, or a device on a satellite) continues the parent's own line at the same angle. Returns the widest x.
  function columns(rows, pitch) {
    var wide = 0, column = new Map();
    rows.forEach(function (r) { r.x = 6 + r.lane * pitch; });
    // satellites that hang off the same stop, each on a lane of its own, share the widest of those columns
    rows.forEach(function (r) {
      var p = r.parent;
      if (p && !r.sub && !r.radio && !p.radio && r.lane !== p.lane) column.set(p, Math.max(column.get(p) || 0, r.x));
    });
    rows.forEach(function (r) {
      var p = r.parent, pp = p && p.parent;
      if (p && column.has(p) && !r.sub && !r.radio && !p.radio && r.lane !== p.lane) r.x = column.get(p);
      if (pp && !p.radio && !r.radio && r.lane === p.lane && p.lane !== pp.lane) r.x = p.x + (p.x - pp.x) * (r.y - p.y) / (p.y - pp.y);
      wide = Math.max(wide, r.x);
    });
    return wide;
  }
  var api = { stops: stops, layout: layout, columns: columns };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.HartTimetable = api;
})(typeof self !== "undefined" ? self : this);
