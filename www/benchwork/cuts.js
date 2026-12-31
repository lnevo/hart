(function startCutBook(data) {
'use strict';
const benchURL=location.protocol==='file:'&&!location.pathname.includes('/benchwork/')?'HART-56M-Benchwork-3D.html':'index.html';
const $=sel=>document.querySelector(sel), $$=sel=>Array.from(document.querySelectorAll(sel));
const { files: pdfs, sources, foam, tracks } = data;
const parts={...data.parts,...foam.parts};
const foamIds=Object.keys(foam.parts), foamBoards=['F1','F2'];
const isFoam=id=>id==='foam'||foamBoards.includes(id)||foamIds.includes(id);
const notes={...data.notes,
  FW1:{name:'West shelf · foam',marks:[['Length','96″'],['Width','23⅞″']],steps:['Rip the full strip. Work from the right end that meets W2.','Cut J and K through the foam from the right edge to the red dots. Keep the end between the dots attached.','Turn the strip right a quarter turn. Butt the north end against N1 and leave ⅛″ clear of the wall. Match the rise at W2.']},
  FN1:{name:'North shelf · foam',marks:[['Depth','23⅜″'],['Radius','10″'],['Pin right / down','10″ / 10″']],steps:['Mark the top-left arc from the two straight edges. Keep the corner that comes off for F.','Fit the round corner under the backdrop. The opposite end meets N2.']},
  FF:{name:'Inside corner · foam',marks:[['Straight edges','10″ each'],['Inside radius','10″']],steps:['Save the curved corner from N1. It is already cut.','Slide it into the inside corner between N1 and W1 without turning it.']},
  FW3:{name:'South end · foam',marks:[['Width','23⅞″'],['Length','48″']],steps:['Crosscut this piece first so you have the full 48″.','Butt it against W2. Stop at the peninsula edge. Leave 36″ of W3 clear for the southwest bridge.']},
  FN2:{name:'North end · foam',marks:[['Rough length','57⅞″'],['Depth','23⅜″'],['Front bend starts','27.265″ right'],['Right edge','17.355″']],steps:['Leave the blank at 57⅞″ until you fit the end to the wall. The drawn outline ends at 57.855″.','Use the edge offsets to ease the front right corner. Match it to the plywood before gluing.']},
  FW2:{name:'West middle · foam',marks:[['Length','51½″'],['Width','23⅞″'],['Pocket depth','Match the thickness of S2']],steps:['Cut J and K through the foam from the top edge to the left edge. Keep all three pieces.','Turn right a quarter turn. Match J and K to W1 and raise the strip on spacers above flat W2. Leave the bridge route flat.','Trace the S2 tab on the gold area. Recess only the thickness of S2. Leave foam under it and check the grade before gluing.']}
};
const paths={...tracks.guides,...foam.guides};
let trackMode=false,showTongues=true;
const tongueKey='hart-cuts-show-tongues';
try{showTongues=localStorage.getItem(tongueKey)!=='off'}catch{}
const letter=[...'ABCDEFGHI',...foamBoards], ids=Object.keys(parts),parent={T1:'W2',Lift:'B2',L7:'H2',T2:'L5S'}, real=id=>parent[id]||id,part=id=>parts[real(id)],sheetOf=id=>part(id).sheet;
const inSheet=s=>ids.filter(i=>parts[i].sheet===s), blanks=s=>inSheet(s).filter(n=>n!=='B1'),extra=id=>Object.keys(parent).find(k=>parent[k]===id);
const names={F1:'North & west shelves',F2:'Shelf ends & west middle',A:'North wall',B:'West wall & foam lift',C:'B1 remnant',D:'Closet bases',E:'Yard & northwest corner',F:'South peninsula & north shelf',G:'South peninsula nose',H:'Yard & closet opening',I:'South closet & T2'};
const actions={
 F1:'Rip W1 at 23⅞″. Cut N1 to 23⅜″ deep and round its wall corner with a 10″ radius. Save the offcut for F. Cut J and K on W1 to the stop dots.',
 F2:'Crosscut W3 at 23⅞″ first. Split the rest into two strips for N2 and W2. Cut J and K through W2 foam. Keep all three pieces. Gold marks the shallow S2 pocket.',
 A:'Round the top left of N1 to R10. Pin 10″ right and 10″ down to match FN1. Leave the 13⅞″ × 4½″ tongue on N2. Check the gap behind the plywood before you mark it.',
 B:'Check the rip first. W2, W3 and a ⅛″ kerf use all 48″. Keep W2 flat. Cut J and K only in the foam. Fit spacers between W2 and the foam. Gold marks S2 above W2.',
 C:'Cut W1 from the clear corner of the remnant. B1 is already installed. Its dashed shape is approximate.',
 D:'Mark both 23″ arcs first. Lay B2 back up and B3 face up. Leave an extra ½″ on the B2 tab until it fits B1.',
 E:'Mark L2 before cutting H1. Set the trammel pin 56.696″ right and 36.475″ down from the sheet’s top left. Swing a 31″ arc. Round the top right of L2 to R10 with the pin 86″ right and 10″ down.',
 F:'Start B at the top and C3 at the right. Stop at the dots and leave both ends attached.',
 G:'Keep the corner square. Start A at 7.685″ and keep the gold tab. Start the smooth outside edge at 12.200″ and blend into R18. Leave the divider recess clear.',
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
const key='hart56m-cutbook-6';
try{const inherited=localStorage.getItem(key)??localStorage.getItem('hart56l-cutbook-6')??localStorage.getItem('hart56k-cutbook-6');const prev=inherited===null;
const v=JSON.parse(prev?localStorage.getItem('hart56e-cutbook-4'):inherited);
if(prev && Array.isArray(v))for(const n of ['S1','L9','S2'])if(v.includes(n))v.splice(v.indexOf(n),1);if(Array.isArray(v))completed=new Set(v.filter(id=>ids.includes(id)&&(localStorage.getItem(key)!==null||!['N1','L2'].includes(id))));}catch(e){}
const finished=s=>blanks(s).every(n=>completed.has(n));
function renderHeader(){
 const area=({N1:'north',N2:'north',L2:'north',L3:'north',L4:'north',FN1:'north',FN2:'north',FF:'north',A:'north',F1:'north',B:'west',C:'west',F2:'west',W1:'west',W2:'west',W3:'west',FW1:'west',FW2:'west',FW3:'west',L1:'west',L9:'west',S1:'south',S2:'south',S4:'south',F:'south',G:'south',D:'T2',I:'T2',B2:'T2',B3:'T2',L5S:'T2',L5N:'T2',Lift:'T2',T1:'T1',T2:'T2',B1:'helix',H1:'helix',H2:'helix',E:'helix',H:'helix'})[selected]||'full';
 const brand='<svg class="rails" viewBox="0 0 43 40" fill="none" stroke="currentColor" stroke-width="3.2"><path d="M16 4 5 36M27 4l11 32M11 8h21M8.5 15h26M5 23h33M1 33h41"/></svg>';
 $('#top').innerHTML=`<div class="branding"><a href="${location.protocol==='file:'?route('E'):'../index.html'}" aria-label="HART Railroad home" >${brand}<span>HART<small>RAILROAD</small></span></a><a class="bookname" href="${route('E')}">Cut book</a></div>
 <nav aria-label="Main">${[['sheets','Cut sheets',focusSheet],['parts','Parts',focusPart],['foam','Foam','F1'],['map','Layout','layout']].map(([m,l,id])=>`<a href="${route(id)}" ${(isFoam(selected)?m==='foam':mode===m)?'aria-current="page"':''} data-tab="${m}">${icon(m,19)}${l}</a>`).join('')}</nav>
 <div class="tools"><span>5.6M · NW corner</span><a class="benchlink" aria-label="Benchwork 3D" href="${benchURL}#${area}"><svg viewBox="0 0 24 24" height="20" width="20" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true"><path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10"/></svg><span>Benchwork 3D</span><b>3D</b></a>${location.protocol==='file:'?'':'<a class="buildlink" href="../build/index.html"><span class="long">Back to </span>The Build</a>'}${location.protocol==='file:'?'':'<button type="button" class="lightmode" aria-label="Switch light and dark mode" title="Switch light and dark mode"><svg viewBox="0 0 20 20" width="17" height="17" aria-hidden="true"><circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10 2a8 8 0 0 0 0 16Z" fill="currentColor"/></svg></button>'}<button class="files"  data-do="files" aria-label="Downloads">${icon('download')}<span>Downloads</span></button></div>`;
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
const blendPanel=`<section class="card lap"><h2>S2 · Smooth edge at FW2</h2><p>Start the outer edge at 12.200″ on the top of Sheet G, flush with FW2. Bend a flexible strip through the offsets to 18.611″ right, 7.549″ down. Continue on the 18″ radius. Keep cut A and the tab intact.</p><p>Measure from the top left of Sheet G. Choose Decimal for precise offsets or use the full-size pattern.</p><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(122px,1fr));gap:6px;margin:12px 0;font-variant-numeric:tabular-nums"><div style="padding:8px;background:#eef5f2;border-radius:6px">0″ down<br><b>12.200″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">1″ down<br><b>12.793″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">2″ down<br><b>13.451″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">3″ down<br><b>14.181″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">4″ down<br><b>14.991″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">5″ down<br><b>15.887″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">6″ down<br><b>16.876″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">7″ down<br><b>17.967″ right</b></div><div style="padding:8px;background:#eef5f2;border-radius:6px">7.5492″ down<br><b>18.611″ right</b></div></div><div class="links"><a class="textlink" href="${benchURL}#T1/joint">Inspect the smooth joint in 3D ↗</a></div></section>`;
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
    <svg viewBox="0 0 340 198" role="img" aria-label="Spacers rest on flat W2. The S2 tab sits flush in the foam. Cork runs across both.">
     <g stroke-width="1.2" stroke-linejoin="round">
      <path d="M12 145 H237 V180 H12 Z" fill="#c6eadf" stroke="#195e55"/>
      <path d="M26 145 V122 L41 121 V145 Z M87 145 V117.9 L102 116.8 V145 Z M164 145 V112.5 L179 111.4 V145 Z M218 145 V108.7 L233 107.6 V145 Z" fill="#c58550" stroke="#92551e"/>
      ${text(124,167,'¾″ flat W2',14,700)+text(284,137,'Spacers',13,700,'#774722')+ln(252,137,227,130,ink,1)}
     </g>
     <g transform="rotate(-4 170 95)" stroke-width="1.2" stroke-linejoin="round">
      <path d="M10 60 H114 V86 H236 V112 H10 Z" fill="#c7e0f7" stroke="#376592"/>
      <path d="M114 60 H330 V86 H114 Z" fill="#ffd477" stroke="#885715"/>
      <path d="M10 51 H330 V60 H10 Z" fill="#bf9169" stroke="#7e5c42"/>
      ${text(48,33,'Cork',14,700)+ln(48,43,48,55,ink,1.1)}
      ${text(215,73,'½″ S2',15,700,'#60400d')+text(64,88,'1″ foam',15,700,'#204c73')}
      
      ${ln(114,45,236,45,ink,1)+ln(114,40,114,49,ink,1)+ln(236,40,236,49,ink,1)+text(175,31,'≈ '+inch(4.358)+' overlap',14,700)}
     </g>
    </svg>
    <p>Cut J and K only in the foam. Set the spacers on flat W2, then trace the tab on FW2. Recess only the thickness of S2 and keep foam underneath.</p></div>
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
 ${s==='G'?blendPanel:''}${liftPanel(s)}<div class="partgroup"><div class="rowtitle"><h2>Parts on sheet ${s}</h2><span>Right and down from the sheet’s top left</span></div><div class="card tablebox"><table class="stocktable"><thead><tr><th>Part</th><th>Width × depth</th><th>Right</th><th>Down</th><th>Install</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></div>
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
 <div class="links">${isB1?'':oneFile('part-'+n,'Full-size '+title(n)+' pattern')}${sources['detail-'+n]?oneFile('detail-'+n,(isB1?'B1 joint drawing':n+' dimension sheet')+(n==='S2'?' · tab template on page 3':'')):''}<a class="textlink" href="${route(s)}">${icon('sheets',17)} View sheet ${s}</a></div>
 ${liftPanel(id)}${id==='S2'?blendPanel:''}${jointDetail(id)}${['W3','FW3'].includes(id)?'<div class="links"><a class="textlink" href="${benchURL}#south/bridge">36″ southwest bridge in 3D ↗</a></div>':''}<section class="instructions"><h2>${isB1?'Fit to B1':'Marking notes'}</h2><ol>${j.steps.map(x=>'<li>'+x+'</li>').join('')}</ol></section>${!isB1?offsetPanel(n):''}`;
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
 '<footer><span>HART Railroad &nbsp; / &nbsp; Neville Island &nbsp; · &nbsp; 5.6M · NW corner</span><span>Inches · Drawings reduced</span></footer>');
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
 const tip=(off(pin)||second&&off(second))&&!(mark.n==='L2'||mark.name==='Left shoulder'||mark.name==='Outer arc'||mark.name==='Cut A · S4 end')?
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
 if(n==='W2')t+=text(44.7,16.7,'Flat W2',1.25*U,700,green);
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
 if(id==='B1')return '<svg id="drawing" viewBox="101 101 66 35" data-unit=".8" aria-label="Installed B1 between the helix exit and the 13 inch B2 wall tab"><polygon points="106.2218,110.6981 106.6397,110.9276 107.0618,111.1555 107.4877,111.3818 107.9172,111.6067 108.3500,111.8303 108.7856,112.0527 109.2238,112.2741 109.6643,112.4945 110.1068,112.7142 110.5508,112.9332 110.9962,113.1517 111.4425,113.3698 111.8895,113.5877 112.3367,113.8054 112.7840,114.0231 113.2310,114.2410 113.6773,114.4591 114.1227,114.6776 114.5667,114.8966 115.0092,115.1163 115.4497,115.3367 115.8879,115.5581 116.3235,115.7805 116.7563,116.0041 117.1858,116.2290 117.6117,116.4553 118.0338,116.6831 118.4517,116.9127 118.8650,117.1441 119.2735,117.3774 123.6755,109.7524 102.2113,102.5540 102.0000,102.4894 102.0000,108.5896 102.1398,108.6432 102.9752,108.9978 103.7976,109.3814 104.6063,109.7934 105.4000,110.2333 105.8085,110.4667" fill="#f3dbb7" stroke="#26645b" stroke-width="0.12"/><polygon points="123.6755,109.7524 132.5371,112.7243 133.0446,112.8907 133.5521,113.0460 134.0592,113.1900 134.5657,113.3226 135.0711,113.4438 135.5751,113.5536 136.0775,113.6517 136.5779,113.7383 137.0761,113.8133 137.5716,113.8767 138.0643,113.9284 138.5537,113.9686 139.0397,113.9972 139.5219,114.0143 140.0000,114.0200 158.5000,114.0000 158.5000,130.2500 158.0781,130.2481 157.6561,130.2424 157.2341,130.2329 156.8121,130.2198 156.3900,130.2029 155.9679,130.1823 155.5459,130.1582 155.1238,130.1304 154.7017,130.0991 154.2797,130.0642 153.8577,130.0258 153.4358,129.9840 153.0139,129.9387 152.5921,129.8900 152.1704,129.8380 151.7488,129.7826 151.3273,129.7239 150.9059,129.6619 150.4846,129.5967 150.0635,129.5282 149.6425,129.4566 149.2217,129.3818 148.8010,129.3040 148.3806,129.2230 147.9603,129.1390 147.5402,129.0519 147.1203,128.9619 146.7007,128.8690 146.2813,128.7731 145.8621,128.6743 145.4432,128.5726 145.0245,128.4682 144.6061,128.3609 144.1880,128.2509 143.7703,128.1381 143.3528,128.0227 142.9356,127.9045 142.5188,127.7838 142.1023,127.6604 141.6861,127.5345 141.2704,127.4061 140.8550,127.2751 140.4399,127.1417 140.0253,127.0058 139.6111,126.8676 139.1973,126.7269 138.7839,126.5839 138.3710,126.4386 137.9585,126.2910 137.5464,126.1412 137.1348,125.9891 136.7238,125.8349 136.3132,125.6785 135.9031,125.5201 135.4935,125.3595 135.0844,125.1968 134.6759,125.0322 134.2679,124.8656 133.8605,124.6970 133.4536,124.5264 133.0473,124.3540 132.6416,124.1797 132.2365,124.0036 131.8320,123.8257 131.4281,123.6461 131.0249,123.4647 130.6223,123.2816 130.2203,123.0968 129.8190,122.9104 129.4184,122.7224 129.0185,122.5329 128.6192,122.3418 128.2207,122.1492 127.8229,121.9551 127.4258,121.7595 127.0294,121.5626 126.6338,121.3643 126.2390,121.1646 125.8449,120.9637 125.4516,120.7614 125.0591,120.5579 124.6673,120.3532 124.2764,120.1473 123.8864,119.9402 123.4971,119.7321 123.1087,119.5228 122.7212,119.3125 122.3345,119.1011 121.9487,118.8888 121.5638,118.6755 121.1798,118.4613 120.7966,118.2462 120.4145,118.0302 120.0332,117.8134 119.6529,117.5958 119.2735,117.3774" fill="#ade0d0" stroke="#26645b" stroke-width="0.12"/><polygon points="163.0000,117.2500 163.0000,130.2500 158.5000,130.2500 158.5000,117.2500" fill="#d9e4e5" stroke="#26645b" stroke-width="0.12"/><polyline points="102.0000,103.3047 102.0170,103.3102 102.2221,103.3776 102.4268,103.4464 102.6309,103.5167 102.8347,103.5884 103.0379,103.6615 103.2407,103.7360 103.4429,103.8120 103.6447,103.8894 103.8459,103.9682 104.0467,104.0484 104.2469,104.1301 104.4466,104.2131 104.6458,104.2976 104.8444,104.3835 105.0424,104.4708 105.2399,104.5594 105.4368,104.6495 105.6332,104.7410 105.8289,104.8339 106.0241,104.9282 106.2187,105.0239 106.4127,105.1210 106.6060,105.2194 106.7988,105.3193 106.9909,105.4205 107.1823,105.5232 107.3731,105.6272 107.5633,105.7326 107.7528,105.8393 107.9417,105.9475 108.1835,106.0871 108.4253,106.2267 108.6671,106.3662 108.9089,106.5058 109.1507,106.6453 109.3926,106.7849 109.6344,106.9244 109.8763,107.0639 110.1181,107.2034 110.3600,107.3429 110.6019,107.4824 110.8437,107.6219 111.0856,107.7614 111.3275,107.9008 111.5694,108.0403 111.8113,108.1797 112.0532,108.3192 112.2951,108.4586 112.5370,108.5980 112.7789,108.7374 113.0208,108.8768 113.2627,109.0163 113.5046,109.1557 113.7466,109.2950 113.9885,109.4344 114.2304,109.5738 114.4723,109.7132 114.7143,109.8526 114.9562,109.9920 115.1981,110.1313 115.4401,110.2707 115.6820,110.4101 115.9239,110.5494 116.1659,110.6888 116.4078,110.8282 116.6497,110.9675 116.8917,111.1069 117.1336,111.2463 117.3756,111.3856 117.6175,111.5250 117.8594,111.6643 118.1014,111.8037 118.3433,111.9431 118.5853,112.0824 118.8272,112.2218 119.0691,112.3612 119.3111,112.5006 119.5530,112.6399 119.7949,112.7793 120.0368,112.9187 120.2788,113.0581 120.5207,113.1975 120.7626,113.3369 121.0045,113.4763 121.2464,113.6157 121.4883,113.7551 121.7302,113.8946 121.9721,114.0340 122.2140,114.1734 122.4559,114.3129 122.6978,114.4523 122.9397,114.5918 123.1816,114.7313 123.4235,114.8707 123.6653,115.0102 123.9072,115.1497 124.1490,115.2892 124.3909,115.4287 124.6327,115.5683 124.8746,115.7078 125.1164,115.8473 125.3582,115.9869 125.6000,116.1265 125.8419,116.2661 126.0837,116.4057 126.2573,116.5051 126.4315,116.6032 126.6063,116.7001 126.7818,116.7958 126.9578,116.8901 127.1344,116.9832 127.3116,117.0750 127.4893,117.1655 127.6677,117.2548 127.8466,117.3427 128.0260,117.4294 128.2060,117.5148 128.3865,117.5989 128.5675,117.6818 128.7491,117.7633 128.9312,117.8435 129.1138,117.9225 129.2969,118.0002 129.4804,118.0765 129.6645,118.1516 129.8491,118.2253 130.0341,118.2978 130.2196,118.3689 130.4055,118.4388 130.5920,118.5073 130.7788,118.5745 130.9661,118.6405 131.1538,118.7051 131.3420,118.7683 131.5305,118.8303 131.7195,118.8909 131.9089,118.9503 132.0986,119.0083 132.2888,119.0649 132.4793,119.1203 132.6703,119.1743 132.8615,119.2270 133.0532,119.2783 133.2452,119.3284 133.4375,119.3770 133.6302,119.4244 133.8232,119.4704 134.0166,119.5150 134.2103,119.5583 134.4042,119.6003 134.5985,119.6409 134.7931,119.6802 134.9880,119.7181 135.1831,119.7547 135.3785,119.7899 135.5742,119.8237 135.7702,119.8562 135.9664,119.8874 136.1629,119.9171 136.3596,119.9455 136.5565,119.9725 136.7537,119.9982 136.9511,120.0225 137.1487,120.0454 137.3465,120.0670 137.5445,120.0871 137.7427,120.1059 137.9411,120.1233 138.1397,120.1394 138.3384,120.1540 138.5373,120.1673 138.7364,120.1792 138.9356,120.1896 139.1349,120.1987 139.3344,120.2064 139.5340,120.2127 139.7338,120.2176 139.9336,120.2211 140.1336,120.2232 140.3337,120.2239 140.5785,120.2235 140.8203,120.2221 141.0591,120.2199 141.2952,120.2168 141.5288,120.2129 141.7600,120.2082 141.9890,120.2027 142.2161,120.1964 142.4415,120.1895 142.6652,120.1818 142.8876,120.1735 143.1087,120.1645 143.3289,120.1549 143.5482,120.1447 143.7670,120.1339 143.9853,120.1226 144.2033,120.1107 144.4213,120.0984 144.6395,120.0856 144.8580,120.0723 145.0770,120.0587 145.2967,120.0446 145.5174,120.0302 145.7391,120.0154 145.9622,120.0003 146.1867,119.9850 146.4129,119.9693 146.6410,119.9534 146.8711,119.9374 147.1035,119.9211 147.3384,119.9046 147.5758,119.8880 147.8161,119.8713 148.0594,119.8546 148.3060,119.8377 148.5559,119.8208 148.8094,119.8040 149.0668,119.7871 149.3280,119.7703 149.5935,119.7535 149.8633,119.7368 150.1377,119.7203 150.4168,119.7038 150.7009,119.6876 150.9901,119.6715 151.2845,119.6557 151.5846,119.6401 151.8903,119.6248 152.2019,119.6098 152.5196,119.5951 152.8435,119.5807 153.1740,119.5667 153.5111,119.5532 153.8550,119.5400 154.2060,119.5273 154.5642,119.5150 154.9299,119.5033 155.3031,119.4921 155.6842,119.4814 156.0733,119.4713 156.4706,119.4618 156.8762,119.4530 157.2905,119.4448 157.7135,119.4372 158.1454,119.4304 158.5865,119.4243 159.0370,119.4190 159.4970,119.4144 159.9667,119.4107 160.4464,119.4077 160.9361,119.4057 161.4361,119.4045 161.9467,119.4042 162.4679,119.4049 163.0000,119.4065" stroke="#163939" stroke-width="0.17" fill="none"/><polyline points="102.0000,105.9217 102.0625,105.9437 102.2493,106.0109 102.4357,106.0794 102.6217,106.1493 102.8072,106.2204 102.9922,106.2929 103.1768,106.3666 103.3608,106.4417 103.5444,106.5181 103.7275,106.5957 103.9101,106.6747 104.0922,106.7549 104.2738,106.8364 104.4548,106.9193 104.6353,107.0034 104.8153,107.0888 104.9947,107.1755 105.1736,107.2634 105.3519,107.3527 105.5297,107.4432 105.7069,107.5350 105.8835,107.6281 106.0595,107.7225 106.2350,107.8181 106.4098,107.9150 106.5840,108.0131 106.7576,108.1125 107.0478,108.2801 107.3340,108.4454 107.6164,108.6084 107.8950,108.7693 108.1700,108.9281 108.4414,109.0849 108.7094,109.2397 108.9741,109.3926 109.2355,109.5437 109.4939,109.6930 109.7493,109.8406 110.0017,109.9865 110.2515,110.1308 110.4985,110.2736 110.7430,110.4149 110.9850,110.5549 111.2247,110.6934 111.4622,110.8308 111.6975,110.9668 111.9309,111.1018 112.1623,111.2356 112.3919,111.3684 112.6199,111.5002 112.8462,111.6312 113.0711,111.7613 113.2947,111.8906 113.5169,112.0192 113.7381,112.1471 113.9582,112.2744 114.1774,112.4013 114.3957,112.5276 114.6134,112.6535 114.8305,112.7791 115.0470,112.9044 115.2632,113.0295 115.4791,113.1545 115.6949,113.2793 115.9106,113.4041 116.1263,113.5290 116.3422,113.6539 116.5584,113.7790 116.7750,113.9043 116.9921,114.0299 117.2097,114.1558 117.4281,114.2822 117.6473,114.4090 117.8674,114.5363 118.0885,114.6643 118.3108,114.7928 118.5343,114.9222 118.7592,115.0522 118.9856,115.1832 119.2135,115.3150 119.4431,115.4478 119.6745,115.5816 119.9079,115.7166 120.1432,115.8526 120.3807,115.9899 120.6203,116.1285 120.8624,116.2684 121.1069,116.4098 121.3539,116.5525 121.6036,116.6969 121.8561,116.8428 122.1114,116.9903 122.3698,117.1396 122.6312,117.2907 122.8959,117.4436 123.1639,117.5984 123.4353,117.7552 123.7102,117.9140 123.9888,118.0749 124.2712,118.2379 124.5574,118.4032 124.8476,118.5707 125.0364,118.6789 125.2259,118.7856 125.4161,118.8910 125.6069,118.9950 125.7984,119.0977 125.9905,119.1989 126.1832,119.2988 126.3765,119.3972 126.5705,119.4943 126.7651,119.5900 126.9603,119.6843 127.1560,119.7772 127.3524,119.8687 127.5493,119.9588 127.7468,120.0475 127.9448,120.1347 128.1435,120.2206 128.3426,120.3051 128.5423,120.3881 128.7425,120.4698 128.9433,120.5500 129.1445,120.6288 129.3463,120.7062 129.5485,120.7822 129.7513,120.8567 129.9545,120.9299 130.1583,121.0016 130.3624,121.0718 130.5671,121.1407 130.7722,121.2081 130.9777,121.2740 131.1837,121.3385 131.3902,121.4016 131.5970,121.4633 131.8043,121.5235 132.0119,121.5822 132.2200,121.6395 132.4284,121.6954 132.6373,121.7498 132.8465,121.8027 133.0561,121.8542 133.2660,121.9043 133.4763,121.9528 133.6870,122.0000 133.8980,122.0456 134.1093,122.0898 134.3210,122.1325 134.5329,122.1737 134.7452,122.2135 134.9578,122.2518 135.1706,122.2886 135.3838,122.3240 135.5972,122.3578 135.8109,122.3902 136.0249,122.4211 136.2391,122.4505 136.4536,122.4784 136.6683,122.5048 136.8832,122.5298 137.0984,122.5532 137.3138,122.5751 137.5293,122.5956 137.7451,122.6145 137.9611,122.6320 138.1773,122.6479 138.3936,122.6623 138.6102,122.6752 138.8268,122.6866 139.0437,122.6965 139.2607,122.7049 139.4778,122.7117 139.6950,122.7171 139.9124,122.7209 140.1299,122.7232 140.3476,122.7239 140.6139,122.7234 140.8783,122.7220 141.1408,122.7196 141.4016,122.7162 141.6607,122.7120 141.9183,122.7069 142.1745,122.7010 142.4295,122.6943 142.6833,122.6869 142.9361,122.6787 143.1881,122.6698 143.4392,122.6602 143.6897,122.6500 143.9396,122.6392 144.1891,122.6277 144.4383,122.6158 144.6874,122.6033 144.9364,122.5903 145.1855,122.5768 145.4348,122.5629 145.6844,122.5486 145.9344,122.5339 146.1850,122.5189 146.4363,122.5035 146.6883,122.4879 146.9413,122.4720 147.1954,122.4558 147.4506,122.4395 147.7071,122.4230 147.9650,122.4064 148.2244,122.3897 148.4855,122.3729 148.7484,122.3560 149.0131,122.3391 149.2799,122.3222 149.5488,122.3054 149.8200,122.2887 150.0936,122.2720 150.3696,122.2555 150.6483,122.2391 150.9297,122.2229 151.2140,122.2070 151.5013,122.1913 151.7917,122.1759 152.0853,122.1608 152.3823,122.1460 152.6828,122.1316 152.9868,122.1176 153.2946,122.1040 153.6062,122.0909 153.9218,122.0783 154.2414,122.0662 154.5653,122.0546 154.8935,122.0437 155.2261,122.0333 155.5633,122.0236 155.9052,122.0145 156.2519,122.0062 156.6036,121.9985 156.9603,121.9917 157.3222,121.9856 157.6893,121.9803 158.0619,121.9759 158.4401,121.9724 158.8238,121.9698 159.2134,121.9681 159.6089,121.9673 160.0104,121.9676 160.4181,121.9689 160.8320,121.9713 161.2523,121.9747 161.6792,121.9793 162.1127,121.9850 162.5529,121.9919 163.0000,122.0000" stroke="#163939" stroke-width="0.17" fill="none"/><g fill="#193b36" font-weight="700" text-anchor="middle" font-size="1.85"><text x="119" y="106">Helix exit</text><path d="M119 107L115 109.4M155 109L158.5 114" stroke="#226962" stroke-width=".14" fill="none"/><text x="151" y="108.6">16¼″ at wall</text><text x="146" y="127" font-size="2.8">B1</text><text x="160.7" y="127">B2</text></g><g id="locator" pointer-events="none"></g></svg>';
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
  const points=new Set([0,len]); if(n==='N1')points.add(10);if(n==='L2'){points.add(axis?10:23.625);if(!axis)points.add(25.25)} if(n==='S2')for(const [x,y] of [[12.2,0],[13.31,1.794424],[15,4.010912],[18,7.028976],[18.611032,7.549168]])points.add(axis?y:x);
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
// Use the two native foam guides directly. W2 has no interior cuts.
for(const id of ['FW1','FW2'])tongues[id]=parts[id].cuts;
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
  <p><b>Lift is the total rise above flat foam.</b> Use the full lift between the flat W2 plywood and the foam. FW1 mark 5 and FW2 mark 1 share one spacer.</p>
  <p>Keep the slope smooth between marks. ${fractions?'Switch to Decimal for the final fit.':''} ${id==='FW2'?'The gold pocket adds no height.':''}</p>
  <div class="links"><a class="textlink" href="${route(other)}">${title(other)} foam</a><a class="textlink" href="${route('T1')}">T1 foam lift</a></div>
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
    <p class="note">Follow the red cuts across W1 and W2. Gold marks the shallow S2 pocket. Select either piece for lift heights. Leave ⅛″ along the walls. Stop FW3 at the peninsula. The main track crosses the final 36″ of W3 on the southwest bridge to the wall.</p>`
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
  set.includes('S2')?'The gold tab carries about '+inch(4.358)+' of track over W2.':set.includes('FW2')?'Gold marks the shallow pocket for S2.':set.includes('W2')?'Gold shows the S2 tab above flat W2.':'',
  lines.some(p=>p.grade)?'Orange shows the T1 climb.':'',
  set.some(k=>foam.lift[k])?'J and K are foam cuts only. W2 stays flat.':'',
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
 saveAs(new Blob([values],{type:'text/csv'}),(trackMode?'HART-56M-track-':'HART-56M-')+n+'-offsets-inches.csv')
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
 if(base)labs+=linkShape('B1','<polygon points="119.1755,62.1274 128.0371,65.0993 128.5446,65.2657 129.0521,65.4210 129.5592,65.5650 130.0657,65.6976 130.5711,65.8188 131.0751,65.9286 131.5775,66.0267 132.0779,66.1133 132.5761,66.1883 133.0716,66.2517 133.5643,66.3034 134.0537,66.3436 134.5397,66.3722 135.0219,66.3893 135.5000,66.3950 154.0000,66.3750 154.0000,82.6250 153.5781,82.6231 153.1561,82.6174 152.7341,82.6079 152.3121,82.5948 151.8900,82.5779 151.4679,82.5573 151.0459,82.5332 150.6238,82.5054 150.2017,82.4741 149.7797,82.4392 149.3577,82.4008 148.9358,82.3590 148.5139,82.3137 148.0921,82.2650 147.6704,82.2130 147.2488,82.1576 146.8273,82.0989 146.4059,82.0369 145.9846,81.9717 145.5635,81.9032 145.1425,81.8316 144.7217,81.7568 144.3010,81.6790 143.8806,81.5980 143.4603,81.5140 143.0402,81.4269 142.6203,81.3369 142.2007,81.2440 141.7813,81.1481 141.3621,81.0493 140.9432,80.9476 140.5245,80.8432 140.1061,80.7359 139.6880,80.6259 139.2703,80.5131 138.8528,80.3977 138.4356,80.2795 138.0188,80.1588 137.6023,80.0354 137.1861,79.9095 136.7704,79.7811 136.3550,79.6501 135.9399,79.5167 135.5253,79.3808 135.1111,79.2426 134.6973,79.1019 134.2839,78.9589 133.8710,78.8136 133.4585,78.6660 133.0464,78.5162 132.6348,78.3641 132.2238,78.2099 131.8132,78.0535 131.4031,77.8951 130.9935,77.7345 130.5844,77.5718 130.1759,77.4072 129.7679,77.2406 129.3605,77.0720 128.9536,76.9014 128.5473,76.7290 128.1416,76.5547 127.7365,76.3786 127.3320,76.2007 126.9281,76.0211 126.5249,75.8397 126.1223,75.6566 125.7203,75.4718 125.3190,75.2854 124.9184,75.0974 124.5185,74.9079 124.1192,74.7168 123.7207,74.5242 123.3229,74.3301 122.9258,74.1345 122.5294,73.9376 122.1338,73.7393 121.7390,73.5396 121.3449,73.3387 120.9516,73.1364 120.5591,72.9329 120.1673,72.7282 119.7764,72.5223 119.3864,72.3152 118.9971,72.1071 118.6087,71.8978 118.2212,71.6875 117.8345,71.4761 117.4487,71.2638 117.0638,71.0505 116.6798,70.8363 116.2966,70.6212 115.9145,70.4052 115.5332,70.1884 115.1529,69.9708 114.7735,69.7524" fill="#ade0d0" stroke="#26645b" stroke-width="0.45"/>'+(trackMode?'<polyline points="103.5000,58.3562 103.6835,58.4621 103.9253,58.6017 104.1671,58.7412 104.4089,58.8808 104.6507,59.0203 104.8926,59.1599 105.1344,59.2994 105.3763,59.4389 105.6181,59.5784 105.8600,59.7179 106.1019,59.8574 106.3437,59.9969 106.5856,60.1364 106.8275,60.2758 107.0694,60.4153 107.3113,60.5547 107.5532,60.6942 107.7951,60.8336 108.0370,60.9730 108.2789,61.1124 108.5208,61.2518 108.7627,61.3913 109.0046,61.5307 109.2466,61.6700 109.4885,61.8094 109.7304,61.9488 109.9723,62.0882 110.2143,62.2276 110.4562,62.3670 110.6981,62.5063 110.9401,62.6457 111.1820,62.7851 111.4239,62.9244 111.6659,63.0638 111.9078,63.2032 112.1497,63.3425 112.3917,63.4819 112.6336,63.6213 112.8756,63.7606 113.1175,63.9000 113.3594,64.0393 113.6014,64.1787 113.8433,64.3181 114.0853,64.4574 114.3272,64.5968 114.5691,64.7362 114.8111,64.8756 115.0530,65.0149 115.2949,65.1543 115.5368,65.2937 115.7788,65.4331 116.0207,65.5725 116.2626,65.7119 116.5045,65.8513 116.7464,65.9907 116.9883,66.1301 117.2302,66.2696 117.4721,66.4090 117.7140,66.5484 117.9559,66.6879 118.1978,66.8273 118.4397,66.9668 118.6816,67.1063 118.9235,67.2457 119.1653,67.3852 119.4072,67.5247 119.6490,67.6642 119.8909,67.8037 120.1327,67.9433 120.3746,68.0828 120.6164,68.2223 120.8582,68.3619 121.1000,68.5015 121.3419,68.6411 121.5837,68.7807 121.7573,68.8801 121.9315,68.9782 122.1063,69.0751 122.2818,69.1708 122.4578,69.2651 122.6344,69.3582 122.8116,69.4500 122.9893,69.5405 123.1677,69.6298 123.3466,69.7177 123.5260,69.8044 123.7060,69.8898 123.8865,69.9739 124.0675,70.0568 124.2491,70.1383 124.4312,70.2185 124.6138,70.2975 124.7969,70.3752 124.9804,70.4515 125.1645,70.5266 125.3491,70.6003 125.5341,70.6728 125.7196,70.7439 125.9055,70.8138 126.0920,70.8823 126.2788,70.9495 126.4661,71.0155 126.6538,71.0801 126.8420,71.1433 127.0305,71.2053 127.2195,71.2659 127.4089,71.3253 127.5986,71.3833 127.7888,71.4399 127.9793,71.4953 128.1703,71.5493 128.3615,71.6020 128.5532,71.6533 128.7452,71.7034 128.9375,71.7520 129.1302,71.7994 129.3232,71.8454 129.5166,71.8900 129.7103,71.9333 129.9042,71.9753 130.0985,72.0159 130.2931,72.0552 130.4880,72.0931 130.6831,72.1297 130.8785,72.1649 131.0742,72.1987 131.2702,72.2312 131.4664,72.2624 131.6629,72.2921 131.8596,72.3205 132.0565,72.3475 132.2537,72.3732 132.4511,72.3975 132.6487,72.4204 132.8465,72.4420 133.0445,72.4621 133.2427,72.4809 133.4411,72.4983 133.6397,72.5144 133.8384,72.5290 134.0373,72.5423 134.2364,72.5542 134.4356,72.5646 134.6349,72.5737 134.8344,72.5814 135.0340,72.5877 135.2338,72.5926 135.4336,72.5961 135.6336,72.5982 135.8337,72.5989 136.0785,72.5985 136.3203,72.5971 136.5591,72.5949 136.7952,72.5918 137.0288,72.5879 137.2600,72.5832 137.4890,72.5777 137.7161,72.5714 137.9415,72.5645 138.1652,72.5568 138.3876,72.5485 138.6087,72.5395 138.8289,72.5299 139.0482,72.5197 139.2670,72.5089 139.4853,72.4976 139.7033,72.4857 139.9213,72.4734 140.1395,72.4606 140.3580,72.4473 140.5770,72.4337 140.7967,72.4196 141.0174,72.4052 141.2391,72.3904 141.4622,72.3753 141.6867,72.3600 141.9129,72.3443 142.1410,72.3284 142.3711,72.3124 142.6035,72.2961 142.8384,72.2796 143.0758,72.2630 143.3161,72.2463 143.5594,72.2296 143.8060,72.2127 144.0559,72.1958 144.3094,72.1790 144.5668,72.1621 144.8280,72.1453 145.0935,72.1285 145.3633,72.1118 145.6377,72.0953 145.9168,72.0788 146.2009,72.0626 146.4901,72.0465 146.7845,72.0307 147.0846,72.0151 147.3903,71.9998 147.7019,71.9848 148.0196,71.9701 148.3435,71.9557 148.6740,71.9417 149.0111,71.9282 149.3550,71.9150 149.7060,71.9023 150.0642,71.8900 150.4299,71.8783 150.8031,71.8671 151.1842,71.8564 151.5733,71.8463 151.9706,71.8368 152.3762,71.8280 152.7905,71.8198 153.2135,71.8122 153.6454,71.8054 154.0000,71.8005" stroke="#163939" stroke-width="0.38" fill="none"/><polyline points="103.5000,61.2050 103.6700,61.3031 103.9414,61.4599 104.2094,61.6147 104.4741,61.7676 104.7355,61.9187 104.9939,62.0680 105.2493,62.2156 105.5017,62.3615 105.7515,62.5058 105.9985,62.6486 106.2430,62.7899 106.4850,62.9299 106.7247,63.0684 106.9622,63.2058 107.1975,63.3418 107.4309,63.4768 107.6623,63.6106 107.8919,63.7434 108.1199,63.8752 108.3462,64.0062 108.5711,64.1363 108.7947,64.2656 109.0169,64.3942 109.2381,64.5221 109.4582,64.6494 109.6774,64.7763 109.8957,64.9026 110.1134,65.0285 110.3305,65.1541 110.5470,65.2794 110.7632,65.4045 110.9791,65.5295 111.1949,65.6543 111.4106,65.7791 111.6263,65.9040 111.8422,66.0289 112.0584,66.1540 112.2750,66.2793 112.4921,66.4049 112.7097,66.5308 112.9281,66.6572 113.1473,66.7840 113.3674,66.9113 113.5885,67.0393 113.8108,67.1678 114.0343,67.2972 114.2592,67.4272 114.4856,67.5582 114.7135,67.6900 114.9431,67.8228 115.1745,67.9566 115.4079,68.0916 115.6432,68.2276 115.8807,68.3649 116.1203,68.5035 116.3624,68.6434 116.6069,68.7848 116.8539,68.9275 117.1036,69.0719 117.3561,69.2178 117.6114,69.3653 117.8698,69.5146 118.1312,69.6657 118.3959,69.8186 118.6639,69.9734 118.9353,70.1302 119.2102,70.2890 119.4888,70.4499 119.7712,70.6129 120.0574,70.7782 120.3476,70.9457 120.5364,71.0539 120.7259,71.1606 120.9161,71.2660 121.1069,71.3700 121.2984,71.4727 121.4905,71.5739 121.6832,71.6738 121.8765,71.7722 122.0705,71.8693 122.2651,71.9650 122.4603,72.0593 122.6560,72.1522 122.8524,72.2437 123.0493,72.3338 123.2468,72.4225 123.4448,72.5097 123.6435,72.5956 123.8426,72.6801 124.0423,72.7631 124.2425,72.8448 124.4433,72.9250 124.6445,73.0038 124.8463,73.0812 125.0485,73.1572 125.2513,73.2317 125.4545,73.3049 125.6583,73.3766 125.8624,73.4468 126.0671,73.5157 126.2722,73.5831 126.4777,73.6490 126.6837,73.7135 126.8902,73.7766 127.0970,73.8383 127.3043,73.8985 127.5119,73.9572 127.7200,74.0145 127.9284,74.0704 128.1373,74.1248 128.3465,74.1777 128.5561,74.2292 128.7660,74.2793 128.9763,74.3278 129.1870,74.3750 129.3980,74.4206 129.6093,74.4648 129.8210,74.5075 130.0329,74.5487 130.2452,74.5885 130.4578,74.6268 130.6706,74.6636 130.8838,74.6990 131.0972,74.7328 131.3109,74.7652 131.5249,74.7961 131.7391,74.8255 131.9536,74.8534 132.1683,74.8798 132.3832,74.9048 132.5984,74.9282 132.8138,74.9501 133.0293,74.9706 133.2451,74.9895 133.4611,75.0070 133.6773,75.0229 133.8936,75.0373 134.1102,75.0502 134.3268,75.0616 134.5437,75.0715 134.7607,75.0799 134.9778,75.0867 135.1950,75.0921 135.4124,75.0959 135.6299,75.0982 135.8476,75.0989 136.1139,75.0984 136.3783,75.0970 136.6408,75.0946 136.9016,75.0912 137.1607,75.0870 137.4183,75.0819 137.6745,75.0760 137.9295,75.0693 138.1833,75.0619 138.4361,75.0537 138.6881,75.0448 138.9392,75.0352 139.1897,75.0250 139.4396,75.0142 139.6891,75.0027 139.9383,74.9908 140.1874,74.9783 140.4364,74.9653 140.6855,74.9518 140.9348,74.9379 141.1844,74.9236 141.4344,74.9089 141.6850,74.8939 141.9363,74.8785 142.1883,74.8629 142.4413,74.8470 142.6954,74.8308 142.9506,74.8145 143.2071,74.7980 143.4650,74.7814 143.7244,74.7647 143.9855,74.7479 144.2484,74.7310 144.5131,74.7141 144.7799,74.6972 145.0488,74.6804 145.3200,74.6637 145.5936,74.6470 145.8696,74.6305 146.1483,74.6141 146.4297,74.5979 146.7140,74.5820 147.0013,74.5663 147.2917,74.5509 147.5853,74.5358 147.8823,74.5210 148.1828,74.5066 148.4868,74.4926 148.7946,74.4790 149.1062,74.4659 149.4218,74.4533 149.7414,74.4412 150.0653,74.4296 150.3935,74.4187 150.7261,74.4083 151.0633,74.3986 151.4052,74.3895 151.7519,74.3812 152.1036,74.3735 152.4603,74.3667 152.8222,74.3606 153.1893,74.3553 153.5619,74.3509 153.9401,74.3474 154.0000,74.3470" stroke="#163939" stroke-width="0.38" fill="none"/>':'')+ln(116,91,137,79,dgray,.55)+text(114,91,'B1 · installed',6.1,700,ink,'end'))+linkShape('Lift',ln(175,81,175,95,dgray,.6)+text(175,100,'B2 lift',6.6,700,ink));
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
      script.src = path+'?rev=56m-nw';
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
  saveAs(new Blob([bytes], {type:'application/pdf'}), 'HART-56M-' + name + '.pdf');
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
  const html = document.implementation.createHTMLDocument('HART 5.6M · Cut book');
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
    'HART-56M-Cut-Book.html');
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
 items.push(['detail-B1','B1 at the helix exit','Installed board and wall joint · reference only']);
 items.push(['Lower-Level','Lower deck and curved B4 returns','Room plan and pivot marks · 2 pages'],['Lower-Closet-Patterns','B4, B3a and B2a at full size','Lower level · 3 patterns at 1:1']);
 if(['F1','F2','FW1','FW2','W2','T1','S2','foam'].includes(selected))items.unshift(['foam-T1','W2 and W1 foam','Foam cuts and spacer heights · 2 pages']);
 if(mode==='sheets'&&!isFoam(selected))items.unshift(['sheet-'+selected,'Sheet '+selected,'Letter · dimensions and cutting notes'],['pattern-'+selected,'Sheet '+selected+' at full size','Pattern at 1:1']);
 if(mode==='parts'&&!isFoam(selected)&&selected!=='B1'){
  const n=real(selected);items.unshift(['part-'+n,title(n)+' at full size','Individual blank · 1:1 pattern']);
  if(sources['detail-'+n])items.unshift(['detail-'+n,n+' dimension sheet',n==='S2'?'Tab template on page 3 · print at 100%':'Detailed marking guide · letter']);
 }
 $('#files').innerHTML=`<div class="rowtitle"><h2 id="fileTitle">Downloads</h2>${icbtn('dismiss','Close','x')}</div>
 <p>The pivot guide covers plywood and foam. Use Print for the current view. Check both scale bars on full-size patterns at 100%.</p>
 ${items.map(([k,h,s])=>`<button data-pdf="${k}" class="dl">${icon('file',22)}<span>${h}<small>${s}</small></span>${icon('download')}</button>`).join('')}
 ${location.protocol==='file:'?'':`<a class="dl" href="${benchURL}" download="HART-56M-Benchwork-3D.html">${icon('sheets',22)}<span>Benchwork 3D<small>Save beside the offline cut book · HTML</small></span>${icon('download')}</a>`}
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
