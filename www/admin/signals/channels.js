// The Wi-Fi channel bands and the radio table.
const radio=[
['Orbi','Clients',2.4,1,20,2402,2422,11,'Reported'],
['MT3000','Train',2.4,11,20,2452,2472,3,'Reported'],
['Orbi','Clients',5,36,80,5170,5250,9,'Reported'],
['Orbi','Backhaul',5,100,80,5490,5570,2,'Inferred'],
['MT3000','Train',5,149,80,5735,5815,1,'Reported']]
el('radios').innerHTML=table('Device|Carries|GHz|Channel|Width (MHz)|Range (MHz)|Clients|Source',radio.map(([a,b,c,d,e,f,g,h,j])=>[a,b,c,d,e,f+'–'+g,h,j]))
el('bands').innerHTML=[[2.4,2400,2484],[5,5150,5850]].map(([band,l,h])=>{
const pos=(a,b)=>'left:'+100*(a-l)/(h-l)+'%;width:'+100*(b-a)/(h-l)+'%'
return '<div><h3>'+band+' GHz</h3>'+radio.filter(r=>r[2]===band).map(([owner,role,,ch,,a,b])=>'<p>'+owner+' · '+role+' · Ch '+ch+'</p><div class="track">'+(band===5?[[5250,5350],[5470,5730]].map(r=>'<i style="background:var(--hq-bea080);'+pos(...r)+'"></i>').join(''):'')+'<i style="'+pos(a,b)+(owner==='MT3000'?';background:var(--gold)':role==='Backhaul'?';background:none;border:2px dashed var(--blue)':'')+'"></i></div>').join('')+'</div>'}).join('')
