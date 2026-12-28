'use strict'

// Use the same review panel in the standalone editor and the desktop webview.
// Decisions are explicit, revision-checked edits. Preview audio is temporary.
async function reviewEffects(){
 if(!desk)throw Error('Wait for Music & SFX to finish opening.')
 if(desk.dirty)throw Error('Save your cue changes before scanning the book.')
 $('#sxSpeech')?.pause()
 const dialog=$('#modal'),base=bookUrl(),endpoint=base+'/sound-suggestions'
 const drafts=new Map()
 let result,selected,busy=false,changed=false,jump,previewUrl
 const button=(key,label,ic,cl='',disabled=false)=>`<button type="button" data-fx="${key}" class="${cl}" ${disabled?'disabled':''}>${icon(ic)}${label}</button>`
 modal('Sound effect suggestions',`<div id="fxReview" class="stack">
   <div class="between wrap"><div><b>${esc(b.title)}</b><p id="fxSummary" role="status">Scanning the full script…</p></div>
     ${button('scan','Rescan','RefreshCw','small')}</div>
   <div class="fxTools">
     <input id="fxSearch" type="search" aria-label="Search suggestions" placeholder="Search effects or script">
     <select id="fxChapter" aria-label="Suggestion chapter">${opts([['','All chapters'],...b.chapters.map(x=>[x.n,'Chapter '+x.n])],'')}</select>
     <select id="fxFilter" aria-label="Suggestion status"></select>
   </div>
   <div class="fxGrid">
     <div id="fxRows" aria-label="Suggested effects"></div>
     <section id="fxDetail" aria-label="Review sound effect"></section>
   </div>
   <input hidden type="file" accept="audio/*,.wav,.flac,.mp3,.m4a,.ogg" id="fxUpload">
   <small class="warn" id="fxIssues"></small>
 </div>`)
 const root=$('#fxReview'),detail=$('#fxDetail'),rows=$('#fxRows'),filter=$('#fxFilter')
 const closeButton=dialog.querySelector('[data-do="close"]')
 const guard=e=>{if(busy)e.preventDefault()}
 dialog.addEventListener('cancel',guard)
 dialog.addEventListener('close',async()=>{
   dialog.removeEventListener('cancel',guard)
   stop()
   if((changed||jump)&&view==='sound'&&base===bookUrl()){
     try{
       await refresh()
       if(view!=='sound'||base!==bookUrl())return
       if(jump)soundJump={id:jump.anchor||jump.clip,offset:jump.shift}
       await go('sound',false,jump?.chapter??ch)
     }catch(err){fail(err)}
   }
 },{once:true})

 function stop(){
   detail.querySelector('audio')?.pause()
   if(previewUrl)URL.revokeObjectURL(previewUrl)
   previewUrl=null
 }
 async function run(task){
   if(busy)return
   busy=true;root.inert=true;closeButton.disabled=true
   $('#modal .errors').textContent=''
   try{await task()}catch(err){fail(err)}
   finally{busy=false;root.inert=false;closeButton.disabled=false}
 }
 const status=x=>x.state==='pending'?(x.asset?'matched':'missing'):x.state
 const labels={pending:'To review',matched:'Matched',missing:'Missing file',placed:'Placed',rejected:'Rejected',all:'All suggestions'}
 function render(preferred=selected?.id){
   if(!result)return
   const all=result.suggestions,q=$('#fxSearch').value.trim().toLowerCase(),n=+$('#fxChapter').value
   const candidates=all.filter(x=>(!n||x.chapter===n)&&(!q||[x.name,x.clip,x.text].some(v=>v.toLowerCase().includes(q))))
   const groups=Object.keys(labels).map(key=>[key,candidates.filter(x=>key==='all'||key===status(x)||key===x.state)])
   const key=filter.value||'pending'
   filter.innerHTML=opts(groups.map(([id,xs])=>[id,labels[id]+' ('+xs.length+')']),key)
   const visible=groups.find(([id])=>id===key)[1]
   const total=all.filter(x=>x.state==='pending').length
   const missing=new Set(all.filter(x=>status(x)==='missing').map(x=>x.name))
   $('#fxSummary').textContent=`${all.length} suggestions across ${b.chapters.length} chapters · ${total} to review · ${missing.size} unmatched effect types`
   $('#fxIssues').textContent=result.issues.join(' • ')
   selected=visible.find(x=>x.id===preferred)||visible[0]
   rows.innerHTML=visible.map(x=>`<button class="fxRow" data-pick-fx="${x.id}" aria-pressed="${x===selected}">
     <span class="between"><small>Ch. ${x.chapter} · ${esc(x.clip)}</small><small class="fxState ${status(x)}">${labels[status(x)]}</small></span>
     <b>${esc(x.name)}</b><span class="fxExcerpt">${esc(x.text)}</span></button>`).join('')||
     '<p class="sxBlank">No suggestions in this view.</p>'
   showDetail()
   rows.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'})
 }
 function draft(x){
   if(!drafts.has(x.id))drafts.set(x.id,{asset:x.asset,shift:x.shift,gain:x.ambience?-24:-15,loop:x.ambience})
   return drafts.get(x.id)
 }
 function showDetail(){
   stop()
   const x=selected
   if(!x){
     detail.innerHTML=`<div class="fxEmpty">${icon('Waves')}<h3>${result.suggestions.length?'No matching lines':'No effects detected'}</h3>
       <p>${result.suggestions.length?'Change the chapter, search or status filter.':'The scanner checks narrated actions. You can still place effects manually on the timeline.'}</p></div>`
     return
   }
   const d=draft(x),file=result.files.find(a=>a.id===(x.state==='placed'?x.asset:d.asset))
   const chars=Array.from(x.text)
   const prefix=chars.slice(0,x.position).join(''),suffix=x.text.slice(prefix.length+x.phrase.length)
   const header=`<div class="between wrap"><h2>${esc(x.name)}</h2><small>Chapter ${x.chapter} · Line ${esc(x.clip)}</small></div>
      <p class="source">${esc(prefix)}<mark>${esc(x.phrase)}</mark>${esc(suffix)}</p>`
   if(x.state!=='pending'){
     detail.innerHTML=header+(x.state==='rejected'?
       `<p>You rejected this suggestion.</p><div>${button('restore','Restore suggestion','RefreshCw')}</div>`:
       `<p>${esc(file?.name||'File unavailable')} · ${x.own?'Saved on the timeline':'An existing cue matches this line'}</p>
       <div class="row wrap">${x.ready?button('jump','Open timeline','AudioLines','primary'):''}
       ${x.own?button('remove','Remove placement','Trash2'):''}</div>
       ${x.suggested_shift!=null&&Math.abs(x.suggested_shift-x.shift)>.0005?
       `<p class="hint">Saved delay: ${ms3(x.shift)} s. Whisper estimates the phrase at ${ms3(x.suggested_shift)} s in the selected take.</p>
       ${button('realign','Use word timing','RefreshCw','small')}`:''}`)
     return
   }
   const length=file?Math.min(120,ms3(file.length)):2
   const hint=file?(file.id===x.asset?'Matched by filename':'Selected manually'):'Choose a library effect or import a recording.'
   detail.innerHTML=header+`<div class="fxFile">
     <label>Effect recording<select id="fxFile">${opts([['','Choose an effect…'],...result.files.map(a=>[a.id,a.name])],file?.id||'')}</select></label>
     ${button('upload','Import effect','Upload')}</div>
     <small class="${file?'muted':'warn'}">${hint}${file?' · '+ms3(file.length)+' s':''}</small>
     ${file?`<div class="fxParams">
       ${num('shift','Delay from line start · s',d.shift,0,60,.001)}
       ${num('gain','Volume · dB',d.gain,-60,0,.5)}
       ${num('duration','Duration · s',d.duration??(d.loop?12:length),.001,120,.001)}
       ${check('loop','Loop',d.loop)}</div>
       <div class="row wrap">${button('hear','Hear effect','Play','small')}
       ${button('preview','Preview with narration','Headphones','small',!x.ready)}</div>
       <audio controls hidden id="fxPlayer"></audio>`:''}
     <p class="hint">${x.timing==='whisper'?'Delay uses estimated Whisper word timing for the selected take. Check it by listening.':x.ready?'No reliable word timestamps are available; delay is an approximate position in this line. Check timing before saving.':'No selected narration yet. Place now and use word timing after generating narration.'}</p>
     <div class="between fxActions">${button('reject','Reject','X','ghost')}${button('accept','Accept &amp; save','Check','primary',!file)}</div>`
 }
 async function scan(){
   stop()
   result=await api(endpoint,{})
   for(const x of result.suggestions){
     const d=drafts.get(x.id)
     if(d&&(!d.asset||!result.files.some(f=>f.id===d.asset)))drafts.delete(x.id)
     else if(d&&!d.manualShift)d.shift=x.shift
     if(x.id===selected?.id&&filter.value==='missing'&&x.asset)filter.value='pending'
   }
   render()
 }
 function values(){
   const d=draft(selected)
   for(const el of detail.querySelectorAll('input[name]')){
     if(!el.checkValidity())throw Error('Check the value for '+el.name+'.')
     d[el.name]=el.type==='checkbox'?el.checked:+el.value
   }
   return d
 }
 async function decide(action){
   const x=selected
   if(action==='jump'){jump=x;dialog.close();return}
   const item={rev:result.rev,chapter:x.chapter,clip:x.clip,id:x.id}
   const endpointAction=endpoint+'/'+action
   if(['accept','preview','hear'].includes(action)){
     const d=values(),a=result.files.find(file=>file.id===d.asset)
     if(!a)throw Error('Choose a recording.')
     const {manualShift,...parameters}=d
     Object.assign(item,parameters,{sha:a.sha})
     if(action!=='accept'){
       const player=$('#fxPlayer')
       stop()
       if(action==='preview'){
         const r=await fetch(endpointAction,{method:'POST',headers:{'x-studio':'local','Content-Type':'application/json'},body:JSON.stringify(item)})
         if(!r.ok)throw Error((await r.json()).detail||'Unable to preview this line.')
         previewUrl=URL.createObjectURL(await r.blob())
       }
       player.src=previewUrl||url('asset',a.id)
       player.hidden=false
       await player.play()
       return
     }
   }
   if(action==='realign'){
     if(!confirm('Replace the saved delay with the estimated Whisper phrase timing? Other cue settings will stay the same.'))return
     item.take=x.take
   }
   if(action==='remove'&&!confirm('Remove this saved effect, including any timeline adjustments?'))return
   const index=[...rows.children].findIndex(el=>el.dataset.pickFx===x.id)
   const next=rows.children[index+1]?.dataset.pickFx
   stop()
   const saved=await api(endpointAction,item)
   result.rev=saved.rev;changed=true
   if(action==='accept'){
     x.asset=item.asset;x.state='placed';x.own=true;x.shift=item.shift
   }else if(action==='reject')x.state='rejected'
   else if(action!=='realign')x.state='pending'
   if(action==='remove'||action==='realign'){
     drafts.delete(x.id)
     await scan()
   }else render(next||x.id)
   const verb={accept:'Saved',reject:'Rejected',restore:'Restored',remove:'Removed',realign:'Updated timing for'}[action]
   $('#fxSummary').textContent=verb+' '+x.name+' · '+$('#fxSummary').textContent
 }
 root.onclick=e=>{
   const el=e.target.closest('button')
   if(!el||busy)return
   if(el.dataset.pickFx){
     selected=result.suggestions.find(x=>x.id===el.dataset.pickFx)
     for(const row of rows.children)row.setAttribute('aria-pressed',String(row===el))
     showDetail()
     return
   }
   const key=el.dataset.fx
   if(key==='upload')$('#fxUpload').click()
   else if(key==='scan')run(scan)
   else if(key)run(()=>decide(key))
 }
 $('#fxSearch').oninput=()=>render()
 $('#fxChapter').onchange=filter.onchange=()=>render()
 detail.onchange=e=>{
   if(e.target.id==='fxFile'){
     const d=draft(selected)
     d.asset=e.target.value;delete d.duration
     showDetail()
   }else if(e.target.name){
     const el=e.target
     const d=draft(selected)
     d[el.name]=el.type==='checkbox'?el.checked:+el.value
     if(el.name==='shift')d.manualShift=true
     stop()
     $('#fxPlayer').hidden=true
   }
 }
 $('#fxUpload').onchange=e=>{
   const file=e.target.files[0]
   e.target.value=''
   if(!file)return
   run(async()=>{
     const form=new FormData()
     form.append('file',file)
     const id=await api(base+'/upload/sfx',form)
     changed=true
     const d=draft(selected)
     d.asset=id;delete d.duration
     await scan()
   })
 }
 await run(scan)
}
