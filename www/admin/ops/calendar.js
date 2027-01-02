// The element helper and the session calendar.
const $=id=>document.getElementById(id);
function make(tag,text,attrs){
 const node=document.createElement(tag)
 if(text!=null)node.textContent=text
 Object.entries(attrs||{}).forEach(([k,v])=>node.setAttribute(k,v))
 return node
}
function paintSessions(got){
 const C=HARTCrewCall,now=C.today(),coming=C.upcoming(got,now),next=C.next(got,now)
 const list=coming.length?coming:got.sessions.slice(-3)
 $('cal-events').replaceChildren(...(list.length?list.map(s=>{
  const row=make('div',null,{class:'row'})
  row.append(make('span',C.day(s.date)),make('b',C.label(s)))
  return row
 }):[make('p',got.ok?'No sessions yet':got.error)]))
 const shown=next?next.date:now
 $('cal-month').textContent=new Date(shown+'T12:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',month:'long',year:'numeric'})
 const line=cells=>{const row=make('div',null,{role:'row',style:'display:contents'});row.append(...cells);return row}
 $('cal').replaceChildren(line(['Su','Mo','Tu','We','Th','Fr','Sa'].map(d=>make('span',d,{class:'cal-dow',role:'columnheader'}))),
  ...C.weeks(shown).map(week=>line(week.map(d=>{
   const on=got.sessions.filter(s=>s.date===d.iso)
   const cell=make('span',null,{class:'cal-day'+(d.out?' is-out':'')+(d.iso===now?' is-today':'')+(on.length?' is-event':''),role:'gridcell'})
   if(d.out)cell.setAttribute('aria-label',C.day(d.iso))
   cell.append(make('b',String(Number(d.iso.slice(8)))),...on.map(s=>make('span',C.label(s),{class:'cal-ev'})))
   return cell
  }))))
 $('next-session').textContent=got.ok&&!next?'No session planned':C.nextText(got,now)
}
