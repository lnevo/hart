// The signal map, its detail panel and the clients behind each node.
const clients={
1:['Mac mini|Wired','Windows PC|5 GHz','Television|5 GHz','Tablet|5 GHz','Speaker|2.4 GHz','Thermostat|IoT','Phone 1|5 GHz','Phone 2|5 GHz','Printer|2.4 GHz','Hub|Wired'],
2:['TV|5 GHz','Console|Wired','Speaker|2.4 GHz','Tablet|5 GHz','Phone|5 GHz','Watch|2.4 GHz','Camera|IoT','Plug|IoT'],
3:['MT3000|Wired','Tablet|5 GHz','Phone|5 GHz','Sensor|IoT','Switch|IoT','Speaker|2.4 GHz'],
4:['RPi-JMRI|−46 dBm','Throttle 1|−58 dBm','Throttle 2|−61 dBm','Layout panel|−52 dBm']}
const nodes=[
['Internet','18.4 ms',0,0,-1,'WAN|Up;Link|1 Gbps;Orbi report|Connected;Packet loss|0%'],
['Orbi router','1.2 ms',1,0,0,'WAN|1 Gbps;Packet loss|0%;Mesh clients|24 · 0 unplaced;Device table|26 incl. satellites;5 / 2.4 / wired / IoT|4 / 2 / 2 / 2'],
['Satellite 1','2.3 ms',2,0,1,'Backhaul|Good · 5 GHz;Hop|1;Packet loss|0%;5 / 2.4 / wired / IoT|3 / 2 / 1 / 2'],
['Satellite 3','3.6 ms',3,0,2,'Backhaul|Good · 5 GHz;Hop|2;Packet loss|0%;5 / 2.4 / wired / IoT|2 / 1 / 1 / 2'],
['MT3000','4 clients',4,0,3,'Train Wi-Fi|Up;Ping|4.1 ms;Packet loss|0%;2.4 / 5 GHz|Ch 11 / 149'],
['RPi-JMRI','5.8 ms',5,0,4,'Access point|Train Wi-Fi;mDNS|Resolves;Packet loss|0%;Worst hour · 24h|0% loss;JMRI|Running;CPU / RAM|14% / 42%;Disk used|36%'],
['JMRI','Running',6,0,5,'Web check|HTTP 200;Uptime|6d 04h;Layout connection|Active'],
['Command','Online',7,0,6,'Connection|Active;Last response|14:00 ET;Round trip|12 ms'],
['Mac mini','CPU 12%',1,1,1,'RAM used|58%;Disk used|43%;Uptime|16d 02h;Monitor|Running'],
['Windows PC','CPU 18%',2.5,1,1,'RAM used|47%;Disk used|51%;Uptime|3d 07h;Last sync|13:40 ET'],
['MQTT','Connected',5,1,5,'Clients|6;Messages / min|128;Last message|14:00 ET'],
['Bridge','Running',6,1,10,'MQTT|Connected;Last heartbeat|13:59:58 ET;Queued events|0'],
['LCOS','Online',7,1,11,'Last heartbeat|13:59:59 ET;Missed checks|0'],
['Backups','Overdue',1,2,8,'STS snapshot|19 d ago;Maximum age|14 days;Pi tables|2 d ago;DecoderPro roster|6 d ago;Operations Pro|6 d ago'],
['Deploys','Passed',2.5,2,8,'Site|Passed · 13:41;Windows|Passed · 13:40;RPi-JMRI|Passed · 13:38;Operating flag|Off'],
['Pocket ID','Sign-in up',4,2,8,'Discovery|HTTP 200;Response|87 ms;Certificate expiry|58 days'],
['Satellite 2','—',3.9,1,1,'Backhaul|—']]
const X=i=>60+125*nodes[i][2],Y=i=>80+130*nodes[i][3]
let paths=''
nodes.forEach(([name,v,x,y,p],i)=>{
if(p<0)return
let a=X(p),b=Y(p),c=X(i),d=Y(i)
let path=b===d?'H'+c:'h35 l42 65 H'+(c-77)+' l42 65 H'+c
if(i===8||i===10||i===13)path='h-31 l-19 22 v86 l19 22 H'+c

paths+='<path data-node="'+i+'" class="none" d="M'+a+' '+b+path+'" stroke="'+(y===2?'#b39a6b':'#85cec6')+'"/>'
})
el('map').innerHTML='<svg viewBox="0 0 1000 410" preserveAspectRatio="none" aria-hidden="true"><g fill="none" stroke-width="4" stroke-linejoin="round">'+paths+'</g></svg>'+['01  /  NETWORK & LAYOUT','02  /  COMPUTERS & LIGHTING','03  /  SERVICES'].map((s,i)=>'<small class="maplabel" style="top:'+(3+i*31.7)+'%">'+s+'</small>').join('')+
nodes.map(([name,v,x,y,p],i)=>'<button class="node none" style="--x:'+X(i)/10+'%;--y:'+Y(i)/4.1+'%;--depth:'+Math.min(x,5)+'" onclick="selectNode('+i+',true)">'+name+'<i></i><span>'+v+'</span></button>').join('')
const signals=Array.from(document.querySelectorAll('.node'))
const narrow=matchMedia('(max-width:850px)')
function arrange(){
const map=el('map')
map.querySelectorAll('.branch').forEach(b=>b.remove())
function build(parent,container){
nodes.forEach((node,i)=>{
if(node[4]!==parent)return
const branch=document.createElement('div')
branch.className='branch'
container.append(branch)
branch.append(signals[i])
build(i,branch)
})
}
if(narrow.matches)build(-1,map)
else map.append(...signals)
}
arrange()
narrow.addEventListener('change',arrange)
function selectNode(i,jump=false){
const [name,v,x,y,p,data]=nodes[i],bad=false
signals.forEach((n,k)=>n.setAttribute('aria-pressed',i===k))
const dest=bad?'alerts':i===4?'channels':i<=5?'latency':'tools'
el('detail').scrollTop=0;el('detail').innerHTML='<div class="head"><small>Sample · Signal detail</small><span class="push badge '+(bad?'bad':'')+'">'+(bad?'● Fault':'● Healthy')+'</span></div><div class="pad"><h2>'+(i===7?'Command station':name)+'</h2><p class="'+(bad?'red':'')+'">'+(bad?'STS snapshot is 5 days overdue':v+(p>=0?' · via '+nodes[p][0]:''))+'</p>'+data.split(';').map(r=>{let [a,b]=r.split('|');return '<div class="row">'+a+'<b>'+b+'</b></div>'}).join('')+(clients[i]?'<details><summary>'+clients[i].length+' clients · 14:00 ET</summary>'+table('Device|'+(i===4?'Signal':'Band'),clients[i].map(r=>r.split('|')))+'</details>':'')+'</div><a href="#'+dest+'">View '+links[dest].toLowerCase()+' →</a>'

}
selectNode(6);activate()
el('nav').addEventListener('click',e=>{if(e.target.hash==='#mesh')hartPaintMeshNet()})
