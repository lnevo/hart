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


// The chronology (the wave dashboards' timeline, owner 2026-11-30): one dot per lane on one time axis. A filled dot
// is done or merged, at the time it finished; a hollow dot is planned, at its ETA; the dashed line marks now.
// Labels stack on five levels above the axis, each on a leader line; one that finds no room keeps only its dot.
const DONE=['done','merged'];
/** An ETA "HH:MM" as a time: the day of `ref` (now, or the run's start), the next day when over an hour before `from`. */
function etaAt(hhmm, ref, from){
  const m=/^(\d{1,2}):(\d{2})$/.exec(String(hhmm||'').trim()); if(!m) return null;
  const d=new Date(ref); d.setHours(+m[1],+m[2],0,0); let t=d.getTime();
  if(t<from-3600e3) t+=864e5;
  return t;
}
/** A dot's label: the lane's short name, else its id, at most 14 characters. */
const label=l=>{const s=String(l.short||l.id||l.name||'');return s.length>14?s.slice(0,13)+'…':s};
function chronology(p, nowMs, want='all'){
  const live=p.status==='running', start=ms(p.timeline[0]?.at||p.started||new Date(nowMs).toISOString());
  const pts=p.lanes.map(l=>{
    const done=DONE.includes(l.status);
    const t=done?(l.updated?ms(l.updated):null):(etaAt(l.eta, live?nowMs:start, start)??(l.updated?ms(l.updated):null));
    return t==null?null:{l,t,done,eta:!done&&!!l.eta};
  }).filter(Boolean).filter(q=>want==='all'||(want==='done'?q.done:!q.done)).sort((a,b)=>a.t-b.t);
  if(!pts.length) return `<p class="note">${p.lanes.length?'Nothing to show for this filter.':'No lanes yet.'}</p>`;
  const W=1000, levels=5, lh=17, top=8, axisY=top+(levels+1)*lh+10, H=axisY+28, cw=6.6;
  const ref=live?nowMs:null, lo=Math.min(ref??Infinity, pts[0].t)-10*60e3, hi=Math.max(ref??-Infinity, pts[pts.length-1].t)+15*60e3;
  const X=t=>28+(t-lo)/(hi-lo)*(W-56), fmt=t=>{const d=new Date(t);return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')};
  let g='';
  const span=hi-lo, step=[15,30,60,120,180,360,720].map(m=>m*60e3).find(s=>span/s<=10)||864e5;
  for(let t=Math.ceil(lo/step)*step;t<=hi;t+=step){const d=new Date(t), mid=d.getHours()===0&&d.getMinutes()===0;
    g+=`<line class="axtick" x1="${X(t)}" x2="${X(t)}" y1="${axisY}" y2="${axisY+5}"/><text class="ax" x="${X(t)}" y="${axisY+18}" text-anchor="middle">${mid?esc(short(new Date(t-new Date(t).getTimezoneOffset()*60e3).toISOString().slice(0,10))):fmt(t)}</text>`;}
  for(let d=new Date(lo);d.getTime()<=hi;d.setDate(d.getDate()+1)){d.setHours(0,0,0,0);const t=d.getTime();if(t<=lo)continue;
    g+=`<line class="midnight" x1="${X(t)}" x2="${X(t)}" y1="${top}" y2="${axisY+4}"><title>midnight</title></line>`;}
  g+=`<line class="axline" x1="28" x2="${W-28}" y1="${axisY}" y2="${axisY}"/>`;
  const used=Array.from({length:levels+1},()=>[]), free=(lv,a,b)=>used[lv].every(([u,v])=>b<u||a>v);
  if(ref!=null){
    g+=`<rect class="past" x="${X(lo)}" y="${axisY-3}" width="${Math.max(0,X(ref)-X(lo))}" height="3"/>`;
    g+=`<line class="now" x1="${X(ref)}" x2="${X(ref)}" y1="${top}" y2="${axisY+4}"/>`;
    const txt='now '+fmt(ref), nw=txt.length*cw, nx=Math.min(X(ref)+4, W-nw-2);
    g+=`<text class="nowlbl" x="${nx}" y="${top+10}">${txt}</text>`; used[0].push([nx-2,nx+nw+2]);
  }
  pts.forEach(q=>{
    const px=X(q.t), name=label(q.l), w=name.length*cw;
    let lx=Math.min(px+4, W-w-2), lv=1;
    while(lv<levels&&!free(lv,lx-3,lx+w+3)) lv++;
    const fits=free(lv,lx-3,lx+w+3); if(fits) used[lv].push([lx-3,lx+w+3]);
    const y=top+10+lv*lh, bad=['blocked','failed'].includes(q.l.status);
    g+=`<g class="hit"><title>${esc(q.l.name||q.l.id)} · ${esc(q.l.status)}${q.l.prs.length?' · '+q.l.prs.map(n=>'#'+n).join(', '):''} · ${q.done?'done':q.eta?'ETA':'changed'} ${fmt(q.t)}${q.l.blocker?' · '+esc(q.l.blocker):''}</title>
      ${fits?`<line class="lead" x1="${px}" x2="${px}" y1="${y+3}" y2="${axisY}"/><text class="clbl" x="${lx}" y="${y}">${esc(name)}</text>`:''}
      <circle class="cdot${q.done?' done':''}${bad?' bad':''}" cx="${px}" cy="${axisY}" r="5"/></g>`;
  });
  const nd=pts.filter(q=>q.done).length;
  return `<svg class="chron" viewBox="0 0 ${W} ${H}" role="img" aria-label="Chronology from ${fmt(lo)} to ${fmt(hi)}: ${nd} lanes done, ${pts.length-nd} planned">${g}</svg>`;
}
/** Chips (All, Done, Planned) and the chronology in `el`; the choice is kept per page while it reloads. */
let CHRON_WANT='all';
function chronologyBlock(el, p, nowMs){
  el.innerHTML=`<div class="chips" role="group" aria-label="Show on the chronology">${[['all','All'],['done','Done'],['planned','Planned']].map(([k,t])=>`<button type="button" class="chip" data-w="${k}" aria-pressed="${k===CHRON_WANT}">${t}</button>`).join('')}</div>
    <div class="tl">${chronology(p,nowMs,CHRON_WANT)}</div><p class="note">● done · ○ ETA · ┆ now</p>`;
  el.querySelectorAll('.chip').forEach(b=>b.onclick=()=>{CHRON_WANT=b.dataset.w;chronologyBlock(el,p,nowMs)});
}

/** A project's lanes as a table: lane (with its name), state, what it is doing (with any blocker), PRs, ETA, last change. */
function lanesTable(p){
  if(!p.lanes.length) return '';
  return `<div class="tablewrap"><table><thead><tr><th>Lane</th><th>State</th><th>What</th><th>PRs</th><th>ETA</th><th>Updated</th></tr></thead><tbody>${
    p.lanes.map(l=>`<tr><td class="mono">${esc(l.id)}${l.name?`<br><span class="mute">${esc(l.name)}</span>`:''}</td><td>${pill(l.status)}</td><td>${esc(l.text)}${l.blocker?`<br><span class="mute">${esc(l.blocker)}</span>`:''}</td><td class="mono">${l.prs.map(prLink).join(' ')}</td><td class="mono">${esc(l.eta)}</td><td class="mono">${esc(hm(l.updated))}</td></tr>`).join('')}</tbody></table></div>`;
}

/** One project's numbers, built once for every place that shows them: start and end times, duration (min),
    lanes and lanes done, merges. `built` is the data's build time (a running project ends now). */
function runSummary(p, built){
  const a=p.timeline[0]?.at||p.started||built, z=p.status==='running'?built:(p.ended||p.timeline[p.timeline.length-1]?.at||a);
  return {a, z, min:(ms(z)-ms(a))/60000, lanes:p.lanes.length, done:p.lanes.filter(l=>DONE.includes(l.status)).length,
    merges:p.timeline.filter(e=>e.kind==='merge').length};
}

/** The link to a project's own page; `h` marks an earlier (claude.ai) dashboard. */
const projectLink=(p,h)=>`project.html?id=${encodeURIComponent(p.id)}${h?'&h=1':''}`;
window.Work={prLink,STATUS,pill,dur,exitCls,projectLink,chronology,chronologyBlock,runSummary,lanesTable};
})();
