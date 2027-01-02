// The tab row and which panels each tab shows.
const el=id=>document.getElementById(id)
const table=(heads,rows)=>'<table><thead><tr>'+heads.split('|').map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
const links={status:'Status now',mesh:'Mesh',latency:'Latency & usage',days:'Day by day',alerts:'Alerts',tickets:'Open Tickets',tools:'Tools'}
el('nav').innerHTML=Object.entries(links).map(([id,t])=>'<a href="#'+id+'">'+t+'</a>').join('')
function activate(){
let id=location.hash.slice(1)||'status'
// ?view=mesh is the expand popup of the GM network timetable: the Mesh tab, forced active and shown whole (the page then hides all else)
if(new URLSearchParams(location.search).get('view')==='mesh')id='mesh'
if(id==='milestones')id='alerts'
if(id==='network')id='status'
const jump=id
if(id==='channels')id='mesh'
if(id==='tests'||id==='open')id='tickets'
document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash==='#'+id))

const board=['network','status','mesh','alerts'].includes(id)
document.querySelector('.console').hidden=!board
el('mesh').hidden=id==='alerts'||id==='mesh'
el('meshnet').hidden=id!=='mesh'
el('channels').hidden=id!=='mesh'
document.querySelector('.console>.pair').hidden=id==='mesh'
document.querySelector('.reports').hidden=board
for(const section of document.querySelectorAll('.reports>*')){
 section.hidden=section.id!==id
}
if(jump==='channels')el('channels').scrollIntoView()
if(id==='alerts'&&el('unread'))el('unread').hidden=true
if(id==='status')selectNode(6)
}
addEventListener('hashchange',activate)
addEventListener('popstate',activate)
document.addEventListener('click',e=>{
 const link=e.target.closest('a[href^="#"]')
 if(!link||!links[link.hash.slice(1)]||e.ctrlKey||e.metaKey||e.shiftKey)return
 e.preventDefault()
 history.pushState(null,'',link.hash)
 activate()
 if(link.hash==='#status'&&!link.closest('#nav'))window.scrollTo(0,0)
})
