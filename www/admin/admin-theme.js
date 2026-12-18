(function(){
  var root=document.documentElement;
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
  window.HARTHqTheme={asked:asked, sync:sync, effective:effective, choice:activeChoice, onPaint:null};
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
