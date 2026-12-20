/* The Orbi mesh drawing, shared by the Network page (net/index.html) and the Signals page's Mesh tab (www/admin/signals/).
   Served from <portal>/shared/ next to portal.js, which it needs (Portal.live, esc, f1, when). It draws into elements the page
   passes in and takes its colours from CSS variables (--panel, --panel2, --line, --fg, --mute, --good, --warn, --bad, --bg,
   --accent, --f-head, --f-mono), so each page restyles it through its own tokens.
     HARTMesh.draw(D, {svg, list, when, cap, ST, WAN, pop})   D is netdata.json; ST(k) is a check's status, WAN the WAN box label,
                                                                pop(key) opens the client list for a node (HARTMesh.pop)
     HARTMesh.pop(D, key, {dlg, title, sub, body})            fills and opens the client list dialog */
(function(){
'use strict';
const {esc,f1,when}=Portal;
const satName=n=>n.replace('Orbi ','');
function draw(D,o){
  const {ST,WAN}=o;
  const n=D.now, N=D.mesh.nodes, live=D.mesh.label==='live', placed=N.reduce((a,x)=>a+(x.clients||0),0), un=D.mesh.unplaced;
  o.when.textContent=D.mesh.ts?`${live?'Live read':'Saved snapshot'} ${when(D.mesh.ts)} · ${N.length-1} satellites · ${placed} clients on named nodes${un?` + ${un} on a satellite the Orbi doesn't name`:''}`:'';
  const root=N.find(x=>x.parent==null); if(!root){o.svg.innerHTML='<p class="note">The Orbi returned no mesh.</p>';return}
  const has=nm=>N.some(q=>q.name===nm);
  // a satellite listed with no known parent (backhaul "Disconnected") hangs off the router on a red dashed link
  const par=x=>x.parent==null?null:has(x.parent)?x.parent:root.name;
  const kids=p=>N.filter(x=>x.parent!=null&&par(x)===p);
  // link color: the satellite's backhaul state plus the latest ping to it
  const linkCls=x=>Portal.live(x.loss>=100||(x.backhaul!=='Good'&&x.backhaul!=='—')?'bad':x.loss>0?'warn':x.loss==null?'idle':'good',n.ts);
  const color=c=>c==='idle'?'var(--mute)':`var(--${c})`;
  const keyNote=k=>k.key==='pi'?`${f1(n.pi_ms)} ms${n.jmri_up?' · JMRI':''}`:k.key==='mac'?'netmon':k.key==='mt300n'?'RPi-JMRI AP':'';
  const keyCls=k=>k.key==='pi'?ST('pi'):k.key==='mt300n'?ST('mt300n'):'idle';

  // SVG: one row per leaf, parents centered on their children
  const CW=290, NW=200, NH=96, CH=24, X0=24, ONTW=120;
  let row=0; const pos={};
  const place=x=>{const k=kids(x.name); if(!k.length){pos[x.name]=row++} else {k.forEach(place); const rs=k.map(c=>pos[c.name]); pos[x.name]=(Math.min(...rs)+Math.max(...rs))/2}};
  place(root);
  const maxChips=Math.max(1,...N.map(x=>(x.keys||[]).length)), RH=NH+maxChips*(CH+6)+46;
  // The train AP box goes right of the MT300N's node when that column is free there, else in its own row below the mesh
  const mtNode=N.find(x=>(x.keys||[]).some(k=>k.key==='mt300n')), apBelow=!!(D.train_ap&&mtNode&&kids(mtNode.name).length);
  const H=Math.max(row*RH+20,NH+80)+(apBelow?140:0), maxHop=Math.max(...N.map(x=>x.hops||0));
  const colX=h=>X0+ONTW+110+h*CW, nodeY=x=>20+pos[x.name]*RH;
  const W=colX(maxHop+1)+NW+10;
  const flow=(d,c)=>c==='bad'||c==='idle'?'':`<path class="flow" d="${d}" fill="none" stroke="var(--bg)" stroke-width="3"/>`;
  let edges='', boxes='';
  const ry=nodeY(root)+NH/2, wc=ST('inet'), wd=`M${X0+ONTW},${ry} L${colX(0)},${ry}`;
  boxes+=`<rect class="box" x="${X0}" y="${ry-34}" width="${ONTW}" height="68" rx="6"/><text class="nm" x="${X0+ONTW/2}" y="${ry-6}" text-anchor="middle">${esc(WAN)}</text><text class="sm" x="${X0+ONTW/2}" y="${ry+14}" text-anchor="middle">internet</text>`;
  edges+=`<path d="${wd}" stroke="${color(wc)}" stroke-width="3" fill="none"/>${flow(wd,wc)}
    <text class="el" x="${(X0+ONTW+colX(0))/2}" y="${ry-10}" text-anchor="middle" style="fill:var(--fg)">${esc(n.orbi_wan_link)}</text><text class="el" x="${(X0+ONTW+colX(0))/2}" y="${ry+20}" text-anchor="middle" style="fill:var(--mute)">${f1(n.inet_ms)} ms</text>`;
  N.forEach(x=>{
    const x0=colX(x.hops||0), y0=nodeY(x), isRoot=x===root;
    if(!isRoot){
      const orphan=!has(x.parent), p=N.find(q=>q.name===par(x)), px=colX(p.hops||0)+NW, py=nodeY(p)+NH/2, cy=y0+NH/2, c=orphan?'bad':linkCls(x), mx=(px+x0)/2;
      const d=`M${px},${py} C${mx},${py} ${mx},${cy} ${x0},${cy}`, ly=(py+cy)/2;
      edges+=`<path d="${d}" fill="none" stroke="${color(c)}" stroke-width="3"${orphan?' stroke-dasharray="4 6"':''}/>${orphan?'':flow(d,c)}
        <text class="el" x="${mx}" y="${ly-6}" text-anchor="middle" style="fill:var(--fg)">${esc(x.backhaul)}</text><text class="el" x="${mx}" y="${ly+14}" text-anchor="middle" style="fill:var(--mute)">${x.ms==null?'not pinged':f1(x.ms)+' ms'}${x.loss?' · '+x.loss+'% loss':''}</text>`;
    }
    const b=x.bands||{};
    boxes+=`<g data-pop="${esc(x.name)}" role="button" tabindex="0" aria-label="${esc(satName(x.name))}: list ${x.clients} clients"><title>${esc(x.name)}: ${x.clients} clients. Click for the list.</title><rect class="box" x="${x0}" y="${y0}" width="${NW}" height="${NH}" rx="6"/>
      <text class="nm" x="${x0+14}" y="${y0+24}">${esc(satName(x.name))}</text><text class="sm" x="${x0+NW-14}" y="${y0+24}" text-anchor="end">${esc(x.ip)}</text>
      <text class="big" x="${x0+14}" y="${y0+60}">${x.clients??'—'}</text><text class="sm" x="${x0+14+String(x.clients??'—').length*15+6}" y="${y0+60}">clients</text>
      <text class="sm" x="${x0+14}" y="${y0+82}">${[['5G',b['5G']],['2.4G',b['2.4G']],['wired',b.wired],['IoT',b.guest]].filter(v=>v[1]).map(v=>v[0]+' '+v[1]).join(' · ')}</text></g>`;
    (x.keys||[]).forEach((k,i)=>{
      const cy=y0+NH+14+i*(CH+6), cx=x0+18, note=keyNote(k), text=`${k.label} ${k.how}${note?' · '+note:''}`, cw=Math.max(NW-18,text.length*6.8+26);
      boxes+=`<line x1="${x0+8}" y1="${y0+NH}" x2="${x0+8}" y2="${cy+CH/2}" stroke="var(--line)" stroke-width="1.5" ${k.how==='wired'?'':'stroke-dasharray="3 3"'}/><line x1="${x0+8}" y1="${cy+CH/2}" x2="${cx}" y2="${cy+CH/2}" stroke="var(--line)" stroke-width="1.5"/>
        <rect class="chipbg" x="${cx}" y="${cy}" width="${cw}" height="${CH}" rx="12" stroke="${color(keyCls(k))}"/><text class="chipt" x="${cx+12}" y="${cy+16}">${esc(k.label)} <tspan style="fill:var(--mute)">${esc(k.how)}${note?' · '+esc(note):''}</tspan></text>`;
      if(k.key==='mt300n'&&D.train_ap){
        const mc=ST('mt300n'), A=D.train_ap, tx=apBelow?cx:colX((x.hops||0)+1), ty=apBelow?20+row*RH:cy-20;
        const d=apBelow?`M${cx+40},${cy+CH} L${cx+40},${ty}`:`M${cx+cw},${cy+CH/2} L${tx},${cy+CH/2}`;
        const lx=apBelow?cx+50:(cx+cw+tx)/2, ly=apBelow?(cy+CH+ty)/2+4:cy+CH/2-8, la=apBelow?'start':'middle';
        const MR=(D.radios||[]).filter(r=>r.owner==='MT3000'), radioTxt=MR.length?MR.map(r=>`ch${r.channel} ${r.band==='5'?'5G':'2.4G'}`).join(' + '):A.radio;
        const piC=((D.train_clients||{}).clients||[]).find(c=>c.name==='RPi-JMRI'), piBand=piC&&/5 GHz/.test(piC.band)?'5G':piC&&/2.4 GHz/.test(piC.band)?'2.4G':'Wi-Fi';
        const piIn=String(n.pi_ap||'').includes('RPi-JMRI'), pn=keyNote({key:'pi'}), TC=D.train_clients, tcount=TC&&TC.label==='live'?TC.clients.length:'?';
        boxes+=`<path d="${d}" stroke="${color(mc)}" stroke-width="3" fill="none"/>${flow(d,mc)}<text class="el" x="${lx}" y="${ly}" text-anchor="${la}" style="fill:var(--mute)">${n.mt300n_ms==null?'not pinged':f1(n.mt300n_ms)+' ms'}</text>
          <g data-pop="train" role="button" tabindex="0" aria-label="${esc(A.ssid)}: list ${tcount} client${tcount===1?'':'s'}"><title>${esc(A.ssid)} (${esc(A.subnet)}): ${tcount} client${tcount===1?'':'s'}. Click for the list.</title>
          <rect class="box" x="${tx}" y="${ty}" width="${NW}" height="66" rx="6"/><text class="nm" x="${tx+14}" y="${ty+24}">${esc(A.ssid)}</text><text class="sm" x="${tx+NW-14}" y="${ty+24}" text-anchor="end">${tcount} client${tcount===1?'':'s'}</text>
          <text class="sm" x="${tx+14}" y="${ty+42}">${esc(radioTxt)}</text><text class="sm" x="${tx+14}" y="${ty+58}">${esc(A.serves)}</text></g>`;
        if(piIn){
          const py=ty+66+10, pw=Math.max(NW-18,('RPi-JMRI.local '+piBand+' · '+pn).length*6.8+26);
          boxes+=`<line x1="${tx+8}" y1="${ty+66}" x2="${tx+8}" y2="${py+CH/2}" stroke="var(--line)" stroke-width="1.5" stroke-dasharray="3 3"/><line x1="${tx+8}" y1="${py+CH/2}" x2="${tx+18}" y2="${py+CH/2}" stroke="var(--line)" stroke-width="1.5"/>
            <rect class="chipbg" x="${tx+18}" y="${py}" width="${pw}" height="${CH}" rx="12" stroke="${color(ST('pi'))}"/><text class="chipt" x="${tx+30}" y="${py+16}">RPi-JMRI.local <tspan style="fill:var(--mute)">${piBand} · ${esc(pn)}</tspan></text>`;
        }
      }
    });
  });
  o.svg.innerHTML=`<svg class="mesh" viewBox="0 0 ${W} ${H}" role="img" aria-label="Orbi mesh: ${esc(WAN)} to the router, then ${N.length-1} satellites; each link colored by its backhaul state and latest ping">${edges}${boxes}</svg>`;
  // phone list: the same nodes, indented by hop
  const order=[]; const walk=p=>kids(p).forEach(x=>{order.push(x);walk(x.name)}); order.push(root); walk(root.name);
  o.list.innerHTML=order.map(x=>`<div data-pop="${esc(x.name)}" role="button" tabindex="0" class="node hop${x.hops||0} ${x===root?ST('orbi'):linkCls(x)}"><span class="n">${esc(satName(x.name))}</span><span class="r">${x.ms==null?'—':f1(x.ms)+' ms'}</span>
    <span class="m">${esc(x.ip)} · ${x.clients??'—'} clients${x===root?' · WAN '+esc(n.orbi_wan_link):' · backhaul '+esc(x.backhaul)}${(x.keys||[]).length?' · '+x.keys.map(k=>esc(k.label)).join(', '):''}</span></div>`).join('')+
    (un?`<p class="note">${un} more clients on a satellite the Orbi doesn't name.</p>`:'');
  const sw=(c,d)=>`<span><svg width="22" height="10" aria-hidden="true" style="vertical-align:0;margin-right:6px"><line x1="1" y1="5" x2="21" y2="5" stroke="${c}" stroke-width="3"${d?' stroke-dasharray="3 3"':''}/></svg>`;
  o.cap.innerHTML=[sw('var(--good)')+'backhaul Good</span>',sw('var(--warn)')+'some loss</span>',sw('var(--bad)')+'degraded or down</span>',sw('var(--mute)')+'no reading</span>',
    sw('var(--line)',1)+'Wi-Fi</span>',sw('var(--line)')+'wired</span>','<span>Click a box for its clients</span>'].join('');
  const open=o.pop;
  [o.svg,o.list].forEach(el=>{
    el.onclick=e=>{const g=e.target.closest('[data-pop]'); if(g) open(g.dataset.pop)};
    el.onkeydown=e=>{const g=e.target.closest('[data-pop]'); if(g&&(e.key==='Enter'||e.key===' ')){e.preventDefault(); open(g.dataset.pop)}};});
}

// Client list popup for one node (an Orbi node by name, or "train" for the MT300N's RPi-JMRI AP)
function pop(D,key,o){
  const dlg=o.dlg, train=key==='train', TC=D.train_clients||{label:'none',clients:[]};
  const node=train?null:D.mesh.nodes.find(x=>x.name===key); if(!train&&!node) return;
  const list=train?TC.clients:(node.devices||[]);
  const when_=train?(TC.label==='live'?`read from the MT3000 when the page data was built (${when(D.generated)})`:`couldn't read the MT3000: ${TC.label}`)
    :`${D.mesh.label==='live'?'live read':'saved snapshot'} ${when(D.mesh.ts)}`;
  o.title.textContent=train?(D.train_ap?D.train_ap.ssid:'Train Wi-Fi'):satName(node.name);
  o.sub.textContent=`${list.length} client${list.length===1?'':'s'} · ${when_}`;
  o.body.innerHTML=list.length?`<table><thead><tr><th>Name</th><th>IP</th><th>${train?'Signal':'Band'}</th></tr></thead><tbody>${
    list.map(c=>`<tr><td>${esc(c.name)}</td><td class="mono">${esc(c.ip||'—')}</td><td class="mono">${esc((c.band||'—').replace(' Guest',' · IoT'))}</td></tr>`).join('')}</tbody></table>`
    :`<p class="note">${train&&TC.label!=='live'?'No list: the MT3000 did not answer.':'No clients listed.'}</p>`;
  dlg.showModal();
}

window.HARTMesh={draw,pop,satName};
})();
