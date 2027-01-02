// The invites made so far, and making or revoking one.
function loadInvites(){
 return HARTInvites.read().then(got=>{
  invites=got
  $('invites').replaceChildren(!got.ok?make('p','Invites not read: '+got.error):!got.invites.length?make('p','No invites yet'):
   table(['Name','Assignment','Session','Status','Action'],got.invites.map(v=>{
    let action=null
    if(v.state==='open'){
     action=make('button','Revoke',{type:'button'})
     action.onclick=()=>HARTInvites.signed(got.key,'POST',HARTInvites.api+'/'+encodeURIComponent(v.invite_id)+'/cancel',{}).then(done=>{
      $('result').textContent=done.ok?'Invite revoked for '+v.name+'.':'Not revoked: '+done.error
      loadInvites()
     })
    }
    return [v.name,v.label,HARTCrewCall.day(v.session_date),[v.state,v.request&&'key '+v.request].filter(Boolean).join(' · '),action]
   })))
  paintForm()
 })
}
$('replies').className=$('invites').className='scroll'
$('invite').onsubmit=async e=>{
 e.preventDefault()
 const who=contacts.find(c=>String(c.id)===$('who').value),button=$('invite').querySelector('button')
 if(!who||!session||!invites||!invites.ok)return
 button.disabled=true
 const label=id=>(invites.jobs.find(j=>j.id===id)||{label:id}).label
 let made
 try{made=await HARTInvites.create(invites.key,{name:who.name,email:who.email,job:$('role').value,session_date:session.date,hours:$('period').value},label)}
 catch(err){made={ok:false,error:err.message}}
 if(made.ok)$('result').replaceChildren('Invite made for '+who.name+'. Send this link: ',make('code',made.link),' ',make('a','Open an email',{href:made.mail}))
 else $('result').textContent='Not made: '+made.error
 await loadInvites()
}
