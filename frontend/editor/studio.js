'use strict'
const $=q=>document.querySelector(q), $$=q=>[...document.querySelectorAll(q)]
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icon=(k,cl='')=>`<svg aria-hidden="true" class="${cl}" viewBox="0 0 24 24">${icons[k]||''}</svg>`
const btn=(id,txt,ic='',cl='',extra='')=>`<button type="button" data-do="${esc(id)}" class="${cl}" ${extra}>${ic?icon(ic):''}${txt}</button>`
const ib=(id,ic,label)=>btn(id,'',ic,'icon',`title="${esc(label)}" aria-label="${esc(label)}"`)
const sub=(txt,ic='Check')=>`<button class="primary" type="submit">${icon(ic)}${txt}</button>`
const opts=(xs,val)=>xs.map(([v,k])=>`<option value="${esc(v)}" ${String(v)===String(val)?'selected':''}>${esc(k)}</option>`).join('')
const num=(k,title,v,min,max,step=1)=>`<label>${title}<input type="number" name="${k}" required value="${v}" min="${min}" max="${max}" step="${step}"></label>`
const fld=(k,title,v='',required=false)=>`<label>${title}<input name="${k}" value="${esc(v)}" ${required?'required':''}></label>`
const area=(k,title,v='',r=3,required=true)=>`<label>${title}<textarea name="${k}" rows="${r}" ${required?'required':''}>${esc(v)}</textarea></label>`
const check=(k,title,c=false)=>`<label class="check"><input name="${k}" type="checkbox" ${c?'checked':''}>${title}</label>`
const sel=(k,title,xs,val)=>`<label>${title}<select name="${k}">${opts(xs,val)}</select></label>`
const badge=(txt,c='muted')=>`<span class="badge ${c}"><i class="dot"></i>${esc(txt)}</span>`
const bar=n=>`<div class="bar"><span style="width:${Math.min(n,100)}%"></span></div>`
const title=(t,info='',controls='')=>`<div class="between title"><div><h1>${t}</h1>${info?`<p>${info}</p>`:''}</div><div class="actions">${controls}</div></div>`
const head=(t,c='')=>`<div class="between head"><h3>${t}</h3><div class="actions">${c}</div></div>`
const empty=(ic,t,p='',c='')=>`<div class="empty">${icon(ic)}<h3>${t}</h3>${p?`<p>${p}</p>`:''}${c}</div>`
const stamp=t=>new Date(t*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})
const size=n=>n>1073741824?(n/1073741824).toFixed(1)+' GB':n>1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'
const pad=n=>String(n).padStart(2,'0')
const clock=t=>!Number.isFinite(t)?'—':(t>=3600?Math.floor(t/3600)+':':'')+pad(Math.floor(t/60)%60)+':'+pad(Math.floor(t%60))
const sec=t=>String(t).split(':').reduce((a,x)=>60*a+Number(x),0)
const url=(kind,id)=>'/media/'+kind+'/'+id
const player=(kind,id)=>`<audio controls preload="none" src="${url(kind,id)}"></audio>`
const download=(kind,id)=>`<a class="btn small" href="${url(kind,id)}?download=true" download>${icon('Download')}Save</a>`
const pages={library:['Library','Library'],overview:['Overview','LayoutDashboard'],script:['Script','FileText'],voices:['Voice Studio','MicVocal'],generate:['Generation','AudioLines'],review:['Audio review','Headphones'],pace:['Pacing','SlidersHorizontal'],sound:['Music & SFX','Music'],master:['Mastering','Disc3'],settings:['Book settings','Settings']}
let lib,b,sys,jobs=[],view='library',ch=1,rows=[],cid,selection=new Set(),chosen=new Set(),voiceId,roleId,filter='',search='',speaker='',currentJob,marks=[],activeAsset,seq=0,toastTime,renderedJobState='',audioList=[],localVoice,batch=8,desktop=false
const bookUrl=()=>'/api/books/'+b.id, assets=k=>b.assets.filter(x=>x.kind===k), chapters=()=>b.chapters.map(x=>x.n)
const live=j=>['running','pausing','stopping','queued'].includes(j.state)
const busy=()=>jobs.find(j=>j.p===b?.id&&live(j))
const counts=xs=>xs.reduce((a,c)=>{for(let k in a)a[k]+=c[k];return a},{total:0,done:0,bad:0,inferred:0,estimated:0,bytes:0})
function notify(msg,error=false){
 const t=$('#toast');t.textContent=msg;t.className=error?'error':'';t.hidden=false;clearTimeout(toastTime);toastTime=setTimeout(()=>t.hidden=true,error?8500:3700)
}
function fail(e){
 if($('#modal').open&&$('#modal .errors')){$('#modal .errors').textContent=e.message;return}
 notify(e.message||String(e),true)
}
let pendingWrites=0
async function api(path,data){
 if(data!==undefined)pendingWrites++
 try{return await request(path,data)}
 finally{if(data!==undefined)pendingWrites--}
}
async function request(path,data){
 const opts=data===undefined?{}:{method:'POST',headers:{'x-studio':'local'},body:data}
 if(data!==undefined&&!(data instanceof FormData)){opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(data)}
 let r=await fetch(path,opts)
 if(!r.ok){const j=await r.json().catch(()=>({}));throw Error(typeof j.detail==='string'?j.detail:j.detail?.[0]?.msg||'Request failed • '+r.status)}
 return r.json()
}
function modal(t,body){
 const d=$('#modal');d.innerHTML=head(t,ib('close','X','Close'))+`<div class="pad stack">${body}<p class="danger errors"></p></div>`
 if(!d.open)d.showModal()
}
function textChanged(form){
 return $$(form+' input, '+form+' textarea, '+form+' select').some(field=>{
   if(field.type==='checkbox'||field.type==='radio')return field.checked!==field.defaultChecked
   if(field.type==='select-one')return field.selectedIndex!==Math.max(0,[...field.options].findIndex(o=>o.defaultSelected))
   return field.value!==field.defaultValue
 })
}
const pageForms=['#edit','#settings','#pace']
function discardPage(){
 const changed=pageForms.filter(textChanged)
 if(!changed.length)return true
 if(!confirm('Discard unsaved changes?'))return false
 changed.forEach(id=>$(id).reset())
 return true
}
function discardClip(){
 if(!textChanged('#edit'))return true
 if(!confirm('Discard unsaved changes to this clip?'))return false
 $('#edit').reset()
 return true
}
function requireSavedClip(){
 if(textChanged('#edit'))throw Error('Save your edits before continuing.')
}
let preferences={mixes:{}}, savingPreferences, mixError, mixDirty=false
function mixPreferences(){
 return {...(preferences.mixes[b.id]||JSON.parse(localStorage['mix'+b.id]||'{}'))}
}
async function flushMix(){
 if(view==='master')rememberMix()
 await savingPreferences
 if(mixError)throw mixError
}
function savePreferences(change){
 // Apply writes in the same order as the user's changes.
 const write=Promise.resolve(savingPreferences)
   .then(()=>api('/api/preferences',change))
   .then(()=>{if(change.mix)mixError=null})
   .catch(error=>{
     if(change.mix && preferences.mixes[change.book]===change.mix){
       delete preferences.mixes[change.book]
       mixError=error
     }
     fail(error)
   })
   .finally(()=>{
     if(savingPreferences===write)savingPreferences=null
   })
 savingPreferences=write
 return write
}
window.addEventListener('beforeunload',event=>{
 if(pendingWrites || desk?.dirty || savingPreferences || mixDirty || mixError || pageForms.some(textChanged) || textChanged('#modal form')){
   event.preventDefault()
 }
})
function navigation(){
 if(window.renderEditorShell)return telemetry()
 const nav=names=>`<nav>${names.map(x=>btn('nav:'+x,pages[x][0],pages[x][1],view===x?'active':'')).join('')}</nav>`
 const project=desktop
   ?btn('workspace','Back to workspace','ChevronLeft','ghost')
   :b&&btn('switch',`<span class="name">${esc(b.title)}</span>${icon('ChevronsUpDown')}`,'BookOpen','switch')
 const workspace=desktop?[]:['library','overview']
 $('#rail').innerHTML=`<div class="brand"><i>${icon('AudioLines')}</i>Audiobook Studio</div>
 ${project||''}
 <div class="navtitle">Workspace</div>${nav(b?[...workspace,'script','voices']:['library'])}
 ${b?`<div class="navtitle">Production</div>${nav(['generate','review','pace','sound','master'])}`:''}
 <div class="foot">${b?nav(['settings']):''}${desktop?btn('workspaceSettings','Workspace settings','Settings2','ghost'):''}<div class="device" id="device"></div></div>`
 $('#top').innerHTML=`<div class="row">${ib('menu','ListOrdered','Navigation').replace('class="icon"','class="icon mobile"')}${icon(pages[view][1])} <strong>${pages[view][0]}</strong>${view!=='library'?`<span class="muted hide">${icon('ChevronRight')}</span><span class="muted clip hide limit">${esc(b.title)}</span>`:''}</div>
 <div class="row"><span id="queue"></span>${ib('theme',document.documentElement.classList.contains('light')?'Moon':'Sun','Switch appearance')}${view==='library'?btn('import','New project','Plus','primary'):ib('folder','FolderOpen','Project folders')}</div>`
 telemetry()
}
// Compare our last template, not browser-normalized HTML. Only use for
// containers whose structure is owned by the editor, never editable fields.
const lastMarkup=new WeakMap()
function setMarkup(node,html){
 if(lastMarkup.get(node)===html)return
 node.innerHTML=html
 lastMarkup.set(node,html)
}
function setText(node,text){
 if(node.textContent!==text)node.textContent=text
}
let shellState
function telemetry(){
 if(window.renderEditorShell){
   if(!b){location.replace('/studio/');return}
   const state={
     title:b.title,view,light:document.documentElement.classList.contains('light'),
     active:jobs.filter(live).length,error:sys?.queue_error
   }
   if(shellState&&Object.keys(state).every(k=>state[k]===shellState[k]))return
   shellState=state
   window.renderEditorShell({...state,run:name=>action(name).catch(fail)})
   return
 }
 if(!$('#device'))return
 setMarkup($('#device'),`<div class="row"><span class="dot teal"></span><b>Local studio</b></div>${sys?`<small>${esc(sys.gpu?sys.gpu.name.replace('NVIDIA GeForce ','')+' • '+sys.gpu.usage+'%':'GPU data unavailable')}</small>${sys.gpu?bar(sys.gpu.used*100/sys.gpu.total)+`<small>${(sys.gpu.used/1024).toFixed(1)} / ${Math.round(sys.gpu.total/1024)} GB VRAM</small>`:''}<small>${size(sys.free)} free on disk</small>`:''}`)
 const q=jobs.filter(live)
 setMarkup($('#queue'),sys?.queue_error?badge(sys.queue_error,'warn'):b?btn('nav:generate',q.length?`${q.length} active / queued`:'Job queue','ListMusic','ghost small'):'')
}
async function openBook(id,to='overview',chapter=null,selected=null){
 const book=await api('/api/books/'+id)
 const nums=book.chapters.map(x=>x.n)
 await go(to,true,nums.includes(chapter)?chapter:nums[0],book,selected)
}
async function refresh(){
 lib=await api('/api/library')
 if(b)b=await api(bookUrl())
 jobs=await api('/api/jobs')
}
let pageContext,quality=null
async function go(v,reset=true,next=ch,opening=null,selected=null,focusClip=null){
 if(!discardPage())return
 const token=++seq,book=opening||b,page=$('#page')
 if(!book)v='library'
 let data
 page.inert=true
 try{
   if(view==='master')await flushMix()
   if(['script','review','pace'].includes(v)){
     data=await api('/api/books/'+book.id+'/chapters/'+next)
     if(!data.length)throw Error('This chapter has no clips.')
   }
 }finally{if(token===seq)page.inert=false}
 if(token!==seq)return
 if(view==='sound'&&!leaveDesk())return
 if(v!=='review'||opening&&opening.id!==b?.id)quality=null
 if(opening){
   b=opening;localStorage.book=b.id;roleId=voiceId=currentJob=null
   const wanted=selected===null?null:new Set(selected.split(',').map(Number))
   selection=new Set(chapters().filter(n=>!wanted||wanted.has(n)))
 }
 if(opening||next!==ch)selectChapter(next)
 if(data){rows=data;if(focusClip&&rows.some(x=>x.id===focusClip)){cid=focusClip;speaker=filter=search=''}else if(!rows.some(x=>x.id===cid))cid=rows[0].id}
 pageContext=book&&{book:book.id,chapter:ch,rev:book.rev}
 if(localVoice)localVoice.pause();audioList=[]
 view=v;navigation();if(reset)window.scrollTo(0,0)
 $('#rail')?.classList.remove('show')
 rememberLocation()
 // Pause before unmounting. Media events may arrive after navigation.
 const previous=$('#track')
 if(previous){
   previous.onplay=previous.onpause=previous.ontimeupdate=previous.onseeked=previous.onloadedmetadata=null
   previous.pause()
 }
 window.renderClips?.(null)
 if(v==='voices'&&window.renderCasting&&$('#casting')&&!opening){drawCasting();return}
 window.renderCasting?.(null)
 $('#page').innerHTML=({library,overview,script:editor,review:editor,voices,generate,pace,sound:soundPage,master,settings})[view]()
 if(v==='overview'||v==='generate')renderChapters()
 if(v==='review'||v==='script'){drawRows();await inspectClip()}
 if(token!==seq)return
 if(v==='review'||v==='pace')await wirePlayer()
 if(v==='sound')await openDesk()
 if(v==='voices')window.renderCasting?drawCasting():drawWaves()
 if(v==='generate')updateJobs()
}
function library(){
 return `<div class="hero"><div class="stack"><div class="eyebrow">Audiobook Studio</div><h1>${lib.books.length?'Your library':'Start your first audiobook'}</h1><p>${lib.books.length?lib.books.length+' local project'+(lib.books.length>1?'s':''):'Open your existing recordings, import a book, or start with a chapter of text.'}</p>
 <div class="actions">${lib.existing&&!lib.books.some(x=>x.id==='existing')?btn('existing','Import existing project','FolderOpen','primary'):btn('import','Import book','Upload','primary')}${lib.books.length?'':btn('newtext','Paste text','FileText','ghost')}</div></div></div>
 ${lib.shelf?.length?`<div class="between section"><h2>Found in books/</h2></div><div class="grid">${lib.shelf.map(item=>`<div class="card pad stack"><h3>${esc(item.name)}</h3><small>${esc(item.file)}</small>${btn('shelf:'+item.key,'Import','BookOpen')}</div>`).join('')}</div>`:''}
 <div class="between section"><h2>Projects</h2>${btn('folder','Project folders','FolderOpen','ghost')}</div>
 ${lib.books.length?`<div class="grid">${lib.books.map(x=>`<div class="card pad stack"><div class="between"><div class="pill">${icon('BookOpen')}</div>${x.id==='existing'?badge('Linked project','teal'):''}</div><h2>${esc(x.title)}</h2>${btn('open:'+x.id,'Open project','ArrowRight')}</div>`).join('')}</div>`:
 `<div class="two"><div class="card pad stack"><div class="pill">${icon('BookMarked')}</div><h2>Import a manuscript</h2><p>Choose an EPUB or a speaker-tagged JSON plan.</p>${btn('import','Choose a file','Upload')}</div>
 <div class="card pad stack"><div class="pill">${icon('HardDrive')}</div><h2>Existing recordings</h2><p>${lib.existing?'Your project is available in the configured folder.':'No full voice plan detected in this folder.'}</p><code>${esc(lib.root)}</code>${lib.existing?btn('existing','Index local recordings','ScanLine'):btn('recheck','Check again','RefreshCw')}</div></div>`}`
}
function stateOf(x){
 const j=jobs.find(j=>live(j)&&j.kind==='render'&&j.p===b.id&&j.opts.chapters.includes(x.n)&&(!j.stats.chapter||j.stats.chapter<=x.n))
 if(j)return j.stats.chapter===x.n?'Rendering':'Queued'
 return x.bad||x.inferred?'Needs review':x.done===x.total?'Complete':x.done?'In progress':'Not started'
}
function labelState(t){return badge(t,({'Complete':'teal','Needs review':'warn','Rendering':'blue','In progress':'blue','Queued':'blue'})[t])}
function overview(){
 let c=counts(b.chapters),pct=c.done*100/c.total,last=b.assets.find(x=>['master','preview','assembly'].includes(x.kind))
 return `<div class="stack loose"><div class="hero">${b.cover?`<img src="${url('asset',b.cover)}" alt="">`:''}<div class="stack">
 <div class="eyebrow">${esc(b.series||'Current project')}</div><h1>${esc(b.title)}</h1>
 <div class="meta row"><span>${icon('BookOpen')} ${b.chapters.length} chapters</span><span>${icon('MicVocal')} ${Object.values(b.cast).filter(id=>b.voices.some(x=>x.available&&x.id===id)).length} voices</span>${b.author?`<span>${esc(b.author)}</span>`:''}</div>
 <div class="meter"><div class="between"><span>${c.done.toLocaleString()} of ${c.total.toLocaleString()} clips verified</span><b>${+pct.toFixed(1)}%</b></div>${bar(pct)}</div></div></div>
 ${busy()?`<div class="notice between">${esc(busy().stats.phase||'Job queued')} ${btn('nav:generate','View progress','ArrowRight','small')}</div>`:''}
 ${b.skipped?.length?`<div class="notice">${b.skipped.length} spine entries had no readable text. Check the source before production.</div>`:''}
 <div class="card stats">${[['CircleCheck','Complete chapters',b.chapters.filter(x=>stateOf(x)==='Complete').length+' / '+b.chapters.length],['CircleAlert','Clips to review',c.bad+c.inferred],['AudioLines','Remaining clips',c.total-c.done],['HardDrive','Est. new audio',size(c.estimated)]].map(([ic,label,val])=>`<div><div class="row">${icon(ic)}${label}</div><div class="stat">${val}</div></div>`).join('')}</div>
 ${production()}${last?`<div class="card">${head('Last output')}${output(last)}</div>`:''}</div>`
}
function production(){
 return `<section class="card">${head('Chapters',`<select id="scope" aria-label="Status filter">${opts(['All chapters','Needs review','Not started','In progress','Complete','Queued','Rendering'].map(t=>[t,t]))}</select>${view==='overview'?btn('append','','Plus','icon','title="Add a chapter" aria-label="Add a chapter"'):''}`)}
 <div class="scroll table"><table><thead><tr><th><input type="checkbox" aria-label="Select all visible" id="all"></th><th>Chapter</th><th>Status</th><th>Verified clips</th><th>Progress</th><th class="right">Open</th></tr></thead><tbody id="chapterRows"></tbody></table></div>
 <div class="between pad wrap"><div class="row"><strong id="selected"></strong>${btn('selectAll','All','CheckCheck','ghost small')}${btn('clear','Clear','','ghost small')}</div><div class="actions">${btn('assemble','Assemble','Layers3')}${btn('render','Generate selected','Play','primary')}</div></div></section>`
}
function visible(){return b.chapters.filter(x=>$('#scope').value==='All chapters'||stateOf(x)===$('#scope').value)}
function rememberLocation(){
 if(!window.renderEditorShell||!b)return
 const url=new URL(location.href)
 url.searchParams.set('view',view)
 url.searchParams.set('chapter',ch)
 url.searchParams.set('selected',chapters().filter(n=>selection.has(n)).join(','))
 if(url.href!==location.href)history.replaceState(null,'',url)
}
function renderChapters(){
 rememberLocation()
 const xs=visible(),body=$('#chapterRows')
 // Keep the controls mounted as counts change. Only the chapter list or
 // status filter can change the row structure.
 setMarkup(body,xs.map(x=>`<tr><td><input type="checkbox" data-select="${x.n}" aria-label="Chapter ${x.n}"></td><td>${btn('chapter:'+x.n,'Chapter '+pad(x.n),'','link')}${x.name?`<div class="muted limit clip">${esc(x.name)}</div>`:''}</td><td></td><td class="mono"><span></span> <span class="quiet">/ ${x.total}</span></td><td>${bar(0)}</td><td class="right"><div class="row" style="justify-content:end">${ib('script:'+x.n,'FileText','Edit script')}${ib('chapter:'+x.n,'Headphones','Review audio')}</div></td></tr>`).join('')||'<tr><td colspan="6">No matching chapters.</td></tr>')
 xs.forEach((x,i)=>{
   const cells=body.rows[i].cells
   cells[0].firstElementChild.checked=selection.has(x.n)
   setMarkup(cells[2],labelState(stateOf(x)))
   setText(cells[3].firstElementChild,String(x.done))
   cells[4].querySelector('.bar span').style.width=Math.min(100,x.done*100/x.total)+'%'
 })
 setText($('#selected'),selection.size+' selected')
 $('#all').checked=!!xs.length&&xs.every(x=>selection.has(x.n));$('#all').indeterminate=!$('#all').checked&&xs.some(x=>selection.has(x.n))
 if($('#runtime'))setText($('#runtime'),estimate())
}
function estimate(){
 let c=counts(b.chapters.filter(x=>selection.has(x.n))),j=jobs.find(x=>x.p===b.id&&x.kind==='render'&&x.stats.accepted&&x.stats.elapsed)
 return (c.total-c.done)+' pending • '+size(c.estimated)+' estimated PCM'+(j?' • ~'+clock((c.total-c.done)*j.stats.elapsed/j.stats.accepted)+' from observed rate':' • ETA after first accepted batch')
}
function generate(){
 return title('Generation','Only missing or invalid clips are queued by default.',btn('benchmark','Benchmark','Gauge'))+`<div class="stack"><div class="card pad between wrap"><div class="stack tight"><b>${b.attention==='sdpa'?'SDPA':'FlashAttention 2 · single clip'} · Original clone · GPU Whisper</b><p id="runtime"></p></div>${sel('batch','Native batch size',[[8,'8 clips'],[4,'4 clips'],[2,'2 clips'],[1,'1 clip'],[0,'Auto benchmark']],b.attention==='sdpa'?batch:1)}</div><div id="jobbox"></div>${production()}
 <section class="card">${head('Job history')}<div id="history"></div></section>
 ${assets('benchmark').map(a=>`<section class="card">${head('Batch benchmark • selected '+a.meta.selected,download('asset',a.id))}<div class="pad stack tight">${a.meta.results.map(x=>`<div>Batch ${x.size} · ${x.error?esc(x.error):x.passed+'/'+x.tested+' passed • '+Number(x.wall_seconds).toFixed(1)+'s'}</div>`).join('')}</div></section>`).join('')}</div>`
}
function jobControls(j){
 return `<div class="actions">${['running','queued'].includes(j.state)?ib('pause:'+j.id,'Pause','Pause after current unit'):''}${['paused','failed','interrupted','cancelled','review'].includes(j.state)?btn('resume:'+j.id,'Resume','Play','small'):''}${['paused','running','pausing','queued'].includes(j.state)?ib('cancel:'+j.id,'Square','Cancel after current unit'):''}${ib('log:'+j.id,'Terminal','Job log')}</div>`
}
let jobUpdate=0
async function updateJobs(){
 const box=$('#jobbox')
 if(view!=='generate'||!box)return
 const request=++jobUpdate
 const current=()=>box.isConnected&&request===jobUpdate
 const list=jobs.filter(j=>j.p===b.id),j=list.find(live)||list.find(x=>x.id===currentJob)||list[0]
 setMarkup($('#history'),list.map(x=>`<div class="job"><div class="between wrap"><div class="row"><span class="mono quiet">#${x.id}</span><b>${esc(x.kind)}</b>${badge(x.state,x.state==='failed'?'danger':x.state==='complete'?'teal':'blue')}<small>${stamp(x.created)}</small></div>${jobControls(x)}</div></div>`).join('')||empty('ListMusic','No jobs yet','Choose one or more chapters to begin.'))
 if(!j){box.replaceChildren();delete box.dataset.job;return}
 // A log request can take several frames. Keep the previous log and its
 // scroll position visible right up to the moment new output arrives.
 if(box.dataset.job!==String(j.id)){
   box.dataset.job=j.id
   box.innerHTML=`<div class="card pad stack">
     <div id="jobHeader" class="between wrap"></div>
     <div class="between"><b id="jobPhase"></b><small id="jobElapsed"></small></div>
     ${bar(0)}
     <div id="jobProgress" class="between"><span></span><small></small></div>
     <p id="jobStats" class="hint" hidden></p>
     <p id="jobError" class="danger" hidden></p>
     <small id="jobNotice">Pause and stop take effect between work units. A running encode may finish first.</small>
     <pre id="tail" hidden></pre></div>`
 }
 const a=j.stats,e=a.elapsed||0,rate=e&&a.accepted?a.accepted*60/e:0
 setMarkup($('#jobHeader'),`<div class="row">${icon(live(j)?'Loader2':'Activity',live(j)?'spin':'')}<h2>${esc(j.kind)} · #${j.id}</h2>${badge(j.state,j.state==='failed'?'danger':'teal')}</div>${jobControls(j)}`)
 setText($('#jobPhase'),(live(j)?a.phase||'Waiting':j.state)+(a.chapter?' • Chapter '+a.chapter:'')+(a.batch?' • Batch of '+a.batch:''))
 setText($('#jobElapsed'),clock(e)+' elapsed')
 const meter=box.querySelector('.bar'),progress=$('#jobProgress')
 meter.hidden=progress.hidden=!a.total
 if(a.total){
   meter.firstElementChild.style.width=Math.min(100,(a.done||0)*100/a.total)+'%'
   setText(progress.querySelector('span'),`${a.done||0} / ${a.total} processed`)
   setText(progress.querySelector('small'),rate?rate.toFixed(1)+' accepted/min'+(live(j)?' • ETA '+clock((a.total-(a.done||0))*60/rate):''):'Throughput unavailable')
 }
 $('#jobStats').hidden=j.kind!=='render'
 if(j.kind==='render')setText($('#jobStats'),`${a.accepted||0} accepted · ${a.rejected||0} rejected attempts · ${a.retries||0} retries · ${a.failed||0} unresolved · ${(a.qwen_seconds||0).toFixed(1)}s Qwen · ${(a.verification_seconds||0).toFixed(1)}s Whisper`)
 setText($('#jobError'),j.error||'')
 $('#jobError').hidden=!j.error
 $('#jobNotice').hidden=!live(j)
 if(live(j)&&j.kind==='render'&&a.chapter&&a.accepted){
   const snapshot=await api(bookUrl()+'/chapters/'+a.chapter)
   if(!current())return
   const found=b.chapters.find(c=>c.n===a.chapter)
   if(found){
     found.done=snapshot.filter(x=>x.take).length
     found.bad=snapshot.filter(x=>x.status==='review'||x.replacement_failed||x.flag).length
     renderChapters()
   }
 }
 const txt=(await api('/api/jobs/'+j.id+'/log')).slice(-1800)
 if(!current())return
 const tail=$('#tail')
 if(tail.textContent===txt)return
 const follow=tail.hidden||tail.scrollTop+tail.clientHeight>=tail.scrollHeight-2
 tail.textContent=txt
 tail.hidden=!txt
 if(follow)tail.scrollTop=tail.scrollHeight
}

