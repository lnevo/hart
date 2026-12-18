/* Shared by the Work page and the project pages: a project's timeline, its lanes table and small helpers.
   A project has the shape factory/status/work.py (and history.py for the earlier dashboards) writes. */
(function () {
'use strict';
const {esc,short,hm,ms,when}=Portal;
const REPO=Portal.REPO;
/** A PR link; only a positive integer renders (event fields are data from anywhere), and it is escaped anyway. */
const prLink=n=>{const k=Number(n); if(!Number.isInteger(k)||k<=0) return '';
  return REPO?`<a href="${esc(REPO)}/pull/${esc(k)}"${Portal.out(REPO)}>#${esc(k)}</a>`:`#${esc(k)}`;};
const STATUS={running:'run',review:'run',ci:'run',remote:'run',merged:'good',done:'good',blocked:'warn',failed:'bad',queued:'',closed:'closed',paused:'closed'};
const pill=s=>`<span class="pill ${STATUS[s]??''}">${esc(s)}</span>`;
const dur=m=>m<60?`${Math.round(m)} min`:m<48*60?`${(m/60).toFixed(1)} h`:`${Math.round(m/1440)} days`;
const exitCls=e=>e==null?'':(+e===0?'good':'bad');


// The chronology (the wave dashboards' timeline, owner 2026-11-30): one dot per lane on one time axis. A filled dot
// is done or merged, at the time it finished; a hollow dot is planned, at its ETA; the dashed line marks now.
// Labels stack on five levels above the axis, each on a leader line; one that finds no room keeps only its dot.
// A project can run for a day or more with idle hours between waves: any gap of more than GAP with no dot (and not
// spanning now) is cut out of the axis and drawn as a break that names its length, so a long run never squeezes
// its lanes into a few pixels (2026-12-01).
const DONE=['done','merged'], GAP=90*60e3, BREAK=34;
/** An ETA as a time, for data without `eta_at` (the earlier dashboards, or a work.json older than the page), by
    work.py's eta_at rule: "HH:MM" is its first time no earlier than an hour before `from`, when the ETA was given
    (23:50 given at 00:05 is the day before, 15 minutes late); "Thu 14:00" the first such weekday and time by the same
    rule; "YYYY-MM-DD HH:MM" that time. This keeps the page right when the data lags. */
const DAYS=['sunday','monday','tuesday','wednesday','thursday','friday','saturday'];
function etaAt(eta, from){
  const s=String(eta||'').trim(), d=/^(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):?(\d{2})$/.exec(s);
  if(d) return new Date(+d[1],+d[2]-1,+d[3],+d[4],+d[5]).getTime();
  const m=/^(?:([A-Za-z]+)\s+)?(\d{1,2}):?(\d{2})$/.exec(s); if(!m||+m[2]>23||+m[3]>59||from==null||isNaN(from)) return null;
  const start=from-3600e3, t=new Date(start); t.setHours(+m[2],+m[3],0,0);
  if(m[1]){const w=m[1].toLowerCase(), day=DAYS.findIndex(n=>w===n||w===n.slice(0,3)); if(day<0) return null;
    t.setDate(t.getDate()+(day-t.getDay()+7)%7); if(t.getTime()<start) t.setDate(t.getDate()+7);}
  else if(t.getTime()<start) t.setDate(t.getDate()+1);
  return t.getTime();
}
/** When lane `l`'s ETA was given: its last note with an ETA, else its last change, else the run's start. */
function etaGiven(p, l, start){
  const n=p.timeline.filter(e=>e.kind==='note'&&e.lane===l.id&&e.eta).pop();
  return n?ms(n.at):(l.updated?ms(l.updated):start);
}
/** A dot's label: the lane's short name, else its id, at most 14 characters. */
const label=l=>{const s=String(l.short||l.id||l.name||'');return s.length>14?s.slice(0,13)+'…':s};
/** The axis for times `ts` (sorted) from x0 to x1 px: runs of time joined where no gap exceeds GAP, the rest cut out.
    Each run is padded 10 min before and 15 after; a break's a..b is the real gap, from the last time before it to the
    first after it. Breaks are BREAK px wide, narrower when there are many, so they take at most 30% of the axis.
    Returns {X, segs:[[a,b]...], breaks:[{a,b,x}], k, brk}; X maps a time inside a run to its pixel. */
function axis(ts, x0, x1){
  const raw=[];
  ts.forEach(t=>{const s=raw[raw.length-1]; if(s&&t-s[1]<=GAP) s[1]=Math.max(s[1],t); else raw.push([t,t]);});
  const segs=raw.map(([a,b])=>[a-10*60e3,b+15*60e3]);   // runs over GAP apart: padded, they never overlap
  const brk=Math.min(BREAK,(x1-x0)*0.3/Math.max(1,segs.length-1));
  const live=segs.reduce((n,[a,b])=>n+b-a,0), k=(x1-x0-brk*(segs.length-1))/live, starts=[];
  let x=x0; segs.forEach(([a,b])=>{starts.push(x); x+=(b-a)*k+brk;});
  const X=t=>{let i=segs.findIndex(([,b])=>t<=b); if(i<0) i=segs.length-1;
    return starts[i]+(Math.max(segs[i][0],Math.min(t,segs[i][1]))-segs[i][0])*k;};
  const breaks=raw.slice(1).map(([a],i)=>({a:raw[i][1],b:a,x:starts[i+1]-brk/2}));
  return {X,segs,breaks,k,brk};
}
function chronology(p, nowMs, want='all'){
  const live=p.status==='running', start=ms(p.timeline[0]?.at||p.started||new Date(nowMs).toISOString());
  const pts=p.lanes.map(l=>{
    const done=DONE.includes(l.status);
    const t=done?(l.updated?ms(l.updated):null):((l.eta_at?ms(l.eta_at):etaAt(l.eta, etaGiven(p,l,start)))??(l.updated?ms(l.updated):null));
    return t==null?null:{l,t,done,eta:!done&&!!l.eta};
  }).filter(Boolean).filter(q=>want==='all'||(want==='done'?q.done:!q.done)).sort((a,b)=>a.t-b.t);
  if(!pts.length) return `<p class="note">${p.lanes.length?'Nothing to show for this filter.':'No lanes yet.'}</p>`;
  const W=1000, levels=5, lh=17, top=8, axisY=top+(levels+1)*lh+10, H=axisY+28, cw=6.6;
  const ref=live?nowMs:null, ts=pts.map(q=>q.t).concat(ref==null?[]:[ref]).sort((a,b)=>a-b);
  const {X,segs,breaks,k,brk}=axis(ts,28,W-28), lo=segs[0][0], hi=segs[segs.length-1][1];
  const fmt=t=>{const d=new Date(t);return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')};
  const day=t=>esc(short(new Date(t-new Date(t).getTimezoneOffset()*60e3).toISOString().slice(0,10)));
  let g='';
  // Ticks at least 70 px apart, in each run; a run that starts on a later day than the one before names its day.
  const step=[15,30,60,120,180,360,720].map(m=>m*60e3).find(s=>s*k>=70)||864e5;
  segs.forEach(([a,b],i)=>{
    const newDay=i>0&&new Date(a).toDateString()!==new Date(segs[i-1][1]).toDateString();
    let first=true;
    for(let t=Math.ceil(a/step)*step;t<=b;t+=step){const d=new Date(t), mid=d.getHours()===0&&d.getMinutes()===0;
      if(breaks.some(r=>Math.abs(X(t)-r.x)<34)) continue;
      g+=`<line class="axtick" x1="${X(t)}" x2="${X(t)}" y1="${axisY}" y2="${axisY+5}"/><text class="ax" x="${X(t)}" y="${axisY+18}" text-anchor="middle">${mid||(first&&newDay)?day(t):fmt(t)}</text>`;
      first=false;}
    const t0=a+10*60e3;   // a short run with no tick names the time of its first dot, where a break label leaves room
    if(first&&!breaks.some(r=>Math.abs(X(t0)-r.x)<34)){const t=t0;
      g+=`<text class="ax" x="${X(t)}" y="${axisY+18}" text-anchor="middle">${newDay?day(t):fmt(t)}</text>`;}
    for(let d=new Date(a);d.getTime()<=b;d.setDate(d.getDate()+1)){d.setHours(0,0,0,0);const t=d.getTime();if(t<=a||t>b)continue;
      g+=`<line class="midnight" x1="${X(t)}" x2="${X(t)}" y1="${top}" y2="${axisY+4}"><title>midnight</title></line>`;}
    g+=`<line class="axline" x1="${X(a)}" x2="${X(b)}" y1="${axisY}" y2="${axisY}"/>`;
  });
  breaks.forEach(r=>{const h=(r.b-r.a)/3600e3, len=h<48?`${h<10?h.toFixed(1):Math.round(h)} h`:`${Math.round(h/24)} d`;
    g+=`<g class="brk"><title>${fmt(r.a)}–${fmt(r.b)}: ${len} with nothing on the timeline, cut out</title>
      <line x1="${r.x-brk/5}" x2="${r.x-brk/11}" y1="${axisY+5}" y2="${axisY-5}"/><line x1="${r.x+brk/11}" x2="${r.x+brk/5}" y1="${axisY+5}" y2="${axisY-5}"/>
      ${brk>=20?`<text class="ax" x="${r.x}" y="${axisY+18}" text-anchor="middle">${len}</text>`:''}</g>`;});
  const used=Array.from({length:levels+1},()=>[]), free=(lv,a,b)=>used[lv].every(([u,v])=>b<u||a>v);
  if(ref!=null){
    segs.forEach(([a,b])=>{if(a<ref) g+=`<rect class="past" x="${X(a)}" y="${axisY-3}" width="${Math.max(0,X(Math.min(b,ref))-X(a))}" height="3"/>`;});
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
  return `<svg class="chron" viewBox="0 0 ${W} ${H}" role="img" aria-label="Chronology from ${fmt(lo)} to ${fmt(hi)}${breaks.length?`, ${breaks.length} idle gaps cut out`:''}: ${nd} lanes done, ${pts.length-nd} planned">${g}</svg>`;
}
/** Chips (All, Done, Planned) and the chronology in `el`; the choice is kept per page while it reloads. */
let CHRON_WANT='all';
function chronologyBlock(el, p, nowMs){
  el.innerHTML=`<div class="chips" role="group" aria-label="Show on the chronology">${[['all','All'],['done','Done'],['planned','Planned']].map(([k,t])=>`<button type="button" class="chip" data-w="${k}" aria-pressed="${k===CHRON_WANT}">${t}</button>`).join('')}</div>
    <div class="tl">${chronology(p,nowMs,CHRON_WANT)}</div><p class="note">● done · ○ ETA · ┆ now · ⫽ idle hours cut out</p>`;
  el.querySelectorAll('.chip').forEach(b=>b.onclick=()=>{CHRON_WANT=b.dataset.w;chronologyBlock(el,p,nowMs)});
}

/** A lane's description: its What from the project page, then its latest note, muted, when that says something
    else and is no "worktree <topic>"; with no What, the note alone. HTML, escaped. */
function laneWhat(l){
  const note=l.text||'';
  if(!l.what) return esc(note);
  const extra=note&&note!==l.what&&!/^worktree\b/.test(note);
  return `${esc(l.what)}${extra?`<br><span class="mute">${esc(note)}</span>`:''}`;
}

/** The start date of a lane the Unowned day view carries from an earlier day (work.json `carried`, factory/status/unowned.py). */
const fromDay=l=>l.carried&&l.started?`<br><span class="mute">from ${esc(l.started.slice(0,10))}</span>`:'';

/** A project's lanes as a table: lane (with its name), state, what it is doing (with any blocker), PRs, ETA (an OPEN lane's only), last change. */
function lanesTable(p){
  if(!p.lanes.length) return '';
  return `<div class="tablewrap"><table><thead><tr><th>Lane</th><th>State</th><th>What</th><th>PRs</th><th>ETA</th><th>Updated</th></tr></thead><tbody>${
    p.lanes.map(l=>`<tr><td class="mono">${esc(l.id)}${l.name?`<br><span class="mute">${esc(l.name)}</span>`:''}${fromDay(l)}</td><td>${pill(l.status)}</td><td>${laneWhat(l)}${l.blocker?`<br><span class="mute">${esc(l.blocker)}</span>`:''}</td><td class="mono">${l.prs.map(prLink).join(' ')}</td><td class="mono">${OPEN.includes(l.status)?esc(l.eta):''}</td><td class="mono">${esc(hm(l.updated))}</td></tr>`).join('')}</tbody></table></div>`;
}

/** The lane states that are still open: factory/status/unowned.py OPEN, the set lane_waits.py writes `waits` for. */
const OPEN=['queued','running','remote','review','ci','blocked'];
/** Waits-on text shown in the warning colour: a blocker, or a failed check (lane_waits.CI_FAILED). */
const waitsCls=l=>l.status==='blocked'||l.waits==='CI check failed'?' class="warn-t"':'';
/** The project's open lanes as a table (the Open now panel): lane, what it is, state, PRs, what it waits on (work.json's
    `waits`, from factory/status/lane_waits.py), ETA and the time since its last update; "Nothing open." when none is. */
function openTable(p, built){
  const L=p.lanes.filter(l=>OPEN.includes(l.status));
  if(!L.length) return '<p class="note">Nothing open.</p>';
  const ago=l=>l.updated&&built?`${dur(Math.max(0,ms(built)-ms(l.updated))/60000)} ago`:'—';
  return `<div class="tablewrap"><table><thead><tr><th>Lane</th><th>What</th><th>State</th><th>PRs</th><th>Waits on</th><th>ETA</th><th>Updated</th></tr></thead><tbody>${
    L.map(l=>`<tr><td class="mono">${esc(l.id)}${l.name?`<br><span class="mute">${esc(l.name)}</span>`:''}${fromDay(l)}</td><td>${esc(l.what||l.text||'')}</td><td>${pill(l.status)}</td><td class="mono">${l.prs.map(prLink).join(' ')}</td><td${waitsCls(l)}>${esc(l.waits||'')}</td><td class="mono">${esc(l.eta)}</td><td class="mono">${esc(ago(l))}</td></tr>`).join('')}</tbody></table></div>`;
}

/** One project's numbers, built once for every place that shows them: start and end times, duration (min),
    lanes and lanes done, merges, the blocked lanes, and the project's ETA: its own (`eta_at`, a note with no lane)
    while that is ahead, else the latest ETA among its unfinished lanes, else its own ("" when none was logged).
    `built` is the data's build time (a running project ends now). */
function runSummary(p, built){
  const a=p.timeline[0]?.at||p.started||built, z=p.status==='running'?built:(p.ended||p.timeline[p.timeline.length-1]?.at||a);
  const open=p.lanes.filter(l=>!DONE.includes(l.status)&&!['closed','paused'].includes(l.status)), etas=open.map(l=>l.eta_at).filter(Boolean).sort();
  return {a, z, min:(ms(z)-ms(a))/60000, lanes:p.lanes.length, done:p.lanes.filter(l=>DONE.includes(l.status)).length,
    merges:p.timeline.filter(e=>e.kind==='merge').length, open:open.length,
    blocked:open.filter(l=>['blocked','failed'].includes(l.status)).map(l=>l.name||l.id), eta:p.eta_at&&ms(p.eta_at)>=ms(built)?p.eta_at:(etas[etas.length-1]||p.eta_at||'')};
}

/** Projects with no ETA by design: one-off work (factory/status/work_check.py NO_ETA_PROJECTS). */
const NO_ETA=['unowned'];
/** The project in one line: state, lanes done, blockers and ETA. HTML, escaped. */
function statusLine(p, built){
  const s=runSummary(p,built), parts=[esc(p.status.charAt(0).toUpperCase()+p.status.slice(1))];
  if(s.lanes) parts.push(`${s.done} of ${s.lanes} lanes done`);
  if(p.waits) parts.push(`waits: ${esc(p.waits)}`);
  if(p.status!=='running') return parts.concat(p.timeline.length?[`${esc(when(s.z.slice(0,16)))}`,dur(s.min)]:[]).join(' · ');
  if(!s.lanes&&p.waits) return parts.join(' · ');
  parts.push(s.blocked.length?`<span class="warn-t">blocked: ${esc(s.blocked.join(', '))}</span>`:'no blockers');
  if(s.lanes&&!s.open) parts.push('closing out');
  else if(s.eta) parts.push(`ETA ${esc(hm(s.eta))}${ms(s.eta)<ms(built)?' <span class="warn-t">(passed)</span>':''}`);
  else parts.push(NO_ETA.includes(p.wave||p.id)?'no ETA logged':'<span class="warn-t">no ETA logged</span>');
  return parts.join(' · ');
}

/** Clean merges (work.json friction, factory/status/friction.py): today's and the week's rate, breaks by kind, the daily rates. */
const BREAK_KINDS={main:'main broken',collision:'collision',repeat:'repeated check',tooling:'tooling',stuck:'stuck on guard'};
/** Each kind's chart colour, fixed whatever the counts (portal.css --mk1 to --mk5: the --s hues, darkened on the light theme to 3:1 against the panel). */
const BREAK_COLORS={repeat:'var(--mk1)',stuck:'var(--mk2)',tooling:'var(--mk3)',collision:'var(--mk4)',main:'var(--mk5)'};
/** Median minutes from make land to merged, or a dash when no merge that day went through make land. */
const mins=m=>m==null?'—':`${m} min`;
function flow(D){
  const F=D.friction; if(!F) return null;
  const t=F.days[F.days.length-1], r=F.rate_today, ref=r??F.rate_week;
  const kinds=Object.entries(t.breaks).filter(([,n])=>n).sort((a,b)=>b[1]-a[1]).map(([k,n])=>`${BREAK_KINDS[k]||k} ${n}`);
  return {rate:r, week:F.rate_week, cls:ref==null?'':ref>=85?'good':ref>=70?'warn':'bad',
    rates:F.days.map(d=>d.merges?Math.round(100*d.clean/d.merges):null),
    short:`${t.clean} of ${t.merges} today · 7-day ${F.rate_week??'—'}%`,
    sub:`${t.clean} of ${t.merges} merges today · 7-day ${F.rate_week??'—'}%${kinds.length?' · '+kinds.join(' · '):' · no breaks'} · all the numbers on the activity page`};
}
/** The merges-per-day chart's bottom segment: clean merges in the neutral text-mute grey. Broken merges stack above it, one segment per BREAK_COLORS kind. */
const CLEAN_SERIES={key:'clean',label:'Clean',color:'var(--mute)'};
/** The tiles above the clean-merges charts: each leads with today's value (v, u), then a smaller line `wk` with the 7-day
 *  figure, then `sub` for any extra context. The colour class follows today's value. Dropped: median CI duration
 *  (the github cache keeps no run durations for past days) and first-pass CI % (it needs per-PR run history). */
function flowTiles(F){
  const rt=F.rate_today, cls=rt==null?'':rt>=85?'good':rt>=70?'warn':'bad';
  const zero=(n,c)=>n?c:'good';
  return [
    {k:'Merges',v:F.merges_today,u:'today',wk:`7 days: ${F.merges_week}`,sub:`broken ${F.broken_week} in 7 days`,cls:''},
    {k:'Clean merges',v:rt??'—',u:rt==null?'':'%',wk:`7 days: ${F.rate_week==null?'—':F.rate_week+'%'}`,sub:'',cls:cls},
    {k:'Median to merge',v:F.median_today==null?'—':F.median_today,u:F.median_today==null?'':'min',wk:`7 days: ${mins(F.median_week)}`,sub:'make land to merged',cls:''},
    {k:'Repeated checks',v:F.repeat_today,u:'today',wk:`7 days: ${F.repeat_week}`,sub:'',cls:zero(F.repeat_today,'warn')},
    {k:'Main broken',v:F.main_today,u:'today',wk:`7 days: ${F.main_week}`,sub:'',cls:zero(F.main_today,'bad')},
    {k:'Friction events',v:F.friction_today,u:'today',wk:`7 days: ${F.friction_week}`,sub:'the process logged a snag',cls:''},
  ];
}

// The lead's context gauge (F19b): an arc filled to the lead's own estimate, a tick at the 70% hand-off line.
const GAUGE_FADE=45*60e3, GAUGE_HIDE=3*3600e3, GAUGE_R=11;
/** A lead's live context reading, or null: the gauge, the Lead context row and the Claude now average share these rules
    (older than 45 minutes is faded, older than 3 hours is dropped, over 70% is red). */
function contextReading(p, built){
  const pct=p.lead_context, at=p.lead_context_at;
  if(!Number.isInteger(pct)||pct<0||pct>100||!at||!built) return null;
  const age=ms(built)-ms(at); if(isNaN(age)||age>GAUGE_HIDE) return null;
  const mins=Math.max(0,Math.round(age/60000));
  return {pct,at,cls:pct>70?'bad':pct>=50?'warn':'good',old:age>GAUGE_FADE,
    ago:mins<60?`${mins}m`:`${Math.floor(mins/60)}h${mins%60?String(mins%60).padStart(2,'0'):''}`};
}
/** The gauge for a project's lead (or, with `what`, a session: Sessions table) as HTML, or '' when there is no estimate or it is older than 3 hours. */
function contextGauge(p, built, what="Lead's own context estimate"){
  const r=contextReading(p,built); if(!r) return '';
  const {pct,at,cls,ago}=r;
  const pt=f=>{const a=(135+270*f)*Math.PI/180; return [14+GAUGE_R*Math.cos(a),14+GAUGE_R*Math.sin(a)];};
  const arc=f=>{const [x0,y0]=pt(0),[x1,y1]=pt(f); return `M${x0.toFixed(2)} ${y0.toFixed(2)}A${GAUGE_R} ${GAUGE_R} 0 ${f>2/3?1:0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;};
  const [tx0,ty0]=[14+(GAUGE_R-4)*Math.cos((135+270*.7)*Math.PI/180),14+(GAUGE_R-4)*Math.sin((135+270*.7)*Math.PI/180)];
  const [tx1,ty1]=[14+(GAUGE_R+3)*Math.cos((135+270*.7)*Math.PI/180),14+(GAUGE_R+3)*Math.sin((135+270*.7)*Math.PI/180)];
  const tip=`${what}, ${when(at.slice(0,16))}; hand off near 70%`;
  return `<span class="ctx${r.old?' old':''}" title="${esc(tip)}"><svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true">`+
    `<path class="ctxbg" d="${arc(1)}"/>${pct?`<path class="ctxfill ${cls}" d="${arc(pct/100)}"/>`:''}`+
    `<line class="ctxtick" x1="${tx0.toFixed(2)}" y1="${ty0.toFixed(2)}" x2="${tx1.toFixed(2)}" y2="${ty1.toFixed(2)}"/></svg>`+
    `<span class="mono">${pct}% · ${ago}</span></span>`;
}

/** Whether the Projects list shows a project: a closed Unowned or Dependabot wave (work.json `wave`, factory/status/waves.py)
    stays on the Activity tab and its own page only (owner, F31). */
const listed=p=>!(p.wave&&p.status!=='running');
/** The link to a project's own page; `h` marks an earlier (claude.ai) dashboard. */
const projectLink=(p,h)=>`project.html?id=${encodeURIComponent(p.id)}${h?'&h=1':''}`;
// Mac load is sampled every minute and Windows every fifth, so the hover box takes each host's nearest sample within 6 minutes
// Host load as % of cores, so the Mac and Windows share one scale; the raw load and core count ride along for the tooltip.
const LOAD_TOP=200;  // the load charts' y cap in % of cores; a host above it is off scale
function loadRows(samples){
  const pct=(l,c)=>c?Math.round(100*l/c):null;
  return samples.map(s=>({t:s.at.slice(0,19),mac:pct(s.mac_load1,s.mac_cpus),win:pct(s.win_load1,s.win_cpus),
    macRaw:s.mac_cpus?{load:s.mac_load1,cpus:s.mac_cpus}:null,winRaw:s.win_cpus?{load:s.win_load1,cpus:s.win_cpus}:null,
    sessions:s.sessions??null,subagents:s.subagents??null}));  // raw, as the Claude now tile reads them; a missing field is no point
}
/** A project's host-load samples from data/samples.json: those inside its [from,to] span, thinned to `shown` (work.py project_samples does the same). */
function spanSamples(all,shown,span){
  if(!span||!span.length) return [];
  const inside=all.filter(s=>{const t=Portal.ms(s.at);return t>=span[0]-1&&t<=span[1]+1}), step=Math.ceil(inside.length/shown)||1;
  return inside.filter((s,i)=>i%step===0||'win_load1' in s);
}
function loadTip(S,r){
  const t=Portal.ms(r.t), near=k=>{let b=null,d=6*60e3;S.forEach(x=>{const e=Math.abs(Portal.ms(x.t)-t);if(x[k]!=null&&e<=d){d=e;b=x}});return b};
  const v=(k,n,c)=>{const x=near(k),raw=x&&x[k+'Raw'];
    return `<i class="sw" style="background:${c}"></i>${n} <b>${x?x[k]+'%':'—'}</b>${raw?` (load ${Portal.f1?Portal.f1(raw.load):raw.load} of ${raw.cpus})`:''}${x&&x[k]>LOAD_TOP?', off scale':''}`};
  return `${Portal.esc(Portal.when(r.t))}<br>${v('mac','Mac','var(--s1)')}<br>${v('win','Windows','var(--s2)')}`;
}
/** The context trial's daily rows (work.json ctx_trial) and the baseline, from existing data only. Every day from baseline_from to `today` gets a row
 * (a day the script printed nothing for is all zeros; its ratios are null: no turns, no point). Ratios use summed numerators and denominators, as
 * ctx_measure's report() does; the baseline is the plain mean of the daily counts over baseline_from..baseline_to. Rows sit at noon for lines, at
 * midnight (t0) for bars. */
function ctxRows(T,today){
  const num=v=>+v||0, byDay={}; (T.rows||[]).forEach(r=>byDay[r.day]=r);
  const days=[]; for(let d=new Date(T.baseline_from+'T00:00');days.length<400;d.setDate(d.getDate()+1)){
    const k=`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; if(k>today)break; days.push(k)}
  const m=a=>{const turns=num(a.turns),cost=num(a.cost);return {turns,tokens:num(a.tokens),compactions:num(a.compactions),cold:num(a.cold),
    pctTurns:turns?100*num(a.big_turns)/turns:null,pctCost:cost?100*num(a.big_cost)/cost:null,tokensM:num(a.tokens)/1e6,meanK:turns?cost/turns/1000:null}};
  const rows=days.map(k=>({day:k,t:k+'T12:00',t0:k,partial:k===today,...m(byDay[k]||{})}));
  const sum={turns:0,cost:0,tokens:0,big_turns:0,big_cost:0,compactions:0,cold:0}, n=days.filter(k=>k>=T.baseline_from&&k<=T.baseline_to).length||1;
  days.filter(k=>k>=T.baseline_from&&k<=T.baseline_to).forEach(k=>Object.keys(sum).forEach(f=>sum[f]+=num((byDay[k]||{})[f])));
  const b=m(sum); b.tokensM=sum.tokens/1e6/n; b.compactions=sum.compactions/n; b.cold=sum.cold/n;
  return {rows,base:b,days:n};
}
window.Work={ctxRows,listed,LOAD_TOP,loadRows,spanSamples,loadTip,flow,flowTiles,CLEAN_SERIES,BREAK_KINDS,BREAK_COLORS,axis,etaAt,prLink,STATUS,pill,dur,exitCls,projectLink,contextGauge,contextReading,chronology,chronologyBlock,runSummary,statusLine,lanesTable,laneWhat,openTable,OPEN,NO_ETA};
})();
