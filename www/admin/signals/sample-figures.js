// The figures the page shows before the feeds are read.
const range=n=>Array.from({length:n},(_,i)=>i)
const hours=range(326).map(i=>{
const day=3+Math.floor(i/24),hr=i%24,rand=k=>Math.abs(Math.sin(i*k+1)**7)
return {day,hr,values:[+(15+4*Math.sin(i*.6)**2+12*rand(32)).toFixed(1),+(1+1.6*rand(7)).toFixed(1),+(4+2*Math.sin(i)**2+8*rand(13)).toFixed(1),Math.round(120+1300*rand(5)+hr*18),Math.round(35+170*rand(3))],loss:day===14&&hr===8}
})
const sum=(data,k)=>data.reduce((s,r)=>s+r.values[k],0)
const today=hours.filter(r=>r.day===16),gb=n=>(n/1000).toFixed(2)
function plot(rows,k,mini=false){
let w=rows.length,peak=Math.max(...rows.map(r=>r.values[k]+(k===3?r.values[4]:0)))
const points=rows.map((r,i)=>i+','+(95-r.values[k]*86/peak)).join(' ')
let body=k===3?rows.map((r,i)=>'<rect x="'+i+'" y="'+(100-95*(r.values[3]+r.values[4])/peak)+'" width=".78" height="'+95*r.values[3]/peak+'" fill="#80c6e2"/><rect x="'+i+'" y="'+(100-95*r.values[4]/peak)+'" width=".78" height="'+95*r.values[4]/peak+'" fill="#efc376"/>').join(''):'<polygon points="0,100 '+points+' '+(w-1)+',100" fill="currentColor" opacity=".12"/><polyline points="'+points+'" fill="none" stroke="currentColor" stroke-width="1.7" vector-effect="non-scaling-stroke"/>'
if(k===2)rows.forEach((r,i)=>{if(r.loss)body+='<rect x="'+i+'" width="2" y="88" height="12" fill="#ff8278"/>'})
return '<svg '+(mini?'aria-hidden="true"':'tabindex="0" role="slider" aria-label="Hourly '+['Internet','router','Pi','usage'][k]+'" aria-valuemin="0" aria-valuemax="'+(w-1)+'" aria-valuenow="'+(w-1)+'"')+' style="color:'+(k===2?'var(--hq-80dbb1)':'var(--hq-80c6e2)')+'" viewBox="0 0 '+w+' 100" preserveAspectRatio="none">'+body+'</svg>'
}
el('stats').innerHTML=[
['Sample · Internet','18.4','ms','WAN up · 0% loss',0,'latency'],
['Sample · Orbi router','1.2','ms','24 clients · 1 Gbps',1,'mesh'],
['Sample · Usage today',gb(sum(today,3)),'GB ↓',gb(sum(today,4))+' GB ↑ · WAN',3,'latency'],
['Sample · RPi-JMRI','5.8','ms','24h worst · 0% loss',2,'latency'],
['Layout','Sample · 4/4','up','JMRI running',4,'mesh']
].map(([name,n,u,s,k,d])=>'<a class="stat" href="#'+d+'" '+(k===4?'onclick="setTimeout(()=>selectNode(6,true),20)"':'')+'><small>'+name+'</small><div class="metric"><strong>'+n+' <span>'+u+'</span></strong>'+(k===4?'<div>'+['MQTT','Bridge','LCOS','Command station'].map(t=>'<i class="light" title="'+t+'"></i>').join('')+'</div>':plot(hours.slice(-24),k,true))+'</div><p>'+s+'</p></a>').join('')
el('charts').innerHTML=['Internet','Orbi router','RPi-JMRI'].map((name,i)=>'<div class="chart" id="'+['chart-inet','chart-orbi','chart-pi'][i]+'"><h3>'+name+'</h3><p>…</p><div class="plot">'+plot(hours,i)+'</div><output></output></div>').join('')+'<div class="chart" id="chart-use"><h3>Sample · Internet usage</h3><p>Blue ↓ downloads · Gold ↑ uploads</p>'+plot(hours,3)+'<output></output></div>'
const useSvg=el('chart-use').querySelector('svg')
let index
function show(i){
index=Math.max(0,Math.min(hours.length-1,i))
let {day,hr,values:v}=hours[index]
let label='Dec '+day+' · '+String(hr).padStart(2,'0')+':00 ET · '+v[3]+' MB ↓ '+v[4]+' MB ↑'
useSvg.nextElementSibling.textContent=label
useSvg.setAttribute('aria-valuenow',index);useSvg.setAttribute('aria-valuetext',label)
}
show(hours.length-1)
useSvg.onpointermove=useSvg.onpointerdown=e=>show(Math.floor((e.clientX-useSvg.getBoundingClientRect().left)/useSvg.getBoundingClientRect().width*hours.length))
useSvg.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(index+(e.key==='ArrowRight'?1:-1))}}
el('month').textContent='Sample · Orbi traffic meter since Dec 1 · Today '+gb(sum(today,3))+' GB ↓ / '+gb(sum(today,4))+' GB ↑ · Month '+gb(sum(hours,3)+25100)+' GB ↓ / '+gb(sum(hours,4)+4120)+' GB ↑'
el('daily').innerHTML=table('Dec|Samples|Inet|Inet p95|Router|Pi|Pi p95|Inet loss|Pi loss|Pi down|MB ↓|MB ↑',range(14).map(i=>{
const day=16-i,r=hours.filter(h=>h.day===day)
function cell(k,p,w,b){let n=r.map(h=>h.values[k]).sort((a,b)=>a-b)[Math.floor(r.length*p)];return '<span class="'+(n>=b?'red':n>=w?'gold':'')+'">'+n+'</span>'}
return [day+(i?'':' so far'),r.length*12,cell(0,.5,25,60),cell(0,.95,35,100),cell(1,.5,15,40),cell(2,.5,35,80),cell(2,.95,100,200),0,day===14?'<span class="gold">1</span>':0,0,sum(r,3),sum(r,4)]
}))
el('monitors').innerHTML=table('Monitor|Runs on|Since|Reading|View',[
['Sample · Network monitor','Mac mini','Dec 3','Five pings every 5 minutes','latency'],['Sample · Traffic meter','Orbi router','Dec 1','WAN bytes by direction','days'],['Sample · Mesh inventory','Mac mini','Dec 3','Associated devices and backhaul','mesh'],['Sample · Layout heartbeat','RPi-JMRI','Dec 6','MQTT, bridge, LCOS and command station','status'],['Sample · Backup check','Mac mini','Nov 1','Snapshot age against retention limit','alerts']
].map(([a,b,c,d,id])=>[a,b,c,d,'<a class="gold" href="#'+id+'">'+links[id]+' →</a>']))
