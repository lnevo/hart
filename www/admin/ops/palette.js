// Transportation's colours, painted in the mast before the menu is drawn.
(()=>{
const shade=window.HARTHqFrame.shade;
/* Calendar colours from a palette, for light and dark: heads and lines from the palette, cells pale in light and deep in dark. */
const CAL_KEYS=["line","cell","ink","out","out-ink","today","event","event-ink","head","head-ink","edge"];
function mix(a,b,t){
  const n=h=>parseInt(h.slice(1),16);
  const c=s=>Math.round(((n(a)>>s)&255)*(1-t)+((n(b)>>s)&255)*t);
  return "#"+[16,8,0].map(s=>c(s).toString(16).padStart(2,"0")).join("");
}
function calPalette(p,dark){
  const pale=(parseInt(p.box.slice(1,3),16)*299+parseInt(p.box.slice(3,5),16)*587+parseInt(p.box.slice(5,7),16)*114)/1000>150;
  let c;
  if(dark){
    const cell=shade(p.box,-14);
    c={line:p.line,cell,ink:p.ink,out:shade(p.box,-34),"out-ink":mix(p.ink,p.box,.35),today:mix(p.edge,cell,.55),event:mix(p.cap,cell,.72),"event-ink":p.ink,head:shade(p.box,-30),"head-ink":p.ink,edge:p.cap};
  }else if(pale){
    c={line:p.line,cell:p.card,ink:p.ink,out:mix(p.box,p.line,.5),"out-ink":mix(p.ink,p.box,.3),today:mix(p.edge,p.card,.7),event:mix(p.cap,p.card,.85),"event-ink":p.ink,head:p.cap,"head-ink":p.card,edge:p.cap};
  }else{
    const ink=mix(p.box,"#000000",.45);
    c={line:mix(p.box,"#ffffff",.45),cell:mix(p.box,"#ffffff",.95),ink,out:mix(p.box,"#ffffff",.8),"out-ink":mix(p.box,"#ffffff",.15),today:mix(p.edge,"#ffffff",.6),event:mix(p.box,"#ffffff",.84),"event-ink":ink,head:p.box,"head-ink":p.ink,edge:p.box};
  }
  return c;
}
window.HARTHqFrame.palette({box:"#141518",card:"#1e2024",ink:"#f2f3f5",cap:"#ff964a",edge:"#e67829",line:"#343840"},{ribbonB:true,extra:(p,dark)=>{
  const cal=calPalette(p,dark);
  CAL_KEYS.forEach(k=>document.documentElement.style.setProperty("--pal-cal-"+k,cal[k]));
}});
})();
