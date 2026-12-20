// The site menu's links, the one list every admin page's nav reads (www/admin/*.html set items from it)
window.HARTHqNav=[
{label:"Home",href:"/index.html"},
{label:"Prototype",href:"/history/index.html"},
{label:"Operations",href:"/operators/index.html"},
{label:"Backshop",href:"/behind/index.html"},
{label:"Rerouted",href:"/ai/index.html"},
{label:"About",href:"/about/",rule:true},
{label:"Rulebook",href:"/admin/rules/",admin:true},
{label:"Org chart",href:"/admin/orgchart.html",admin:true}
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