function picker(){
 const index=chapters().indexOf(ch)
 return `<div class="chapter-picker">
 ${btn('prevchapter','','ChevronLeft','icon','aria-label="Previous chapter" title="Previous chapter" '+(index<=0?'disabled':''))}
 <select id="chapter" aria-label="Select chapter">${opts(b.chapters.map(x=>[x.n,'Chapter '+pad(x.n)+(x.name?' · '+x.name:'')]),ch)}</select>
 ${btn('nextchapter','','ChevronRight','icon','aria-label="Next chapter" title="Next chapter" '+(index>=b.chapters.length-1?'disabled':''))}
 </div>`
}
const assemblies=()=>assets('assembly').filter(a=>a.meta.ch===ch)
const speakerName=role=>role.replaceAll('_',' ').replace(/\b[a-z]/g,c=>c.toUpperCase())
function legendMarkup(markers,colors){
 const cast=[...new Set(markers.map(m=>m.role))]
 cast.sort((a,b)=>Number(b==='narrator')-Number(a==='narrator')||a.localeCompare(b))
 return cast.map(r=>`<li data-speaker="${esc(r)}"><i aria-hidden="true" style="background:${esc(colors[r])}"></i>${esc(speakerName(r))}</li>`).join('')
}
function transport(){
 let list=assemblies()
 if(!list.length)return `<div class="card between pad wrap"><p>Build a timeline from the available takes. Missing clips are skipped in partial playback.</p>${btn('partial','Build playback','Play')}</div>`
 if(!list.some(a=>a.id===activeAsset))activeAsset=list[0].id
 return `<div class="card pad stack"><div class="between wrap"><select id="version" aria-label="Playback version">${opts(list.map(a=>[a.id,(a.meta.imported?a.name:a.meta.partial?'Partial':'Assembly')+' • '+stamp(a.at)]),activeAsset)}</select><div class="actions">${btn('placeSound','Place sound','Music','small')}${btn('partial','Build playback','RefreshCw','small')}${download('asset',activeAsset)}</div></div>
 <small id="sync"></small><div class="stack tight"><div class="timeline" title="Click to seek"><canvas id="ruler" aria-label="Speaker timeline"></canvas><i class="playhead"></i></div>
 <ul id="speakerLegend" aria-label="Speakers in this recording"></ul></div><audio preload="metadata" id="track" src="${url('asset',activeAsset)}"></audio>
 <div class="between wrap"><div class="row">${ib('back','SkipBack','Previous clip')}${btn('play','','Play','circle primary','aria-label="Play or pause"')}${ib('next','SkipForward','Next clip')}<time id="time">00:00</time><span class="muted" id="duration"></span></div>
 <div class="row"><span class="muted" id="now"></span><input type="text" id="seek" placeholder="3:56" aria-label="Jump to time" style="width:84px">${btn('seek','Jump','','small')}${ib('report','Flag','Report issue at current time')}</div></div><div class="source" id="spoken"></div></div>`
}
async function wirePlayer(){
 const t=$('#track');marks=[];if(!t)return
 const data=await api('/api/assets/'+activeAsset);if(t!==$('#track'))return
 marks=data.markers
 const colors=data.colors
 $('#speakerLegend').innerHTML=legendMarkup(marks,colors)
 const legend=$$('#speakerLegend li')
 let activeSpeaker
 const stale=marks.length!==rows.length||marks.some((m,i)=>m.id!==rows[i]?.id||m.text!==rows[i]?.text||m.take&&m.take!==rows[i].take||i>0&&m.ms!==undefined&&m.ms!==rows[i].ms)
 $('#sync').textContent=data.imported?'Imported playback uses the original timing file. Rebuild to hear current edits.':stale?'This saved version differs from the current script, takes or pauses. Rebuild for current timing.':'Playback is synchronized with the selected takes.'
 if(stale)$('#sync').className='warn'
 const paint=()=>{
 if(!t.duration)return
 $('#duration').textContent='/ '+clock(t.duration)
 const c=$('#ruler'),g=c.getContext('2d');c.width=c.clientWidth*2;c.height=c.clientHeight*2
 marks.forEach((m,i)=>{
 const a=m.start/t.duration*c.width,z=(m.end??marks[i+1]?.start??t.duration)/t.duration*c.width
 g.fillStyle=colors[m.role]
 g.fillRect(a,32,Math.max(1,z-a-2),72)
 if(z-a>75){g.font='19px Inter';g.fillStyle='#95a8be';g.fillText(clock(m.start),a+3,23)}
 })
 }
 function tick(){
 const m=marks.findLast(x=>x.start<=t.currentTime)||marks[0]
 $('#time').textContent=clock(t.currentTime);$('.playhead').style.left=(t.currentTime/(t.duration||1)*100)+'%'
 if(m){
 if(activeSpeaker!==m.role){
   activeSpeaker=m.role
   for(const el of legend)el.setAttribute('aria-current',String(el.dataset.speaker===activeSpeaker))
 }
 $('#now').textContent=m.id+' · '+speakerName(m.role);$('#spoken').textContent=m.text+(m.heard?'   /   Whisper: '+m.heard:'')
 if(!quality&&m.id!==cid&&!$('#page').inert&&!textChanged('#edit')&&rows.some(x=>x.id===m.id)){
 cid=m.id;highlight(true);if(view==='review')inspectClip().catch(fail)
 }
 }
 }
 t.onloadedmetadata=paint;t.ontimeupdate=tick;t.onseeked=tick;t.onplay=()=>{$('[data-do="play"]').innerHTML=icon('Pause')};t.onpause=()=>{$('[data-do="play"]').innerHTML=icon('Play')}
 const timeline=$('.timeline')
 const timeAt=e=>Math.min(t.duration,e.offsetX/$('#ruler').clientWidth*t.duration)
 timeline.onclick=e=>{if(t.duration){t.currentTime=timeAt(e);tick()}}
 timeline.onmousemove=e=>{
   const at=timeAt(e),m=marks.findLast(x=>x.start<=at)
   timeline.title=m?`${clock(at)} · ${speakerName(m.role)} · ${m.id}`:'Click to seek'
 }
 const initial=marks.find(x=>x.id===cid)
 if(initial)t.currentTime=initial.start
 paint();tick()
}
function highlight(scroll){
 if($('#clip-browser')&&window.renderClips)drawRows()
 else $$('[data-clip]').forEach(el=>el.classList.toggle('selected',el.dataset.clip===cid))
 if(scroll)$('[data-clip="'+cid+'"]')?.scrollIntoView({block:'nearest'})
}
// The review queue is scoped to a book, uses chapter + clip IDs (IDs may
// repeat in other chapters), and leaves approval/retry semantics unchanged.
const qualityKey=(chapter,clip)=>chapter+'/'+clip
const qualityIndex=()=>quality?.issues.findIndex(x=>x.chapter===ch&&x.clip===cid)??-1
function qualityAvailable(){
 return (quality?.issues||[]).filter(issue=>!jobs.some(j=>j.p===b.id&&j.kind==='render'&&live(j)&&j.opts.chapters.includes(issue.chapter)&&(!j.opts.ids?.length||j.opts.ids.includes(issue.clip))))
}
function qualityMarkup(){
 if(!quality)return ''
 const issue=quality.issues[qualityIndex()],available=qualityAvailable(),x=rows.find(x=>x.id===cid)
 const summary=quality.issues.length?`${quality.issues.length} issue${quality.issues.length===1?'':'s'} remaining across the book`:'No outstanding quality issues found'
 return `<div class="notice stack tight"><div class="between wrap"><div><b>Whole-book quality review</b><p role="status">${summary}${available.length<quality.issues.length?' · '+(quality.issues.length-available.length)+' awaiting generation':''}</p></div>${btn('qualityStop','Exit queue','X','small')}</div>
 ${issue?`<div>Chapter ${issue.chapter} · ${esc(issue.clip)} · ${esc(issue.reasons.join(' · '))}</div>`:'<small>Review covers flagged clips, rejected or failed takes, and provisional speakers. Unstarted clips are handled by Generation.</small>'}
 <div class="actions wrap">${btn('qualityPrev','Previous issue','ChevronLeft','small',available.length?'':'disabled')}${btn('qualityNext','Next issue','ChevronRight','small',available.length?'':'disabled')}${btn('qualityRefresh','Refresh queue','RefreshCw','small')}${issue&&x?.flag&&x.take&&!x.replacement_failed?btn('qualityResolveFlag','Resolve flag after listening','Check','small'):''}${issue&&x&&!x.inferred?btn('qualityRetry','Retry & next','RotateCw','small',available.includes(issue)?'':'disabled'):''}</div></div>`
}
function drawQuality(){if(view==='review'&&$('#qualityQueue'))setMarkup($('#qualityQueue'),qualityMarkup())}
async function loadQuality(){
 const token=seq,book=b.id
 const result=await api(bookUrl()+'/quality-review')
 if(token!==seq||b.id!==book||view!=='review')return false
 if(!quality||quality.book!==book)return false
 quality.issues=result.issues
 return true
}
async function qualityMove(direction=1,resolved=false,first=false){
 if(!discardClip())return
 const old=qualityIndex(), before=quality?.issues||[]
 if(!await loadQuality())return
 const available=qualityAvailable()
 if(!available.length){if(first)await go('review',false);drawQuality();return}
 const current=available.findIndex(x=>x.chapter===ch&&x.clip===cid)
 // After an approval, the current item disappears. Preserve the manuscript
 // position rather than restarting at chapter one or using only clip IDs.
 let target
 if(first)target=available[0]
 else if(resolved&&current>=0){drawQuality();return}
 else if(current>=0)target=available[(current+direction+available.length)%available.length]
 else if(old>=0){
   const ahead=before.slice(old+1).map(x=>qualityKey(x.chapter,x.clip))
   target=available.find(x=>ahead.includes(qualityKey(x.chapter,x.clip)))||available[0]
 }else target=direction<0?available.at(-1):available[0]
 await go('review',false,target.chapter,null,null,target.clip)
 highlight(true)
}
async function startQuality(){
 if(!discardPage())return
 quality={book:b.id,issues:[]}
 await qualityMove(1,false,true)
 drawQuality()
}
async function retryQuality(){
 const issue=quality?.issues[qualityIndex()]
 if(!issue||!qualityAvailable().includes(issue))throw Error('This issue is no longer available. Refresh the queue.')
 requireSavedClip()
 if(!confirm('Generate a replacement take and advance to the next issue? Previously accepted takes stay available.'))return
 const r=await api(bookUrl()+'/jobs',{kind:'render',chapters:[ch],ids:[cid],batch:b.attention==='sdpa'?batch:1})
 currentJob=r.id;jobs=await api('/api/jobs')
 await qualityMove(1)
 notify('Replacement queued. Check Generation for progress.')
}
function editor(){
 const rev=view==='review'
 const append=desktop&&!rev?ib('append','Plus','Add a chapter'):''
 return title(rev?'Audio review':'Script editor',rev?'Select a take, jump to a timestamp or flag an issue.':'Original text stays available alongside pronunciation edits.',picker()+append+(rev&&!quality?btn('qualityStart','Review whole book','ListOrdered'):'')+(!rev?btn('dictionary','Pronunciations','NotebookText'):'')+btn('retry','Retry selected','RotateCw','primary'))+
 `<div class="stack">${rev?`<div id="qualityQueue">${qualityMarkup()}</div>`+transport():''}${rows.some(x=>x.inferred)?`<div class="notice between wrap">Speaker assignments are provisional. Check them before final export. ${btn('reviewed','Confirm this chapter','CheckCheck','small')}</div>`:''}
 <div class="split edit-panes">${window.renderClips?'<section class="card" id="clip-browser"></section>':`<section class="card"><div class="pad stack tight"><input type="search" placeholder="Search clip ID, text or transcript" id="find" value="${esc(search)}"><div class="wrap">
 <select id="speaker" aria-label="Role filter">${opts([['','All roles'],...b.roles.map(r=>[r,r])],speaker)}</select><select id="filter" aria-label="Clip status">${opts([['','All clips'],['review','Needs review'],['missing','Missing'],['verified','Verified'],['flag','Flagged'],['diff','Text changed'],['inferred','Check speaker']],filter)}</select><small id="rowCount"></small></div></div>
 <div class="cliplist" id="rows"></div></section>`}<section class="card pad stack" id="inspect"></section></div></div>`
}
function drawRows(){
 const match=rows.filter(x=>(!speaker||x.role===speaker)&&(!filter||filter===x.status||filter==='review'&&(x.replacement_failed||x.flag||x.inferred)||filter==='flag'&&x.flag||filter==='diff'&&x.source!==x.text||filter==='inferred'&&x.inferred)&&[x.id,x.text,x.heard,x.source].join(' ').toLowerCase().includes(search.toLowerCase()))
 if(window.renderClips){
   const retry=$('[data-do="retry"]')
   retry.disabled=!chosen.size
   retry.title=chosen.size?'Generate replacement takes':'Select clips to retry'
   return window.renderClips({
     clips:match,active:cid,roles:b.roles,chosen:new Set(chosen),search,speaker,filter,
     update:(text,role,status)=>{search=text;speaker=role;filter=status;drawRows()},
     pick:(ids,checked)=>{for(const id of ids)chosen[checked?'add':'delete'](id);drawRows()},
     inspect:id=>selectClip(id).catch(fail),
     play:id=>action('audition:'+id).catch(fail)
   })
 }
 $('#rowCount').textContent=match.length+' clips • '+chosen.size+' selected'
 $('#rows').innerHTML=match.map(x=>`<div class="cliprow ${x.id===cid?'selected':''}" data-clip="${x.id}"><input type="checkbox" data-pick="${x.id}" aria-label="Select ${x.id}" ${chosen.has(x.id)?'checked':''}><div class="grow"><div class="between"><div class="row"><span class="mono quiet">${x.id}</span><b class="teal">${esc(x.role)}</b></div>${x.flag?badge('Flagged','warn'):x.replacement_failed?badge('Take failed','warn'):x.inferred?badge('Check role','warn'):badge(x.status,x.take?'teal':x.status==='review'?'warn':'muted')}</div><p>${esc(x.text)}</p></div>${x.take?ib('audition:'+x.take,'Play','Listen'):''}</div>`).join('')||empty('Search','No matching clips')
}
async function inspectClip(){
 let x=rows.find(x=>x.id===cid);if(!x||!$('#inspect'))return
 let rev=view==='review'
 $('#inspect').innerHTML=`<div class="between"><h2>Clip ${cid}</h2><div class="actions">${ib('prevclip','ChevronLeft','Previous clip')}${ib('nextclip','ChevronRight','Next clip')}${ib('flag','Flag','Flag or clear an issue')}</div></div>
 ${x.flag?`<div class="notice">${esc(x.flag)}</div>`:''}
 <div class="stack tight"><span class="eyebrow">Source · Paragraph ${x.par}</span><div class="source">${esc(x.source)}</div></div>
 <form id="edit" class="stack">${area('text','Spoken text',x.text,3)}<label>Speaker<input name="role" list="roles" required pattern="[a-z][a-z0-9_]*" value="${esc(x.role)}"><datalist id="roles">${opts(b.roles.map(r=>[r,r]))}</datalist></label>
 <div class="actions">${sub('Save edits','Save')}${btn('redo','New take','RotateCw')}${!rev?ib('split','Scissors','Split clip')+ib('merge','Combine','Merge with next'):''}</div></form>
 <div class="between"><h3>Takes</h3><div class="actions">${btn('compare','Play in order','Play','small ghost')}</div></div><div id="takes" class="takes"></div>`
 $('#edit').studioTarget={...pageContext,clip:x.id}
 const target=$('#takes'),ts=await api(bookUrl()+'/takes/'+ch+'/'+x.id)
 if(target!==$('#takes'))return
 target.innerHTML=ts.map(t=>`<div class="take"><div class="between"><div class="row">${badge(x.take===t.id?'Active':!t.current?'Prior version':t.accepted?'Passed':'Review',x.take===t.id?'teal':'warn')}<small>#${t.id} · ${esc(t.origin)}</small></div><small>${t.seconds?.toFixed(2)||'—'} s</small></div>
 <p>${esc(t.meta.item?.text)}</p><small>Whisper · ${esc(t.meta.heard||'No transcript')}</small>
 ${t.meta.reason?`<small class="warn">${esc(t.meta.reason)}</small>`:''}
 ${t.valid?player('take',t.id):'<small>Audio missing or changed</small>'}
 ${t.valid&&t.current&&(x.take!==t.id||x.replacement_failed)?btn('approve:'+t.id,x.take===t.id?'Keep current performance':'Approve after listening','Check','small')+(t.alias?btn('alias:'+t.id,'Accept exact alias','CheckCheck','small'):''):''}
 <details><summary>Log and approvals</summary><pre>${esc(JSON.stringify({at:stamp(t.at),...t.meta,approvals:t.history},null,2))}</pre></details></div>`).join('')||'<p>No recordings for this clip yet.</p>'
}
function pace(){
 return title('Pacing','Added silence between clips, in milliseconds. Recorded pauses remain intact.',picker()+btn('rebuild','Reassemble chapter','Layers3','primary'))+
 `<div class="stack">${transport()}<div class="split"><section class="card">${head('Transitions',badge('Nuanced','teal'))}<div class="scroll table"><table><thead><tr><th>Next clip</th><th>Reason</th><th>Gap</th><th></th></tr></thead><tbody>
 ${rows.slice(1).map(x=>`<tr data-clip="${x.id}" class="selectable"><td class="mono">${x.id}</td><td>${esc(x.why)}<div class="muted clip limit">${esc(x.text)}</div></td><td>${x.ms} ms</td><td>${ib('gap:'+x.id,'PenLine','Override gap')}</td></tr>`).join('')}</tbody></table></div></section>
 <section class="card">${head('Book defaults',btn('resetGaps','Reset','RotateCcw','small ghost'))}<form id="pace" class="pad stack">${Object.entries(b.gaps).map(([k,v])=>`<div class="between"><span>${esc(k)}</span><input aria-label="${k}" name="${k}" type="number" min="0" max="5000" required style="width:85px" value="${v}"></div>`).join('')}${sub('Save pacing','Save')}<small>Manual overrides take priority. Compare assemblies from the playback menu.</small></form></section></div></div>`
}
function drawWaves(){
 $$('.wave').forEach(c=>{
 const a=b.voices.find(v=>v.id===c.dataset.voice).meta.peaks,g=c.getContext('2d')
 c.width=720;c.height=112;let max=Math.max(...a)
 a.forEach((y,i)=>{g.fillStyle=i%5===0?'#3ea08c':'#61cbb6';g.fillRect(i*4,55-y/max*52,2,2+y/max*104)})
 })
}
// Desktop uses the Spectrum casting panel. The standalone editor remains buildless.
function drawCasting(){
 if(!window.renderCasting||!$('#casting'))return
 const book=b,token=seq
 window.renderCasting({
   book,initialRole:roleId,initialVoice:voiceId,canReuse:typeof previewCast==="function",
   jobs:jobs.filter(j=>j.p===book.id&&j.kind==='design'),
   run:(name,role,id)=>{
     if(token!==seq)return
     roleId=role;voiceId=id
     return action(name).catch(fail)
   },
   design:async opts=>{
     const job=await api('/api/books/'+book.id+'/jobs',{kind:'design',...opts})
     if(token===seq)notify('Queued voice auditions #'+job.id)
     return job.id
   },
   saveReference:async fd=>{
     const id=await api('/api/voice',fd)
     if(token!==seq)return
     const data=await api('/api/books/'+book.id)
     if(token!==seq)return
     b=data;drawCasting();notify('Reference saved to the voice library')
     return id
   },
   fail
 })
}
function voices(){
 if(window.renderCasting)return '<div id="casting"></div>'
 roleId=b.roles.includes(roleId)?roleId:b.roles[0]
 const selected=b.voices.find(x=>x.id===(voiceId||b.cast[roleId]))||b.voices[0]
 voiceId=selected?.id
 const v=selected,m=v?.meta
 return title('Voice Studio','Reusable references and per-book cast assignments.',btn('reference','Import reference','Upload')+btn('design','Design a voice','Wand2','primary'))+
 `<div class="stack"><div class="split"><div class="card">${head('Cast',btn('reuseCast','Reuse previous cast','BookOpen','small ghost')+btn('addRole','New role','Plus','small ghost'))}
 <div class="cliplist">${b.roles.map(r=>{const a=b.voices.find(x=>x.id===b.cast[r]);return `<div class="between selectable pad ${r===roleId?'selected':''}" data-do="role:${r}"><span class="row"><i class="pill">${r.slice(0,2).toUpperCase()}</i><span><b>${r}</b><br><small>${esc(a?.name||'Unassigned')}</small></span></span>${badge(a?.available?'Ready':'Missing',a?.available?'teal':'warn')}</div>`}).join('')}</div></div>
 <div class="card pad stack">${v?`<div class="between"><h2>${esc(v.name)} ${m.option||''}</h2>${v.available?`<a class="btn small" href="/api/voices/${v.id}/export">${icon('Download')}Export</a>`:badge('Unavailable','warn')}</div>
 <canvas class="wave" data-voice="${v.id}"></canvas>${v.available?player('voice',v.id):''}
 <small>${m.rate/1000} kHz mono · ${m.seconds}s · ${m.rms} dBFS RMS · ${stamp(v.at)}</small>
 <div class="source">${esc(v.script)}</div>
 ${m.prompt?`<p class="hint">${esc(m.prompt)}<br>Seed ${m.seed} · VoiceDesign · SDPA<br>Whisper · ${esc(m.heard)}</p>`:''}
 ${m.reason?`<p class="warn">${esc(m.reason)}</p>`:''}
 ${v.available?`<div class="actions">${btn('assign','Assign to '+roleId,'Check','primary')}${btn('clone','Test clone','Play')}${ib('trim','Scissors','Trim or correct transcript')}</div>`:''}
 <small>Assignment keeps all previous versions. Whisper checks words. Judge accent and likeness by ear.</small>
 ${assets('clone').filter(x=>x.meta.voice===voiceId).map(x=>`<div class="divider stack tight"><b>Clone test</b><p>${esc(x.meta.text)}</p>${player('asset',x.id)}<small>${esc(x.meta.reason||'Passed')} • ${esc(x.meta.heard)}</small></div>`).join('')}`:empty('MicVocal','Add your first reference','Use a clear 5–15 second recording and its exact transcript.',btn('reference','Import recording','Upload'))}</div></div>
 <div class="between"><h2>Voice library · ${b.voices.length}</h2>${btn('sequence','Play selected in order','Play','small')}</div><div class="grid">
 ${b.voices.map(x=>`<div class="card pad stack tight ${x.id===voiceId?'selected':''}"><div class="between">${btn('voice:'+x.id,esc(x.name)+' '+(x.meta.option||''),'','link')}<input type="checkbox" aria-label="Compare ${esc(x.name)}" data-compare="${x.id}"></div><small>${stamp(x.at)} · ${x.meta.seconds}s</small>${x.available?player('voice',x.id):badge('Unavailable','warn')}${btn('voice:'+x.id,'Inspect reference','ArrowRight','small ghost')}</div>`).join('')}</div></div>`
}
function output(a){
 return `<div class="pad stack tight"><div class="between wrap"><b>${esc(a.name)}</b><div class="actions"><small>${stamp(a.at)}</small>${download('asset',a.id)}</div></div>${player('asset',a.id)}<details><summary>File location</summary><code>${esc(lib.root+'/'+a.path)}</code></details></div>`
}
function showExportRange(){
 const all=$('#mix [name=range]').value==='all'
 const nums=chapters().filter(n=>all||selection.has(n))
 $('#exportRange').textContent=all?nums.length+' chapters':nums.length?'Chapters '+nums.join(', '):'Select chapters in Overview or choose Whole book.'
 $('#mix button[type=submit]').disabled=!nums.length
 const info=b.chapterHeadings||{narrator:false,ready:{}},missing=nums.filter(n=>!info.ready[n])
 const status=$('#headingStatus'),generate=$('[data-do=generateHeadings]')
 if(status)status.textContent=info.narrator?(nums.length?(missing.length?'Missing or stale: chapter '+missing.join(', '):'All selected announcements are verified.'):'Select chapters to generate announcements.'):'Assign a narrator in Voice Studio to generate announcements.'
 if(generate)generate.disabled=!info.narrator||!missing.length
 const preview=$('[data-do=generatePreviewHeading]'),pn=+$('#mix [name=previewChapter]').value
 if(preview)preview.disabled=!info.narrator||!!info.ready[pn]
}
function master(){
 const vals=mixPreferences()
 delete vals.range;delete vals.previewChapter
 const music=[['','None'],...assets('music').map(x=>[x.id,x.name])],headingInfo=b.chapterHeadings||{narrator:false,ready:{}}
 const chosen=chapters().filter(x=>selection.has(x)),includeHeadings=chosen.length>0&&chosen.every(n=>headingInfo.ready[n])
 const form=`<form class="card pad stack" id="mix"><h2>Export settings</h2>
 ${sel('range','Chapters',[['all','Whole book'],['selected','Selected chapters ('+chosen.length+')']],chosen.length===chapters().length?'all':'selected')}
 <small id="exportRange"></small>
 ${sel('format','Format',[['m4b','M4B · AAC 160 kbps · Chapters'],['mp3','MP3 · 192 kbps'],['wav','WAV · 48 kHz stereo']])}
 <div class="two">${num('speech','Speech · LUFS',-18,-30,-12,.5)}${num('gap','Chapter gap · seconds',includeHeadings?.5:2,0,15,.05)}</div>
 ${check('dry','Keep a separate dry WAV')}
 <div class="divider stack tight"><h3>Spoken chapter announcements</h3>
 ${check('headings','Include spoken chapter announcements',includeHeadings)}
 <small>Uses the assigned narrator; new announcements do not replace story takes. After each announcement, the story begins after 0.5 seconds.</small>
 <small id="headingStatus" aria-live="polite"></small>
 ${btn('generateHeadings','Generate missing announcements','MicVocal')}
 ${Object.keys(headingInfo.ready).length?`<details><summary>Listen to verified announcements</summary>${Object.entries(headingInfo.ready).map(([n,id])=>`<div class="divider stack tight"><small>Chapter ${esc(n)}</small>${player('asset',id)}</div>`).join('')}</details>`:''}
 </div>
 ${sub('Export audiobook','Disc3')}
 <div class="between divider wrap"><h3>Music &amp; SFX</h3>${btn('nav:sound','Edit timeline','Music','small')}</div>
 ${check('placed','Include placed sounds ('+Object.values(b.soundtrack||{}).flat().filter(x=>!x.muted).length+' active)',true)}
 <details class="divider stack" ${music.length>1?'open':''}><summary>Background music</summary>
 <div class="stack">${btn('music','Import music','Upload')}
 ${sel('music','Normal track',music)}${sel('action','Action track',music)}
 <div class="row"><div class="grow">${sel('cues','Action cues',[[ '',b.id==='existing'?'Original scene cues':'Upload cue map'],...assets('cues').map(x=>[x.id,x.name])])}</div>${ib('cues','Upload','Upload cue JSON')}</div>
 <div class="two">${num('level','Normal · LUFS',-30,-45,-20,.5)}${num('action_level','Action · LUFS',-30,-45,-20,.5)}</div>
 ${num('offset','Music start · seconds',0,0,86400,.1)}${check('loop','Loop with seam crossfade',true)}
 <details><summary>Sidechain ducking</summary><div class="two">${num('threshold','Threshold',.09,.001,1,.001)}${num('ratio','Ratio',2,1,10,.1)}${num('attack','Attack · ms',65,1,1000)}${num('release','Release · ms',700,20,4000)}</div></details>
 </div></details>
 <div class="divider stack tight"><h3>Preview</h3>${sel('previewChapter','Chapter',chapters().map(n=>[n,'Chapter '+n]),ch)}
 <div class="two">${num('start','Start · seconds',0,0,86400,.1)}${num('length','Duration · seconds',90,1,600,.1)}</div>
 ${btn('generatePreviewHeading','Generate preview chapter announcement','MicVocal')}${btn('preview','Render preview','Play')}</div>
 </form>`
 setTimeout(()=>{if(!$('#mix'))return;for(let [k,v] of Object.entries(vals)){let el=$('#mix').elements.namedItem(k);if(!el)continue;if(el.type==='checkbox')el.checked=v;else if(el.type!=='select-one'||[...el.options].some(o=>o.value===String(v)))el.value=v}showExportRange()},0)
 return title('Mastering','Export from verified speech with versioned audio and chapter markers.',btn('nav:settings','Book metadata','Settings2'))+`<div class="split"><div class="stack"><div class="card">${head('Listening room',btn('music','Add music','Plus','small'))}${assets('preview').length?output(assets('preview')[0]):empty('Headphones','Preview the mix','Choose a chapter and render a short section to hear your settings.')}</div><div class="card">${head('Export history')}${b.assets.filter(x=>['master','dry','preview'].includes(x.kind)).map(output).join('')||empty('Disc3','No exports yet')}</div>${assets('music').length?`<div class="card">${head('Music library')}${assets('music').map(output).join('')}</div>`:''}</div>${form}</div>`
}
function settings(){
 return title('Book settings','Changes to voices and attention affect speech reuse. Pacing and mix changes preserve it.')+`<div class="two"><div class="stack"><form id="settings" class="card pad stack"><h2>Book metadata</h2>${fld('title','Book title',b.title,true)}${fld('author','Author',b.author)}${fld('series','Series',b.series)}${btn('cover','Choose cover artwork','Upload')}
 ${sel('attention','Inference backend',[['sdpa','SDPA · Native batches'],['flash_attention_2','FlashAttention 2 · Single clip']],b.attention)}
 <p class="hint">Qwen3-TTS 1.7B Base · bfloat16 · original clone<br>Temperature 0.75 · top-p 0.95 · repetition penalty 1.05<br>Whisper base.en · GPU · 24 kHz mono speech</p>${sub('Save settings','Save')}</form>
 <section class="card pad stack"><h2>Revision history</h2><p class="hint">Restore the book configuration from before an edit. Saved takes remain available.</p><div class="cliplist">${b.history.map(x=>`<div class="between job"><span>${esc(x.note)}<br><small>v${x.rev} • ${stamp(x.at)}</small></span>${btn('restore:'+x.rev,'Restore','RotateCcw','small')}</div>`).join('')||'No edits yet.'}</div></section></div>
 <div class="stack"><div class="card pad stack"><h2>Local workspace</h2><code>${esc(lib.root)}</code>
 ${b.id==='existing'?btn('scan','Rescan original cache','ScanLine'):''}${(b.scan||[]).map(t=>`<p>${esc(t)}</p>`).join('')}
 <a class="btn" href="${bookUrl()}/plan">${icon('Download')}Export voice plan</a>${btn('folder','Project folders','FolderOpen')}${btn('health','Project health & storage','Activity')}</div>
 <div class="card pad stack"><h2>System</h2>${sys?`<p>Python ${sys.python} · ${sys.cpu} threads · ${size(sys.ram)} memory</p><p>${esc(sys.gpu?.name||'GPU telemetry unavailable')}</p>${Object.entries({...sys.tools,...sys.modules}).map(([k,v])=>`<div class="between">${k}${badge(v?'Detected':k==='flash_attn'?'Optional':'Unavailable',v?'teal':'warn')}</div>`).join('')}`:'Checking installed tools…'}</div></div></div>`
}


