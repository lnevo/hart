/* The Work page's lane Gantt (lane F19a of process-followups): one row per lane, grouped by project, from work.json.
   A bar runs from the lane's start to its ETA, or to its merge time once merged. A planned lane (no start, no PR)
   starts at `planned_start` (work.py: the ETA of the lane its page's "Starts after" cell names, else now). A lane
   whose ETA passed or was cleared draws to now, the last stretch hatched. A project's merged lanes are one thin
   summary row (`merged_span`) with a control to open them. Lane F30: the chart shows a 3-hour window, the last 3 hours
   with now 1 hour in (30 minutes when lanes run further ahead); a slider moves it back to the earliest bar or forward to the latest. The Dependabot
   batch never sets the slider's reach; its bars stay on the chart, clipped at the window's edges. */
(function () {
'use strict';
const {esc,ms}=Portal;
const at=t=>new Date(t).toLocaleString('en-US',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const FULL={ROW:14,HEAD:16,PAD:{l:300,r:16,t:22,b:8},COL:{lane:8,state:112,eta:212},W:1100,TITLE:30,ID:14};
// the compact chart (GM page, half width): tight rows, short text; only open lanes and today's merges (opt.compact)
const SMALL={ROW:11,HEAD:13,PAD:{l:178,r:8,t:16,b:4},COL:{lane:4,state:74,eta:130},W:640,TITLE:24,ID:10};
const MIN_W=4, HATCH=14;
const MERGED=['merged','done'], OPEN=['queued','running','remote','review','ci','blocked'];
const expanded=new Set();
const WIN=3*3600e3, LEAD=3600e3, LEAD_SOON=1800e3, STEP=3*3600e3, DEP='dependabot';
let back=0, lastMax=0;  // how far the window is moved back from the default, in ms
/** The status column's words for a bar class (owner, F19a preview: statuses in their own column). */
const STATE={merged:'merged',running:'running',landing:'in review',waiting:'waiting',planned:'planned'};
const hm=t=>{const d=new Date(t);return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')};
/** `hm`, with the day when `t` is not on `now`'s day. */
const dayHm=(t,now)=>now==null||new Date(t).toDateString()===new Date(now).toDateString()?hm(t)
  :`${new Date(t).toLocaleDateString('en-GB',{day:'numeric',month:'short'})} ${hm(t)}`;
/** The status column's words: the data's `state` where it says more than the bar's class does. */
const word=(k,l,compact)=>k!=='merged'&&['blocked','waiting on you','in checks'].includes(l.state)
  ?(compact&&l.state==='waiting on you'?'on you':l.state):STATE[k];
/** The ETA column: the merge time, the ETA, 'passed' or a dash. */
/** Where a lane row goes on click (owner, 2026-12-11): its newest PR, else its section of the project's wiki page
    (a lane's detail heading, e.g. '### F16', has the anchor #f16 on GitHub; a lane with none opens the page). */
function laneHref(p,l){
  const prs=(l.prs||[]).filter(Number.isFinite);
  if(prs.length) return `${Portal.REPO}/pull/${Math.max(...prs)}`;
  return p.page?`${Portal.REPO}/blob/main/${p.page}#${String(l.id).toLowerCase().replace(/[^a-z0-9-]/g,'')}`:'';
}
const etaCell=(k,s,now)=>k==='merged'?dayHm(s.b,now):s.late?(s.eta?'passed':'—'):s.noEta?'—':dayHm(s.b,now);

/** The bar class of a lane: merged, running, landing (a PR in review or the merge queue), waiting or planned. */
function kind(l){
  if(MERGED.includes(l.status)) return 'merged';
  if(l.status==='running'||l.status==='remote') return 'running';
  if(l.status==='review'||l.status==='ci') return 'landing';
  if(l.status==='queued'&&!l.started&&!(l.prs||[]).length) return 'planned';
  return 'waiting';
}
/** A lane's span in ms: {a,b,late}. `late` is true when the bar ends at now because the ETA passed or was cleared.
    A planned lane with no ETA whose start is still ahead is a stub at that start. */
function span(l,now){
  const k=kind(l), t=s=>s?ms(s):NaN;
  if(k==='merged'){const b=t(l.updated)||t(l.started)||now, a=t(l.started)||b; return {a:Math.min(a,b),b,late:false}}
  const a=t(l.started)||t(l.planned_start)||now, eta=t(l.eta_at);
  if(eta&&eta>=now) return {a:Math.min(a,eta),b:eta,late:false};
  if(k==='planned'&&!eta&&a>now) return {a,b:a,late:false,noEta:true};
  return {a:Math.min(a,now),b:now,late:true,eta:eta||NaN};
}
const str=v=>typeof v==='string'?v:'';
const tip=(l,k,s,now)=>[`${l.id} · ${str(l.state)||k}`,l.what,str(l.who)?'who: '+l.who:'',
  (l.prs||[]).length?'PRs '+l.prs.map(n=>'#'+n).join(', '):'',
  l.waits?'waits on: '+l.waits:'',
  k==='planned'?`planned start ${at(s.a)}`:l.started?`started ${at(ms(l.started))}`:'',
  k==='merged'?`merged ${at(s.b)}`:s.late?(s.eta?`ETA passed, late by ${Math.max(1,Math.round((now-s.eta)/60000))} min`:'no ETA'):s.noEta?'no ETA':`ETA ${at(s.b)}`].filter(Boolean).join('\n');

/** The rows to draw: per running project a header, its merged summary (or its merged lanes when opened), its open lanes. */
function rows(D,now,compact){
  const out=[], day=new Date(now).toDateString();
  for(const p of D.projects){
    let open=p.lanes.filter(l=>OPEN.includes(l.status)), merged=p.lanes.filter(l=>MERGED.includes(l.status));
    if(compact){  // running, in review and waiting lanes first, then one row for the merges of today
      open=open.filter(l=>kind(l)!=='planned');
      // why: work.json names the lanes merged today, as its tiles count them; older data goes by the lane's last change
      merged=merged.filter(l=>p.merged_today?p.merged_today.includes(l.id):l.updated&&new Date(ms(l.updated)).toDateString()===day);
    }
    if(p.status!=='running'||(!open.length&&!merged.length)) continue;
    out.push({t:'head',p});
    if(compact) open.forEach(l=>out.push({t:'lane',p,l}));
    const ends=merged.map(l=>l.updated).sort();
    const m=compact?{n:merged.length,start:ends[0]||'',end:ends[ends.length-1]||''}:(p.merged_span||{n:merged.length,start:'',end:''});
    if(m.n){
      out.push({t:'sum',p,m,open:expanded.has(p.id)});
      if(expanded.has(p.id)) merged.forEach(l=>out.push({t:'lane',p,l}));
    }
    if(!compact) open.forEach(l=>out.push({t:'lane',p,l}));
  }
  return out;
}
/** The rows with their spans, and the window: {R,x0,x1,max,fwd,off}. By default "now" sits 1 hour into the window,
    or 30 minutes in when lanes run past the window's end (owner, 2026-12-11). `max` is how far back the window can go
    (to the earliest bar of any project but Dependabot) and `fwd` how far forward (to the latest bar end), in whole
    steps; `off` is the window's shift back from the default, negative when moved forward. */
function scale(D,now,off,compact){
  const R=rows(D,now,compact);
  R.filter(r=>r.t==='lane').forEach(r=>{r.s=span(r.l,now)});
  const own=R.filter(r=>(r.p.wave||r.p.id)!==DEP);  // why: a Dependabot wave is wave 'dependabot' (waves.py)
  const all=[...own.filter(r=>r.t==='lane').flatMap(r=>[r.s.a,r.s.b]),
    ...own.filter(r=>r.t==='sum'&&r.m.start).flatMap(r=>[ms(r.m.start),ms(r.m.end||r.m.start)])].filter(Number.isFinite);
  const late=all.length?Math.max(...all):now, lead=late>now-LEAD+WIN?LEAD_SOON:LEAD;
  const start0=now-lead, early=all.length?Math.min(...all,start0):start0;
  const max=Math.max(0,Math.ceil((start0-early)/STEP)*STEP), fwd=Math.max(0,Math.ceil((late-(start0+WIN))/STEP)*STEP);
  const e=Math.min(Math.max(off,-fwd),max);
  return {R,x0:start0-e,x1:start0-e+WIN,max,fwd,off:e};
}
const CTL='<div class="gctl"><button type="button" data-g="older" title="Move the window 3 hours earlier">◂ earlier</button>'+
  '<input type="range" min="0" step="1" value="0" aria-label="Move the 3-hour window through earlier or later time">'+
  '<button type="button" data-g="newer" title="Move the window 3 hours later">later ▸</button>'+
  '<button type="button" data-g="now" title="Back to the window around now">now</button><span class="gwin"></span></div><div class="gsvg"></div>';
function draw(el,keyEl,D,opt){
  const C=!!(opt&&opt.compact), {ROW,HEAD,COL,W,TITLE,ID}=C?SMALL:FULL;
  const now=ms(D.built), {R,x0,x1,max,fwd,off}=scale(D,now,C?0:back,C); if(!C){back=off; lastMax=max}
  // the compact chart's ETA column is narrow: it moves the bars over when an ETA names its day
  const wide=C&&R.some(r=>r.t==='lane'&&etaCell(kind(r.l),r.s,now).includes(' '));
  const PAD=wide?{...SMALL.PAD,l:SMALL.PAD.l+20}:(C?SMALL:FULL).PAD;
  if(!R.length){el.innerHTML='<p class="note">No running project has lanes.</p>';keyEl.innerHTML='';return}
  if(C){if(!el.querySelector('.gsvg')) el.innerHTML='<div class="gsvg"></div>'}
  else{
  if(!el.querySelector('.gsvg')) el.innerHTML=CTL;
  const rng=el.querySelector('input[type=range]');
  rng.max=(max+fwd)/STEP; rng.value=(max-off)/STEP;  // left end the earliest bar, right end the latest; default is now
  rng.disabled=!(max+fwd);
  el.querySelector('[data-g=older]').disabled=off>=max;
  el.querySelector('[data-g=newer]').disabled=off<=-fwd;
  el.querySelector('[data-g=now]').disabled=!off;
  el.querySelector('.gwin').textContent=`${at(x0)} – ${hm(x1)}${off?'':' (now)'}`;
  }
  const X=t=>PAD.l+(Math.min(Math.max(t,x0),x1)-x0)/Math.max(1,x1-x0)*(W-PAD.l-PAD.r);
  const edge=(a,b)=>b<x0?'l':a>x1?'r':'';  // a bar wholly outside the window is marked at the edge it lies beyond
  const mark=(side,y,cls)=>{const x=side==='l'?PAD.l:W-PAD.r, d=side==='l'?-1:1;
    return `<polygon class="gedge ${cls}" points="${x},${y} ${x-d*7},${y-4} ${x-d*7},${y+4}"/>`};
  const H=PAD.t+R.reduce((h,r)=>h+(r.t==='head'?HEAD:ROW),0)+PAD.b;
  const step=1;
  let g=`<defs><pattern id="gh" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="5" height="5" fill="var(--panel)"/><line x1="0" y1="0" x2="0" y2="5" stroke="var(--mute)" stroke-width="2"/></pattern></defs>`;
  for(let t=Math.ceil(x0/3600e3)*3600e3;t<=x1;t+=3600e3){const d=new Date(t);if(d.getHours()%step)continue;const mid=d.getHours()===0;
    g+=`<line class="grid" x1="${X(t)}" x2="${X(t)}" y1="${PAD.t-6}" y2="${H-PAD.b}" ${mid?'':'stroke-dasharray="2 4"'}/><text class="ax" x="${X(t)}" y="12" text-anchor="middle">${mid?`${d.getDate()} ${d.toLocaleString('en-US',{month:'short'})}`:String(d.getHours()).padStart(2,'0')+':00'}</text>`}
  g+=`<text class="ax colh" x="${COL.lane}" y="12">Lane</text><text class="ax colh" x="${COL.state}" y="12">Status</text><text class="ax colh" x="${COL.eta}" y="12">ETA</text>`;
  let y=PAD.t;
  for(const r of R){
    if(r.t==='head'){g+=`<text class="lbl proj" x="4" y="${y+HEAD-4}">${esc(r.p.title.length>TITLE?r.p.title.slice(0,TITLE-1)+'…':r.p.title)}</text>`;y+=HEAD;continue}
    const cy=y+ROW/2;
    if(r.t==='sum'){
      const a=X(ms(r.m.start||D.built)), b=Math.max(X(ms(r.m.end||r.m.start||D.built)),a+MIN_W);
      g+=`<g class="hit sum" data-p="${esc(r.p.id)}" role="button" tabindex="0" aria-expanded="${r.open}"><title>${r.m.n} merged lanes${C?' today':''}; click to ${r.open?'collapse':'show'} them</title>
        <text class="lbl dim" x="${COL.lane}" y="${cy+3.5}">${r.open?'▾':'▸'} ${r.m.n} merged${C?' today':''}</text>
        ${C?'':`<text class="lbl dim" x="${COL.state}" y="${cy+3.5}">merged</text>`}
        ${edge(ms(r.m.start||D.built),ms(r.m.end||r.m.start||D.built))?mark(edge(ms(r.m.start||D.built),ms(r.m.end||r.m.start||D.built)),cy,'merged'):`<rect class="gbar merged thin" x="${a}" y="${cy-1.5}" width="${b-a}" height="3" rx="1.5"/>`}<rect x="0" y="${y}" width="${W}" height="${ROW}" fill="transparent"/></g>`;
    }else{
      const k=kind(r.l), s=r.s, a=X(s.a), b=Math.max(X(s.b),a+MIN_W), hx=s.late?Math.max(a,Math.min(isNaN(s.eta)?b-HATCH:X(s.eta),b-MIN_W)):b;
      const href=laneHref(r.p,r.l), out=edge(s.a,s.b);
      g+=`${href?`<a href="${esc(href)}" target="_blank" rel="noopener">`:''}<g class="hit${href?' link':''}"><title>${esc(tip(r.l,k,s,now))}${href?'\nClick: '+((r.l.prs||[]).length?'open the PR':'open its section of the project page'):''}</title>
        <text class="lbl${k==='merged'?' dim':''}" x="${COL.lane}" y="${cy+3.5}">${esc(r.l.id.length>ID?r.l.id.slice(0,ID-1)+'…':r.l.id)}</text>
        <text class="lbl st ${k}${k==='merged'?' dim':''}" x="${COL.state}" y="${cy+3.5}">${word(k,r.l,C)}</text>
        <text class="lbl${k==='merged'?' dim':''}" x="${COL.eta}" y="${cy+3.5}">${etaCell(k,s,now)}</text>
        ${out?mark(out,cy,k):`<rect class="gbar ${k}" x="${a}" y="${y+2}" width="${b-a}" height="${ROW-4}" rx="2"/>`}${!out&&s.late&&b>hx?`<rect class="gbar late" x="${hx}" y="${y+2}" width="${b-hx}" height="${ROW-4}" rx="2"/>`:''}
        <rect x="0" y="${y}" width="${W}" height="${ROW}" fill="transparent"/></g>${href?'</a>':''}`;
    }
    y+=ROW;
  }
  if(now>=x0&&now<=x1) g+=`<line class="now" x1="${X(now)}" x2="${X(now)}" y1="${PAD.t-6}" y2="${H-PAD.b}"/><text class="nowt" x="${X(now)}" y="${H-1}" text-anchor="middle">now</text>`;
  el.querySelector('.gsvg').innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Lanes by project, from start to ETA or merge">${g}</svg>`;
  keyEl.innerHTML=(C?[['merged','merged today'],['running','running'],['landing','in review'],['waiting','waiting']]
    :[['merged','merged'],['running','running'],['landing','landing (PR in review or queue)'],['waiting','waiting (blocked or not started)'],['planned','planned']])
    .map(([c,t])=>`<span><i class="gbar ${c}"></i>${t}</span>`).join('')+'<span><i class="gbar late"></i>ETA passed or none</span><span class="nowkey">│ now</span>'+(C?'':'<span><i class="gedge"></i>outside the window</span>');
}
function bind(el,redraw){
  const toggle=e=>{const g=e.target.closest('[data-p]'); if(!g) return; if(e.type==='keydown'&&e.key!=='Enter'&&e.key!==' ') return;
    e.preventDefault(); const id=g.dataset.p; expanded.has(id)?expanded.delete(id):expanded.add(id); redraw()};
  const go=e=>{const c=e.target.closest('[data-g]'); if(!c) return;
    back=c.dataset.g==='now'?0:back+(c.dataset.g==='older'?STEP:-STEP); redraw()};
  el.addEventListener('click',e=>{toggle(e);go(e)}); el.addEventListener('keydown',toggle);
  el.addEventListener('input',e=>{if(e.target.matches('input[type=range]')){back=(lastMax/STEP-e.target.value)*STEP; redraw()}});
}
window.Gantt={draw,scale,bind,kind,span,rows,etaCell,laneHref};
})();
