(function startCutBook(data) {
'use strict';
const $=sel=>document.querySelector(sel), $$=sel=>Array.from(document.querySelectorAll(sel));
const { files: pdfs, sources, foam, tracks } = data;
const parts={...data.parts,...foam.parts};
const foamIds=Object.keys(foam.parts), foamBoards=['F1','F2'];
const isFoam=id=>id==='foam'||foamBoards.includes(id)||foamIds.includes(id);
const notes={...data.notes,
  FW1:{name:'West shelf · foam',marks:[['Length','96″'],['Width','23⅞″']],steps:['Rip the full strip. Work from the right end that meets W2.','Cut J and K through the foam from the right edge to the red dots. Keep the end between the dots attached.','Turn the strip right a quarter turn. Butt the north end against N1 and leave ⅛″ clear of the wall. Match the rise at W2.']},
  FN1:{name:'North shelf · foam',marks:[['Depth','23⅜″'],['Radius','10″'],['Pin right / down','10″ / 10″']],steps:['Mark the top-left arc from the two straight edges. Keep the corner that comes off for F.','Fit the round corner under the backdrop. The opposite end meets N2.']},
  FF:{name:'Inside corner · foam',marks:[['Straight edges','10″ each'],['Inside radius','10″']],steps:['Save the curved corner from N1. It is already cut.','Slide it into the inside corner between N1 and W1 without turning it.']},
  FW3:{name:'South end · foam',marks:[['Width','23⅞″'],['Length','48″']],steps:['Crosscut this piece first so you have the full 48″.','Butt it against W2. Stop at the peninsula edge and leave the last 36″ bare.']},
  FN2:{name:'North end · foam',marks:[['Rough length','57⅞″'],['Depth','23⅜″'],['Front bend starts','27.265″ right'],['Right edge','17.355″']],steps:['Leave the blank at 57⅞″ until you fit the end to the wall. The drawn outline ends at 57.855″.','Use the edge offsets to ease the front right corner. Match it to the plywood before gluing.']},
  FW2:{name:'West middle · foam',marks:[['Length','51½″'],['Width','23⅞″'],['Pocket depth','Match the thickness of S2']],steps:['Cut J and K through the foam from the top edge to the left edge. Keep all three pieces.','Turn right a quarter turn. Match J and K to W1 and lift only the strip above the T1 plywood tongue. Leave the bridge route flat.','Trace the S2 tab on the gold area. Recess only the thickness of S2. Leave foam under it and check the grade before gluing.']}
};
const paths={...tracks.guides,...foam.guides};
let trackMode=false,showTongues=true;
const tongueKey='hart-cuts-show-tongues';
try{showTongues=localStorage.getItem(tongueKey)!=='off'}catch{}
const letter=[...'ABCDEFGHI',...foamBoards], ids=Object.keys(parts),parent={T1:'W2',Lift:'B2',L7:'H2',T2:'L5S'}, real=id=>parent[id]||id,part=id=>parts[real(id)],sheetOf=id=>part(id).sheet;
const inSheet=s=>ids.filter(i=>parts[i].sheet===s), blanks=s=>inSheet(s).filter(n=>n!=='B1'),extra=id=>Object.keys(parent).find(k=>parent[k]===id);
const names={F1:'North & west shelves',F2:'Shelf ends & west middle',A:'North wall',B:'West wall & T1',C:'B1 remnant',D:'Closet bases',E:'Yard & northwest corner',F:'South peninsula & north shelf',G:'South peninsula nose',H:'Yard & closet opening',I:'South closet & T2'};
const actions={
 F1:'Rip W1 at 23⅞″. Cut N1 to 23⅜″ deep and round its wall corner with a 10″ radius. Save the offcut for F. Cut J and K on W1 to the stop dots.',
 F2:'Crosscut W3 at 23⅞″ first. Split the rest into two strips for N2 and W2. Cut J and K through W2 foam. Keep all three pieces. Gold marks the shallow S2 pocket.',
 A:'Leave the 13⅞″ × 4½″ tongue on N2. Check the gap behind the plywood before you mark it.',
 B:'Check the rip first. W2, W3 and a ⅛″ kerf use all 48″. Cut J and K in W2 to the dots. Gold shows where S2 sits above the plywood.',
 C:'Cut W1 from the clear corner of the remnant. B1 is already installed. Its dashed shape is approximate.',
 D:'Mark both 23″ arcs first. Lay B2 back up and B3 face up. Leave an extra ½″ on the B2 tab until it fits B1.',
 E:'Mark L2 before cutting H1. Set the trammel pin 56.696″ right and 36.475″ down from the sheet’s top left. Swing a 31″ arc.',
 F:'Start B at the top and C3 at the right. Stop at the dots and leave both ends attached.',
 G:'Keep the top left corner square. Start A at the top edge, 7.685″ from the left. Retain the level corner beside S1 and the gold tab on the ramp. Leave the divider recess clear.',
 H:'Leave L7 attached to H2. Cut DN through L5N and keep both pieces. Fit the wharf before opening the cap.',
 I:'Cut L5S and T2 as one blank. Cut their shared curve last, keeping the blade on the L5S side. Cut C through L4 and save both pieces.'
};
const sheetShort={...names,E:'Yard & NW corner',F:'Peninsula & shelf',H:'Yard & closet',I:'L5S & T2'};
const sizes=s=>s<'E'?'¾″':'½″', mat=s=>isFoam(s)?'1″ XPS foam':sizes(s)+(s==='C'?' remnant':' plywood');
const title=id=>foamIds.includes(id)?id:id==='Lift'?'B2 lift':id==='L5S'?'L5S + T2':id;
const all=letter.flatMap(s=>inSheet(s).flatMap(n=>extra(n)?[n,extra(n)]:[n]));
const colors=[['#b5e3d6','#195e55','#084a41'],['#f6dfaf','#996429','#75481a'],['#c5dff2','#366989','#1f4d6a'],['#dad4ee','#685f89','#51436f']];
const color=id=>id==='B1'?['#eaedea','#7c8786','#526160']:colors[part(id).ci];
const art={
 foam:'<path d="M3 5h18v5H9v9H3zM14 5v5M3 13h6"/>',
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
const unitsKey='hart-cuts-inches';
let fractions=true;
try{fractions=localStorage.getItem(unitsKey)!=='in'}catch{}
// Round only the readout. Never feed a tape mark back into the geometry.
function inch(value){
 if(!fractions)return +value.toFixed(3)+'″';
 const n=Math.round(Math.abs(value)*16),whole=Math.floor(n/16),rem=n%16;
 const tail=rem%2?(whole?' ':'')+rem+'/16':frac[rem/2];
 return (value<0&&n?'−':'')+(whole||!tail?String(whole):'')+tail+'″'
}
// The shop notes and older diagram labels already contain inch marks.
// Only rewrite inch literals, leaving SVG coordinates and part numbers intact.
function sizeLabels(str){
 return fractions?str.replace(/\d+\.\d+″/g,m=>inch(parseFloat(m))):
  str.replace(/(\d*)([⅛¼⅜½⅝¾⅞])″/g,(_,n,f)=>inch(+n+frac.indexOf(f)/8))
}
const overall=p=>inch(p.w)+' × '+inch(p.h);
const dimText=n=>n==='S1'?'77.7762″ × 11.675″':n==='L9'?'28.4738″ × 6¾″':n==='FN2'?'57⅞″ × 23⅜″ rough':n==='B2'?'58⅜″ × 41¾″':n==='B1'?'Installed':overall(parts[n]);
const turn=n=>({FW1:'Right 90°',FW2:'Right 90°',W2:'Left 90°',W3:'Left 90°',L1:'Left 90°',S1:'Left 90°',L9:'Left 90°',H1:'Left 90°',L2:'Left 90°',Cap:'Right 90°',B2:'Flip over'})[n]||'As shown';
const route=(id,track=trackMode)=>'#'+(letter.includes(id)?'sheet/':['layout','foam'].includes(id)?'':'part/')+id+(track?'/track':'');
function getRoute() {
  const [view, id] = location.hash.slice(1).split('/');
  trackMode=location.hash.endsWith('/track');
  if (view === 'layout'||view === 'foam') return view;
  if (view === 'part' && all.includes(id)) return id;
  if (view === 'sheet' && letter.includes(id)) return id;
  return 'E';
}
let selected=getRoute(),mode,focusSheet='E',focusPart='H1',q='',zoom=1,reading=false;
let completed=new Set(ids.filter(id=>sheetOf(id)<'E'));
const key='hart56k-cutbook-6';
try{const prev=localStorage.getItem(key)===null;
const v=JSON.parse(localStorage.getItem(prev?'hart56e-cutbook-4':key));
if(prev && Array.isArray(v))for(const n of ['S1','L9','S2'])if(v.includes(n))v.splice(v.indexOf(n),1);if(Array.isArray(v))completed=new Set(v.filter(id=>ids.includes(id)));}catch(e){}
const finished=s=>blanks(s).every(n=>completed.has(n));
function renderHeader(){
 const brand='<svg class="rails" viewBox="0 0 43 40" fill="none" stroke="currentColor" stroke-width="3.2"><path d="M16 4 5 36M27 4l11 32M11 8h21M8.5 15h26M5 23h33M1 33h41"/></svg>';
 $('#top').innerHTML=`<div class="branding"><a href="${route('E')}" aria-label="HART Railroad cut book">${brand}<span>HART<small>RAILROAD</small></span></a><span class="bookname">Cut book</span></div>
 <nav aria-label="Main">${[['sheets','Cut sheets',focusSheet],['parts','Parts',focusPart],['foam','Foam','F1'],['map','Layout','layout']].map(([m,l,id])=>`<a href="${route(id)}" ${(isFoam(selected)?m==='foam':mode===m)?'aria-current="page"':''} data-tab="${m}">${icon(m,19)}${l}</a>`).join('')}</nav>
 <div class="tools"><span>5.6K track · Rev 6 cuts</span><button class="files" data-do="files" aria-label="Downloads">${icon('download')}<span>Downloads</span></button></div>`;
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
 return `<a href="${route(id)}" class="sideitem pitem ${id===selected?'current':''}" ${selected===id?'aria-current="page"':''}><b class="code" style="background:${c[0]};color:${c[2]}">${foamIds.includes(id)?title(id):id}</b><span>${notes[id].name}<small>Sheet ${sheetOf(id)}${parent[id]?' · on '+n:id==='L5S'?' · with T2':''}</small></span>${parent[id]?'':flag(completed.has(n))}</a>`
}
function refreshList(){
 const list=$('#library'),word=q.trim().toLowerCase(),group=(name,items,f,ct='')=>items.length?`<section><h3>${name}<span>${ct}</span></h3>${items.map(f).join('')}</section>`:'';
 let str='';
 if(word){
  const filter=s=>s.toLowerCase().includes(word);
  str=group('Sheets',letter.filter(s=>filter('Sheet '+s+' '+names[s]+' '+mat(s))),sheetRow)+group('Parts & features',all.filter(n=>filter(n+' '+title(n)+' '+notes[n].name+' Sheet '+sheetOf(n)+' '+(parent[n]||'')+' '+({Lift:'ramp',T1:'J K bridge',T2:'grade',S2:'A scenic divider W2 tab overlap',FW2:'S2 tab pocket overlap',L3:'C3',L5N:'DN',B2:'tongue',L4:'notch',L2:'arc',Cap:'wharf'}[n]||''))),partRow);
  if(!str)str='<p class="none">No matches. Try a part code like L5S or a place like closet.</p>';
 } else if(mode==='parts'){
  for(let [label,ng] of [['¾″ · Base',['N1','N2','W1','W2','W3','B1','B2','B3']],['½″ · Upper deck',['H1','H2','Cap','L1','L2','L3','L4','L5N','L5S','L9','S1','S2','S4']],['Tongues & ramps',['T1','Lift','T2','L7']],['1″ · Foam',foamIds]])str+=group(label,ng,partRow)
 } else {
  for(let [label,ng] of [['¾″ · Base',letter.slice(0,4)],['½″ · Upper deck',letter.slice(4,9)],['1″ · Foam',foamBoards]]){
   str+=group(label,ng,sheetRow,ng.filter(finished).length+' / '+ng.length+' cut')
  }
 }
 list.innerHTML=sizeLabels(str);
}
function btn(f,label,image,extra='',attrs=''){return `<button type="button" class="btn ${extra}" data-do="${f}" ${attrs}>${image?icon(image):''}${label}</button>`}
function icbtn(f,description,img,attr=''){return `<button type="button" class="icbtn" data-do="${f}" title="${description}" aria-label="${description}" ${attr}>${icon(img,19)}</button>`}
function tongueControl(){
 if(!trackMode)return '';
 const set=selected==='layout'?Object.keys(data.parts):selected==='foam'?foamIds:
  letter.includes(selected)?inSheet(selected):[real(selected)];
 const cuts=set.flatMap(n=>tongues[n]||[]);
 if(!cuts.length)return '';
 const foamView=isFoam(selected);
 const note=foamView?'J and K · foam cuts':cuts.some(c=>c.stop)?'Stop at the dots':'';
 return `<div class="tongue-option">
   <label><input type="checkbox" id="show-tongues" ${showTongues?'checked':''}>Show tongue cuts</label>
   <span class="tongue-key ${foamView?'below':''}">${note||'Tongue cuts'}</span>
  </div>`
}
function unitToggle(){
 return `<div class="inch-toggle" role="group" aria-label="Display measurements in inches">
  <button type="button" data-units="in" aria-pressed="${!fractions}">Decimal</button>
  <button type="button" data-units="frac" aria-pressed="${fractions}">Fractions · 1/16″</button></div>`
}
function measurementBar(){
 const f=isFoam(selected),face=f?'Foam':'Wood';
 const toggle=(on,label)=>`<a href="${route(selected,on)}" ${trackMode===on?'aria-current="true"':''}>${label}</a>`;
 const tabs=f?`<div class="foam-tabs">${[['F1','Board 1'],['F2','Board 2'],['foam','Installed']].map(([id,label])=>
  `<a href="${route(id)}" ${(id===selected||foamIds.includes(selected)&&sheetOf(selected)===id)?'aria-current="page"':''}>${label}</a>`).join('')}</div>`:'';
 const control=tongueControl();
 const hint=mode==='map'?'Choose a part to measure.':trackMode?'Drag the red line or tap a track.':mode==='sheets'?'Select a piece for its measurements.':'';
 return `<div class="measure-bar"><div class="measurement" role="group" aria-label="Measure"><b>Measure</b><div>${toggle(false,face)}${toggle(true,'Track')}</div></div>${unitToggle()}${control}${tabs||(!control?`<span>${hint}</span>`:'')}</div>`
}

function head(label,titleText,done){
 let mark=done==null?'':btn('mark',done?'Cut':'Mark as cut',done?'done':'tick',done?'positive':'primary',`aria-pressed="${done}" title="${done?'Undo cut status':'Mark this '+(mode==='sheets'?'sheet':'part')+' as cut'}"`);
 return `<div class="headline"><div class="heading"><div class="kicker">${label}</div><h1>${titleText}</h1></div><div class="head-actions">${btn('print','<span>Print</span>','print','print','aria-label="Print this view"')}${mark}</div></div>`+measurementBar();
}
function oneFile(key,text){if(!sources[key])return '';return `<button class="filelink" data-pdf="${key}">${icon('download',17)}${text}</button>`}
function chip(n){let [bg,,tx]=color(n);return `<span class="code" style="background:${bg};color:${tx}">${title(n)}</span>`}
// The plan view uses the actual perimeter of S2. The section shows the layers
// along the track, with vertical dimensions enlarged for clarity.
function jointDetail(id){
 if(!['S2','W2','T1','FW2'].includes(id))return '';
 const s=parts.S2,tip=s.tab[0][0],heel=s.tab.at(-1);
 const links=[['S2','Sheet G · S2'],['W2','Sheet B · W2'],['FW2','Board F2 · W2 foam']];
 return `<section class="card lap">
  <h2>How S2 fits over W2</h2>
  <div class="lap-grid">
   <div><h3>Sheet G · top left</h3>
    <svg viewBox="-0.65 -2.7 21.6 12.6" role="img" aria-label="The gold tab stays on the S2 ramp. Cut A starts at the top edge.">
     ${poly(s.edges,'#c6eadf','#195e55',.09)}${tabArt('S2')}
     <polyline points="${pts(s.cuts[0].points)}" stroke="${red}" stroke-width=".14" fill="none"/>
     ${ln(0,0,tip,0,dgray,.055,'.2 .16')+ln(0,0,0,10,dgray,.055,'.2 .16')}
     ${ln(0,-1.02,tip,-1.02,dgray,.052)+ln(0,-1.32,0,-.25,dgray,.06)+ln(tip,-1.32,tip,-.25,dgray,.06)}
     ${text(3.84,-1.94,inch(tip),.88,700)+text(12.3,-1.7,'S2',1,700,green)}
     ${text(3.75,3.02,'Keep tab',.96,700,'#805000')+ln(6.4,3.0,10.8,1.6,'#805000',.075)+dot(10.8,1.6,.145,'#805000','none',0)}
     ${text(4.8,7,'Cut A',.92,700,red)+ln(7.6,heel[1],...heel,dgray,.065,'.18 .12')+dot(...heel,.15,red,'none',0)}
    </svg>
    <p>Keep both sides of cut A. The square corner stays level beside S1. The gold tab follows the ramp into the W2 foam pocket.</p></div>
   <div><h3>Side view · along the grade</h3>
    <svg viewBox="0 0 340 198" role="img" aria-label="The top of the S2 tab sits flush with the foam above the raised W2 plywood. Cork runs across both.">
     <g transform="rotate(-4 170 95)" stroke-width="1.2" stroke-linejoin="round">
      <path d="M10 112 H236 V151 H10 Z" fill="#c6eadf" stroke="#195e55"/>
      <path d="M10 60 H114 V86 H236 V112 H10 Z" fill="#c7e0f7" stroke="#376592"/>
      <path d="M114 60 H330 V86 H114 Z" fill="#ffd477" stroke="#885715"/>
      <path d="M10 51 H330 V60 H10 Z" fill="#bf9169" stroke="#7e5c42"/>
      ${text(48,33,'Cork',14,700)+ln(48,43,48,55,ink,1.1)}
      ${text(215,73,'½″ S2',15,700,'#60400d')+text(64,88,'1″ foam',15,700,'#204c73')}
      ${text(119,132,'¾″ W2 tongue',15,700)}
      ${ln(114,45,236,45,ink,1)+ln(114,40,114,49,ink,1)+ln(236,40,236,49,ink,1)+text(175,31,'≈ '+inch(4.358)+' overlap',14,700)}
     </g>
    </svg>
    <p>Trace the tab on the foam over T1. Recess only the thickness of S2. Match the foam cuts to J and K in the plywood. Check the slope before gluing.</p></div>
  </div>
  <div class="links">${id==='S2'?'':oneFile('detail-S2','S2 tab template · page 3')}${links.filter(([key])=>id!==key).map(([key,label])=>`<a class="textlink" href="${route(key)}">${label}</a>`).join('')}</div>
 </section>`
}
function sheetPage(s){
 if(trackMode)return trackPage(s);
 const rows=inSheet(s).map(n=>{const p=part(n);return `<tr data-part="${n}"><td><a href="${route(n)}">${chip(n)}<span>${notes[n].name}</span></a></td>${n==='B1'?'<td colspan="4">Installed · approximate outline only</td>':`<td>${dimText(n)}${n==='B2'?'<small>58⅞″ before fitting</small>':''}</td><td>${inch(p.x)}</td><td>${inch(p.y)}</td><td>${turn(n)}</td>`}<td>${flag(completed.has(n))}</td></tr>`}).join('');
 let perks=blanks(s).map(extra).filter(Boolean).map(n=>`<a class="textlink" href="${route(n)}">${title(n)} measurements</a>`).join('');
 return head(`<b>Sheet ${s}</b><i></i>${mat(s)}<i></i>96″ × 48″`,names[s],finished(s))+
 `<div class="card sheetcard">${view(s)}<div class="note">${icon(['B','C','D','E'].includes(s)?'pin':'info',21)}<span>${actions[s]}</span></div></div>
 ${liftPanel(s)}<div class="partgroup"><div class="rowtitle"><h2>Parts on sheet ${s}</h2><span>Right and down from the sheet’s top left</span></div><div class="card tablebox"><table class="stocktable"><thead><tr><th>Part</th><th>Width × depth</th><th>Right</th><th>Down</th><th>Install</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></div>
 <div class="links">${oneFile('sheet-'+s,'Sheet '+s+' PDF')}${oneFile('pattern-'+s,'Full-size pattern')}${s==='G'?oneFile('detail-S2','S2 tab template · page 3'):''}${perks}</div>`;
}
function partPage(id){
 if(trackMode)return trackPage(id);
 const n=real(id),p=part(id),s=p.sheet,j=notes[id],i=extra(n),isB1=n==='B1';
 const desc=isB1?'Installed · reference only':(n==='B2'?'Back up · flip left to right':turn(n)==='As shown'?'Face up · install as shown':'Turn '+turn(n).toLowerCase()+' to install');
 const related=parent[id]||i;
 const jumps=related?`<a href="${route(related)}" class="textlink">${parent[id]?'View '+title(n):title(i)+' measurements'}</a>`:'';
 return head(`<a href="${route(s)}">Sheet ${s}</a><i></i>${mat(s)}<i></i>${parent[id]?'On '+title(n):isB1?'Reference':dimText(n)}`,`<span class="partid">${title(id)}</span> ${j.name}`,isB1||parent[id]?null:completed.has(n))+
 `<div class="partbody"><div class="card figure">${view(id)}<div class="note">${icon('info',19)}<span>${desc}${isB1?'':'. Start '+title(n)+' '+inch(p.x)+' right and '+inch(p.y)+' down on Sheet '+s+'.'}</span></div></div>
 <div class="card keymarks"><h2>${isB1?'As built':'Key measurements'}</h2><p>${isB1?'Approximate dimensions only.':'From the top left of '+title(n)+', unless noted.'}</p><dl>${j.marks.map(k=>`<div><dt>${k[0]}</dt><dd>${k[1]}</dd></div>`).join('')}</dl>${jumps}</div></div>
 <div class="links">${isB1?'':oneFile('part-'+n,'Full-size '+title(n)+' pattern')}${sources['detail-'+n]?oneFile('detail-'+n,n+' dimension sheet'+(n==='S2'?' · tab template on page 3':'')):''}<a class="textlink" href="${route(s)}">${icon('sheets',17)} View sheet ${s}</a></div>
 ${liftPanel(id)}${jointDetail(id)}<section class="instructions"><h2>${isB1?'Fit to B1':'Marking notes'}</h2><ol>${j.steps.map(x=>'<li>'+x+'</li>').join('')}</ol></section>${!isB1?offsetPanel(n):''}`;
}
function setUnits(value,focus){
 if((value==='frac')===fractions)return;
 fractions=value==='frac';
 try{localStorage.setItem(unitsKey,value)}catch{}
 const y=window.scrollY,pan=$('#pan'),station=$('#station');
 const keep={curveIndex,zoom,x:pan?.scrollLeft,y:pan?.scrollTop,reading,cutPoint,
  located:!trackMode&&station&&!reading&&!!$('#locator').innerHTML};
 if(station)Object.assign(keep,{axis:report.axis,flips:report.flips,point:report.point,
  anchor:report.anchor,distance:station.value,step:$('#step').value,open:$('#tablemore').open});
 render(keep);
 if(keep.reading){
  commands.read();
  if(keep.cutPoint)placeCutPoint(keep.cutPoint)
 }else if(keep.located)showMark(true,true);
 if(pan){
  zoomTo(keep.zoom);
  $('#pan').scrollLeft=keep.x;$('#pan').scrollTop=keep.y
 }
 $(focus)?.focus({preventScroll:true});
 window.scrollTo(0,y)
}
let cutPoint;
function render(keep){
 cutPoint=null;
 curveIndex=keep?.curveIndex??0;drag=null;moved=false;
 document.body.classList.remove('wide','drawer');zoom=1;reading=false;selected=getRoute();q='';
 mode=selected==='foam'?'foam':selected==='layout'?'map':letter.includes(selected)?'sheets':'parts';
 if(!isFoam(selected)&&mode==='sheets'){focusSheet=selected;focusPart=blanks(selected)[0]}
 if(!isFoam(selected)&&mode==='parts'){focusPart=selected;focusSheet=sheetOf(selected)}
 document.body.classList.toggle('tracking',trackMode);
 document.body.classList.toggle('hide-tongues',!showTongues);
 renderHeader();searchPanel();document.title='HART · '+(trackMode?'Track · ':'')+(mode==='foam'?'Foam layout':mode==='map'?'Layout':mode==='sheets'?'Sheet '+selected+' · '+names[selected]:title(selected)+' · '+notes[selected].name);
 const chooser=btn('browse',mode==='parts'?'Browse parts':'Browse sheets','menu','choose');
 $('#main').innerHTML=sizeLabels(chooser+(mode==='foam'?foamLayout():mode==='map'?layout():mode==='sheets'?sheetPage(selected):partPage(selected))+
 '<footer><span>HART Railroad &nbsp; / &nbsp; Neville Island &nbsp; · &nbsp; 5.6K track · Rev 6 cuts</span><span>Inches · Drawings reduced</span></footer>');
 $('#main').focus({preventScroll:true});window.scrollTo(0,0);
 if($('.current')){let m=$('.current'),l=$('#library');if(m.offsetTop+m.offsetHeight>l.offsetHeight)l.scrollTop=m.offsetTop-l.offsetHeight/2;}
 if($('#station')){
  if(keep){
   $('#axis').value=keep.axis;$('#step').value=keep.step;
   $('#station').value=keep.distance;$('#tablemore').open=keep.open
  }
  $('#units').value=fractions?'frac':'in';
  $('#units').onchange=e=>setUnits($('#units').value,'#units');
  (trackMode?setupTracks:setupOffsets)(real(selected),keep);
 }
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
  if(i%12===0){
   a+=text(i,-2.52,i+'',1.64,400,'#42595b','middle','data-right="'+i+'"');
   if(i<=48)a+=text(-1.7,i,i+'',1.64,400,'#42595b','end','data-down="'+i+'"');
  }
 }
 return a;
}
const green='#00684f',red='#b4442c',ink='#284846',dgray='#446365';
const pos={FW1:[48,12],FN1:[48,35.8],FF:[2.2,26],FW3:[12,24],FN2:[52,11],FW2:[49.75,43.65],N1:[48,11.4],N2:[27,35],W2:[50,8.5],W3:[64,35.8],W1:[12,20],B1:[73,21],B2:[13,32.5],B3:[81,9.5],H1:[31,24],L2:[84,9.25],S4:[39,15.5],L3:[42,41.2],S2:[46,30],H2:[27,28.6],L5N:[86,7.8],Cap:[70.5,38.4],L9:[32.24,3.25],L5S:[86,41.65],L1:[39.5,3.25],S1:[38.89,12.8],L4:[19,22.9]};
function linkShape(n,content,active=true){
 return active?`<a class="region" href="${route(n)}" aria-label="${title(n)} · ${esc(notes[n].name)}"><title>${title(n)} · ${esc(notes[n].name)}</title>${content}</a>`:content
}
const trackLabels={
 N1:[40,17],N2:[24,30],W2:[41,6],W1:[17,19],L1:[15,1.9],S1:[8,12],
 L4:[12,21.7],L9:[42,2.0],L3:[27,39],FN1:[39,42],FW1:[36,19],FN2:[50,6],FW2:[65,36]
};
function shape(n,onSheet,unit=1){
 const p=part(n),[bg,outline,tint]=color(n),[x,y]=pos[n];
 let art=poly(p.edges,bg,outline,.205*unit,n==='B1'?'stroke-dasharray=".6 .5"':'');
 if(n==='B2')art+=ln(58.375,34,58.375,47,'#714211',.15*unit,'.5 .4');
 if(n==='L5S')art+=poly(data.t2,'#fae2ac','#986226',.11*unit,trackMode?'class="tongue-lines"':'');
 art+=tabArt(n);
 if(onSheet&&trackMode){
  const code=n==='L5S'?'L5S':title(n);
  const [tx,ty]=trackLabels[n]||[x,y];
  art+=text(tx,ty,code,n==='FF'?1.8:2.36,700,tint,'middle','class="contrast"');
 }else if(onSheet){
  const small=['L4','S1','L9','L1','Cap','L3','FF'].includes(n),code=n==='L5S'?'L5S':title(n);
  const sub= n==='B1'?'Installed · approx.':n==='B2'?'Back up':n==='B3'?'Face up':dimText(n);
  art+=text(x,y-(small?0:1.18),code,small?2.65:3.65,700,tint);
  if(!small)art+=text(x,y+1.91,sub,1.88,400,tint);
 }
 return linkShape(n,art,onSheet)
}
// Every mark is stored in sheet coordinates, including pins beyond the board.
// A part uses the same drawing and shifts only the tape readings to its own origin.
let curveIndex=0;
function curvesFor(id){
 if(trackMode)return [];
 if(id==='Lift')return data.pivots.B2.slice(1).map(mark=>({...mark,n:'B2'}));
 const set=letter.includes(id)?inSheet(id):[real(id)];
 if(id==='E'||id==='B')set.reverse();
 return set.flatMap(n=>{
  if(n==='FF'&&set.includes('FN1'))return [];
  return (data.pivots[n]||[]).map(mark=>({...mark,n}))
 });
}
function curveArt(mark,u,box){
 const {pin:[x,y],start:a,end:b,radius:r,second,kind}=mark;
 const k='#075776',size=.19*u,d=1.35*u;
 const pin=([x,y])=>dot(x,y,d*.68,'white',k,size)+ln(x-d,y,x+d,y,k,size)+ln(x,y-d,x,y+d,k,size);
 const ray=(p,q)=>ln(...p,...q,k,.18*u,.7*u+' '+.46*u);
 const first=mark.pin;
 let art=pin(first);
 if(second){
  // Show the pencil at the start of the ellipse, with one string end on each pin.
  art+=pin(second)+ray(first,a)+ray(second,a);
 }else{
  art+=ray(first,a)+ray(first,b);
  const sweep=(a[0]-x)*(b[1]-y)-(a[1]-y)*(b[0]-x)>0?1:0;
  art+='<path d="M'+a+' A'+r+' '+r+' 0 0 '+sweep+' '+b+'" fill="none" stroke="'+k+'" stroke-width="'+(.42*u)+'" opacity=".85"/>';
 }
 for(const pt of [a,b])art+=dot(...pt,.46*u,k,'white',.14*u);
 const side=x>box[0]+box[2]/2?-1:1;
 const dy=mark.n==='S2'&&y>44?-3*u:mark.n==='S4'&&y<1?3.8*u:
  mark.n==='H1'||mark.n==='H2'||mark.n==='L5N'||mark.n==='L5S'?-2.3*u:0;
 const label=second?'Cord '+inch(r):(kind==='guide'?'≈ R':'R')+inch(r);
 art+=text(x+side*1.85*u,y+dy,label,2.04*u,700,k,side<0?'end':'start','class="contrast"');
 return '<g pointer-events="none" class="trammel-mark">'+art+'</g>'
}
function pinBounds(box,mark,u){
 const [left,top,w,h]=box,margin=4.2*u;
 const pins=mark.second?[mark.pin,mark.second]:[mark.pin];
 let x=left,y=top,r=x+w,b=y+h;
 for(const [px,py] of pins){
  x=Math.min(x,px-margin); y=Math.min(y,py-margin);
  r=Math.max(r,px+margin); b=Math.max(b,py+margin);
 }
 return [x,y,r-x,b-y];
}
function markValues(id,mark){
 const board=letter.includes(id),p=board?{x:0,y:0,w:96,h:48}:part(id);
 const from=board?'Sheet '+id:title(real(id));
 const coordinate=(v,axis)=>inch(Math.abs(v))+' '+(axis?(v<0?'above':'down'):(v<0?'left':'right'));
 const location=([x,y])=>coordinate(x-p.x,0)+' · '+coordinate(y-p.y,1);
 const off=([x,y])=>x<p.x||x>p.x+p.w||y<p.y||y>p.y+p.h;
 const {second,pin,radius,start,end,note,kind}=mark;
 const setup=second?'Cord via pencil':kind==='guide'?'Approx. radius':'Radius';
 const fields=[[setup,inch(radius)],[second?'Pin 1':'Pivot',location(pin)]];
 if(second)fields.push(['Pin 2',location(second)]);
 fields.push(['Start',location(start)],['Finish',location(end)]);
 const tip=(off(pin)||second&&off(second))&&!(mark.n==='L2'||mark.name==='Left shoulder'||mark.name==='Cut A · S4 end')?
  ' Use the uncut sheet or a flush extension for the pin.':'';
 const fit=kind==='guide'?' Check the sweep against the pattern.':'';
 return '<dl class="curve-values">'+fields.map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+value+'</dd></div>').join('')+
  '</dl><p>From the top left of <b>'+from+'</b> as drawn.'+tip+(note?' '+note:'')+fit+'</p>'
}
function curvePanel(id){
 const rows=curvesFor(id);
 if(!rows.length)return '';
 return '<section class="curves"><div class="curve-top"><label for="curve-select">'+icon('pin',18)+' Radii &amp; pivots</label>'+
  '<select id="curve-select">'+rows.map(({name,n},i)=>'<option value="'+i+'"'+(i===curveIndex?' selected':'')+'>'+(i+1)+' / '+rows.length+' · '+(n==='L5S'?'L5S':title(n))+' · '+name+'</option>').join('')+
  '<option value="-1"'+(curveIndex===-1?' selected':'')+'>Hide pivot marks</option></select>'+oneFile('Pivots','All pivots PDF')+'</div>'+
  '<div id="curve-readings" aria-live="polite">'+(rows[curveIndex]?markValues(id,rows[curveIndex]):'')+'</div></section>'
}
document.addEventListener('change',event=>{
 if(event.target.id!=='curve-select')return;
 curveIndex=+event.target.value;
 const mark=curvesFor(selected)[curveIndex];
 clearpoint();
 $('#space').innerHTML=sizeLabels(renderSVG(selected));
 $('#curve-readings').innerHTML=mark?sizeLabels(markValues(selected,mark)):'';
 zoomTo(1);
});
const cutTags={J:[33,21.6],K:[24,13.45],B:[80,24.8],C3:[85,42.65],A:[50,15],DN:[75.8,8.1],C:[12,25.1],Lift:[43.8,34.35],T2:[76,24.3]};
function sawPath(q,stop,u,reference=false){
 const dash=reference?`stroke-dasharray="${.66*u} ${.45*u}"`:'';
 let line=`<polyline points="${pts(q)}" fill="none" stroke="${red}" stroke-width="${.32*u}" stroke-linecap="round" stroke-linejoin="round" ${dash}/>`;
 if(stop)line+=dot(...q.at(-1),.51*u,red,'#fff',.14*u);
 if(stop===2)line+=dot(...q[0],.51*u,red,'#fff',.14*u);
 return line
}
const foamTags={FW2:{J:[35,25.85],K:[29,34.1]},FW1:{J:[89,3.4],K:[94.65,12.45]}};
function saws(n,board,U=1){
 let t='',p=part(n);
 for(const c of p.cuts){
  const q=c.points,l=c.label;
  let line=sawPath(q,c.stop,U);
  const [x,y]=(foamTags[n]||cutTags)[l];
  line+=text(x,y,l==='Lift'?'B2 lift':l,(l==='C'?1.72:1.92)*U,700,red,'middle','class="contrast"');
  if(l==='T2')line+=ln(x+2*U,y,83.5,25.6,red,.12*U)
  t+=line
 }
 if(n==='H2')t+=text(60.7,26,'L7',1.85*U,700,green)
 if(n==='W2')t+=text(44.7,16.7,'T1',1.74*U,700,green);
 if(n==='S2')t+=ln(5.9,5.2,10.85,1.6,'#784700',.12*U)+dot(10.85,1.6,.24*U,'#784700','none',0)+
  text(4.65,6.6,'Keep tab',1.68*U,700,'#784700','middle','class="contrast"');
 if(foam.lift[n])t+=liftDrawing(n,board,U);
 if(n==='FW2')t+=ln(49.4,24.8,54,26.2,'#784700',.12*U)+
  text(54.4,26.35,'S2 recess',1.76*U,700,'#784700','start','class="contrast"');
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

 if(n==='FN2')z+=point(51.265,23.375)+label(43,20,'27.265″ to bend');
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
 if(trackMode){
  b+=trackArt(set,u);
  if(board||single)b+=`<g id="ruler-origin" pointer-events="none">${dot(0,0,.44*u,green,'white',.12*u)}</g>`;
 }else{
  b+=set.map(id=>saws(id,board,u)).join('');
  if(single)b+=details(n,u);
  const curve=curvesFor(id)[curveIndex];
  if(curve){
   const reach=pinBounds(V,curve,u);
   const scale=Math.max(u,reach[2]/104,reach[3]/72);
   V=pinBounds(V,curve,scale);
   b+=curveArt(curve,scale,V);
  }
 }
 if(!trackMode)for(const k of set){
  const feature=extra(k);
  if(!feature||id===feature)continue;
  const [x,y,w,h]=({T2:[72,21,9,7],Lift:[39,32.3,10,4],T1:[41,15.3,7,3],L7:[58.5,19.477,4.5,13]})[feature];
  let hit='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx=".5" fill="transparent"/>';
  if(k==='L5S')hit+=poly(data.t2,'transparent','none',0);
  if(k==='B2')hit+=poly(parts[k].cuts[0].points,'transparent','none',0);
  b+=linkShape(feature,hit)
 }
 if(board&&!trackMode)b+=dot(0,0,.39,ink,'white',.12);
 return `<svg id="drawing" viewBox="${V.join(' ')}" data-unit="${u}" aria-label="${trackMode?'Track centers · '+title(id):board?'Sheet '+id+' cut layout. Select an outline to see dimensions.':esc(notes[id].name)+' in sheet orientation'}">${b}<g id="locator" pointer-events="none"></g></svg>`;
}
function rulerControl(){
 return `<div class="ruler-control">
  <label for="ruler">Slide <span id="ruler-axis"></span></label>
  <input type="range" id="ruler" min="0" step="any" aria-label="Track measurement line">
  <span id="ruler-value"></span>
 </div><div class="ruler-options">
  <button type="button" id="swap-axis" title="Switch between a vertical and horizontal line">Swap axis</button>
  <button type="button" id="flip-ruler" aria-pressed="false" title="Count the slider distance from the other end">Invert ruler</button>
  <button type="button" id="flip-offsets" aria-pressed="false" title="Measure track crossings from the opposite edge">Invert offsets</button>
  <span id="from-corner"></span>
 </div>`
}
function view(id){
 const s=letter.includes(id),n=real(id),items=s?inSheet(id):[n],has=items.some(k=>part(k).cuts.length),arc=!!curvesFor(id)[curveIndex],dots=items.some(k=>part(k).cuts.some(c=>c.stop));
 return `<div class="visual ${s?'board':'single'}"><div id="pan"><div id="space">${renderSVG(id)}</div></div>${trackMode&&items.some(k=>paths[k]?.length)?rulerControl():''}<div class="bar"><div class="legend">${trackMode?trackLegend(items):`<span><i></i>${n==='B1'?'Reference':'Part edge'}</span>${arc?'<span><i class="dash"></i>Radius guide</span>':''}${has?'<span><i class="saw '+(dots?'stop':'')+'"></i>'+(dots?'Cut to dot':'Through cut')+'</span>':''}`}</div>
 <div class="vtools">${!trackMode&&n!=='B1'?btn('read','<span>Measure</span>','ruler','measure','aria-label="Measure on drawing" aria-pressed="false"'):''}${icbtn('minus','Zoom out','minus','disabled')}<button data-do="reset" id="pct" aria-label="Reset zoom">100%</button>${icbtn('plus','Zoom in','plus')}${icbtn('wide','Expand drawing','expand')}</div></div><div id="readout" role="status" hidden></div>${curvePanel(id)}</div>`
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
 <p>Measure from the top left of ${title(n)} in the drawing. Pick a distance to locate the edges and cuts. The CSV uses decimal inches. ${isFoam(n)?'Fit the foam against the deck before gluing.':'Use the full-size pattern between marks.'}</p>
 ${offsetControls()}</section>`
}
function offsetControls(){
 return `<div class="controls"><label>Measure<select id="axis"><option value="0">Right, then down</option><option value="1">Down, then right</option></select></label><label>Spacing<select id="step">${[1,2,3,4,6,12].map(k=>'<option value="'+k+'" '+(k===4?'selected':'')+'>'+k+'″</option>').join('')}</select></label><label>Readout<select id="units"><option value="in">Decimal</option><option value="frac">Nearest 1/16″</option></select></label><label>Decimal input (in)<input type="number" id="station" min="0" step="any" inputmode="decimal"></label>${btn('locate','Show mark','target','secondary')}</div>
 <div id="previewmark" aria-live="polite"></div><details id="tablemore"><summary>All offsets</summary><div class="tablebox" id="offsettable"></div></details>`
}
let report;
function setupOffsets(n,keep){
 const p=parts[n],a=$('#axis'),step=$('#step'),inp=$('#station');
 const calc=(reset=true)=>{
  const axis=+a.value,arr=cellArr(p,axis),len=axis?p.h:p.w,L=['Right','Down'],headers=[L[axis],L[1-axis]+' to edges',...p.cuts.map(c=>L[1-axis]+' to '+c.label)];
  inp.max=len;if(reset)inp.value=+(len/2).toFixed(3);
  const points=new Set([0,len]);
  for(let i=+step.value;i<len;i+=+step.value)points.add(i);
  arr.forEach(row=>{
   points.add(row[0][0]);points.add(row.at(-1)[0]);
   for(let i=0;i<row.length-1;i++)if(Math.hypot(row[i+1][0]-row[i][0],row[i+1][1]-row[i][1])>3){points.add(row[i][0]);points.add(row[i+1][0])}
   for(let k of [0,1])for(let t of [-1,1])points.add(row.reduce((a,b)=>a[k]*t>b[k]*t?a:b)[0]);
  });
  const row=(x,dec=false)=>{
   const show=dec||!fractions?fmt3:inch;
   return [show(x),...arr.map(r=>intersections(r,x).map(show).join(' / ')||'—')]
  };
  let rows=[...points].sort((x,y)=>x-y).filter((v,i,r)=>!i||v-r[i-1]>.0005).map(v=>[v,row(v)]);
  report={axis,headers,rows,row,arr,n,len};
  $('#offsettable').innerHTML='<table><thead><tr>'+headers.map(s=>'<th>'+s+'</th>').join('')+'</tr></thead><tbody>'+rows.map(([x,r])=>'<tr><td><button data-station="'+x+'">'+r[0]+'</button></td>'+r.slice(1).map(m=>'<td>'+m+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('#tablemore summary').textContent='All offsets ('+rows.length+' marks)';
  showMark(false);
 };
 a.onchange=step.onchange=calc;
 inp.oninput=()=>showMark(false);inp.onkeydown=e=>{if(e.key==='Enter')showMark(true)};
 calc(!keep);
}
function showMark(go,restore=false){
 const {n,axis,len,row,headers,arr}=report,p=parts[n],inp=$('#station'),x=inp.valueAsNumber;
 const dest=$('#previewmark');
 if(!Number.isFinite(x)||x<0||x>len+.000001){dest.textContent='Enter a distance from 0 to '+inch(len)+'.';$('#locator').innerHTML='';return}
 const vals=row(x);
 dest.innerHTML=vals.map((s,j)=>`<span>${headers[j]} <b>${s}</b></span>`).join('');
 if(!go)return;
 if(!restore)zoomTo(1);
 clearpoint();const u=+$('#drawing').dataset.unit,fix=axis?p.y+x:p.x+x;
 let line=axis?ln(p.x,fix,p.x+p.w,fix,'#1c477b',.24*u,'.48 .3'):ln(fix,p.y,fix,p.y+p.h,'#1c477b',.24*u,'.48 .3');
 let marks=arr.map((a,i)=>intersections(a,x).map(y=>dot(...(axis?[p.x+y,fix]:[fix,p.y+y]),.55*u,i?red:'#143c79','white',.16*u)).join('')).join('');
 $('#locator').innerHTML=line+marks;
 const rd=$('#readout');rd.hidden=false;rd.innerHTML=dest.innerHTML+icbtn('clearpoint','Clear mark','x');$('.measure').setAttribute('aria-pressed','false');
 if(!restore)$('.visual').scrollIntoView({block:'center'});
}
// All drawings and marks start in stock space. Use room space only to
// assemble the overviews and to register a plywood turnout on its foam.
function installed(n,[x,y]){
 const p=parts[n],[a,b]=p.installed,u=x-p.x,v=y-p.y;
 const [r,d]=p.turn.startsWith('Turn left')?[v,p.w-u]:
  p.turn.startsWith('Turn right')?[p.h-v,u]:n==='B2'?[58.375-u,v]:[u,v];
 return [a+r,b+d]
}
// Map room coordinates back to the orientation of a foam blank.
function foamLocal(p,x,y){
 const u=x-p.installed[0],v=y-p.installed[1];
 return p.turn.startsWith('Turn right')?[v,p.h-u]:[u,v]
}
// One footprint in three cutting orientations. This is a surface recess on
// the foam, so it must never become a through cut or a ruler crossing.
const tab=parts.S2.tab;
const footprint=[...tab,[tab.at(-1)[0],tab[0][1]]];
const onDeck=footprint.map(pt=>installed('S2',pt));
const base=parts.W2, topper=parts.FW2;
const tabShapes={
 S2:footprint,
 W2:onDeck.map(([x,y])=>[base.x+base.w-(y-base.installed[1]),base.y+x-base.installed[0]]),
 FW2:onDeck.map(pt=>{
  const [x,y]=foamLocal(topper,...pt);
  return [topper.x+x,topper.y+y]
 })
};
function tabArt(id,transform=(_,pt)=>pt){
 if(!tabShapes[id])return '';
 const q=tabShapes[id].map(pt=>transform(id,pt));
 // No line across the base of the tab. It stays on S2.
 return '<g class="lap-mark'+(trackMode?' tongue-lines':'')+'" pointer-events="none">'+
  poly(q,'#ffc650','none',0)+
  (id==='FW2'?poly(q,'none','#8a5600',.15,'stroke-dasharray=".38 .22"'):'')+'</g>'
}
const toes={...tracks.toes};
for(const wood of ['N1','N2','W1','W2','W3']){
 for(const t of toes[wood]||[]){
  const [x,y]=installed(wood,[t.x,t.y]);
  for(const id of foamIds){
   const p=parts[id],[dx,dy]=foamLocal(p,x,y);
   if(dx<0||dy<0||dx>p.w||dy>p.h)continue;
   (toes[id]??=[]).push({name:t.name,x:dx+p.x,y:dy+p.y});
   break
  }
 }
}

// Reference layer only. Keep saw lines out of centerline snapping and offsets.
const tongues=Object.fromEntries(Object.entries(data.parts).map(([id,p])=>[id,[...p.cuts]]));
// N2 and L7 have three exposed edges. Never draw a cut across the attached side.
for(const id of ['N2','H2']){
 const {edges,x,w}=parts[id];
 for(let i=1;i<edges.length;i++){
  const a=edges[i-1],b=edges[i];
  if(Math.max(a[0],b[0])===x+w)tongues[id].push({points:[a,b],stop:0})
 }
}
// Split both T1 saw paths at the foam seam. The stop dots lie on FW1.
const seam=parts.FW2.installed[1];
for(const cut of parts.W2.cuts){
 const path=cut.points.map(pt=>installed('W2',pt));
 const i=path.findIndex(pt=>pt[1]<=seam);
 const [ax,ay]=path[i-1],[bx,by]=path[i];
 const joint=[ax+(bx-ax)*(seam-ay)/(by-ay),seam];
 for(const [id,segment] of [['FW2',[...path.slice(0,i),joint]],['FW1',[joint,...path.slice(i)]]]){
  const p=parts[id];
  const points=segment.map(pt=>{
   const [x,y]=foamLocal(p,...pt);
   return [p.x+x,p.y+y]
  });
  (tongues[id]??=[]).push({label:cut.label,points,stop:id==='FW1'?cut.stop:0});
 }
}
// Reuse the projected J/K paths for the foam cutting view, its edge ruler
// and its CSV. Leave the input unmodified for repeated offline exports.
for(const id of ['FW1','FW2']){
 const p=parts[id]={...parts[id],cuts:tongues[id]};
 const marks=notes[id].marks,raw=v=>v.toFixed(3)+'″';
 for(const cut of p.cuts){
  const [x,y]=cut.points[0], [ex,ey]=cut.points.at(-1);
  marks.push(id==='FW2' ?
   [cut.label+' · top to left',raw(x-p.x)+' right to '+raw(ey-p.y)+' down'] :
   [cut.label+' · stop dot',raw(ex-p.x)+' right, '+raw(ey-p.y)+' down']);
 }
}
// Keep lift targets separate from the track ruler. They are measured
// vertically at track center, in the same blank orientation as J and K.
function liftRows(id){
 const p=parts[id],center=paths[id].find(path=>path.grade==='T1');
 return foam.lift[id].map(([right,lift])=>{
  const down=path=>{
   const value=intersections(path.points,p.x+right)[0];
   return value==null?null:Math.max(0,value-p.y)
  };
  return {right,lift,down:down(center),j:down(p.cuts[0]),k:down(p.cuts[1])}
 })
}
function liftDrawing(id,board,u){
 const p=parts[id],w2=id==='FW2',rows=liftRows(id);
 const color='#07485f',line='#376e81',size=Math.min(u,w2 ? .78 : 1);
 let g='';
 for(const [i,m] of rows.entries()){
  const x=p.x+m.right,y=p.y+m.down;
  const tx=p.x+(w2?3.45+i*5.95:62+i*7.4),ty=p.y+(w2?14:16.2);
  g+=ln(x,y,tx,ty-1.2*size,line,.11*size)+dot(x,y,.36*size,color,'white',.1*size);
  g+=text(tx,ty,inch(m.lift),1.58*size,700,color,'middle','class="contrast"')
 }
 g+=text(p.x+(w2 ? (board ? 12.4 : 24.25) : 76.8),p.y+(w2 ? 17.2 : 19.5),
  'Total lift at track center',1.58*size,700,color,'middle','class="contrast"');
 return '<g class="lift-lines">'+g+'</g>'
}
function liftPanel(view){
 const id=({F1:'FW1',F2:'FW2'})[view]||view;
 if(!foam.lift[id])return '';
 const board=letter.includes(view),p=parts[id],dx=board?p.x:0,dy=board?p.y:0;
 const offset=v=>v==null?'—':inch(v+dy);
 const other=id==='FW2'?'FW1':'FW2';
 const rows=liftRows(id).map(m=>`<tr><td>${inch(m.right+dx)}</td><td>${offset(m.j)}</td><td>${offset(m.down)}</td><td>${offset(m.k)}</td><td><b>${inch(m.lift)}</b></td></tr>`).join('');
 const part=title(id);
 return `<section class="card lift-card">
  <div class="rowtitle"><h2>${part} foam · spacer heights</h2>${oneFile('foam-T1','Print W2 and W1')}</div>
  <p>Measure right and down from the top left of <b>${board?'board '+view:part+' foam'}</b>. ${id==='FW2'?'Start at the W1 seam. The last two marks show where the track meets the S2 tab and where it leaves W2.':'The climb starts 7¼″ past turnout 07. The last mark meets W2.'}</p>
  <div class="tablebox"><table aria-label="${part} foam offsets and lift in inches"><thead><tr><th>Right</th><th>J down</th><th>Track down</th><th>K down</th><th>Lift</th></tr></thead><tbody>${rows}</tbody></table></div>
  <p><b>Lift is the total rise above flat foam.</b> If you put spacers between the foam and plywood, subtract the rise already in the plywood. Where the plywood is flat, use the full lift. Where it follows the grade, no extra spacer is needed.</p>
  <p>Keep the slope smooth between marks. ${fractions?'Switch to Decimal for the final fit.':''} ${id==='FW2'?'The gold pocket adds no height.':''}</p>
  <div class="links"><a class="textlink" href="${route(other)}">${title(other)} foam</a><a class="textlink" href="${route('T1')}">T1 plywood</a></div>
 </section>`
}

function tongueArt(set,u,transform){
 let art='';
 for(const id of set)for(const {points,stop} of tongues[id]||[]){
  art+=sawPath(points.map(point=>transform(id,point)),stop,u*.86,isFoam(id))
 }
 return art?`<g class="tongue-lines" pointer-events="none">${art}</g>`:''
}

const linesOf=set=>set.flatMap(n=>(paths[n]||[]).map(line=>({...line,n})));
// Keep the helix visible without giving it ruler marks, offsets or snap targets.
const measuredLines=set=>linesOf(set).filter(line=>!line.reference);
const toesOf=set=>set.flatMap(n=>(toes[n]||[]).map(t=>({...t,n}))).sort((a,b)=>a.name.localeCompare(b.name));
const category=line=>line.type==='covered'?'Covered':line.grade?'T1 climb':'Track';
const inks={'Track':'#075ea1','T1 climb':'#a94b05','Covered':'#79418c'};
function trackLegend(set){
 const kinds=new Set(linesOf(set).map(category));
 const legend=Object.keys(inks).filter(key=>kinds.has(key)).map(key=>
  `<span><i style="border-color:${inks[key]};border-top-style:${key==='Covered'?'dashed':'solid'}"></i>${key==='Track'?'Centerline':key}</span>`);
 if(toesOf(set).length)legend.push('<span><i class="toe-dot"></i>Turnout</span>');
 return legend.join('')
}
function trackArt(set,u,transform=(_,p)=>p){
 const lines=linesOf(set).sort((a,b)=>Number(b.type==='covered')-Number(a.type==='covered'));
 let art='',halo='';
 for(const line of lines){
  const points=pts(line.points.map(p=>transform(line.n,p)));
  const dash=line.type==='covered'?`stroke-dasharray="${.78*u} ${.54*u}"`:'';
  halo+=`<polyline points="${points}" stroke="white" stroke-width="${.58*u}" ${dash}/>`;
  art+=`<polyline points="${points}" stroke="${inks[category(line)]}" stroke-width="${.31*u}" ${dash}/>`;
 }
 for(const t of toesOf(set))art+=dot(...transform(t.n,[t.x,t.y]),.49*u,'#132f39','#fff',.18*u);
 return tongueArt(set,u,transform)+`<g pointer-events="none" fill="none" stroke-linecap="round" stroke-linejoin="round">${halo+art}</g>`
}
function foamLayout(){
 const coords={FN1:[53,17],FN2:[121,5.4],FW1:[5.5,66],FW2:[17,155],FW3:[16,194],FF:[36,32]};
 const shapes=foamIds.map(n=>{
  const [x,y]=coords[n],points=parts[n].edges.map(pt=>installed(n,pt));
  return linkShape(n,poly(points,color(n)[0],color(n)[1],.45)+tabArt(n,installed)+
   (trackMode?'':parts[n].cuts.map(c=>sawPath(c.points.map(pt=>installed(n,pt)),c.stop,1.5)).join(''))+(n==='FF'?ln(26,25,33,30):'')+
   text(x,y,title(n),5.3,700,color(n)[2],'middle','class="contrast"'));
 }).join('');
 const boardLinks=foamBoards.map((s,i)=>`<h2><a href="${route(s)}">Board ${i+1}</a></h2>${inSheet(s).map(partRow).join('')}`).join('');
 return head('1″ XPS foam <i></i> North up','Installed foam',null)+
  `<div class="mapgrid"><div class="card mapcard">
    <svg viewBox="-3 -4 162 228" aria-label="North and west foam pieces">${shapes}${trackMode?trackArt(foamIds,1.55,installed):''}</svg>
    <div class="legend">${trackMode?trackLegend(foamIds):''}</div></div>
    <div class="card foam-index">${boardLinks}</div></div>
    <p class="note">Follow the red cuts across W1 and W2. Gold marks the shallow S2 pocket. Select either piece for lift heights. Leave ⅛″ along the walls. Stop W3 at the peninsula edge, leaving the closet strip bare.</p>`
}

const stock=id=>letter.includes(id)?{x:0,y:0,w:96,h:48}:part(id);
const origin=id=>letter.includes(id)?'sheet '+id:(isFoam(id)?'foam ':'')+title(real(id))+' blank';
function trackPage(id){
 const board=letter.includes(id),n=real(id),s=board?id:sheetOf(id);
 const set=board?inSheet(s):[n],lines=linesOf(set),switches=toesOf(set);
 const caption=board?`<b>Sheet ${s}</b>`:`<a href="${route(s)}">Sheet ${s}</a>`;
 const heading=board?names[s]:`<span class="partid">${title(id)}</span> ${notes[id].name}`;
 const links=board?set.flatMap(k=>extra(k)?[k,extra(k)]:[k]):[s,...inSheet(s).filter(k=>k!==n)];
 const jump=links.map(k=>`<a class="textlink" href="${route(k)}">${k===s?'View sheet '+s:chip(k)+' '+notes[k].name}</a>`).join('');
 const header=head(`${caption}<i></i>${mat(s)}<i></i>Track centers`,heading,null);
 if(!lines.length){
  const msg=n==='B1'?'B1 is already installed. The outline is approximate. Mark the track on site from the adjoining rails.':'The corner offcut carries no track.';
  return header+`<div class="card">${view(id)}<div class="note">${msg}</div></div><div class="links">${jump}</div>`
 }
 const instructions=[
  `Use the marked corner of ${origin(id)}. Drag the red line or its number to see the crossings. Tap a track for a single point.`,
  parent[id]?`${title(id)} is shown on the whole ${title(n)} blank.`:'',
  set.includes('B2')?'Mark B2 on the back before flipping it left to right.':'',
  set.includes('B1')?'B1 is an approximate outline only.':'',
  set.includes('S2')?'The gold tab carries about '+inch(4.358)+' of track over W2.':set.includes('FW2')?'Gold marks the shallow pocket for S2.':set.includes('W2')?'Gold shows the S2 tab above the W2 tongue.':'',
  lines.some(p=>p.grade)?'Orange shows the T1 climb.':'',
  set.some(k=>foam.lift[k])?'J and K mark the foam cuts over the plywood tongue.':'',
  lines.some(p=>p.reference==='helix')?'The dashed helix top turn is for reference only. The ruler skips it.':'',
  !board&&parts[n].turn.startsWith('Turn')?parts[n].turn+' after marking.':''
 ].filter(Boolean).join(' ');
 const buttons=switches.map((t,i)=>`<button data-toe="${i}">${t.name}</button>`).join('');
 const toeBox=buttons?`<div class="switches"><b>Turnouts</b>${buttons}<small>Marks the center at the single end. Check the actual switch before drilling.</small></div>`:'';
 return header+`<div class="card center-view">${view(id)}${toeBox}<div class="note">${icon('info',19)}<span>${instructions}</span></div></div>
 ${liftPanel(id)}<section class="card offsets track-offsets"><div class="rowtitle"><h2>${icon('ruler',21)} Track offsets</h2><button class="textlink" data-do="csv">${icon('download',16)} CSV</button></div>
 ${offsetControls()}<p>Invert ruler changes where the slider starts. Invert offsets measures the crossings from the opposite edge. The CSV uses the selected directions in decimal inches. Check the marks against the track before fastening it.</p></section>
 <div class="links">${jump}</div>`
}

// Intersect paths independently, including both legs of a turnout. Collapse
// duplicate hits at shared ends within one piece and one type of track.
// Reflection works in either direction. Store measurements from the chosen
// edges and convert them back to physical coordinates only for drawing.
const reflect=(value,length,flip)=>flip?length-value:value;
function trackGroups(set,p,axis,flips){
 const groups=new Map();
 for(const line of measuredLines(set)){
  const kind=category(line),name=title(line.n)+(kind==='Track'?'':' · '+kind);
  if(!groups.has(name))groups.set(name,{name,kind,sections:[]});
  const pts=line.points.map(([x,y])=>{
   const right=reflect(x-p.x,p.w,flips[0]),down=reflect(y-p.y,p.h,flips[1]);
   return axis?[down,right]:[right,down]
  });
  groups.get(name).sections.push(pts);
 }
 return [...groups.values()];
}
function crossings(group,x){
 return group.sections.flatMap(points=>intersections(points,x)).sort((a,b)=>a-b)
  .filter((y,i,r)=>!i||y-r[i-1]>.0005)
}
const readingOf=t=>fractions?inch(t):fmt3(t)+'″';
function setupTracks(id,keep){
 const set=letter.includes(id)?inSheet(id):[id],p=stock(id),axisInput=$('#axis'),inp=$('#station');
 const ruler=$('#ruler'),flips=keep?.flips||[false,false];
 ruler.oninput=()=>slideTo(ruler.valueAsNumber,true);
 ruler.onkeydown=e=>{
  const right=report.reverse?-1/16:1/16;
  const steps={ArrowLeft:-right,ArrowDown:-1/16,ArrowRight:right,ArrowUp:1/16,PageUp:1,PageDown:-1};
  if(!Object.hasOwn(steps,e.key))return;
  e.preventDefault();
  slideTo(ruler.valueAsNumber+steps[e.key],true);
 };
 if(!keep)axisInput.value=p.h>p.w?'1':'0';
 function calc(reset){
  const axis=+axisInput.value,len=axis?p.h:p.w,groups=trackGroups(set,p,axis,flips);
  const reverse=flips[axis],opposite=flips[1-axis];
  const directions=[flips[0]?'Left':'Right',flips[1]?'Up':'Down'];
  const along=directions[axis],across=directions[1-axis];
  const corner=(flips[1]?'bottom':'top')+(flips[0]?' right':' left');
  const zero=[p.x+(flips[0]?p.w:0),p.y+(flips[1]?p.h:0)];
  $('#ruler-origin').setAttribute('transform',`translate(${zero.join(' ')})`);
  $('#from-corner').textContent='From '+corner;
  $('#flip-ruler').setAttribute('aria-pressed',String(reverse));
  $('#flip-offsets').setAttribute('aria-pressed',String(opposite));
  ruler.dir=reverse?'rtl':'ltr';
  axisInput.innerHTML=directions.map((dir,i)=>`<option value="${i}">${dir}, then ${directions[1-i].toLowerCase()}</option>`).join('');
  axisInput.value=String(axis);
  for(const tick of $$('#drawing [data-right],#drawing [data-down]')){
   const horizontal=tick.dataset.right!==undefined;
   tick.textContent=horizontal?reflect(+tick.dataset.right,p.w,flips[0]):reflect(+tick.dataset.down,p.h,flips[1]);
  }
  const headers=[along,...groups.map(g=>across+' · '+g.name)];
  const row=(x,dec=false)=>[dec?fmt3(x):readingOf(x),...groups.map(g=>
    crossings(g,x).map(dec?fmt3:readingOf).join(' / ')||'—')];
  const marks=new Set([0,len]);
  for(let x=+$('#step').value;x<len;x+=+$('#step').value)marks.add(x);
  for(const g of groups)for(const points of g.sections){
   const xs=points.map(v=>v[0]);
   for(const x of [xs[0],xs.at(-1),Math.min(...xs),Math.max(...xs)])marks.add(Math.max(0,Math.min(len,x)));
  }
  const rows=[...marks].sort((a,b)=>a-b).filter((v,i,r)=>!i||v-r[i-1]>.0005)
   .map(x=>[x,row(x)]).filter(([,r])=>r.slice(1).some(v=>v!=='—'));
  report={n:id,axis,len,row,rows,headers,groups,p,set,flips,along,across,reverse,opposite,corner,zero,directions};
  inp.max=len;
  ruler.max=len;
  $('#ruler-axis').textContent=along.toLowerCase();
  if(reset){
   const preferred={T1:40,T2:35,Lift:41,L7:60};
   const center=axis===(p.h>p.w?1:0)&&selected in preferred?preferred[selected]:Math.round(len/2);
   inp.value=groups.some(g=>crossings(g,center).length)?center:rows[Math.floor(rows.length/2)]?.[0]??0;
  }
  $('#offsettable').innerHTML='<table><thead><tr>'+headers.map(s=>'<th>'+s+'</th>').join('')+'</tr></thead><tbody>'+
    rows.map(([x,r])=>`<tr><td><button data-station="${x}">${r[0]}</button></td>${r.slice(1).map(m=>'<td>'+m+'</td>').join('')}</tr>`).join('')+'</tbody></table>';
  $('#tablemore summary').textContent='All offsets ('+rows.length+' marks)';
  showTrack(false);
 }
 function changeView(axis,flip){
  // Pivot about the selected point or the crossing nearest the middle.
  // Keep that point for a second swap so the ruler returns to the same mark.
  const {point,anchor}=report;
  if(flip!=null)flips[flip]=!flips[flip];
  axisInput.value=String(axis);
  if(!anchor){calc(true);return}
  const distance=axis?anchor[1]-p.y:anchor[0]-p.x;
  inp.value=+reflect(distance,axis?p.h:p.w,flips[axis]).toFixed(6);
  calc(false);
  report.anchor=anchor;
  if(point&&flip!=null)pinTrack(point)
 }
 axisInput.onchange=()=>changeView(+axisInput.value);
 $('#swap-axis').onclick=()=>changeView(1-report.axis);
 $('#flip-ruler').onclick=()=>changeView(report.axis,report.axis);
 $('#flip-offsets').onclick=()=>changeView(report.axis,1-report.axis);
 $('#step').onchange=()=>{
  const {point,anchor}=report;
  calc(false);report.anchor=anchor;
  if(point)pinTrack(point)
 };
 inp.oninput=()=>showTrack(false);
 inp.onkeydown=e=>{if(e.key==='Enter')showTrack(true)};
 calc(!keep);
 if(keep?.anchor)report.anchor=keep.anchor;
 if(keep?.point)pinTrack(keep.point)
}

// Share one position between the drawing, the touch slider and the exact input.
// Keep full precision at the two edges, including nonstandard blank sizes.
function slideTo(value,follow=false){
 const step=fractions?16:1000000;
 const rounded=Math.round(value*step)/step;
 const distance=value>=report.len?report.len:Math.max(0,Math.min(report.len,rounded));
 const inp=$('#station');
 if(distance!==inp.valueAsNumber||report.point){
  inp.value=distance;
  showTrack(false)
 }
 // When using the slider at high zoom, keep the line in the viewport.
 if(follow&&zoom>1){
  const {axis,p}=report,pan=$('#pan'),bounds=pan.getBoundingClientRect();
  const m=$('#drawing').getScreenCTM();
  const position=reflect(distance,report.len,report.reverse);
  const pos=axis?m.d*(p.y+position)+m.f-bounds.top:m.a*(p.x+position)+m.e-bounds.left;
  const size=axis?pan.clientHeight:pan.clientWidth,margin=Math.min(65,size/3);
  const delta=pos-Math.min(size-margin,Math.max(margin,pos));
  if(axis)pan.scrollTop+=delta;
  else pan.scrollLeft+=delta;
 }
}
function displayTrack(art,message,go){
 // Hide ruler numbers behind the current mark, including partially covered digits.
 const {point,axis}=report,distance=$('#station').valueAsNumber;
 const ruler=$('#ruler');
 if(art)ruler.value=distance;
 const label=art?readingOf(distance):'—';
 $('#ruler-value').textContent=label;
 ruler.setAttribute('aria-valuetext',report.along+' '+label);
 const position=reflect(distance,report.len,report.reverse);
 const x=point?point.x:axis?NaN:position,y=point?point.y:axis?position:NaN;
 for(const tick of $$('#drawing [data-right],#drawing [data-down]')){
  const delta=tick.dataset.right===undefined?tick.dataset.down-y:tick.dataset.right-x;
  tick.style.visibility=art&&Math.abs(delta)<6.5?'hidden':'visible';
 }
 $('#locator').innerHTML=art;
 $('#readout').hidden=false;
 $('#readout').innerHTML=message;
 $('#previewmark').innerHTML=message;
 if(go){zoomTo(1);$('.visual').scrollIntoView({block:'center'})}
}
// Keep the number next to its crossing. When several tracks are close,
// fan the labels out and draw a short leader back to each dot.
function measureLabels(axis,fix,hits,p,u){
 if(!hits.length)return '';
 const space=2.55*u;
 const lower=(axis?p.x:p.y)+space/2,upper=lower+(axis?p.w:p.h)-space;
 const sorted=hits.sort((a,b)=>a.at-b.at);
 if(upper-lower<(hits.length-1)*space)return '';
 let next=lower;
 for(const hit of sorted){
  hit.label=Math.max(next,hit.at);
  next=hit.label+space
 }
 next=upper;
 for(const hit of [...sorted].reverse()){
  hit.label=Math.min(next,hit.label);
  next=hit.label-space
 }
 // Keep the labels on one side through the middle of the drawing.
 const span=axis?p.h:p.w;
 const sign=fix-(axis?p.y:p.x)<Math.min(12*u,span/2)?1:-1;
 const xy=(a,b)=>axis?[b,a]:[a,b];
 return sorted.map(hit=>{
  const value=readingOf(hit.offset);
  const w=Math.max(5.8,value.length*1.02+.85)*u;
  const [x,y]=xy(fix+sign*(2.2*u+w/2),hit.label);
  const leader=ln(...xy(fix,hit.at),...xy(fix+sign*2.2*u,hit.label),hit.color,.13*u);
  const angle=axis?`transform="rotate(-90 ${x} ${y})"`:'';
  return leader+`<g ${angle}><rect x="${x-w/2}" y="${y-1.13*u}" rx="${.43*u}" width="${w}" height="${2.26*u}" fill="white" stroke="${hit.color}" stroke-width="${.1*u}"/>${text(x,y,value,1.55*u,700,hit.color)}</g>`
 }).join('')
}
function axisMark(x,y,distance,vertical,p,u){
 const value=readingOf(distance),w=(value.length*1.08+1)*u;
 if(vertical)y=Math.max(p.y+w/2,Math.min(y,p.y+p.h-w/2));
 else x=Math.max(p.x+w/2,Math.min(x,p.x+p.w-w/2));
 const angle=vertical?`transform="rotate(-90 ${x} ${y})"`:'';
 const grip=report.point?'':`class="ruler-hit ${vertical?'slide-y':'slide-x'}"`;
 return `<g ${angle} ${grip}><rect x="${x-w/2}" y="${y-1.28*u}" width="${w}" height="${2.56*u}" rx="${.45*u}" fill="#8d341d"/>${text(x,y,value,1.64*u,700,'white')}</g>`
}

function showTrack(go){
 const {axis,p,groups,along,across,len,n}=report,inp=$('#station');
 let x=inp.valueAsNumber;
 report.point=null;report.anchor=null;
 // A displayed end such as 43.950 can be a hair beyond the recorded 43.949999.
 if(x>len&&x-len<=.0005){x=len;inp.value=len}
 if(!Number.isFinite(x)||x<0||x>len){
  displayTrack('','Enter a distance from 0 to '+inch(len)+'.',false);
  return
 }
 const position=reflect(x,len,report.reverse);
 const u=+$('#drawing').dataset.unit,fix=(axis?p.y:p.x)+position;
 const rule=axis?[p.x,fix,p.x+p.w,fix]:[fix,p.y,fix,p.y+p.h];
 let art=ln(...rule,'#ad3f1d',.17*u,`${.52*u} ${.32*u}`),marks='';
 // Extend the invisible grab area across the gaps in the dash pattern.
 art+=`<line class="ruler-hit ${axis?'slide-y':'slide-x'}" x1="${rule[0]}" y1="${rule[1]}" x2="${rule[2]}" y2="${rule[3]}" stroke="transparent" vector-effect="non-scaling-stroke" stroke-width="24"/>`;
 const hits=[];
 art+=axis?axisMark(p.x-2.6*u,fix,x,true,p,u):axisMark(fix,p.y-2.5*u,x,false,p,u);
 const start=`<span>From ${report.corner} of ${origin(n)} · ${along} <b>${readingOf(x)}</b></span>`;
 for(const group of groups){
  const values=crossings(group,x);
  if(!values.length)continue;
  for(const y of values){
   const at=(axis?p.x:p.y)+reflect(y,axis?p.w:p.h,report.opposite);
   hits.push({at,offset:y,color:inks[group.kind]});
  }
  marks+=`<span style="color:${inks[group.kind]}">${group.name} · ${across} <b>${values.map(readingOf).join(' / ')}</b></span>`
 }
 const middle=axis?p.x+p.w/2:p.y+p.h/2;
 const nearest=hits.reduce((a,b)=>Math.abs(b.at-middle)<Math.abs(a.at-middle)?b:a,{at:Infinity});
 const cross=hits.length?nearest.at:middle;
 report.anchor=axis?[cross,fix]:[fix,cross];
 art+=measureLabels(axis,fix,hits,p,u);
 for(const hit of hits)art+=dot(...(axis?[hit.at,fix]:[fix,hit.at]),.53*u,hit.color,'#fff',.18*u);
 displayTrack(art,start+(marks||'<span>No track to measure here.</span>'),go)
}
function pinTrack(point,go=false){
 const {x,y,name}=point,{p,n,axis}=report;
 const u=+$('#drawing').dataset.unit,k='#ad3f1d';
 report.point=point;report.anchor=[x,y];
 const {zero,directions,corner}=report,dx=Math.abs(x-zero[0]),dy=Math.abs(y-zero[1]);
 $('#station').value=+(axis?dy:dx).toFixed(6);
 const art=ln(x,zero[1],x,y,k,.2*u)+ln(zero[0],y,x,y,k,.2*u)+dot(x,y,.62*u,k,'white',.16*u)+
  axisMark(x,p.y-2.5*u,dx,false,p,u)+axisMark(p.x-2.6*u,y,dy,true,p,u);
 const message=`<span><b>${name}</b> · From ${corner} of ${origin(n)}</span><span>${directions[0]} <b>${readingOf(dx)}</b></span><span>${directions[1]} <b>${readingOf(dy)}</b></span>`;
 displayTrack(art,message,go)
}
function markToe(index){
 const t=toesOf(report.set)[index];
 pinTrack({...t,name:title(t.n)+' · '+t.name},true)
}
function snapTrack(e){
 if(!$('#station'))return false;
 const svg=$('#drawing'),matrix=svg.getScreenCTM();
 const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
 const set=report.set;
 let best=12/matrix.a,hit;
 const consider=(x,y,name)=>{
  const distance=Math.hypot(q.x-x,q.y-y);
  if(distance<best){hit={x,y,name};best=distance}
 };
 for(const t of toesOf(set))consider(t.x,t.y,title(t.n)+' · '+t.name);
 if(!hit||best*matrix.a>5){
  for(const line of measuredLines(set)){
   const a=line.points;
   for(let i=1;i<a.length;i++){
    const [x,y]=a[i-1],dx=a[i][0]-x,dy=a[i][1]-y;
    const t=Math.max(0,Math.min(1,((q.x-x)*dx+(q.y-y)*dy)/(dx*dx+dy*dy||1)));
    consider(x+t*dx,y+t*dy,title(line.n)+' · '+category(line));
   }
  }
 }
 if(hit)pinTrack(hit);
 return Boolean(hit)
}

function csvFile(){
 const {n,headers,rows,row}=report;let values=[headers,...rows.map(r=>row(r[0],true))].map(a=>a.map(s=>'"'+s.replace(/—/g,'').replace(/"/g,'""')+'"').join(',')).join('\r\n');
 saveAs(new Blob([values],{type:'text/csv'}),(trackMode?'HART-56K-track-':'HART-56K-')+n+'-offsets-inches.csv')
}
function cutReadout(e){
 const s=$('#drawing');
 placeCutPoint(new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse()))
}
function placeCutPoint(q){
 const board=mode==='sheets',s=$('#drawing');
 const p=board?{x:0,y:0,w:96,h:48}:part(selected),x=q.x-p.x,y=q.y-p.y;
 if(x<0||x>p.w||y<0||y>p.h)return;
 cutPoint=q;
 const u=+s.dataset.unit,k='#17447b';
 $('#locator').innerHTML=ln(q.x,p.y,q.x,p.y+p.h,k,.14*u,'.5 .24')+ln(p.x,q.y,p.x+p.w,q.y,k,.14*u,'.5 .24')+dot(q.x,q.y,.5*u,k);
 $('#readout').innerHTML='<span>From '+(board?'sheet '+selected:title(real(selected)))+' top left</span><span>Right <b>'+inch(x)+'</b></span><span>Down <b>'+inch(y)+'</b></span><span>Approx.</span>';
}
function layoutMap(base){
 const list=Object.keys(data.parts).filter(n=>n!=='B1' && (sheetOf(n)<'E')===base);
 let elems='',labs='';
 const xy={N1:[47,12],N2:[123,11],B3:[191,11],W1:[12,44],W2:[12,110],W3:[12,200],B2:[193,73],H1:[74,85],H2:[125,80],L2:[12,12],L3:[84,5.6],L4:[154,5.2],L5N:[200,12],L5S:[201,76],Cap:[107,102],L1:[3.5,72],L9:[3.5,126.85],S1:[5.9,184],S2:[57,170],S4:[54,199]};
 for(let n of list){
  const p=parts[n],map=point=>installed(n,point);
  let outline=p.edges.map(map);
  if(n==='B2')outline=outline.map(([x,y])=>[Math.max(154,x),y]);
  let body=poly(outline,color(n)[0],color(n)[1],.72)+tabArt(n,installed);
  if(n==='L5S')labs+=linkShape('T2',poly(data.t2.map(map),'#ffe0a2','#9a582d',.6,trackMode?'class="tongue-lines"':''));
  if(n==='B2')labs+=linkShape('Lift',poly(p.cuts[0].points.map(map),'#fcdd9b',trackMode?'none':red,.46,trackMode?'class="tongue-lines"':''));
  const [x,y]=xy[n],sm=['L1','L9','S1','Cap'].includes(n);
  const label=text(x,y,n,sm?6.4:7.5,700,color(n)[2],'middle',sm&&n!=='Cap'?`transform="rotate(-90 ${x} ${y})"`:'');
  elems+=linkShape(n,body+label);
 }
 if(base)labs+=linkShape('B1',ln(125,79,154,79,dgray,.6)+text(122,79,'B1 · installed',6.6,700,ink,'end'))+linkShape('Lift',ln(175,81,175,95,dgray,.6)+text(175,100,'B2 lift',6.6,700,ink));
 else labs+=linkShape('T2',ln(180,27,202,41,dgray,.6)+text(178,27,'T2',6.6,700,ink,'end'))+linkShape('L7',ln(143,49,156,74,dgray,.6)+text(142,45,'L7',6.6,700,ink));
 return `<div class="card mapcard"><h2>${base?'¾″ · Base':'½″ · Upper deck & ramps'}</h2><svg viewBox="-6 -7 224 269" aria-label="Select a part in the ${base?'base':'upper deck'}">${elems+labs}${trackMode?trackArt(list,2.15,installed):''}</svg></div>`
}
function layout(){return head('Neville Island <i></i> North up','Main-level layout',null)+'<div class="mapgrid">'+layoutMap(true)+layoutMap(false)+'</div><div class="links">'+oneFile('Plywood-Cuts','Complete cut plan')+oneFile('Full-Size-Cuts','All full-size sheets')+'</div>'}

// Keep the PDF assets out of the initial page request. Each pack is a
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
  saveAs(new Blob([bytes], {type:'application/pdf'}), 'HART-56K-' + name + '.pdf');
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
  const html = document.implementation.createHTMLDocument('HART 5.6K · Cut book');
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
    'HART-56K-Cut-Book.html');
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
 let items=[['Pivots','Radii and pivot points','Plywood and foam · printable marking guides'],['Plywood-Cuts','Complete cut plan','Overview and sheets A–I · 10 pages'],['Full-Size-Cuts','Main-level full-size patterns','One drawing per sheet · 9 pages']];
 items.push(['Lower-Level','Lower deck and curved B4 returns','Room plan and pivot marks · 2 pages'],['Lower-Closet-Patterns','B4, B3a and B2a at full size','Lower level · 3 patterns at 1:1']);
 if(['F1','F2','FW1','FW2','W2','T1','S2','foam'].includes(selected))items.unshift(['foam-T1','W2 and W1 foam','Tongue cuts and spacer heights · 2 pages']);
 if(mode==='sheets'&&!isFoam(selected))items.unshift(['sheet-'+selected,'Sheet '+selected,'Letter · dimensions and cutting notes'],['pattern-'+selected,'Sheet '+selected+' at full size','Pattern at 1:1']);
 if(mode==='parts'&&!isFoam(selected)&&selected!=='B1'){
  const n=real(selected);items.unshift(['part-'+n,title(n)+' at full size','Individual blank · 1:1 pattern']);
  if(sources['detail-'+n])items.unshift(['detail-'+n,n+' dimension sheet',n==='S2'?'Tab template on page 3 · print at 100%':'Detailed marking guide · letter']);
 }
 $('#files').innerHTML=`<div class="rowtitle"><h2 id="fileTitle">Downloads</h2>${icbtn('dismiss','Close','x')}</div>
 <p>The pivot guide covers plywood and foam. Use Print for the current view. Check both scale bars on full-size patterns at 100%.</p>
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
function clearpoint(){cutPoint=null;reading=false;$('#locator').innerHTML='';$('#readout').hidden=true;$('.measure')?.setAttribute('aria-pressed','false');$('#pan').classList.remove('reading')}
function showDrawer(v){document.body.classList.toggle('drawer',v);if(v&&!matchMedia('(pointer: coarse)').matches)$('#search').focus()}
function zoomRoom(){
 const wide=document.body.classList.toggle('wide');
 $('[data-do=wide]').innerHTML=icon(wide?'x':'expand',19);
 $('[data-do=wide]').setAttribute('aria-label',wide?'Close expanded drawing':'Expand drawing');$('[data-do=wide]').title=wide?'Close expanded drawing':'Expand drawing';
 zoomTo(1);$('[data-do=wide]').focus({preventScroll:true});
}
const commands={mark:toggleDone,files:downloads,dismiss:()=>$('#files').close(),clear:()=>{q='';$('#search').value='';filter();$('#search').focus()},browse:()=>showDrawer(true),print:()=>{if(document.body.classList.contains('wide'))zoomRoom();zoomTo(1);window.print()},minus:()=>zoomTo(zoom-.5),plus:()=>zoomTo(zoom+.5),reset:()=>zoomTo(1),wide:zoomRoom,read:()=>{
 if(reading){clearpoint();return}
 reading=true;$('#locator').innerHTML='';$('.measure').setAttribute('aria-pressed','true');$('#readout').hidden=false;$('#readout').textContent='Tap the drawing for approximate distances from its top left.';$('#pan').classList.add('reading')
},csv:csvFile,locate:()=>trackMode?showTrack(true):showMark(true),clearpoint};
function filter(){
 q=$('#search').value;refreshList();$('#library').scrollTop=0;
 $('.searchbar kbd').hidden=Boolean(q);$('.searchbar button').hidden=!q;
}
document.addEventListener('input',e=>{if(e.target.id==='search')filter()});
document.addEventListener('change',e=>{
 if(e.target.id!=='show-tongues')return;
 showTongues=e.target.checked;
 document.body.classList.toggle('hide-tongues',!showTongues);
 try{localStorage.setItem(tongueKey,showTongues?'on':'off')}catch{}
});
let drag=null,moved=false;
document.addEventListener('pointerdown',e=>{
 if(drag||e.button!==0||e.isPrimary===false)return;
 moved=false;
 const start={id:e.pointerId,x:e.clientX,y:e.clientY};
 if(e.target.closest('.ruler-hit')){
  // The labels are replaced every frame. Capture on the stable SVG instead.
  const svg=$('#drawing');
  const inverse=svg.getScreenCTM().inverse();
  drag={...start,svg,inverse,initial:$('#station').valueAsNumber,axis:report.axis};
  svg.setPointerCapture(e.pointerId);
  svg.classList.add(drag.axis?'slide-y':'slide-x');
  e.preventDefault();
  return
 }
 const p=e.target.closest('#pan.zoomed');
 if(p&&e.pointerType==='mouse'){
  drag={...start,a:p.scrollLeft,b:p.scrollTop,p};
  e.preventDefault()
 }
});
function dragMove(e){
 if(!drag||drag.id!==e.pointerId)return;
 const {x,y,svg,inverse,axis,p}=drag,dx=e.clientX-x,dy=e.clientY-y;
 if(!moved&&Math.abs(dx)+Math.abs(dy)<3)return;
 moved=true;
 if(svg){
  // A delta keeps the handle under the pointer when grabbed off center.
  const delta=axis?inverse.b*dx+inverse.d*dy:inverse.a*dx+inverse.c*dy;
  slideTo(drag.initial+(report.reverse?-delta:delta))
 }else{
  p.scrollLeft=drag.a-dx;p.scrollTop=drag.b-dy
 }
}
function finishDrag(e){
 if(!drag||(e.pointerId!=null&&drag.id!==e.pointerId))return;
 if(e.type==='pointerup'&&drag.svg)dragMove(e);
 drag.svg?.classList.remove('slide-x','slide-y');
 drag=null
}
document.addEventListener('pointermove',dragMove);
for(const event of ['pointerup','pointercancel','lostpointercapture','blur'])window.addEventListener(event,finishDrag);
document.addEventListener('click',e=>{
 const t=e.target;
 if($('#files').open&&t===$('#files')){let r=t.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)t.close();return}
 if(document.body.classList.contains('drawer')&&!t.closest('#side')){showDrawer(false);e.preventDefault();return}
 if(t.closest('#pan')&&(moved||reading)){e.preventDefault();if(!moved&&reading)cutReadout(e);return}
 if(trackMode&&t.closest('#drawing')&&snapTrack(e)){e.preventDefault();return}
 const toe=t.closest('[data-toe]');
 if(toe){markToe(+toe.dataset.toe);return}
 const units=t.closest('[data-units]');
 if(units){setUnits(units.dataset.units,'[data-units="'+units.dataset.units+'"]');return}
 let b=t.closest('[data-do],[data-pdf],[data-station]');
 if(b){
  if(b.dataset.pdf || b.dataset.do === 'offline') downloadFile(b);
  else if(b.dataset.do)commands[b.dataset.do]();
  else {$('#station').value=b.dataset.station;commands.locate()}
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
window.addEventListener('hashchange',()=>render());
window.addEventListener('beforeprint',()=>{if($('#pan'))zoomTo(1)});
render();

})({...cutBook,tracks:trackCuts,foam:foamCuts});
