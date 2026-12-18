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
  window.HARTHqTheme={asked:asked, sync:sync, effective:effective, choice:activeChoice, onPaint:null};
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
