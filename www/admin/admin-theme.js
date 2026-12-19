(function(){
  var root=document.documentElement;
  var asked="";
  try{
    var m=/[?&]theme=(light|dark|device)\b/.exec(location.search);
    if(m) asked=m[1];
  }catch(e){}
  // A page may declare <html data-theme-default="dark">. It is used until the owner picks a theme on that page; the pick
  // is kept under a key for that page only, so the site-wide choice does not override the default and other pages stay as they are.
  var dflt=root.getAttribute("data-theme-default");
  if(dflt!=="dark"&&dflt!=="light") dflt="";
  var pageKey="hart-admin-theme:"+location.pathname.replace(/index\.html$/,"");
  function pagePick(){
    try{var v=localStorage.getItem(pageKey); return /^(light|dark|device)$/.test(v)?v:"";}catch(e){return "";}
  }
  function savePick(c){
    try{localStorage.setItem(pageKey,c);}catch(e){}
  }
  if(dflt&&asked) savePick(asked);
  function deviceDark(){
    return !!(window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  function activeChoice(){
    if(window.HARTHqTheme&&window.HARTHqTheme.asked) return window.HARTHqTheme.asked;
    if(dflt) return pagePick()||dflt;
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
  if(dflt&&window.HARTTheme){
    window.HARTTheme.set=function(c){
      if(/^(light|dark|device)$/.test(c)) savePick(c);
      else try{localStorage.removeItem(pageKey);}catch(e){}
      window.HARTHqTheme.asked="";
      sync();
      if(window.HARTHqTheme.onPaint) window.HARTHqTheme.onPaint();
    };
  }
  sync();
  if(window.HARTTheme) window.HARTTheme.onChange(sync);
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
