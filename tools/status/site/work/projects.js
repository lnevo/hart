/* Shared by the Work page and the project pages: a project's timeline, its lanes table and small helpers.
   A project has the shape tools/status/work.py (and history.py for the earlier dashboards) writes. */
(function () {
'use strict';
const {esc,short,hm,ms,when}=Portal;
const REPO=Portal.REPO;
const prLink=n=>`<a href="${REPO}/pull/${n}"${Portal.out(REPO)}>#${n}</a>`;
const STATUS={running:'run',review:'run',ci:'run',remote:'run',merged:'good',done:'good',blocked:'warn',failed:'bad',queued:''};
const pill=s=>`<span class="pill ${STATUS[s]??''}">${esc(s)}</span>`;
const dur=m=>m<60?`${Math.round(m)} min`:m<48*60?`${(m/60).toFixed(1)} h`:`${Math.round(m/1440)} days`;
const exitCls=e=>e==null?'':(+e===0?'good':'bad');

// One project's timeline: a row per lane (bar from its first to its last event, running lanes to now), a top row of marks.
function timeline(p, nowMs){
  const evs=p.timeline; if(!evs.length) return '<p class="note">No events logged yet.</p>';
  const t0=ms(evs[0].at), t1=Math.max(p.status==='running'?nowMs:ms(evs[evs.length-1].at), t0+60e3);
  const L=150, R=16, W=1000, RH=26, TOP=34, H=TOP+Math.max(1,p.lanes.length)*RH+26, X=t=>L+(t-t0)/(t1-t0)*(W-L-R);
  let g='';
  const span=t1-t0, step=[5,15,30,60,180,360,720,1440,2880].map(m=>m*60e3).find(s=>span/s<=8)||span/6;
  for(let t=Math.ceil(t0/step)*step;t<=t1;t+=step){
    const d=new Date(t), lab=step>=864e5?`${short(d.toISOString().slice(0,10))}`:`${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
    g+=`<line class="grid" x1="${X(t)}" x2="${X(t)}" y1="${TOP-6}" y2="${H-20}" stroke-dasharray="2 4"/><text class="ax" x="${X(t)}" y="${H-6}" text-anchor="middle">${lab}</text>`;
  }
  // marks: merges, deploys, notes, project start and end
  evs.filter(e=>['merge','deploy','note','project','land'].includes(e.kind)).forEach(e=>{
    const x=X(ms(e.at)), bad=(e.kind==='deploy'||e.kind==='land')&&e.exit!=null&&+e.exit!==0, cls=bad?'bad':e.kind;
    const shape=e.kind==='merge'?`<path class="mk ${cls}" d="M${x},8 L${x+6},18 L${x-6},18 Z"/>`:e.kind==='deploy'?`<path class="mk ${cls}" d="M${x},6 L${x+6},13 L${x},20 L${x-6},13 Z"/>`:`<circle class="mk ${cls}" cx="${x}" cy="13" r="5"/>`;
    g+=`<g class="hit"><title>${esc(when(e.at.slice(0,16)))} · ${esc(e.kind)}${e.lane?' · '+esc(e.lane):''}: ${esc(e.text||'')}</title><rect x="${x-9}" y="2" width="18" height="22" fill="transparent"/>${shape}</g>`;
  });
  p.lanes.forEach((l,i)=>{
    const y=TOP+i*RH, a=X(ms(l.started||evs[0].at)), endT=['running','review','ci','remote','blocked','queued'].includes(l.status)&&p.status==='running'?nowMs:ms(l.updated||l.started), b=Math.max(a+6,X(endT));
    g+=`<text class="lbl" x="${L-10}" y="${y+15}" text-anchor="end">${esc((n=>n.length>18?n.slice(0,17)+'…':n)(String(l.name||l.id)))}</text>
      <g class="hit"><title>${esc(l.id)}${l.name?' '+esc(l.name):''} · ${esc(l.status)}: ${esc(l.text)}${l.prs.length?' · PR '+l.prs.map(n=>'#'+n).join(', '):''}${l.eta?' · ETA '+esc(l.eta):''}${l.blocker?' · '+esc(l.blocker):''} (${esc(when((l.started||'').slice(0,16)))} to ${esc(when((l.updated||'').slice(0,16)))})</title>
      <rect class="bar ${esc(l.status)}" x="${a}" y="${y+4}" width="${b-a}" height="16" rx="4"/></g>`;
  });
  return `<div class="tl"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(p.title)} timeline: ${p.lanes.length} lanes from ${esc(when(evs[0].at.slice(0,16)))}">${g}</svg></div>`;
}

function lanesTable(p){
  if(!p.lanes.length) return '';
  return `<details${p.status==='running'?' open':''}><summary>${p.lanes.length} lanes</summary><div class="tablewrap"><table><thead><tr><th>Lane</th><th>State</th><th>What</th><th>PRs</th><th>ETA</th><th>Updated</th></tr></thead><tbody>${
    p.lanes.map(l=>`<tr><td class="mono">${esc(l.id)}${l.name?`<br><span class="mute">${esc(l.name)}</span>`:''}</td><td>${pill(l.status)}</td><td>${esc(l.text)}${l.blocker?`<br><span class="mute">${esc(l.blocker)}</span>`:''}</td><td class="mono">${l.prs.map(prLink).join(' ')}</td><td class="mono">${esc(l.eta)}</td><td class="mono">${esc(hm(l.updated))}</td></tr>`).join('')}</tbody></table></div></details>`;
}


/** The link to a project's own page; `h` marks an earlier (claude.ai) dashboard. */
const projectLink=(p,h)=>`project.html?id=${encodeURIComponent(p.id)}${h?'&h=1':''}`;
window.Work={prLink,STATUS,pill,dur,exitCls,timeline,lanesTable,projectLink};
})();
