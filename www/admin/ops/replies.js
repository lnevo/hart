// The crew's replies, and the invite form's lists.
function table(heads,rows){
 const row=(tag,cells)=>{const tr=make('tr');tr.append(...cells.map((c,i)=>{const cell=make(tag,null,tag==='td'?{'data-label':heads[i]}:{});cell.append(c||'—');return cell}));return tr}
 const head=make('thead'),body=make('tbody'),out=make('table',null,{class:'register'})
 head.append(row('th',heads))
 body.append(...rows.map(cells=>row('td',cells)))
 out.append(head,body)
 return out
}
let session=null,contacts=[],invites=null
function paintCrew(crew){
 const n=crew.people.length,answered=crew.people.filter(p=>p.reply!=='Pending').length
 $('next-replies').textContent=!crew.ok?'Replies not recorded':session?answered+' of '+n+' replies':'No replies'
 $('replies').replaceChildren(n?table(['Name','Assignment','Reply'],crew.people.map(p=>[p.name,p.job,p.reply])):make('p',crew.ok?'No one invited yet':crew.error))
 contacts=crew.contacts
 paintForm()
}
// why: the minute's refresh must not undo a choice being made, so a list is refilled only when it changed
function options(select,items){
 const was=select.value,next=JSON.stringify(items)
 if(select.dataset.items===next)return
 select.dataset.items=next
 select.replaceChildren(...items.map(([value,text])=>new Option(text,value)))
 if(items.some(i=>i[0]===was))select.value=was
}
function paintForm(){
 options($('who'),contacts.map(c=>[String(c.id),c.name]))
 options($('role'),invites&&invites.ok?invites.jobs.map(j=>[j.id,j.label]):[])
 $('invite').querySelector('button').disabled=!(session&&contacts.length&&invites&&invites.ok)
}
