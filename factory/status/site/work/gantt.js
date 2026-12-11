/* The Work page's lane Gantt (lane F19a of process-followups): one row per lane, grouped by project, from work.json.
   A bar runs from the lane's start to its ETA, or to its merge time once merged. A planned lane (no start, no PR)
   starts at `planned_start` (work.py: the ETA of the lane its page's "Starts after" cell names, else now). A lane
   whose ETA passed or was cleared draws to now, the last stretch hatched. A project's merged lanes are one thin
   summary row (`merged_span`) with a control to open them. */
(function () {
'use strict';
const {esc,ms}=Portal;
const at=t=>new Date(t).toLocaleString('en-US',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const ROW=14, HEAD=16, PAD={l:300,r:16,t:22,b:8}, COL={lane:8,state:112,eta:196}, W=1100, MIN_W=4, HATCH=14;
const MERGED=['merged','done'], OPEN=['queued','running','remote','review','ci','blocked'];
const expanded=new Set();
/** The status column's words for a bar class (owner, F19a preview: statuses in their own column). */
const STATE={merged:'merged',running:'running',landing:'in review',waiting:'waiting',planned:'planned'};
const hm=t=>{const d=new Date(t);return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')};
/** The ETA column: the merge time, the ETA, 'passed' or a dash. */
/** Where a lane row goes on click (owner, 2026-12-11): its newest PR, else its section of the project's wiki page
    (a lane's detail heading, e.g. '### F16', has the anchor #f16 on GitHub; a lane with none opens the page). */
function laneHref(p,l){
  const prs=(l.prs||[]).filter(Number.isFinite);
  if(prs.length) return `${Portal.REPO}/pull/${Math.max(...prs)}`;
  return p.page?`${Portal.REPO}/blob/main/${p.page}#${String(l.id).toLowerCase().replace(/[^a-z0-9-]/g,'')}`:'';
}
const etaCell=(k,s)=>k==='merged'?hm(s.b):s.late?(s.eta?'passed':'—'):s.noEta?'—':hm(s.b);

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
const tip=(l,k,s,now)=>[`${l.id} · ${k}`,l.what,
  (l.prs||[]).length?'PRs '+l.prs.map(n=>'#'+n).join(', '):'',
  l.waits?'waits on: '+l.waits:'',
  k==='planned'?`planned start ${at(s.a)}`:l.started?`started ${at(ms(l.started))}`:'',
  k==='merged'?`merged ${at(s.b)}`:s.late?(s.eta?'ETA passed':'no ETA'):s.noEta?'no ETA':`ETA ${at(s.b)}`].filter(Boolean).join('\n');

/** The rows to draw: per running project a header, its merged summary (or its merged lanes when opened), its open lanes. */
function rows(D,now){
  const out=[];
  for(const p of D.projects){
    const open=p.lanes.filter(l=>OPEN.includes(l.status)), merged=p.lanes.filter(l=>MERGED.includes(l.status));
    if(p.status!=='running'||(!open.length&&!merged.length)) continue;
    out.push({t:'head',p});
    const m=p.merged_span||{n:merged.length,start:'',end:''};
    if(m.n){
      out.push({t:'sum',p,m,open:expanded.has(p.id)});
      if(expanded.has(p.id)) merged.forEach(l=>out.push({t:'lane',p,l}));
    }
    open.forEach(l=>out.push({t:'lane',p,l}));
  }
  return out;
}
function draw(el,keyEl,D){
  const now=ms(D.built), R=rows(D,now);
  if(!R.length){el.innerHTML='<p class="note">No running project has lanes.</p>';keyEl.innerHTML='';return}
  const spans=R.filter(r=>r.t==='lane'); spans.forEach(r=>{r.s=span(r.l,now)});
  const sums=R.filter(r=>r.t==='sum'&&r.m.start).map(r=>[ms(r.m.start),ms(r.m.end||r.m.start)]);
  const all=[now,...spans.flatMap(r=>[r.s.a,r.s.b]),...sums.flat()].filter(Number.isFinite);
  const x0=Math.max(Math.min(...all),now-7*864e5), x1=Math.max(...all,now+3600e3);
  const X=t=>PAD.l+(Math.min(Math.max(t,x0),x1)-x0)/Math.max(1,x1-x0)*(W-PAD.l-PAD.r);
  const H=PAD.t+R.reduce((h,r)=>h+(r.t==='head'?HEAD:ROW),0)+PAD.b;
  const hrs=(x1-x0)/3600e3, step=hrs>96?24:hrs>36?6:2;
  let g=`<defs><pattern id="gh" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="5" height="5" fill="var(--panel)"/><line x1="0" y1="0" x2="0" y2="5" stroke="var(--mute)" stroke-width="2"/></pattern></defs>`;
  for(let t=Math.ceil(x0/3600e3)*3600e3;t<=x1;t+=3600e3){const d=new Date(t);if(d.getHours()%step)continue;const mid=d.getHours()===0;
    g+=`<line class="grid" x1="${X(t)}" x2="${X(t)}" y1="${PAD.t-6}" y2="${H-PAD.b}" ${mid?'':'stroke-dasharray="2 4"'}/><text class="ax" x="${X(t)}" y="12" text-anchor="middle">${mid?`${d.getDate()} ${d.toLocaleString('en-US',{month:'short'})}`:String(d.getHours()).padStart(2,'0')+':00'}</text>`}
  g+=`<text class="ax colh" x="${COL.lane}" y="12">Lane</text><text class="ax colh" x="${COL.state}" y="12">Status</text><text class="ax colh" x="${COL.eta}" y="12">ETA</text>`;
  let y=PAD.t;
  for(const r of R){
    if(r.t==='head'){g+=`<text class="lbl proj" x="4" y="${y+HEAD-4}">${esc(r.p.title.length>30?r.p.title.slice(0,29)+'…':r.p.title)}</text>`;y+=HEAD;continue}
    const cy=y+ROW/2;
    if(r.t==='sum'){
      const a=X(ms(r.m.start||D.built)), b=Math.max(X(ms(r.m.end||r.m.start||D.built)),a+MIN_W);
      g+=`<g class="hit sum" data-p="${esc(r.p.id)}" role="button" tabindex="0" aria-expanded="${r.open}"><title>${r.m.n} merged lanes; click to ${r.open?'collapse':'show'} them</title>
        <text class="lbl dim" x="${COL.lane}" y="${cy+3.5}">${r.open?'▾':'▸'} ${r.m.n} merged</text>
        <text class="lbl dim" x="${COL.state}" y="${cy+3.5}">merged</text>
        <rect class="gbar merged thin" x="${a}" y="${cy-1.5}" width="${b-a}" height="3" rx="1.5"/><rect x="0" y="${y}" width="${W}" height="${ROW}" fill="transparent"/></g>`;
    }else{
      const k=kind(r.l), s=r.s, a=X(s.a), b=Math.max(X(s.b),a+MIN_W), hx=s.late?Math.max(a,Math.min(isNaN(s.eta)?b-HATCH:X(s.eta),b-MIN_W)):b;
      const href=laneHref(r.p,r.l);
      g+=`${href?`<a href="${esc(href)}" target="_blank" rel="noopener">`:''}<g class="hit${href?' link':''}"><title>${esc(tip(r.l,k,s,now))}${href?'\nClick: '+((r.l.prs||[]).length?'open the PR':'open its section of the project page'):''}</title>
        <text class="lbl${k==='merged'?' dim':''}" x="${COL.lane}" y="${cy+3.5}">${esc(r.l.id.length>14?r.l.id.slice(0,13)+'…':r.l.id)}</text>
        <text class="lbl st ${k}${k==='merged'?' dim':''}" x="${COL.state}" y="${cy+3.5}">${STATE[k]}</text>
        <text class="lbl${k==='merged'?' dim':''}" x="${COL.eta}" y="${cy+3.5}">${etaCell(k,s)}</text>
        <rect class="gbar ${k}" x="${a}" y="${y+2}" width="${b-a}" height="${ROW-4}" rx="2"/>${s.late&&b>hx?`<rect class="gbar late" x="${hx}" y="${y+2}" width="${b-hx}" height="${ROW-4}" rx="2"/>`:''}
        <rect x="0" y="${y}" width="${W}" height="${ROW}" fill="transparent"/></g>${href?'</a>':''}`;
    }
    y+=ROW;
  }
  g+=`<line class="now" x1="${X(now)}" x2="${X(now)}" y1="${PAD.t-6}" y2="${H-PAD.b}"/><text class="nowt" x="${X(now)}" y="${H-1}" text-anchor="middle">now</text>`;
  el.innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Lanes by project, from start to ETA or merge">${g}</svg>`;
  keyEl.innerHTML=[['merged','merged'],['running','running'],['landing','landing (PR in review or queue)'],['waiting','waiting (blocked or not started)'],['planned','planned']]
    .map(([c,t])=>`<span><i class="gbar ${c}"></i>${t}</span>`).join('')+'<span><i class="gbar late"></i>ETA passed or none</span><span class="nowkey">│ now</span>';
}
function bind(el,redraw){
  const toggle=e=>{const g=e.target.closest('[data-p]'); if(!g) return; if(e.type==='keydown'&&e.key!=='Enter'&&e.key!==' ') return;
    e.preventDefault(); const id=g.dataset.p; expanded.has(id)?expanded.delete(id):expanded.add(id); redraw()};
  el.addEventListener('click',toggle); el.addEventListener('keydown',toggle);
}
window.Gantt={draw,bind,kind,span,rows,etaCell,laneHref};
})();
