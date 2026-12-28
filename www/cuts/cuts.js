// One entry point for both the site and the self-contained shop copy.
(function startCutBook(data) {
'use strict';
const $=sel=>document.querySelector(sel), $$=sel=>Array.from(document.querySelectorAll(sel));
const { parts, notes, files: pdfs, sources } = data;
const letter=[...'ABCDEFGHI'], ids=Object.keys(parts),parent={T1:'W2',Lift:'B2',L7:'H2',T2:'L5S'}, real=id=>parent[id]||id,part=id=>parts[real(id)],sheetOf=id=>part(id).sheet;
const inSheet=s=>ids.filter(i=>parts[i].sheet===s), blanks=s=>inSheet(s).filter(n=>n!=='B1'),extra=id=>Object.keys(parent).find(k=>parent[k]===id);
const names={A:'North wall',B:'West wall & T1',C:'B1 remnant',D:'Closet bases',E:'Yard & northwest corner',F:'South peninsula & north shelf',G:'South peninsula nose',H:'Yard & closet opening',I:'South closet & T2'};
const actions={
 A:'Leave the 13⅞″ × 4½″ tongue on N2. Check the gap behind the plywood before you mark it.',
 B:'Check the rip first. W2, W3 and a ⅛″ kerf use all 48″. Stop J and K at the dots.',
 C:'Cut W1 from the clear corner of the remnant. B1 is already installed. Its dashed shape is approximate.',
 D:'Mark both 23″ arcs first. Lay B2 back up and B3 face up. Leave an extra ½″ on the B2 tab until it fits B1.',
 E:'Mark L2 before cutting H1. Set the trammel pin 56.696″ right and 36.475″ down from the sheet’s top left. Swing a 31″ arc.',
 F:'Start B at the top and C3 at the right. Stop at the dots and leave both ends attached.',
 G:'Keep the 52.4″ × 1½″ recess for the scenic divider. Cut A all the way through and keep both pieces.',
 H:'Leave L7 attached to H2. Cut DN through L5N and keep both pieces. Fit the wharf before opening the cap.',
 I:'Cut L5S and T2 as one blank. Cut their shared curve last, keeping the blade on the L5S side. Cut C through L4 and save both pieces.'
};
const sheetShort={...names,E:'Yard & NW corner',F:'Peninsula & shelf',H:'Yard & closet',I:'L5S & T2'};
const sizes=s=>s<'E'?'¾″':'½″', mat=s=>sizes(s)+(s==='C'?' remnant':' plywood');
const title=id=>id==='Lift'?'B2 lift':id==='L5S'?'L5S + T2':id;
const all=letter.flatMap(s=>inSheet(s).flatMap(n=>extra(n)?[n,extra(n)]:[n]));
const colors=[['#b5e3d6','#195e55','#084a41'],['#f6dfaf','#996429','#75481a'],['#c5dff2','#366989','#1f4d6a'],['#dad4ee','#685f89','#51436f']];
const color=id=>id==='B1'?['#eaedea','#7c8786','#526160']:colors[part(id).ci];
const art={
 sheets:'<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
 parts:'<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
 map:'<path d="m2 5 6-2 8 3 6-2v15l-6 2-8-3-6 2zM8 3v15M16 6v15"/>',
 download:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
 print:'<path d="M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6zM17 11h1"/>',
 tick:'<path d="m5 12 4.6 4.7L19 7"/>',
 done:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.7"/><path d="m16 16 5 5"/>',
 plus:'<path d="M5 12h14M12 5v14"/>',minus:'<path d="M5 12h14"/>',
 expand:'<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/>',
 x:'<path d="M6 6l12 12M6 18 18 6"/>',
 file:'<path d="M5 3h9l5 5v13H5zM14 3v6h5M8 13h8M8 17h6"/>',
 pin:'<path d="M4 9a9 9 0 0 1 12 11M12 4v3m1 0 6 12M11 7 5 19"/><circle cx="12" cy="6" r="2"/>',
 ruler:'<path d="m3 15 12-12 6 6-12 12zM7 11l2 2m1-5 3 3m0-6 2 2"/>',
 chev:'<path d="m6 9 6 6 6-6"/>',menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',
 target:'<circle cx="12" cy="12" r="7"/><path d="M2 12h5m10 0h5M12 2v5m0 10v5"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.5"/>',
 cut:'<path d="M4 5h16v14H4zM3 14h18M13 5v9"/>',
 save:'<path d="M3 3h14l4 4v14H3zM7 3v6h9V3M7 21v-8h10v8"/>'
};
function icon(name,size=18){return '<svg class="icon" aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'+art[name]+'</svg>'}
const esc=x=>String(x).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
const frac=['','⅛','¼','⅜','½','⅝','¾','⅞'];
const fmt=x=>{let t=Math.abs(x),v=Math.round(t*8),k=Math.floor(v/8),f=frac[v%8];return (x<-.0005?'−':'')+(Math.abs(t-v/8)<.00003?((k||!f?String(k):'')+f):String(+t.toFixed(3)))};
const inch=x=>fmt(x)+'″', overall=p=>inch(p.w)+' × '+inch(p.h);
const dimText=n=>n==='B2'?'58⅜″ × 41¾″':n==='B1'?'Installed':overall(parts[n]);
const turn=n=>({W2:'Left 90°',W3:'Left 90°',L1:'Left 90°',S1:'Left 90°',L9:'Left 90°',H1:'Left 90°',L2:'Left 90°',Cap:'Right 90°',B2:'Flip over'})[n]||'As shown';
const route=id=>'#'+(letter.includes(id)?'sheet/':id==='layout'?'':'part/')+id;
function getRoute() {
  const [view, id] = location.hash.slice(1).split('/');
  if (view === 'layout') return 'layout';
  if (view === 'part' && all.includes(id)) return id;
  if (view === 'sheet' && letter.includes(id)) return id;
  return 'E';
}
let selected=getRoute(),mode,focusSheet='E',focusPart='H1',q='',zoom=1,reading=false;
let completed=new Set(ids.filter(id=>sheetOf(id)<'E'));
const key='hart56e-cutbook-4';
try{const v=JSON.parse(localStorage.getItem(key));if(Array.isArray(v))completed=new Set(v.filter(id=>ids.includes(id)));}catch(e){}
const finished=s=>blanks(s).every(n=>completed.has(n));
function renderHeader(){
 const brand='<svg class="rails" viewBox="0 0 43 40" fill="none" stroke="currentColor" stroke-width="3.2"><path d="M16 4 5 36M27 4l11 32M11 8h21M8.5 15h26M5 23h33M1 33h41"/></svg>';
 $('#top').innerHTML=`<div class="branding"><a href="#sheet/E" aria-label="HART Railroad cut book">${brand}<span>HART<small>RAILROAD</small></span></a><span class="bookname">Cut book</span></div>
 <nav aria-label="Main">${[['sheets','Cut sheets',focusSheet],['parts','Parts',focusPart],['map','Layout','layout']].map(([m,l,id])=>`<a href="${route(id)}" ${mode===m?'aria-current="page"':''} data-tab="${m}">${icon(m,19)}${l}</a>`).join('')}</nav>
 <div class="tools"><span>5.6 E &nbsp; / &nbsp; Rev 4</span><button class="files" data-do="files" aria-label="Downloads">${icon('download')}<span>Downloads</span></button></div>`;
}
const flag=done=>done?`<span class="flag" aria-label="Cut" title="Cut">${icon('tick',14)}</span>`:'';
function searchPanel(){
 $('#side').innerHTML=`<div class="searchbar">${icon('search',19)}<input id="search" aria-label="Find sheet or part" placeholder="Find sheet or part" autocomplete="off" spellcheck="false" value="${esc(q)}"><button data-do="clear" aria-label="Clear search" ${q?'':'hidden'}>${icon('x')}</button><kbd ${q?'hidden':''}>/</kbd></div><div id="library"></div>`;refreshList();
}
function sheetRow(s){
 return `<a href="${route(s)}" class="sideitem ${selected===s?'current':''}" ${selected===s?'aria-current="page"':''}>${mini(s)}<span><b>Sheet ${s}</b><small>${sheetShort[s]}</small></span>${flag(finished(s))}</a>`
}
function partRow(id){
 const n=real(id),c=color(id);
 return `<a href="${route(id)}" class="sideitem pitem ${id===selected?'current':''}" ${selected===id?'aria-current="page"':''}><b class="code" style="background:${c[0]};color:${c[2]}">${id==='Lift'?'Lift':id}</b><span>${notes[id].name}<small>Sheet ${sheetOf(id)}${parent[id]?' · on '+n:id==='L5S'?' · with T2':''}</small></span>${parent[id]?'':flag(completed.has(n))}</a>`
}
function refreshList(){
 const list=$('#library'),word=q.trim().toLowerCase(),group=(name,items,f,ct='')=>items.length?`<section><h3>${name}<span>${ct}</span></h3>${items.map(f).join('')}</section>`:'';
 let str='';
 if(word){
  const filter=s=>s.toLowerCase().includes(word);
  str=group('Sheets',letter.filter(s=>filter('Sheet '+s+' '+names[s]+' '+mat(s))),sheetRow)+group('Parts & features',all.filter(n=>filter(n+' '+title(n)+' '+notes[n].name+' Sheet '+sheetOf(n)+' '+(parent[n]||'')+' '+({Lift:'ramp',T1:'J K bridge',T2:'grade',S2:'A scenic divider',L3:'C3',L5N:'DN',B2:'tongue',L4:'notch',L2:'arc',Cap:'wharf'}[n]||''))),partRow);
  if(!str)str='<p class="none">No matches. Try a part code like L5S or a place like closet.</p>';
 } else if(mode==='parts'){
  for(let [label,ng] of [['¾″ · Base',['N1','N2','W1','W2','W3','B1','B2','B3']],['½″ · Upper deck',['H1','H2','Cap','L1','L2','L3','L4','L5N','L5S','L9','S1','S2','S4']],['Tongues & ramps',['T1','Lift','T2','L7']]])str+=group(label,ng,partRow)
 } else {
  for(let [label,ng] of [['¾″ · Base',letter.slice(0,4)],['½″ · Upper deck',letter.slice(4)]]){
   str+=group(label,ng,sheetRow,ng.filter(finished).length+' / '+ng.length+' cut')
  }
 }
 list.innerHTML=str;
}
function btn(f,label,image,extra='',attrs=''){return `<button type="button" class="btn ${extra}" data-do="${f}" ${attrs}>${image?icon(image):''}${label}</button>`}
function icbtn(f,description,img,attr=''){return `<button type="button" class="icbtn" data-do="${f}" title="${description}" aria-label="${description}" ${attr}>${icon(img,19)}</button>`}
function head(label,titleText,done){
 let mark=done==null?'':btn('mark',done?'Cut':'Mark as cut',done?'done':'tick',done?'positive':'primary',`aria-pressed="${done}" title="${done?'Undo cut status':'Mark this '+(mode==='sheets'?'sheet':'part')+' as cut'}"`);
 return `<div class="headline"><div class="heading"><div class="kicker">${label}</div><h1>${titleText}</h1></div><div class="head-actions">${btn('print','<span>Print</span>','print','print','aria-label="Print this view"')}${mark}</div></div>`;
}
function oneFile(key,text){return `<button class="filelink" data-pdf="${key}">${icon('download',17)}${text}</button>`}
function chip(n){let [bg,,tx]=color(n);return `<span class="code" style="background:${bg};color:${tx}">${title(n)}</span>`}
function sheetPage(s){
 const rows=inSheet(s).map(n=>{const p=part(n);return `<tr data-part="${n}"><td><a href="${route(n)}">${chip(n)}<span>${notes[n].name}</span></a></td>${n==='B1'?'<td colspan="4">Installed · approximate outline only</td>':`<td>${dimText(n)}${n==='B2'?'<small>58⅞″ before fitting</small>':''}</td><td>${inch(p.x)}</td><td>${inch(p.y)}</td><td>${turn(n)}</td>`}<td>${flag(completed.has(n))}</td></tr>`}).join('');
 let perks=blanks(s).map(extra).filter(Boolean).map(n=>`<a class="textlink" href="${route(n)}">${title(n)} measurements</a>`).join('');
 return head(`<b>Sheet ${s}</b><i></i>${mat(s)}<i></i>96″ × 48″`,names[s],finished(s))+
 `<div class="card sheetcard">${view(s)}<div class="note">${icon(['B','C','D','E'].includes(s)?'pin':'info',21)}<span>${actions[s]}</span></div></div>
 <div class="partgroup"><div class="rowtitle"><h2>Parts on sheet ${s}</h2><span>Right and down from the sheet’s top left</span></div><div class="card tablebox"><table class="stocktable"><thead><tr><th>Part</th><th>Width × depth</th><th>Right</th><th>Down</th><th>Install</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></div>
 <div class="links">${oneFile('sheet-'+s,'Sheet '+s+' PDF')}${oneFile('pattern-'+s,'Full-size pattern')}${perks}</div>`;
}
function partPage(id){
 const n=real(id),p=part(id),s=p.sheet,j=notes[id],i=extra(n),isB1=n==='B1';
 const desc=isB1?'Installed · reference only':(n==='B2'?'Back up · flip left to right':turn(n)==='As shown'?'Face up · install as shown':'Turn '+turn(n).toLowerCase()+' to install');
 const related=parent[id]||i;
 const jumps=related?`<a href="${route(related)}" class="textlink">${parent[id]?'View '+title(n):title(i)+' measurements'}</a>`:'';
 return head(`<a href="${route(s)}">Sheet ${s}</a><i></i>${mat(s)}<i></i>${parent[id]?'On '+title(n):isB1?'Reference':dimText(n)}`,`<span class="partid">${title(id)}</span> ${j.name}`,isB1||parent[id]?null:completed.has(n))+
 `<div class="partbody"><div class="card figure">${view(id)}<div class="note">${icon('info',19)}<span>${desc}${isB1?'':'. Start '+title(n)+' '+inch(p.x)+' right and '+inch(p.y)+' down on Sheet '+s+'.'}</span></div></div>
 <div class="card keymarks"><h2>${isB1?'As built':'Key measurements'}</h2><p>${isB1?'Approximate dimensions only.':'From the top left of '+title(n)+', unless noted.'}</p><dl>${j.marks.map(k=>`<div><dt>${k[0]}</dt><dd>${k[1]}</dd></div>`).join('')}</dl>${jumps}</div></div>
 <div class="links">${isB1?'':oneFile('part-'+n,'Full-size '+title(n)+' pattern')}${sources['detail-'+n]?oneFile('detail-'+n,n+' dimension sheet'):''}<a class="textlink" href="${route(s)}">${icon('sheets',17)} View sheet ${s}</a></div>
 <section class="instructions"><h2>${isB1?'Fit to B1':'Marking notes'}</h2><ol>${j.steps.map(x=>'<li>'+x+'</li>').join('')}</ol></section>${!isB1?offsetPanel(n):''}`;
}
function render(){
 document.body.classList.remove('wide','drawer');zoom=1;reading=false;selected=getRoute();q='';
 mode=selected==='layout'?'map':letter.includes(selected)?'sheets':'parts';
 if(mode==='sheets'){focusSheet=selected;focusPart=blanks(selected)[0]}
 if(mode==='parts'){focusPart=selected;focusSheet=sheetOf(selected)}
 renderHeader();searchPanel();document.title='HART · '+(mode==='map'?'Layout':mode==='sheets'?'Sheet '+selected+' · '+names[selected]:title(selected)+' · '+notes[selected].name);
 const chooser=btn('browse',mode==='parts'?'Browse parts':'Browse sheets','menu','choose');
 $('#main').innerHTML=chooser+(mode==='map'?layout():mode==='sheets'?sheetPage(selected):partPage(selected))+
 '<footer><span>HART Railroad &nbsp; / &nbsp; Neville Island &nbsp; · &nbsp; 5.6 E &nbsp; / &nbsp; Rev 4</span><span>Inches · ⅛″ kerf · Drawings reduced</span></footer>';
 $('#main').focus({preventScroll:true});window.scrollTo(0,0);
 if($('.current')){let m=$('.current'),l=$('#library');if(m.offsetTop+m.offsetHeight>l.offsetHeight)l.scrollTop=m.offsetTop-l.offsetHeight/2;}
 if($('#station'))setupOffsets(real(selected));
}

// Stock coordinates are in inches. Part drawings keep the orientation on the sheet.
const pts=q=>q.map(pt=>pt.join(',')).join(' '),poly=(q,fill,stroke,w=.18,attrs='')=>`<polygon points="${pts(q)}" fill="${fill}" stroke="${stroke}" stroke-width="${w}" stroke-linejoin="round" ${attrs}/>`;
const text=(x,y,msg,size=1.8,weight=400,col='#294d50',anchor='middle',attrs='')=>`<text x="${x}" y="${y}" fill="${col}" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}" dominant-baseline="central" ${attrs}>${esc(msg)}</text>`;
const ln=(x,y,u,v,color='#497271',w=.1,dash='')=>`<line x1="${x}" y1="${y}" x2="${u}" y2="${v}" stroke="${color}" stroke-width="${w}" ${dash?'stroke-dasharray="'+dash+'"':''}/>`;
const dot=(x,y,r,k,b='white',w=.12)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${k}" stroke="${b}" stroke-width="${w}"/>`;
function mini(s){
 return `<svg class="thumb" viewBox="-1 -1 98 50" aria-hidden="true"><rect width="96" height="48" fill="#fcfdfb" stroke="#a8b9b6" stroke-width="1"/>${inSheet(s).map(n=>poly(parts[n].edges,color(n)[0],color(n)[1],1.2)+parts[n].cuts.map(c=>`<polyline points="${pts(c.points.filter((_,i)=>i%8===0))}" fill="none" stroke="#ad533b" stroke-width="1.1"/>`).join('')).join('')}</svg>`;
}
function mesh(x,y,w,h,space=12,minor=6){
 let str='';
 for(let i=minor;i<w-.0001;i+=minor)str+=ln(x+i,y,x+i,y+h,'#305f63',i%space?.05:.105);
 for(let i=minor;i<h-.0001;i+=minor)str+=ln(x,y+i,x+w,y+i,'#305f63',i%space?.05:.105);
 return '<g opacity=".18" pointer-events="none">'+str+'</g>'
}
function ticks(){
 let a='';
 for(let i=0;i<=96;i++){
  const l=i%12===0?1.02:i%6===0?.76:i%3===0?.5:.26;
  a+=ln(i,-l,i,0,'#486263',.095);
  if(i<=48)a+=ln(-l,i,0,i,'#486263',.095);
  if(i%12===0){a+=text(i,-2.52,i+'',1.64,400,'#42595b');if(i<=48)a+=text(-1.7,i,i+'',1.64,400,'#42595b','end')}
 }
 return a;
}
const green='#00684f',red='#b4442c',ink='#284846',dgray='#446365';
const pos={N1:[48,11.4],N2:[27,35],W2:[50,8.5],W3:[64,35.8],W1:[12,20],B1:[73,21],B2:[13,32.5],B3:[81,9.5],H1:[31,24],L2:[84,9.25],S4:[39,15.5],L3:[42,41.2],S2:[46,30],H2:[27,28.6],L5N:[86,7.8],Cap:[70.5,38.4],L9:[38,3.25],L5S:[86,41.65],L1:[39.5,3.25],S1:[33,12.8],L4:[19,22.9]};
function linkShape(n,content,active=true){
 return active?`<a class="region" href="${route(n)}" aria-label="${title(n)} · ${esc(notes[n].name)}"><title>${title(n)} · ${esc(notes[n].name)}</title>${content}</a>`:content
}
function shape(n,onSheet,unit=1){
 const p=part(n),[bg,outline,tint]=color(n),[x,y]=pos[n];
 let art=poly(p.edges,bg,outline,.205*unit,n==='B1'?'stroke-dasharray=".6 .5"':'');
 if(n==='B2')art+=ln(58.375,34,58.375,47,'#714211',.15*unit,'.5 .4');
 if(n==='L5S')art+=poly(data.t2,'#fae2ac','#986226',.11*unit);
 if(onSheet){
  const small=['L4','S1','L9','L1','Cap','L3'].includes(n),code=n==='L5S'?'L5S':n;
  const sub= n==='B1'?'Installed · approx.':n==='B2'?'Back up':n==='B3'?'Face up':dimText(n);
  art+=text(x,y-(small?0:1.18),code,small?2.65:3.65,700,tint);
  if(!small)art+=text(x,y+1.91,sub,1.88,400,tint);
 }
 return linkShape(n,art,onSheet)
}
function guide(n,board,U){
 let p=part(n);
 if(!p.arc)return '';
 let [m,a,b,r]=p.arc,[x,y]=m,label='R'+r+'″',t='',k='#136856';
 for(const v of [a,b])t+=ln(...m,...v,k,.18*U,'.75 .48')+dot(...v,.32*U,green,'white',.1*U);
 const d=U*.92;
 t+=ln(x-d,y,x+d,y,k,.19*U)+ln(x,y-d,x,y+d,k,.19*U)+dot(x,y,.39*U,'#fff',k,.18*U);
 const locations={B2:[24,6.4],B3:[72,39.5],W1:[29,13],W3:[24.5,44],L2:[78.5,32.1]};
 let [xx,yy]=locations[n];
 if(!board){
  if(n==='W1'){xx=29;yy=12.3}
  if(n==='L2'){xx=71;yy=33}
 }
 t+=text(xx,yy,label,2.08*U,700,k,'middle','class="contrast"');
 if(board&&n==='L2')t+=text(x-1.5,y+2,'Pivot',1.72,700,k,'end');
 if(!board&&['B2','B3','L2'].includes(n)){
  let str=n==='L2'?'Pin on E': 'Pivot';
  let x1=x+(n==='B3'?-1.6:1.6)*U,y1=y+(n==='B3'?-1.5:1.95)*U;
  t+=text(x1,y1,str,1.85*U,700,k,n==='B3'?'end':'start','class="contrast"')
 }
 return '<g pointer-events="none">'+t+'</g>'
}
const cutTags={J:[33,21.6],K:[24,13.45],B:[80,24.8],C3:[85,42.65],A:[50,15],DN:[75.8,8.1],C:[12,25.1],Lift:[43.8,34.35],T2:[76,24.3]};
function saws(n,board,U=1){
 let t='',p=part(n);
 for(const c of p.cuts){
  const q=c.points,l=c.label;
  let line=`<polyline points="${pts(q)}" fill="none" stroke="${red}" stroke-width="${.32*U}" stroke-linecap="round" stroke-linejoin="round"/>`;
  if(c.stop)line+=dot(...q.at(-1),.51*U,red,'#fff',.14*U);
  if(c.stop===2)line+=dot(...q[0],.51*U,red,'#fff',.14*U);
  const [x,y]=cutTags[l];
  line+=text(x,y,l==='Lift'?'B2 lift':l,(l==='C'?1.72:1.92)*U,700,red,'middle','class="contrast"');
  if(l==='T2')line+=ln(x+2*U,y,83.5,25.6,red,.12*U)
  t+=line
 }
 if(n==='H2')t+=text(60.7,26,'L7',1.85*U,700,green)
 if(n==='W2')t+=text(44.7,16.7,'T1',1.74*U,700,green);
 if(n==='S2')t+=text(26,45.43,'52.4″ × 1½″ divider recess',1.76*U,700,ink,'middle','class="contrast"');
 return '<g pointer-events="none">'+t+'</g>'
}
function dim(a,b,fix,word,U,vert=false){
 let w=.125*U,t=.38*U;let z='';
 const line=(x,y,u,v)=>vert?ln(y,x,v,u,dgray,w):ln(x,y,u,v,dgray,w);
 z+=line(a,fix,b,fix);
 for(let x of [a,b])z+=line(x-t,fix+t,x+t,fix-t);
 let mid=(a+b)/2;
 z+=vert?text(fix-1.52*U,mid,word,2.15*U,700,ink,'middle',`transform="rotate(-90 ${fix-1.52*U} ${mid})" class="contrast"`):text(mid,fix-1.55*U,word,2.15*U,700,ink,'middle','class="contrast"');
 return z
}
function details(n,u){
 let p=part(n),x=p.x,y=p.y,r=x+p.w,b=y+p.h;
 let z='';
 const label=(a,h,t,k=ink,sz=2.1)=>text(a,h,t,sz*u,700,k,'middle','class="contrast"');
 const point=(a,h)=>dot(a,h,.39*u,ink,'white',.08*u);
 const span=(a,b,y,desc)=>dim(a,b,y,desc,u);
 const tall=(a,b,x,desc)=>dim(a,b,x,desc,u,true);
 const at=(a,h,msg,left=false)=>point(a,h)+text(a+(left?-1.3:1.3)*u,h-1.85*u,msg,1.92*u,700,ink,left?'end':'start','class="contrast"');
 z+=dim(x,r,y-2*u,n==='B2'?'58⅞″ rough':inch(p.w),u)+dim(y,b,n==='L2'?r+4.25*u:x-2*u,inch(p.h),u,true);
 for(let X of [x,r])z+=ln(X,y-2.65*u,X,y,'#668481',.09*u);
 for(let Y of [y,b])z+=n==='L2'?ln(r,Y,r+4.8*u,Y,'#668481',.09*u):ln(x-2.65*u,Y,x,Y,'#668481',.09*u);
 z+=dot(x,y,.45*u,green,'#fff',.12*u);
 if(n==='N1'||n==='S1'||n==='L1'||n==='L9')z+=label(x+p.w/2,y+p.h/2,n,ink,2.6);
 if(n==='L2')z+=span(87.625,96,36.3,'8⅜″')+tall(0,6,64.8,'6″')+label(84,9,'Keep solid');
 if(n==='B2')z+=span(0,12.875,11.5,'12⅞″')+span(35.875,53.875,29,'18″')+label(14,28,'BACK UP')+tall(34,47,62,'13″')+span(53.875,58.875,50.4,'5″');
 if(n==='B3')z+=tall(0,18.5,46,'18½″')+span(42.125,60.125,21.6,'18″')+span(83.125,96,44.75,'12⅞″')+label(80,12,'FACE UP');
 if(n==='W3')z+=span(0,36,27.6,'36″ to step')+span(0,30,41.5,'30″')+tall(24,38,5,'14″')+label(63,28,'⅛″ step down');
 if(n==='W1')z+=span(0,23.875,41.85,'23⅞″');
 if(n==='N2')z+=ln(57.875,26.5,57.875,40.375,green,.15,'.5 .4')+point(57.875,26.5)+label(53,27.6,'1⅞″')+at(57.875,40.375,'15¾″',true)+tall(26.5,40.375,65.6,'13⅞″')+span(57.875,62.375,43.75,'4½″')+label(24,33,'57⅞″ to shoulder');
 if(n==='H2')z+=tall(19.476616,32.476616,66.6,'13″')+span(58.5,63,36.5,'4½″')+span(0,35.45,48.7,'35.45″')+ln(58.5,19.477,58.5,32.477,green,.15,'.5 .4');
 if(n==='H1')z+=point(36.29,0)+label(36.29,3.6,'36.29″ from left')+at(0,36.31,'36.31″ down')+at(72,36.51,'36.51″ down',true)+span(1.527251,70.956616,47,'69.429″ joint');
 if(n==='L3')z+=at(31,44.75,'31″ · 8″ down')+at(85,48,'85″',true)+label(12,41,'8⅜″ at left');
 if(n==='L4')z+=label(26,23.1,'4½″ × 1⅞″ notch')+point(23.5,20.875)+point(28,20.875)
 if(n==='S4')z+=at(61.61,33.18,'61.61″',true);
 if(n==='L5N')z+=at(66.125,10.381,'10.381″')+at(87.428,41.875,'21.303″',true);
 if(n==='L5S')z+=span(87.45265,89.95344,10.7,'2½″')+label(55,37.5,'B2 lift joint')+ln(61.8,37.5,64.95,37.5,ink,.11)+label(83,42,'L5S · +4¼″');
 if(n==='Cap')z+=label(71.5,41.5,'Keep solid');
 return z
}
function renderSVG(id){
 const board=letter.includes(id),n=real(id),single=!board&&n!=='B1',p=part(id);
 const set=board?inSheet(id):[n];
 let V=[-5.5,-4.9,104.7,55.1],u=1,b='';
 if(board){
  b=`<defs><pattern id="hatch" width="1.13" height="1.13" patternUnits="userSpaceOnUse"><path d="M0 1.13 1.13 0" stroke="#dae1df" stroke-width=".075"/></pattern></defs><rect width="96" height="48" fill="#fbfcfa" stroke="#738a87" stroke-width=".15"/><rect width="96" height="48" fill="url(#hatch)"/>`+ticks()
 }else{
  u=Math.max(p.w/76,p.h/48);
  const pad=7*u;
  V=[p.x-pad-(n==='L2'?2.8:0),p.y-pad,p.w+pad*2+(n==='L2'?2.8:0),p.h+pad*2];
  if(single)b+=`<rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" fill="none" stroke="#94aaa7" stroke-width="${.1*u}" stroke-dasharray=".55 .45"/>`;
 }
 b+=set.map(id=>shape(id,board,u)).join('');
 if(board||single)b+=board?mesh(0,0,96,48):mesh(p.x,p.y,p.w,p.h,12,6);
 b+=set.map(id=>guide(id,board,u)+saws(id,board,u)).join('');
 if(single)b+=details(n,u);
 for(const k of set){
  const feature=extra(k);
  if(!feature||id===feature)continue;
  const [x,y,w,h]=({T2:[72,21,9,7],Lift:[39,32.3,10,4],T1:[41,15.3,7,3],L7:[58.5,19.477,4.5,13]})[feature];
  let hit='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx=".5" fill="transparent"/>';
  if(k==='L5S')hit+=poly(data.t2,'transparent','none',0);
  if(k==='B2')hit+=poly(parts[k].cuts[0].points,'transparent','none',0);
  b+=linkShape(feature,hit)
 }
 if(board)b+=dot(0,0,.39,ink,'white',.12);
 return `<svg id="drawing" viewBox="${V.join(' ')}" data-unit="${u}" aria-label="${board?'Sheet '+id+' cut layout. Select an outline to see dimensions.':esc(notes[id].name)+' in sheet orientation'}">${b}<g id="locator" pointer-events="none"></g></svg>`;
}
function view(id){
 const s=letter.includes(id),n=real(id),items=s?inSheet(id):[n],has=items.some(k=>part(k).cuts.length),arc=items.some(k=>part(k).arc),dots=items.some(k=>part(k).cuts.some(c=>c.stop));
 return `<div class="visual ${s?'board':'single'}"><div id="pan"><div id="space">${renderSVG(id)}</div></div><div class="bar"><div class="legend"><span><i></i>${n==='B1'?'Reference':'Part edge'}</span>${arc?'<span><i class="dash"></i>Radius guide</span>':''}${has?'<span><i class="saw '+(dots?'stop':'')+'"></i>'+(dots?'Cut to dot':'Through cut')+'</span>':''}</div>
 <div class="vtools">${n!=='B1'?btn('read','<span>Measure</span>','ruler','measure','aria-label="Measure on drawing" aria-pressed="false"'):''}${icbtn('minus','Zoom out','minus','disabled')}<button data-do="reset" id="pct" aria-label="Reset zoom">100%</button>${icbtn('plus','Zoom in','plus')}${icbtn('wide','Expand drawing','expand')}</div></div><div id="readout" hidden></div></div>`
}

// Intersect the perimeter and the saw lines at each requested station.
const fmt3=n=>(Math.abs(n)<.0005?0:n).toFixed(3);
const cellArr=(p,axis)=>[p.edges,...p.cuts.map(c=>c.points)].map(arr=>arr.map(([x,y])=>axis?[y-p.y,x-p.x]:[x-p.x,y-p.y]));
function intersections(points,where){
 const values=[];
 for(let i=1;i<points.length;i++){
  const [x,y]=points[i-1],[u,v]=points[i];
  if(where<Math.min(x,u)-.000001||where>Math.max(x,u)+.000001)continue;
  if(Math.abs(x-u)<.000001)values.push(y,v);
  else values.push(y+(v-y)*Math.max(0,Math.min(1,(where-x)/(u-x))));
 }
 return values.sort((a,b)=>a-b).filter((v,i,arr)=>!i||v-arr[i-1]>.0005)
}
function offsetPanel(n){
 return `<section class="card offsets"><div class="rowtitle"><h2>${icon('ruler',21)} Edge offsets</h2><button class="textlink" data-do="csv">${icon('download',16)} CSV</button></div>
 <p>Measure from the top left of ${title(n)} in the drawing. Pick a distance to locate the edges and cuts. The CSV uses decimal inches. Use the full-size pattern between marks.</p>
 <div class="controls"><label>Measure<select id="axis"><option value="0">Right, then down</option><option value="1">Down, then right</option></select></label><label>Spacing<select id="step">${[1,2,3,4,6,12].map(k=>'<option value="'+k+'" '+(k===4?'selected':'')+'>'+k+'″</option>').join('')}</select></label><label>Readout<select id="units"><option value="in">Decimal</option><option value="frac">Nearest 1/16″</option></select></label><label>Distance (in)<input type="number" id="station" min="0" step="any" inputmode="decimal"></label>${btn('locate','Show mark','target','secondary')}</div>
 <div id="previewmark" aria-live="polite"></div><details id="tablemore"><summary>All offsets</summary><div class="tablebox" id="offsettable"></div></details></section>`
}
let report;
function setupOffsets(n){
 const p=parts[n],a=$('#axis'),step=$('#step'),inp=$('#station');
 const calc=()=>{
  const axis=+a.value,arr=cellArr(p,axis),len=axis?p.h:p.w,L=['Right','Down'],headers=[L[axis],L[1-axis]+' to edges',...p.cuts.map(c=>L[1-axis]+' to '+c.label)];
  inp.max=len;inp.value=+(len/2).toFixed(3);
  const points=new Set([0,len]);
  for(let i=+step.value;i<len;i+=+step.value)points.add(i);
  arr.forEach(row=>{
   points.add(row[0][0]);points.add(row.at(-1)[0]);
   for(let i=0;i<row.length-1;i++)if(Math.hypot(row[i+1][0]-row[i][0],row[i+1][1]-row[i][1])>3){points.add(row[i][0]);points.add(row[i+1][0])}
   for(let k of [0,1])for(let t of [-1,1])points.add(row.reduce((a,b)=>a[k]*t>b[k]*t?a:b)[0]);
  });
  const approximate=$('#units').value==='frac';
  const tape=t=>{
   const n=Math.round(t*16),a=n>>4,b=n%16;
   return (b%2?(a?a+' ':'')+b+'/16':fmt(n/16))+'″'
  };
  const row=(x,dec=false)=>[fmt3(x),...arr.map(r=>intersections(r,x).map(approximate&&!dec?tape:fmt3).join(' / ')||'—')];
  let rows=[...points].sort((x,y)=>x-y).filter((v,i,r)=>!i||v-r[i-1]>.0005).map(v=>[v,row(v)]);
  report={axis,headers,rows,row,arr,n,len};
  $('#offsettable').innerHTML='<table><thead><tr>'+headers.map(s=>'<th>'+s+'</th>').join('')+'</tr></thead><tbody>'+rows.map(([x,r])=>'<tr><td><button data-station="'+x+'">'+r[0]+'</button></td>'+r.slice(1).map(m=>'<td>'+m+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('#tablemore summary').textContent='All offsets ('+rows.length+' marks)';
  showMark(false);
 };
 a.onchange=step.onchange=calc;
 $('#units').onchange=()=>{let keep=inp.value;calc();inp.value=keep;showMark(false)};
 inp.oninput=()=>showMark(false);inp.onkeydown=e=>{if(e.key==='Enter')showMark(true)};
 calc();
}
function showMark(go){
 const {n,axis,len,row,headers,arr}=report,p=parts[n],inp=$('#station'),x=inp.valueAsNumber;
 const dest=$('#previewmark');
 if(!Number.isFinite(x)||x<0||x>len+.000001){dest.textContent='Enter a distance from 0 to '+len+' inches.';$('#locator').innerHTML='';return}
 const vals=row(x);
 dest.innerHTML=vals.map((s,j)=>`<span>${headers[j]} <b>${s}</b></span>`).join('');
 if(!go)return;
 zoomTo(1);clearpoint();const u=+$('#drawing').dataset.unit,fix=axis?p.y+x:p.x+x;
 let line=axis?ln(p.x,fix,p.x+p.w,fix,'#1c477b',.24*u,'.48 .3'):ln(fix,p.y,fix,p.y+p.h,'#1c477b',.24*u,'.48 .3');
 let marks=arr.map((a,i)=>intersections(a,x).map(y=>dot(...(axis?[p.x+y,fix]:[fix,p.y+y]),.55*u,i?red:'#143c79','white',.16*u)).join('')).join('');
 $('#locator').innerHTML=line+marks;
 const rd=$('#readout');rd.hidden=false;rd.innerHTML=dest.innerHTML+icbtn('clearpoint','Clear mark','x');$('.measure').setAttribute('aria-pressed','false');
 $('.visual').scrollIntoView({block:'center'});
}
function csvFile(){
 const {n,headers,rows,row}=report;let values=[headers,...rows.map(r=>row(r[0],true))].map(a=>a.map(s=>'"'+s.replace(/—/g,'').replace(/"/g,'""')+'"').join(',')).join('\r\n');
 saveAs(new Blob([values],{type:'text/csv'}),'HART-56E-'+n+'-offsets-inches.csv')
}
function cutReadout(e){
 const board=mode==='sheets',s=$('#drawing'),q=new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse());
 const p=board?{x:0,y:0,w:96,h:48}:part(selected),x=q.x-p.x,y=q.y-p.y;
 if(x<0||x>p.w||y<0||y>p.h)return;
 const u=+s.dataset.unit,k='#17447b';
 $('#locator').innerHTML=ln(q.x,p.y,q.x,p.y+p.h,k,.14*u,'.5 .24')+ln(p.x,q.y,p.x+p.w,q.y,k,.14*u,'.5 .24')+dot(q.x,q.y,.5*u,k);
 $('#readout').innerHTML='<span>From '+(board?'sheet '+selected:title(real(selected)))+' top left</span><span>Right <b>'+x.toFixed(2)+'″</b></span><span>Down <b>'+y.toFixed(2)+'″</b></span><span>Approx.</span>';
}
function layoutMap(base){
 const list=ids.filter(n=>n!=='B1' && (sheetOf(n)<'E')===base);
 let elems='',labs='';
 const xy={N1:[47,12],N2:[123,11],B3:[191,11],W1:[12,44],W2:[12,110],W3:[12,200],B2:[193,73],H1:[74,85],H2:[125,80],L2:[12,12],L3:[84,5.6],L4:[154,5.2],L5N:[200,12],L5S:[201,76],Cap:[107,102],L1:[3.5,72],L9:[3.5,133],S1:[5.9,184],S2:[57,170],S4:[54,199]};
 for(let n of list){
  let p=parts[n],[a,b]=p.installed;
  let map=([x,y])=>{
   let u=x-p.x,v=y-p.y;
   let [r,d]=p.turn.startsWith('Turn left')?[v,p.w-u]:p.turn.startsWith('Turn right')?[p.h-v,u]:n==='B2'?[58.375-u,v]:[u,v];
   return [a+r,b+d]
  };
  let outline=p.edges.map(map);
  if(n==='B2')outline=outline.map(([x,y])=>[Math.max(154,x),y]);
  let body=poly(outline,color(n)[0],color(n)[1],.72);
  if(n==='L5S')labs+=linkShape('T2',poly(data.t2.map(map),'#ffe0a2','#9a582d',.6));
  if(n==='B2')labs+=linkShape('Lift',poly(p.cuts[0].points.map(map),'#fcdd9b',red,.46));
  const [x,y]=xy[n],sm=['L1','L9','S1','Cap'].includes(n);
  const label=text(x,y,n,sm?6.4:7.5,700,color(n)[2],'middle',sm&&n!=='Cap'?`transform="rotate(-90 ${x} ${y})"`:'');
  elems+=linkShape(n,body+label);
 }
 if(base)labs+=linkShape('B1',ln(125,79,154,79,dgray,.6)+text(122,79,'B1 · installed',6.6,700,ink,'end'))+linkShape('Lift',ln(175,81,175,95,dgray,.6)+text(175,100,'B2 lift',6.6,700,ink));
 else labs+=linkShape('T2',ln(180,27,202,41,dgray,.6)+text(178,27,'T2',6.6,700,ink,'end'))+linkShape('L7',ln(143,49,156,74,dgray,.6)+text(142,45,'L7',6.6,700,ink));
 return `<div class="card mapcard"><h2>${base?'¾″ · Base':'½″ · Upper deck & ramps'}</h2><svg viewBox="-6 -7 224 269" aria-label="Select a part in the ${base?'base':'upper deck'}">${elems+labs}</svg></div>`
}
function layout(){return head('Neville Island <i></i> North up','Main-level layout',null)+'<div class="mapgrid">'+layoutMap(true)+layoutMap(false)+'</div><div class="links">'+oneFile('Plywood-Cuts','Complete cut plan')+oneFile('Full-Size-Cuts','All full-size sheets')+'</div>'}

// Keep the 43 PDF assets out of the initial page request. Each pack is a
// local script so the folder also works when opened directly from disk.
const pending = new Map();

function loadPack(path) {
  if (!pending.has(path)) {
    const request = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = path;
      script.onload = () => { script.remove(); resolve(); };
      script.onerror = () => {
        script.remove();
        pending.delete(path);
        reject(new Error('Cannot read the pattern file.'));
      };
      document.head.append(script);
    });
    pending.set(path, request);
  }
  return pending.get(path);
}

async function getPDF(name) {
  if (!Object.hasOwn(sources, name)) throw new Error('Unknown pattern');
  if (!pdfs[name]) await loadPack(sources[name]);
  if (!pdfs[name]) throw new Error('Pattern not found');
  const bytes = Uint8Array.from(atob(pdfs[name]), ch => ch.charCodeAt(0));
  saveAs(new Blob([bytes], {type:'application/pdf'}), 'HART-56E-' + name + '.pdf');
}

// Export a fresh page, not a snapshot of the current form, route or progress.
// Preserve the font licence, drawing data and PDFs for a disconnected shop.
async function offlineBook() {
  const packs = new Set(Object.keys(sources).filter(k => !pdfs[k]).map(k => sources[k]));
  await Promise.all(Array.from(packs, loadPack));
  if (Object.keys(sources).some(k => !pdfs[k])) throw new Error('Incomplete pattern set');

  const styles = await Promise.all($$('link[data-cuts],style[data-cuts]').map(async node => {
    if (node.tagName === 'STYLE') return node.textContent;
    const response = await fetch(node.getAttribute('href'));
    if (!response.ok) throw new Error('Styles not available');
    return response.text();
  }));
  const html = document.implementation.createHTMLDocument('HART Railroad · Plywood cut book');
  html.documentElement.lang = 'en';
  for (const meta of $$('meta[charset],meta[name="viewport"],meta[name="robots"],meta[name="theme-color"]')) {
    html.head.append(meta.cloneNode(true));
  }
  const style = html.createElement('style');
  style.dataset.cuts = '';
  style.textContent = styles.join('\n');
  html.head.append(style);
  for (const node of [$('#top'), $('.desk'), $('#files'), $('.toast')]) html.body.append(node.cloneNode(false));
  html.querySelector('.desk').append($('#side').cloneNode(false), $('#main').cloneNode(false));
  const script = html.createElement('script');
  const payload = JSON.stringify(data).replaceAll('<', '\\u003c');
  script.textContent = '(' + startCutBook.toString() + ')(' + payload + ');';
  html.body.append(script);
  saveAs(new Blob(['<!doctype html>\n', html.documentElement.outerHTML], {type:'text/html;charset=utf-8'}),
    'HART-56E-Cut-Book.html');
}

async function downloadFile(button) {
  if (button.disabled) return;
  button.disabled = true;
  button.setAttribute('aria-busy','true');
  const status = $('#files').open && $('#download-status');
  const offline = button.dataset.do === 'offline';
  if (status) status.textContent = offline ? 'Preparing the offline copy…' : 'Preparing PDF…';
  try {
    if (offline) await offlineBook();
    else await getPDF(button.dataset.pdf);
    if (status) status.textContent = '';
  } catch (error) {
    const message = 'Could not load the download. Check the connection and try again.';
    if (status) status.textContent = message;
    else tell(message);
  } finally {
    button.disabled = false;
    button.removeAttribute('aria-busy');
  }
}
function saveAs(blob,filename){
 const url=URL.createObjectURL(blob),el=document.createElement('a');el.href=url;el.download=filename;document.body.appendChild(el);el.click();el.remove();setTimeout(()=>URL.revokeObjectURL(url),60000)
}
function downloads(){
 let items=[['Plywood-Cuts','Complete cut plan','Overview and sheets A–I · 10 pages'],['Full-Size-Cuts','All full-size patterns','One drawing per sheet · 9 pages']];
 if(mode==='sheets')items.unshift(['sheet-'+selected,'Sheet '+selected,'Letter · dimensions and cutting notes'],['pattern-'+selected,'Sheet '+selected+' at full size','Pattern at 1:1']);
 if(mode==='parts'&&selected!=='B1'){
  const n=real(selected);items.unshift(['part-'+n,title(n)+' at full size','Individual blank · 1:1 pattern']);
  if(sources['detail-'+n])items.unshift(['detail-'+n,n+' dimension sheet','Detailed marking guide · letter']);
 }
 $('#files').innerHTML=`<div class="rowtitle"><h2 id="fileTitle">Downloads</h2>${icbtn('dismiss','Close','x')}</div>
 <p>Print full-size patterns at 100%. Check both scale bars before marking the wood.</p>
 ${items.map(([k,h,s])=>`<button data-pdf="${k}" class="dl">${icon('file',22)}<span>${h}<small>${s}</small></span>${icon('download')}</button>`).join('')}
 <button class="dl" data-do="offline">${icon('save',22)}<span>Offline cut book<small>All sheets, parts and PDFs · HTML</small></span>${icon('download')}</button><p>Cut status is saved in this browser. The offline copy starts with the ¾″ sheets marked cut.</p><div id="download-status" role="status" class="download-status"></div>`;
 $('#files').showModal();
}
let timer;
function tell(msg){const el=$('.toast');el.textContent=msg;el.classList.add('on');clearTimeout(timer);timer=setTimeout(()=>el.classList.remove('on'),3200)}
function toggleDone(){
 const isS=mode==='sheets',keys=isS?blanks(selected):[real(selected)],was=keys.every(k=>completed.has(k));keys.forEach(n=>was?completed.delete(n):completed.add(n));
 const msg=(isS?'Sheet ':'')+title(selected)+(was?' marked uncut':' marked cut');
 let saved=true;try{localStorage.setItem(key,JSON.stringify([...completed]))}catch(e){saved=false}
 const y=window.scrollY,scroll=$('#library').scrollTop;
 render();window.scrollTo(0,y);$('#library').scrollTop=scroll;tell(msg+(saved?'':' · this view only'));
}
function zoomTo(k){
 const p=$('#pan'),space=$('#space');if(!p)return;
 const x=(p.scrollLeft+p.clientWidth/2)/(p.scrollWidth||1),y=(p.scrollTop+p.clientHeight/2)/(p.scrollHeight||1);
 zoom=Math.min(5,Math.max(1,k));
 space.style.width=space.style.height=zoom*100+'%';
 p.scrollLeft=x*p.scrollWidth-p.clientWidth/2;p.scrollTop=y*p.scrollHeight-p.clientHeight/2;
 $('#pct').textContent=Math.round(zoom*100)+'%';p.classList.toggle('zoomed',zoom>1);
 $('[data-do=plus]').disabled=zoom>=5;$('[data-do=minus]').disabled=zoom===1;
}
function clearpoint(){reading=false;$('#locator').innerHTML='';$('#readout').hidden=true;$('.measure')?.setAttribute('aria-pressed','false');$('#pan').classList.remove('reading')}
function showDrawer(v){document.body.classList.toggle('drawer',v);if(v)$('#search').focus()}
function zoomRoom(){
 const wide=document.body.classList.toggle('wide');
 $('[data-do=wide]').innerHTML=icon(wide?'x':'expand',19);
 $('[data-do=wide]').setAttribute('aria-label',wide?'Close expanded drawing':'Expand drawing');$('[data-do=wide]').title=wide?'Close expanded drawing':'Expand drawing';
 zoomTo(1);$('[data-do=wide]').focus({preventScroll:true});
}
const commands={mark:toggleDone,files:downloads,dismiss:()=>$('#files').close(),clear:()=>{q='';$('#search').value='';filter();$('#search').focus()},browse:()=>showDrawer(true),print:()=>{if(document.body.classList.contains('wide'))zoomRoom();zoomTo(1);window.print()},minus:()=>zoomTo(zoom-.5),plus:()=>zoomTo(zoom+.5),reset:()=>zoomTo(1),wide:zoomRoom,read:()=>{
 if(reading){clearpoint();return}
 reading=true;$('#locator').innerHTML='';$('.measure').setAttribute('aria-pressed','true');$('#readout').hidden=false;$('#readout').textContent='Tap the drawing for approximate distances from its top left.';$('#pan').classList.add('reading')
},csv:csvFile,locate:()=>showMark(true),clearpoint};
function filter(){
 q=$('#search').value;refreshList();$('#library').scrollTop=0;
 $('.searchbar kbd').hidden=Boolean(q);$('.searchbar button').hidden=!q;
}
document.addEventListener('input',e=>{if(e.target.id==='search')filter()});
let drag=null,moved=false;
document.addEventListener('pointerdown',e=>{
 moved=false;let p=e.target.closest('#pan.zoomed');
 if(p&&e.button===0&&e.pointerType==='mouse'){drag={x:e.clientX,y:e.clientY,a:p.scrollLeft,b:p.scrollTop,p};e.preventDefault()}
});
document.addEventListener('pointermove',e=>{
 if(!drag)return;
 let {x,y,a,b,p}=drag;if(Math.abs(x-e.clientX)+Math.abs(y-e.clientY)>4)moved=true;
 if(moved){p.scrollLeft=a+x-e.clientX;p.scrollTop=b+y-e.clientY}
});
window.addEventListener('pointerup',()=>drag=null);window.addEventListener('pointercancel',()=>drag=null);
document.addEventListener('click',e=>{
 const t=e.target;
 if($('#files').open&&t===$('#files')){let r=t.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)t.close();return}
 if(document.body.classList.contains('drawer')&&!t.closest('#side')){showDrawer(false);e.preventDefault();return}
 if(t.closest('#pan')&&(moved||reading)){e.preventDefault();if(!moved&&reading)cutReadout(e);return}
 let b=t.closest('[data-do],[data-pdf],[data-station]');
 if(b){
  if(b.dataset.pdf || b.dataset.do === 'offline') downloadFile(b);
  else if(b.dataset.do)commands[b.dataset.do]();
  else {$('#station').value=b.dataset.station;showMark(true)}
  return
 }
 let a=t.closest('a[href]');
 if(a){
  if(a.getAttribute('href')===location.hash){e.preventDefault();render()}
  return
 }
 let tr=t.closest('[data-part]');if(tr)location.hash=route(tr.dataset.part);
});
document.addEventListener('keydown',e=>{
 if($('#files').open||e.ctrlKey||e.metaKey||e.altKey)return;
 if(e.key==='Escape'){
  if(document.body.classList.contains('wide'))zoomRoom();else if(reading)clearpoint();else if(q)commands.clear();else{showDrawer(false);$('#search').blur()}return
 }
 if(e.target.id==='search'&&e.key==='Enter'){$('#library a')?.click();return}
 if(e.target.matches('input,button,textarea,select'))return;
 if(e.key==='/'){e.preventDefault();if(matchMedia('(max-width: 860px)').matches)showDrawer(true);$('#search').focus();$('#search').select()}
});
window.addEventListener('hashchange',render);
window.addEventListener('beforeprint',()=>{if($('#pan'))zoomTo(1)});
render();

})(cutBook);