function rememberMix(){
 let f=$('#mix');if(!f)return {}
 mixDirty=false
 let data=Object.fromEntries(new FormData(f))
 for(let el of f.elements)if(el.name){if(el.type==='checkbox')data[el.name]=el.checked;if(el.type==='number')data[el.name]=+el.value}
 if(JSON.stringify(preferences.mixes[b.id])!==JSON.stringify(data)){
   preferences.mixes[b.id]=data
   savePreferences({book:b.id,mix:data})
 }
 return {...data}
}
async function edit(op,data,msg='Changes saved'){
 if(op!=='edit')requireSavedClip()
 const form=$('#edit'),target=op==='edit'?form?.studioTarget:pageContext
 if(!target||target.book!==b.id||target.chapter!==ch||$('#page').inert||
    (op==='edit'&&target.clip!==data.clip))throw Error('The editor changed. Reopen this chapter before saving.')
 const token=seq
 await api('/api/books/'+target.book+'/edit',{op,data,chapter:target.chapter,rev:target.rev})
 if(token!==seq)return
 if(op==='settings'||op==='pace'){
   const fields=op==='pace'?data.values:data
   for(const field of $$('#'+op+' [name]')){
     if(field.type==='select-one'){
       for(const option of field.options)option.defaultSelected=option.value===fields[field.name]
     }else field.defaultValue=fields[field.name]
   }
 }
 if(op==='edit'&&form&&form===$('#edit')){
   form.elements.text.defaultValue=data.text
   form.elements.role.defaultValue=data.role
 }
 const advanceQuality=quality&&view==='review'&&(op==='edit'||op==='flag'||op==='review')
 $('#modal').close();await refresh();await go(view,false)
 if(advanceQuality)await qualityMove(1,true)
 notify(msg)
}
async function queue(kind,extra={}){
 requireSavedClip()
 const opts={kind,...extra}
 if(kind==='render'||kind==='benchmark')opts.batch=b.attention==='sdpa'?batch:1
 const r=await api(bookUrl()+'/jobs',opts);currentJob=r.id;$('#modal').close()
 jobs=await api('/api/jobs');renderedJobState=jobs.map(j=>j.id+j.state).join();await go('generate');notify('Queued job #'+r.id)
}
async function exportMix(preview){
 if(!$('#mix').reportValidity())return
 const data=rememberMix(),nums=preview?[+data.previewChapter]:chapters().filter(n=>data.range==='all'||selection.has(n))
 delete data.previewChapter;delete data.range
 if(data.headings){
   const info=b.chapterHeadings||{narrator:false,ready:{}},missing=nums.filter(n=>!info.ready[n])
   if(!info.narrator)throw Error('Assign a narrator in Voice Studio or uncheck spoken chapter announcements.')
   if(missing.length)throw Error('Generate missing or stale chapter announcements for '+missing.join(', ')+' or uncheck spoken chapter announcements.')
 }
 await queue(preview?'preview':'master',{...data,chapters:nums})
}
async function previewCast(source){
 const target=pageContext
 const result=await api(bookUrl()+'/cast-matches?source='+encodeURIComponent(source))
 if(target!==pageContext||target.rev!==result.target_rev)throw Error('Refresh this book before previewing the cast.')
 const eligible=result.rows.filter(x=>x.state==='match')
 const states={assigned:'Already assigned',unmatched:'No matching role',unavailable:'Reference unavailable'}
 const rows=result.rows.map(x=>`<div class="between pad"><div><b>${esc(x.role)}</b><br><small>${esc(x.name||'No reference')}</small></div>${x.state==='match'?`<label class="check"><input name="roles" type="checkbox" value="${esc(x.role)}" checked aria-label="Reuse ${esc(x.role)}">Reuse</label>`:badge(states[x.state],'muted')}</div>`).join('')
 const rules=result.rules||[], eligibleRules=rules.filter(x=>x.state==='match')
 const ruleStates={existing:'Already copied',conflict:'Different rule exists',absent:'Not in spoken text',protected:'Approved audio affected'}
 const ruleRows=rules.map(x=>`<div class="between pad"><div><b>${esc(x.find)} → ${esc(x.replace)}</b></div>${x.state==='match'?`<label class="check"><input type="checkbox" name="rules" value="${x.index}" aria-label="Reuse pronunciation ${esc(x.find)}">Reuse</label>`:badge(ruleStates[x.state],'muted')}</div>`).join('')
 modal('Review matching voices',`<form id="applyCast" class="stack"><input type="hidden" name="source" value="${esc(source)}"><input type="hidden" name="source_rev" value="${result.source_rev}"><p>${eligible.length} exact matches. Select references and optional pronunciation rules from this book. Existing assignments and approved audio are protected.</p><h3>Cast</h3><div class="cliplist">${rows}</div>${rules.length?`<h3>Pronunciations</h3><div class="cliplist">${ruleRows}</div>`:''}${eligible.length||eligibleRules.length?sub('Apply selected matches'):''}</form>`)
}
async function applyCast(source,sourceRev,roles,rules=[]){
 if(!roles.length&&!rules.length)throw Error('Select at least one matching role or pronunciation.')
 await edit('reuse_cast',{source,source_rev:sourceRev,roles,rules},roles.length+' voice assignments reused'+(rules.length?' · '+rules.length+' pronunciation rules copied':''))
}
function recordingForm(trim){
 const v=trim?b.voices.find(x=>x.id===voiceId):null
 modal(trim?'New reference version':'Import reference',`<form id="reference" class="stack">${fld('name','Voice name',v?.name||roleId||'',true)}
 ${v?player('voice',v.id)+`<input type="hidden" name="parent" value="${v.id}">`:'<label>Recording<input type="file" name="file" accept="audio/*" required></label>'}
 ${area('script','Exact transcript of the trimmed recording',v?.script,4)}<div class="two">${num('start','From · seconds',0,0,86400,.001)}${num('end','To · 0 for end',0,0,86400,.001)}</div><p class="hint">Use a clean 5–15 second sample. The original stays in your library. Assign the new version after listening.</p>${sub('Save reference','Save')}</form>`)
}
function selectChapter(n){
 ch=n;chosen.clear();cid=null;activeAsset=null;speaker=filter=search=''
}
function sequence(els){
 audioList=[...els]
 if(!audioList.length)throw Error('Choose recordings first.')
 function next(){
 let a=audioList.shift()
 if(!a)return
 a.currentTime=0;a.onended=next;a.play().catch(fail)
 }
 next()
}
async function selectClip(id,seek=true){
 if(!discardClip())return
 cid=id;highlight(false)
 if(view==='review'||view==='script')await inspectClip()
 drawQuality()
 const m=marks.find(x=>x.id===id)
 if(seek&&m&&$('#track'))$('#track').currentTime=m.start
}
function fileDialog(kind){
 rememberMix()
 modal('Import '+({music:'music',cover:'cover artwork',cues:'action cues'})[kind],`<form id="upload" class="stack" data-kind="${kind}"><input type="file" name="file" required accept="${kind==='music'?'audio/*':kind==='cover'?'image/jpeg,image/png':'.json'}">${sub('Import','Upload')}</form>`)
}
const projectFolders=[
 ['music','Music','Shared scores and ambience.'],
 ['sound_effects','Sound effects','Shared spot effects and loops.'],
 ['books','Books','Source EPUBs and voice plans.'],
 ['voices','Voices','Reference audio, transcripts and auditions.'],
 ['output','Output','Takes, chapters and finished audiobooks.'],
 ['scripts','Scripts','Voice plans and project scripts.']
]
function showFolders(){
 const items=projectFolders.map(([key,name,info])=>`<section class="folder-row between wrap">
 <div class="stack tight"><h3>${name} <small>/${key}</small></h3><p>${info}</p></div>
 <div class="actions">${btn('copyfolder:'+key,'Copy path','Copy','small')}${lib.explorer?btn('explore:'+key,'Open','FolderOpen','small'):''}</div></section>`).join('')
 modal('Project folders',`<code class="folder-root">${esc(lib.root)}</code>${items}
 <details><summary>App data and backups</summary><p>Back up the whole project, including the hidden .audiobook-studio folder. Keep older linked files in place.</p>${btn('copyfolder:.audiobook-studio','Copy app data path','Copy','small')}</details>`)
}
async function action(a){
 const [k,v]=a.split(':'),x=rows.find(x=>x.id===cid)
 let t=$('#track')
 switch(k){
 case 'prevchapter':case 'nextchapter':{
   const target=chapters()[chapters().indexOf(ch)+(k==='prevchapter'?-1:1)]
   if(target!==undefined)await go(view,true,target)
   break}
 case 'shortcuts':
   modal('Keyboard shortcuts',`<div class="stack">${[
     ['Save edits, settings, pacing or cues','Ctrl + S'],['Search clips','Ctrl + F'],
     ['Play or pause timeline','Space'],['Previous or next visible clip','↑ / ↓'],
     ['Previous or next chapter','Alt + ↑ / ↓'],['Close dialog','Esc']
   ].map(([name,keys])=>`<div class="between"><span>${name}</span><kbd>${keys}</kbd></div>`).join('')}</div>`)
   break
 case 'workspaceSettings':case 'workspace':
   if(!discardPage())return
   await flushMix()
   if(view!=='sound'||leaveDesk())location.assign(k==='workspaceSettings'?'/studio/?view=settings':'/studio/'+(b?'?book='+encodeURIComponent(b.id)+'&selected='+[...selection].join(','):''))
   break
 case 'close':if(cancelModal())$('#modal').close();break
 case 'menu':$('#rail').classList.toggle('show');break
 case 'theme':{
   const theme=document.documentElement.classList.toggle('light')?'light':'dark'
   navigation()
   if(window.renderClips&&$('#clip-browser'))drawRows()
   if(view==='voices')drawCasting()
   await savePreferences({theme})
   break}
 case 'qualityStart':await startQuality();break
 case 'qualityStop':if(!discardClip())return;quality=null;await go('review',false);break
 case 'qualityPrev':case 'qualityNext':await qualityMove(k==='qualityPrev'?-1:1);break
 case 'qualityRefresh':if(!discardClip())return;await refresh();await go('review',false);if(await loadQuality())drawQuality();break
 case 'qualityRetry':await retryQuality();break
 case 'qualityResolveFlag':if(x?.flag&&x.take&&!x.replacement_failed&&confirm('Have you listened to the selected take and resolved the flagged issue?'))await edit('flag',{clip:cid,note:''},'Issue resolved');break
 case 'scanEffects':await reviewEffects();break
 case 'placeSound':{const m=marks.findLast(x=>x.start<=t.currentTime);soundJump=m?{id:m.id,offset:t.currentTime-m.start}:null;await refresh();await go('sound');break}
 case 'nav':await refresh();await go(v);break
 case 'folder':showFolders();break
 case 'copyfolder':await navigator.clipboard.writeText(lib.root+'/'+v);notify('Folder path copied');break
 case 'explore':await api('/api/folders/'+v,{});break
 case 'switch':modal('Switch project',lib.books.map(x=>btn('open:'+x.id,esc(x.title),'BookOpen',b.id===x.id?'active':'')).join('')+btn('import','New project','Plus'));break
 case 'open':$('#modal').close();await openBook(v);break
 case 'recheck':await refresh();await go('library');break
 case 'shelf':{const item=await api('/api/shelf/'+v,{});await refresh();await openBook(item.id);break}
 case 'health':{
   const info=await api(bookUrl()+'/health')
   modal('Project health & storage',`<h3>${info.issues.length?info.issues.length+' items to review':'Project checks passed'}</h3><div class="cliplist">${info.issues.map(i=>`<p>${esc(i)}</p>`).join('')}</div>
   <p>Selected takes · ${size(info.current)}</p><p>Other takes · ${size(info.other)}</p><p>Listening copies · ${size(info.cache)}</p>
   <small>Other takes include previous versions and rejected attempts. Keep these for review. Listening copies are rebuilt automatically.</small>
   ${info.cache?btn('clearListening','Clear listening copies','Trash2'):''}`)
   break}
 case 'clearListening':if(confirm('Clear temporary listening copies? Studio will recreate them when you open Music & SFX.')){await api(bookUrl()+'/clear-listening',{});$('#modal').close();notify('Listening copies cleared.')}break
 case 'existing':await api('/api/existing',{});await refresh();renderedJobState='';await openBook('existing','generate');break
 case 'newtext':case 'import':
 modal('New project',`<form id="import" class="stack">${fld('title','Project title • optional')}${k==='import'?'<label>EPUB or voice plan<input type="file" name="file" accept=".json,.epub"></label>':''}
 ${area('text','Or paste the first chapter','',5,false)}<small>EPUB spine entries become chapters. Check provisional narrator assignments in the script editor.</small>${sub('Create project','BookOpen')}</form>`);break
 case 'append':modal('Add chapter',`<form id="append" class="stack">${fld('name','Chapter title')}${area('text','Chapter text','',7)}${sub('Add chapter')}</form>`);break
 case 'scan':await queue('scan');break
 case 'clear':selection.clear();renderChapters();break
 case 'selectAll':selection=new Set(chapters());renderChapters();break
 case 'render':case 'benchmark':case 'assemble':await queue(k,{chapters:[...selection]});break
 case 'rebuild':case 'partial':activeAsset=null;await queue(k==='partial'?k:'assemble',{chapters:[ch]});break
 case 'log':modal('Job #'+v,`<pre>${esc(await api('/api/jobs/'+v+'/log')||'No output yet.')}</pre>`);break
 case 'pause':case 'resume':case 'cancel':await api('/api/jobs/'+v+'/'+k,{});currentJob=+v;jobs=await api('/api/jobs');await updateJobs();break
 case 'chapter':case 'script':await go(k==='script'?k:'review',true,+v);break
 case 'retry':case 'redo':{
 const ids=k==='retry'?[...chosen]:[cid]
 if(!ids.length)throw Error('Select clips using the checkboxes.')
 requireSavedClip()
 if(confirm('Generate '+ids.length+' replacement take(s)? Previously accepted takes stay available.')){await queue('render',{chapters:[ch],ids});chosen.clear()}
 break}
 case 'dictionary':{
 const shared=(await api('/api/pronunciations')).filter(([p,q])=>!b.rules.some(([x,y])=>x===p&&y===q))
 modal('Pronunciations',`<p>Apply a case-sensitive whole-word substitution to spoken text throughout this book.</p>${b.rules.map(([p,q])=>`<div class="source">${esc(p)} → ${esc(q)}</div>`).join('')}${shared.length?`<h3>From other books</h3>${shared.map(([p,q])=>btn('borrowRule',esc(p+' → '+q),'Plus','small',`data-from="${esc(p)}" data-to="${esc(q)}"`)).join('')}`:''}<form id="rule" class="stack">${fld('find','Current spelling','',true)}${fld('replace','Spoken form','',true)}${sub('Apply to book')}</form>`);break}
 case 'reviewed':if(confirm('Have you checked all speaker assignments in this chapter?'))await edit('review',{});break
 case 'report':case 'flag':modal('Issue • '+cid,`<form id="flag" class="stack">${area('note','Review note • clear to resolve',x.flag||(k==='report'?clock(t.currentTime)+' — ':''),3,false)}${sub('Save issue')}</form>`);break
 case 'split':modal('Split after word',`<form id="split" class="stack">${['source','text'].map(key=>`<div class="source">${esc(x[key])}</div>${sel(key,key==='text'?'Spoken':'Source',x[key].trim().split(/\s+/).slice(0,-1).map((z,i)=>[i+1,(i+1)+' · '+z]))}`).join('')}${sub('Split clip','Scissors')}</form>`);break
 case 'merge':if(confirm('Join this clip with the next? This will require a new take.'))await edit('merge',{clip:cid});break
 case 'approve':case 'alias':requireSavedClip();if(k==='alias'||confirm('Have you listened to this take and verified every word?')){await api(bookUrl()+'/approve',{chapter:ch,take:+v,mode:k==='alias'?'alias':'listener'});await refresh();await go(view,false);if(quality&&view==='review')await qualityMove(1,true);notify('Take approved. Reassemble to update the timeline.')}break
 case 'audition':$$('audio').forEach(a=>a.pause());if(localVoice)localVoice.pause();localVoice=new Audio(url('take',v));await localVoice.play();break
 case 'compare':sequence($$('#takes audio'));break
 case 'sequence':sequence($$('[data-compare]:checked').map(x=>x.closest('.card').querySelector('audio')).filter(Boolean));break
 case 'prevclip':case 'nextclip':{
   const ids=$$('[data-clip]').map(el=>el.dataset.clip),i=ids.indexOf(cid)
   const target=ids[i<0?(k==='prevclip'?ids.length-1:0):i+(k==='prevclip'?-1:1)]
   if(target){
     const followFocus=document.activeElement?.matches('.clip-content')
     await selectClip(target)
     highlight(true)
     if(followFocus)$('[data-clip="'+cid+'"] .clip-content')?.focus({preventScroll:true})
   }
   break}
 case 'play':if(t.paused)await t.play();else t.pause();break
 case 'seek':{const z=sec($('#seek').value);if(!Number.isFinite(z)||z<0||z>=t.duration)throw Error('Enter a time inside this recording.');t.currentTime=z;break}
 case 'back':case 'next':{const i=marks.findLastIndex(m=>m.start<=t.currentTime);t.currentTime=marks[Math.max(0,Math.min(marks.length-1,i+(k==='back'?-1:1)))].start;break}
 case 'gap':cid=v;modal('Silence before '+v,`<form id="gap" class="stack"><label>Milliseconds • blank restores the rule<input name="ms" type="number" min="0" max="5000" placeholder="Automatic" value="${b.overrides[ch+'/'+v]??''}"></label>${sub('Save override')}</form>`);break
 case 'resetGaps':await edit('pace',{values:lib.defaults});break
 case 'role':roleId=v;voiceId=null;await go('voices',false);break
 case 'voice':voiceId=v;await go('voices');break
 case 'reuseCast':{
   const others=(await api('/api/library')).books.filter(x=>x.id!==b.id)
   modal('Reuse a previous cast',others.length?`<form id="chooseCast" class="stack"><p>Choose a book that shares characters. Review exact role matches and pronunciation rules. Existing assignments and approved audio are kept.</p>${sel('source','Source book',others.map(x=>[x.id,x.title]))}${sub('Preview matches','ArrowRight')}</form>`:'<p>Import another book and assign its voices first.</p>')
   break}
 case 'assign':if(confirm('Use this recording for '+roleId+'? A changed reference requires new speech for this role.'))await edit('cast',{role:roleId,voice:voiceId},'Voice assigned');break
 case 'addRole':modal('New cast role',`<form id="newrole" class="stack">${fld('role','Role ID • lowercase, underscores','',true)}${sub('Add role')}</form>`);break
 case 'trim':case 'reference':recordingForm(k==='trim');break
 case 'clone':case 'design':{
   const line=b.auditionLines[roleId]?.[0]
   const text=line?.text??'The rain had stopped. Beyond the harbor, a single light was moving slowly across the water.'
   const design=k==='design'
   const fields=design?fld('name','Voice name',roleId,true)+area('prompt','Voice, accent and delivery direction','',4)+
     sel('count','Same dialogue, independent seeds',[[3,'A / B / C'],[4,'4 takes'],[5,'5 takes']]):''
   modal(design?'VoiceDesign auditions':'Test this clone',`<form id="${k}" class="stack">${fields}
     ${area('text','Test dialogue',text,4)}${sub('Generate auditions','MicVocal')}</form>`)
   break}
 case 'cover':case 'cues':case 'music':fileDialog(k);break
 case 'generateHeadings':case 'generatePreviewHeading':{
   const data=rememberMix(),nums=k==='generatePreviewHeading'?[+data.previewChapter]:chapters().filter(n=>data.range==='all'||selection.has(n))
   await queue('headings',{chapters:nums});break
 }
 case 'preview':await exportMix(true);break
 case 'restore':if(confirm('Restore this book revision? The current revision will be saved.')){await edit('restore',{rev:+v});selection=new Set(chapters());selectChapter(chapters()[0])}break
 }
}
document.addEventListener('click',async e=>{
 const el=e.target.closest('[data-do]')
 try{
 if(el?.dataset.do==='borrowRule'){const f=$('#rule');f.elements.namedItem('find').value=el.dataset.from;f.elements.namedItem('replace').value=el.dataset.to;return}
 if(el){el.disabled=true;try{await action(el.dataset.do)}finally{el.disabled=false}return}
 if(e.target.closest('#clip-browser'))return
 const r=e.target.closest('[data-clip]');if(r&&!e.target.matches('input'))await selectClip(r.dataset.clip)
 }catch(err){fail(err)}
})
document.addEventListener('submit',async e=>{
 e.preventDefault()
 const f=e.target,fd=new FormData(f),d=Object.fromEntries(fd),submitter=e.submitter
 if(submitter)submitter.disabled=true
 try{
 switch(f.id){
 case 'import':{if(!d.file?.size)fd.delete('file');const data=await api('/api/import',fd);$('#modal').close();await refresh();await openBook(data.id);break}
 case 'chooseCast':await previewCast(d.source);break
 case 'applyCast':await applyCast(d.source,+d.source_rev,fd.getAll('roles'),fd.getAll('rules').map(Number));break
 case 'reference':voiceId=await api('/api/voice',fd);$('#modal').close();await refresh();await go('voices');break
 case 'upload':await api(bookUrl()+'/upload/'+f.dataset.kind,fd);$('#modal').close();await refresh();await go(view,false);break
 case 'mix':await exportMix(false);break
 case 'design':case 'clone':if(d.count)d.count=+d.count;await queue(f.id,{...d,voice:voiceId||'',name:d.name||roleId});break
 case 'pace':await edit('pace',{values:d});break
 case 'newrole':if(b.roles.includes(d.role))throw Error('Role already exists.');roleId=d.role;voiceId=null;await edit('cast',{role:d.role,voice:''});break
 case 'rule':if(confirm('Apply this pronunciation throughout the book? Affected lines will need new audio.'))await edit('rule',d);break
 case 'settings':if(d.attention===b.attention||confirm('Change attention method? Cached takes are scoped to the selected backend.'))await edit('settings',d);break
 default:await edit(f.id,{...d,clip:cid});highlight(true)
 }
 }catch(err){fail(err)}finally{if(submitter)submitter.disabled=false}
})
document.addEventListener('change',async e=>{
 let el=e.target
 try{
 if(el.dataset.select){selection[el.checked?'add':'delete'](+el.dataset.select);renderChapters()}
 if(el.dataset.pick){chosen[el.checked?'add':'delete'](el.dataset.pick);drawRows()}
 if(el.id==='all'){for(let x of visible())selection[el.checked?'add':'delete'](x.n);renderChapters()}
 if(el.id==='scope')renderChapters()
 if(el.id==='chapter'){const next=+el.value;el.value=ch;await go(view,false,next)}
 if(el.id==='filter'){filter=el.value;drawRows()}
 if(el.id==='speaker'){speaker=el.value;drawRows()}
 if(el.id==='version'){if(!discardClip()){el.value=activeAsset;return}activeAsset=el.value;await go(view,false)}
 if(el.name==='batch'){batch=+el.value;if(b.attention!=='sdpa'){el.value=1;batch=1;notify('FlashAttention uses the single-clip worker.')}}
 if(el.name==='headings'){
   const gap=$('#mix [name=gap]')
   if(gap&&+gap.value===(el.checked?2:.5))gap.value=el.checked?.5:2
 }
 if(el.name==='range'||el.name==='previewChapter')showExportRange()
 if(el.closest('#mix'))rememberMix()
 }catch(err){fail(err)}
})
document.addEventListener('input',e=>{
 if(e.target.closest('#mix'))mixDirty=true
 if(e.target.id==='find'){search=e.target.value;drawRows()}
})
document.addEventListener('keydown',e=>{
 if(e.defaultPrevented||e.isComposing||$('#modal').open||$('#page').inert)return
 const command=e.ctrlKey||e.metaKey
 const key=e.key.toLowerCase()
 if(command&&key==='s'){
   e.preventDefault()
   if(!e.repeat&&!pendingWrites){
     const form=$('#edit, #pace, #settings')
     if(form)form.requestSubmit()
     else $('#sxSave')?.click()
   }
   return
 }
 if(command&&key==='f'){
   const find=$('#find, #clip-browser input[type=search], #casting input[type=search]')
   if(find){e.preventDefault();find.focus();find.select()}
   return
 }
 if(e.key==='Enter'&&e.target.id==='seek'){action('seek').catch(fail);return}
 if(command||e.shiftKey||e.target.closest('input,textarea,select,button:not(.clip-content),a,audio,summary,[contenteditable],[role="button"],[role="listbox"]'))return
 const forward=e.key==='ArrowDown',arrow=forward||e.key==='ArrowUp'
 if(arrow&&e.altKey&&$('#chapter')){
   e.preventDefault();if(!e.repeat)action(forward?'nextchapter':'prevchapter').catch(fail)
 }else if(arrow&&!e.altKey&&$('#rows')){
   e.preventDefault();if(!e.repeat)action(forward?'nextclip':'prevclip').catch(fail)
 }else if(e.key===' '&&!e.altKey&&($('#track')||$('#sxPlay'))){
   e.preventDefault();if(e.repeat)return
   if($('#track'))action('play').catch(fail)
   else $('#sxPlay').click()
 }
})
document.addEventListener('play',e=>{$$('audio').forEach(a=>{if(a!==e.target)a.pause()});if(localVoice&&e.target!==localVoice)localVoice.pause()},true)
function cancelModal(){
 return !textChanged('#modal form') || confirm('Discard unsaved changes?')
}
$('#modal').oncancel=event=>{if(!cancelModal())event.preventDefault()}
$('#modal').onclose=()=>{$('#modal').innerHTML=''}
async function poll(){
 try{
 jobs=await api('/api/jobs')
 const state=jobs.map(j=>j.id+j.state).join()
 if(b&&renderedJobState!==state&&jobs.some(j=>j.p===b.id)){
  const old=b.id,data=await api(bookUrl())
  if(b?.id===old){b=data;if(view==='overview')await go(view,false);if(view==='generate')renderChapters();if(quality&&view==='review'&&!pendingWrites&&await loadQuality())drawQuality()}
 }
 renderedJobState=state;telemetry()
 if(view==='voices'&&window.renderCasting)drawCasting()
 if(view==='generate')await updateJobs()
 }catch(e){console.warn(e)}finally{setTimeout(poll,1800)}
}
async function boot(){
 try{preferences=await api('/api/preferences');batch=preferences.batch??8}catch(error){fail(error)}
 document.documentElement.classList.toggle('light',(preferences.theme||localStorage.theme)==='light')
 await refresh()
 const params=new URLSearchParams(location.search)
 desktop=params.has('book')&&lib.books.some(x=>x.id===params.get('book'))
 const id=params.get('book')||localStorage.book
 const target=params.get('view')
 if(lib.books.some(x=>x.id===id))await openBook(id,Object.hasOwn(pages,target)?target:'overview',Number(params.get('chapter')),params.get('selected'))
 else await go('library')
 const system=async()=>{try{sys=await api('/api/system');telemetry()}catch(e){console.warn(e)}}
 system();setInterval(system,6000);poll()
}
boot().catch(fail)

// Keep the selected transcript stable while the listener edits it.
document.addEventListener('focusin',e=>{
 if(e.target.closest('#edit, #modal form'))$('#track')?.pause()
})
