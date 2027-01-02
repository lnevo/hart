const views=[...document.querySelectorAll('[data-view]')]
function show(){
 const target=document.getElementById(location.hash.slice(1))
 const selected=target?.closest('[data-view]')||views[0]
 views.forEach(v=>v.hidden=v!==selected)
 document.querySelectorAll('main a[href^="#"]').forEach(link=>{
 const id=link.hash.slice(1)
 if(id===selected.id||id===selected.dataset.parent)link.setAttribute('aria-current','location')
 else link.removeAttribute('aria-current')
 })
 equalSummary()
}
document.addEventListener('click',e=>{
 const link=e.target.closest('main a[href^="#"]')
 if(!link||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return
 e.preventDefault()
 if(location.hash!==link.hash)history.pushState(null,'',link.hash)
 show()
 const selected=views.find(v=>!v.hidden)
 if(selected && !link.closest('.switch,.tiles,.tree') && selected.getBoundingClientRect().top<0)
   window.scrollTo(0,0)
 toBox()
})
// #upnext is a box in the News view: open the view, then go to the box
function toBox(){
 const box=document.getElementById(location.hash.slice(1))
 if(box&&!box.matches('[data-view]')&&box.closest('[data-view]'))box.scrollIntoView({block:'nearest'})
}
function equalSummary(){
 const row=document.getElementById('projects')
 if(!row)return
 const boxes=[...row.querySelectorAll(':scope > section.box')]
 boxes.forEach(b=>{b.style.minHeight=''})
 if(row.hidden||!matchMedia('(min-width:921px)').matches)return
 /* Equal height within a grid row only: the small boxes on top stay small. */
 const rows={}
 boxes.forEach(b=>{const r=b.getBoundingClientRect();(rows[Math.round(r.top)]=rows[Math.round(r.top)]||[]).push(b)})
 Object.values(rows).forEach(list=>{
  const h=Math.max(0,...list.map(b=>b.getBoundingClientRect().height))
  if(h)list.forEach(b=>{b.style.minHeight=Math.ceil(h)+'px'})
 })
}
addEventListener('popstate',show)
addEventListener('hashchange',show)
show()
toBox()
equalSummary()
addEventListener('resize',()=>requestAnimationFrame(equalSummary))
new MutationObserver(()=>requestAnimationFrame(equalSummary)).observe(document.getElementById('projects'),{childList:true,subtree:true,characterData:true})
