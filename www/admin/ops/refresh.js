// The ribbon's facts, read at load and every minute.
function refresh(){
 HARTCrewCall.load().then(got=>{
  session=HARTCrewCall.next(got)
  paintSessions(got)
  return HARTCrewCall.crew(got).then(paintCrew)
 })
 fetch('/status/data/headquarters.json',{cache:'no-store',credentials:'same-origin'}).then(r=>r.ok?r.json():null).catch(()=>null).then(d=>{
  const flag=d&&d.operating_flag,names={ops:'Operations',tables:'Panel tables',roster:'Roster'}
  $('op-flag').textContent='Operating flag '+(flag==='clear'||flag==='set'?flag:'not recorded')
  $('pi-unsaved').textContent=!d||!Array.isArray(d.pi_unsaved)?'Unsaved on Pi not recorded':d.pi_unsaved.length?'Unsaved on Pi: '+d.pi_unsaved.map(w=>names[w]||w).join(', '):'Nothing unsaved on Pi'
 })
}
refresh()
loadInvites()
setInterval(refresh,60000)
