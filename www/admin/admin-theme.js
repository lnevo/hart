// The site menu's links, the one list every admin page's nav reads (www/admin/*.html set items from it)
window.HARTHqNav=[
{label:"Home",href:"/index.html"},
{label:"Prototype",href:"/history/index.html"},
{label:"Operations",href:"/operators/index.html"},
{label:"Backshop",href:"/behind/index.html"},
{label:"Rerouted",href:"/ai/index.html"},
{label:"About",href:"/about/",rule:true},
{label:"Rulebook",href:"/admin/rules/",admin:true},
{label:"System Map",href:"/admin/system-map.html",admin:true}
];
(function(){
  var root=document.documentElement;
  // ?theme=light|dark|device is a temporary override for this page load: it is never stored. The one site-wide pref is
  // js/theme.js (localStorage "hart-theme"); a toggle changes it through HARTTheme.set and clears the override.
  var asked="";
  try{
    var m=/[?&]theme=(light|dark|device)\b/.exec(location.search);
    if(m) asked=m[1];
  }catch(e){}
  function deviceDark(){
    return !!(window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  function activeChoice(){
    if(window.HARTHqTheme&&window.HARTHqTheme.asked) return window.HARTHqTheme.asked;
    if(window.HARTTheme) return window.HARTTheme.choice();
    return "light";
  }
  function effective(){
    var c=activeChoice();
    if(c==="device") return deviceDark()?"dark":"light";
    return c==="dark"?"dark":"light";
  }
  function sync(){
    var dark=effective()==="dark";
    root.classList.toggle("night", dark);
    root.setAttribute("data-theme", dark?"dark":"light");
  }
  // A control's border must read 3:1 against the surfaces it sits on. A dark palette's line colour is a hairline for
  // rules between rows, so controls take a blend of the palette's ink toward its lightest surface that reaches 3:1.
  function lin(v){v/=255; return v<=0.04045?v/12.92:Math.pow((v+0.055)/1.055,2.4);}
  function lum(h){var n=parseInt(h.slice(1),16); return 0.2126*lin(n>>16&255)+0.7152*lin(n>>8&255)+0.0722*lin(n&255);}
  function ratio(a,b){var x=lum(a),y=lum(b); return (Math.max(x,y)+0.05)/(Math.min(x,y)+0.05);}
  function blend(a,b,t){
    var x=parseInt(a.slice(1),16), y=parseInt(b.slice(1),16), out="#";
    [16,8,0].forEach(function(sh){
      var v=Math.round((x>>sh&255)*(1-t)+(y>>sh&255)*t);
      out+=(v<16?"0":"")+v.toString(16);
    });
    return out;
  }
  // The surfaces a page paints, read from its own tokens, so a control is checked against what is behind it
  var SURFACE_VARS=["--paper","--sheet","--cell","--surface","--surface-card","--surface-2","--bg-page","--wash"];
  var tint=document.createElement("canvas").getContext("2d");
  function hexOf(v){
    if(!v) return "";
    tint.fillStyle=v.trim();
    return /^#[0-9a-f]{6}$/i.test(tint.fillStyle)?tint.fillStyle:"";
  }
  function pageSurfaces(){
    var cs=getComputedStyle(document.body), out=[];
    SURFACE_VARS.forEach(function(k){var h=hexOf(cs.getPropertyValue(k)); if(h) out.push(h);});
    return out;
  }
  // The blend of ink toward the hardest surface that reaches "need" against every surface; ink itself if none does
  function edge(ink, surfaces, need){
    var hard=surfaces.reduce(function(m,s){return ratio(ink,s)<ratio(ink,m)?s:m;});
    for(var t=0.3;t<1;t+=0.05){
      var c=blend(hard,ink,t);
      if(surfaces.every(function(s){return ratio(c,s)>=need;})) return c;
    }
    return ink;
  }
  // The rule that gives every bordered control a 3:1 border; ink defaults to the page's text colour
  function edgeCss(ink, extra){
    var surfaces=(extra||[]).concat(pageSurfaces());
    var base=ink||hexOf(getComputedStyle(document.body).color);
    if(!base||!surfaces.length) return "";
    return ":is(button,select,summary,input:not([type=checkbox]):not([type=radio]),textarea){border-color:"+edge(base,surfaces,3.1)+" !important}";
  }
  window.HARTHqTheme={asked:asked, sync:sync, effective:effective, choice:activeChoice, edge:edge, edgeCss:edgeCss, onPaint:null};
  sync();
  // a change through HARTTheme.set, from any control, ends the ?theme= override
  if(window.HARTTheme){
    var setPref=window.HARTTheme.set;
    window.HARTTheme.set=function(c){window.HARTHqTheme.asked=""; setPref(c);};
    window.HARTTheme.onChange(sync);
  }
  if(window.matchMedia){
    var mq=window.matchMedia("(prefers-color-scheme: dark)");
    var onDevice=function(){
      if(activeChoice()==="device"){
        sync();
        if(window.HARTHqTheme.onPaint) window.HARTHqTheme.onPaint();
      }
    };
    if(mq.addEventListener) mq.addEventListener("change", onDevice);
    else if(mq.addListener) mq.addListener(onDevice);
  }
})();
// The frame the admin pages share. Each call stands in an inline script at the place where its markup or wiring belongs,
// so it runs there while the page is parsed and the first paint already has it.
window.HARTHqFrame={};
// The site menu: the .nav.hart-site element just before the calling script
window.HARTHqFrame.nav=function(){
const host=document.currentScript.previousElementSibling;
const btn=host.querySelector(".nav-toggle"), panel=host.querySelector(".nav-panel");
const items=window.HARTHqNav;
const esc=s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const path=location.pathname||"";
function here(href){
  if(path===href) return true;
  if(href.length>1 && path.replace(/\/index\.html$/,"/")===href) return true;
  return false;
}
panel.innerHTML=items.map(function(it,i){
  const rule=it.rule||(it.admin&&(i===0||!items[i-1].admin))?'<hr class="nav-rule">':"";
  const cur=here(it.href)?' aria-current="page"':"";
  return rule+'<a href="'+esc(it.href)+'"'+cur+'>'+esc(it.label)+'</a>';
}).join("")+
'<div class="theme-choice" role="group" aria-label="Colors">'+
'<span class="theme-choice-label" aria-hidden="true">Colors</span>'+
'<button type="button" data-theme-choice="light" aria-pressed="false">Light</button>'+
'<button type="button" data-theme-choice="dark" aria-pressed="false">Dark</button>'+
'<button type="button" data-theme-choice="device" aria-pressed="false">Device</button></div>';
function setOpen(open){panel.hidden=!open;btn.setAttribute("aria-expanded",open?"true":"false");if(open)fit()}
// The panel takes the room under the masthead; it scrolls only when its links do not fit there.
function fit(){panel.style.maxHeight=Math.max(120,window.innerHeight-panel.getBoundingClientRect().top-12)+"px"}
addEventListener("resize",()=>{if(!panel.hidden)fit()});
btn.addEventListener("click",()=>setOpen(panel.hidden));
panel.addEventListener("click",e=>{if(e.target.closest&&e.target.closest("a"))setOpen(false)});
document.addEventListener("click",e=>{if(!panel.hidden&&!host.contains(e.target))setOpen(false)});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!panel.hidden){setOpen(false);btn.focus()}});
host.addEventListener("focusout",e=>{if(!panel.hidden&&e.relatedTarget&&!host.contains(e.relatedTarget))setOpen(false)});
};
// The day/night button and the menu's Colors buttons
window.HARTHqFrame.themeToggle=function(){
 const root=document.documentElement, toggle=document.getElementById('theme')
 function syncUi(){
   if(window.HARTHqTheme) window.HARTHqTheme.sync()
   const dark=window.HARTHqTheme?window.HARTHqTheme.effective()==="dark":root.dataset.theme==="dark"
   const choice=window.HARTHqTheme?window.HARTHqTheme.choice():(dark?"dark":"light")
   if(toggle){
     toggle.setAttribute("aria-pressed", dark?"true":"false")
     toggle.title=dark?"Dark colors on. Switch to light.":"Light colors on. Switch to dark."
   }
   const choices=document.querySelectorAll("[data-theme-choice]")
   for(let i=0;i<choices.length;i++){
     choices[i].setAttribute("aria-pressed", choices[i].getAttribute("data-theme-choice")===choice?"true":"false")
   }
   if(window.HARTHqPaint) window.HARTHqPaint()
 }
 function choose(c){
   if(window.HARTHqTheme) window.HARTHqTheme.asked=""
   if(window.HARTTheme) window.HARTTheme.set(c)
   if(location.protocol==="file:"&&location.search)try{history.replaceState(null,"","?theme="+c+location.hash)}catch(e){}
   if(!window.HARTTheme) syncUi()
 }
 if(window.HARTHqTheme) window.HARTHqTheme.onPaint=syncUi
 if(window.HARTTheme) window.HARTTheme.onChange(syncUi)
 if(location.protocol==="file:"){
   document.addEventListener("click",function(e){
     const link=e.target.closest&&e.target.closest("a[href]")
     if(!link) return
     const raw=link.getAttribute("href")
     if(!/^[-a-z]+\.html(?:#|$)/.test(raw)) return
     const q=window.HARTHqTheme?window.HARTHqTheme.choice():(root.dataset.theme||"light")
     link.setAttribute("href", raw.split("#")[0]+"?theme="+q+link.hash)
     setTimeout(function(){link.setAttribute("href", raw)},0)
   },true)
 }
 if(toggle) toggle.addEventListener("click",function(){
   const dark=window.HARTHqTheme?window.HARTHqTheme.effective()==="dark":root.dataset.theme==="dark"
   choose(dark?"light":"dark")
 })
 document.querySelectorAll("[data-theme-choice]").forEach(function(btn){
   btn.addEventListener("click",function(){choose(btn.getAttribute("data-theme-choice"))})
 })
 syncUi()
};
// The bridge scene in a page's header, put before the calling script
window.HARTHqFrame.scene=function(){
  const self=document.currentScript;
  self.insertAdjacentHTML("beforebegin",`
<svg class="scene" viewBox="0 0 1000 200" role="img" aria-label="PC&amp;Y railroad bridge at Neville Island. A Pennsylvania-Petit camelback and Double Warren truss on stone piers lead to the island girders.">
<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#f5deb3"/><stop offset=".72" stop-color="#ffedca"/><stop offset="1" stop-color="#dfa560"/></linearGradient>
<linearGradient id="veil"><stop stop-color="white" stop-opacity="0"/><stop offset=".09" stop-color="white"/><stop offset=".9" stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></linearGradient>
<mask id="edges"><rect width="1000" height="200" fill="url(#veil)"/></mask>
<pattern id="ashlar" width="20" height="10" patternUnits="userSpaceOnUse"><rect width="20" height="10" fill="#645249"/><path d="M0 0H20M0 5H20M5 0V5M15 5V10" stroke="#b79a74" stroke-width=".8"/></pattern>
<g id="pier"><path d="M-28 0H28L31 32H-31Z" fill="url(#ashlar)"/><path d="M-28 0H-11L-12 32H-31Z" fill="#172f36" opacity=".6"/><path d="M-30 1H30" stroke="#27373a" stroke-width="5"/></g>
<g id="steel" fill="none" stroke-linejoin="round">
<!-- Pennsylvania-Petit, subdivided panels -->
<path stroke-width="4" d="M92 142L119 96 167 75 213 69 260 69 310 78 350 144Z"/>
<path stroke-width="2" d="M119 96V142L167 75V143L213 69V143M260 69V143L213 69M310 78V144L260 69"/>
<path stroke-width="1.25" d="M143 86V143M190 72V143M236 69V143M285 74V143M119 96L143 110 167 143 190 106 213 143 236 106 260 143 285 111 310 144M119 119L143 110 167 109 190 106H236L260 107 285 111 310 111"/>
<!-- Double Warren -->
<path stroke-width="5" d="M350 144L398 64 736 32 824 149Z"/>
<path stroke-width="3.5" d="M398 64L456 145 516 53 580 146 650 40 722 148 767 73M398 144L456 59 516 146 580 47 650 147 736 32M736 32L782 149"/>
<path stroke-width="2" d="M398 64V144M456 59V145M516 53V146M580 47V146M650 40V147M736 32L722 148M398 69L736 37"/>
</g></defs>
<g mask="url(#edges)">
<rect width="1000" height="200" fill="url(#sky)"/>
<circle cx="612" cy="57" r="47" fill="#fff8d7"/>
<path fill="#bb895c" opacity=".42" d="M0 84Q116 70 198 39T390 28L484 61 557 81 712 67Q796 23 859 49T1000 62V160H0"/>
<path fill="#849587" d="M0 83L96 94 176 62 225 56 269 44 309 43 350 39 415 61 460 64 540 99 676 85 797 58 855 71 931 94 1000 78V161H0"/>
<path fill="#486d68" d="M0 99L43 84 140 110 211 83 263 89 346 68 448 105 548 114 655 93 727 99 867 77 915 98 1000 80V159H0"/>
<path fill="#2b5152" d="M0 120Q51 94 117 123T260 126T463 131T646 124T797 122T1000 101V158H0"/>
<path fill="#427073" opacity=".45" d="M0 157H1000V200H0Z"/>
<path stroke="#ffe2a0" stroke-width="2" d="M96 164H264M483 164H703M530 169H656M557 174H679M487 180H631M579 185H698M502 191H655M570 197H634M867 177H970"/>
<g opacity=".21" stroke="#15363d" transform="translate(0 226) scale(1 -.42)"><use href="#steel"/></g>
<use href="#pier" transform="translate(95 146) scale(.71 .62)"/><use href="#pier" transform="translate(350 149) scale(1 .83)"/><use href="#pier" transform="translate(824 154) scale(1.22 1.05)"/>
<use href="#steel" transform="translate(35 12) scale(1 .90)" stroke="#53605a"/>
<g fill="none" stroke="#384648" stroke-width="2"><path d="M119 96L154 98 167 75 202 80 213 69 248 74 260 69 295 74 310 78 345 82 385 144M398 64L433 70 456 59 491 65 516 53 551 60 580 47 615 54 650 40 685 48 736 32 771 41 824 149M736 32L803 84 758 61 786 62 771 41M310 78L361 105 327 106 345 82"/></g>
<use href="#steel" stroke="#192f38"/>
<path d="M0 142L842 149" stroke="#17303a" stroke-width="7"/>
<path d="M0 137L842 144M0 132L842 139" stroke="#25363d" stroke-width="1.5"/>
<path d="M0 137L842 144" stroke="#25363d" stroke-dasharray="1 10" stroke-width="10"/>
<path fill="#213842" d="M813 152V128L1000 130V156Z"/><path stroke="#425157" stroke-dasharray="2 21" stroke-width="20" d="M818 141L1000 143"/>
<path stroke="#273b40" opacity=".7" stroke-width="2" d="M38 169H142M298 179H390M309 184H362M756 189H896M795 194H884M135 192H251"/>
</g></svg>
`);
  self.remove();
};
// The station clock's face, put before the calling script; clock() below sets its dial and hands
window.HARTHqFrame.clockFace=function(){
  const self=document.currentScript;
  self.insertAdjacentHTML("beforebegin",`
<svg id="station-clock" viewBox="-50 -50 100 100" role="img" aria-label="Local time">
  <defs>
    <linearGradient id="clock-brass" x2="35%" y2="100%">
      <stop stop-color="#fff1ad"/><stop offset=".35" stop-color="#ad7135"/>
      <stop offset=".65" stop-color="#f4cf7b"/><stop offset="1" stop-color="#875124"/>
    </linearGradient>
  </defs>
  <circle r="49" fill="url(#clock-brass)" stroke="#51341b"/>
  <circle r="44" fill="#fff4d8" stroke="#142d29" stroke-width="4"/>
  <circle r="40" fill="none" stroke="#28241e" stroke-width="2" pathLength="60" stroke-dasharray=".2 .8" transform="rotate(-.6)"/>
  <g id="clock-dial" fill="#172722" style="font-family:var(--font-title)" font-weight="bold" font-size="12" text-anchor="middle"></g>
  <text y="17" text-anchor="middle" style="font-family:var(--font-title)" font-size="5" letter-spacing="1" fill="#70441e">HART</text>
  <g fill="#142722">
    <path id="clock-hour" d="M-2 5L-1.5-13 -3-17 0-24 3-17 1.5-13 2 5Z"/>
    <path id="clock-minute" d="M-1.4 6L-1-25 -2-29 0-37 2-29 1-25 1.4 6Z"/>
  </g>
  <path id="clock-second" stroke="#ae3020" stroke-width="1.4" d="M0 9V-37"/>
  <circle r="2.6" fill="#cd9441" stroke="#422915"/>
</svg>
`);
  self.remove();
};
window.HARTHqFrame.clock=function(){
  const $ = id => document.getElementById(id);
  const dial = $('clock-dial');
  for (let hour = 1; hour <= 12; hour++) {
    const angle = hour * 30;
    dial.insertAdjacentHTML('beforeend', `
      <g transform="rotate(${angle})">
        <rect x="-1" y="-41" width="2" height="4"/>
        <text transform="translate(0 -30) rotate(${-angle})" y="4">${hour}</text>
      </g>`);
  }
  function tick() {
    const now = new Date();
    const seconds = now.getSeconds();
    const minutes = now.getMinutes() + seconds / 60;
    const hours = now.getHours() % 12 + minutes / 60;
    $('clock-hour').setAttribute('transform', `rotate(${hours * 30})`);
    $('clock-minute').setAttribute('transform', `rotate(${minutes * 6})`);
    $('clock-second').setAttribute('transform', `rotate(${seconds * 6})`);
    $('station-clock').setAttribute('aria-label', 'Local time ' + now.toLocaleTimeString());
    setTimeout(tick, 1000 - now.getMilliseconds());
  }
  tick();
};
// The pages' reloads: none while the tab is hidden, and one at once when it is shown again with data older than ms
window.HARTEvery=function(ms,run){
  let last=Date.now();
  const tick=()=>{ if(document.hidden) return; last=Date.now(); run(); };
  setInterval(tick,ms);
  document.addEventListener("visibilitychange",()=>{ if(Date.now()-last>=ms) tick(); });
};
// The header's "Data taken" time: when summary.json was built, in the same run as the work data
window.HARTHqFrame.dataTaken=function(){
fetch("/admin/data/summary.json", { cache: "no-store", credentials: "same-origin" }).then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); }).then(w => {
  const n = document.getElementById("data-taken");
  const t = w && typeof w.built === "string" ? Date.parse(w.built) : NaN;
  if (!n || Number.isNaN(t)) return;
  const o = {};
  for (const p of new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(t))) o[p.type] = p.value;
  n.textContent = o.month + " " + o.day + " " + o.year + " · " + o.hour + ":" + o.minute + " ET";
}).catch(() => { const n = document.getElementById("data-taken"); if (n && n.textContent === "…") n.textContent = "Could not read summary.json"; });
};
function shade(hex,amt){
  const n=parseInt(hex.slice(1),16);
  const ch=shift=>Math.max(0,Math.min(255,((n>>shift)&255)+amt));
  return "#"+[16,8,0].map(shift=>ch(shift).toString(16).padStart(2,"0")).join("");
}
window.HARTHqFrame.shade=shade;
// Paints a page's palette (every box is dark) over the tokens, now and on each theme change; a page with none passes null
// and gets the control borders alone. Options: nightEdge (--brand-2 takes the edge colour at night, where a train drawn in
// the card colour vanishes), ribbonB and stBtn (two more selectors), loose (Signals' two wider light rules), keepBg (leave
// the page background alone), extra(p,dark) (a page's own tokens, set first).
window.HARTHqFrame.palette=function(p,o){
  o=o||{};
  const live=document.createElement("style");
  live.id="palette-live";
  document.head.appendChild(live);
  function paint(){
    const root=document.documentElement;
    const dark=root.classList.contains("night")||root.dataset.theme==="dark";
    ["--brand","--link","--brand-2","--btn-bg","--btn-bg-hover","--thead-bg","--info","--info-text","--info-bg","--accent","--on-brand","--ok","--ok-text","--ok-bg","--green","--brass-text","--bg-page","--bg-page-deep","--bg-grid","--bg-glow-1","--bg-glow-2","--surface","--surface-card","--surface-2","--surface-hover","--border","--border-strong","--chrome-bg","--chrome-bg-2"].forEach(k=>root.style.removeProperty(k));
    if(!p){live.textContent="";if(window.HARTHqTheme&&window.HARTHqTheme.edgeCss)live.textContent=window.HARTHqTheme.edgeCss();return}
    if(o.extra) o.extra(p,dark);
    const accent=dark?p.cap:p.box;
    root.style.setProperty("--brand",accent);
    root.style.setProperty("--link",accent);
    root.style.setProperty("--brand-2",o.nightEdge&&dark?p.edge:p.card);
    root.style.setProperty("--btn-bg",p.box);
    root.style.setProperty("--btn-bg-hover",p.card);
    root.style.setProperty("--thead-bg",p.box);
    root.style.setProperty("--info",p.card);
    root.style.setProperty("--accent",p.edge);
    root.style.setProperty("--on-brand",p.ink);
    const tone=accent;
    root.style.setProperty("--ok",tone);
    root.style.setProperty("--ok-text",tone);
    root.style.setProperty("--ok-bg",dark?shade(p.box,-22):shade(p.box,148));
    root.style.setProperty("--green",tone);
    root.style.setProperty("--info-text",tone);
    root.style.setProperty("--info-bg",dark?shade(p.box,-16):shade(p.box,150));
    if(!o.keepBg){
    root.style.setProperty("--bg-grid","transparent");
    root.style.setProperty("--bg-glow-1","transparent");
    root.style.setProperty("--bg-glow-2","transparent");
    }
    if(dark){
      if(!o.keepBg){
      root.style.setProperty("--bg-page",shade(p.box,-42));
      root.style.setProperty("--bg-page-deep",shade(p.box,-48));
      }
      root.style.setProperty("--surface",shade(p.box,-24));
      root.style.setProperty("--surface-card",p.box);
      root.style.setProperty("--surface-2",shade(p.box,-12));
      root.style.setProperty("--surface-hover",p.card);
      root.style.setProperty("--border",p.line);
      root.style.setProperty("--border-strong",p.line);
      root.style.setProperty("--chrome-bg",shade(p.box,-32));
      root.style.setProperty("--chrome-bg-2",shade(p.box,-18));
      root.style.setProperty("--brass-text",p.cap);
    }else{
      root.style.setProperty("--brass-text",p.box);
    }
    live.textContent="header:not(.mast)>div:first-child,.desk .tray,.strip,.wing>summary,.ribbon,.primary,button[aria-pressed=true],thead,th{background:"+p.box+" !important;color:"+p.ink+" !important;border-color:"+p.line+" !important}header:not(.mast)>div:first-child{border-left:4px solid "+p.edge+" !important}header:not(.mast)>div:first-child .cap{color:"+p.cap+" !important}header:not(.mast) h1{color:"+p.ink+" !important}.desk .box,.box,.pair .box{border-top:4px solid "+p.box+" !important}.desk .box:nth-child(even){border-top-color:"+p.card+" !important}.desk .tray,.strip,.wing>summary,.ribbon{border-top-color:"+p.edge+" !important}main :is(a,.row b,h2,h3,summary,button):not(:where(.primary,[aria-pressed=true],.wing>summary,.ribbon *,.strip *,.tree .chief *,.desk .tray *)){color:"+accent+" !important}.desk .tray :is(a,h2,h3,button,summary,b,p,small),.strip :is(a,b),.wing>summary,.wing>summary span,.ribbon,.ribbon a,.tree .chief,thead,th,button[aria-pressed=true],.primary{color:"+p.ink+" !important}.meter i,.track i{background:"+p.edge+" !important}.desk .tray{--sheet:"+p.card+";--wash:"+p.box+";--line:"+p.line+"}.desk .tray button{background:"+p.card+" !important;color:"+p.ink+" !important;border-color:"+p.line+" !important}.desk .tray button[aria-pressed=true]{background:"+p.edge+" !important;color:#1a1406 !important}"+(o.stBtn?".st-btn[aria-pressed=true] :is(.st-btn-mp,.st-btn-name,.st-btn-time){color:"+p.ink+" !important}":"")+".ok,.wire b,.grade b,.grade .row b,#lamps{color:"+tone+" !important;border-color:"+tone+" !important}body{--green:"+tone+" !important;--ok:"+tone+" !important;--ok-text:"+tone+" !important;--ok-bg:"+(dark?shade(p.box,-22):shade(p.box,148))+" !important}.chart svg[style*='80dbb1']{color:"+p.cap+" !important}html:not(.night) .metric svg[style*='80dbb1']{color:"+tone+" !important}html.night .metric svg[style*='80dbb1'],[data-theme=dark] .metric svg[style*='80dbb1']{color:"+p.cap+" !important}.map .node.bad,.map .node.bad span{color:var(--red) !important}"+(dark?".night body,[data-theme=dark] body{--paper:"+shade(p.box,-42)+" !important;--sheet:"+p.box+" !important;--cell:"+shade(p.box,-14)+" !important;--line:"+p.line+" !important}.night header:not(.mast),[data-theme=dark] header:not(.mast),.night body>.mast,[data-theme=dark] body>.mast{background:"+shade(p.box,-42)+" !important}.night .box,[data-theme=dark] .box{background:"+p.box+" !important}.night .wire>*,[data-theme=dark] .wire>*{background:"+shade(p.box,-14)+" !important;color:"+p.ink+" !important}":"html:not(.night) body{--rust:"+p.box+" !important;--brand:"+p.box+" !important;--ok:"+p.box+" !important;--link:"+p.box+" !important}html:not(.night) :is(.cap,h2,h3,a,.row b,.ok,.wire b,.grade b,.grade .row b,summary)"+(o.loose?"":":not(:where(.skip-link,.ribbon,.strip,.tree .chief,.desk .tray,.wing>summary) *):not(:where(.skip-link))")+"{color:"+p.box+" !important}html:not(.night) .desk .tray :is(.cap,h2,h3,a,b,button,summary,p,small),"+(o.loose?".strip :is(a,b),.wing>summary,.wing>summary span,.ribbon,.ribbon a":"html:not(.night) .strip :is(a,b),html:not(.night) .wing>summary,html:not(.night) .wing>summary span,html:not(.night) .ribbon,html:not(.night) .ribbon a")+(o.ribbonB?",html:not(.night) .ribbon b":"")+"{color:"+p.ink+" !important}html:not(.night) .map :is(.node,.maplabel){color:#fff5e6 !important}html:not(.night) .map .node span{color:#dfc9af !important}html:not(.night) .map .node.bad,html:not(.night) .map .node.bad span{color:#ffa698 !important}html:not(.night) header:not(.mast)>div:first-child .cap{color:"+p.cap+" !important}html:not(.night) :is(.tb-kicker,.dir-kicker){color:"+p.box+" !important}html:not(.night) main .box.strip :is(a,b,span){color:"+p.ink+" !important}");
    // control borders reach 3:1 against the page surfaces; the palette line colour is a hairline for row rules
    if(window.HARTHqTheme&&window.HARTHqTheme.edgeCss)live.textContent+=window.HARTHqTheme.edgeCss(dark?p.ink:p.box,dark?[p.box,p.card]:[]);
  }
  paint();
  setTimeout(paint,0);
  // The day/night button calls this to repaint the palette for the new theme.
  window.HARTHqPaint=paint;
};
