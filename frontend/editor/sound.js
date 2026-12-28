
'use strict'
let desk=null,soundJump=null
const timecode=t=>clock(Math.round(t*1000)/1000)+'.'+String(Math.round(t*1000)%1000).padStart(3,'0')
const ms3=t=>Math.round(t*1000)/1000
const sb=(k,label,ic,cl='small',extra='')=>`<button type="button" data-sx="${esc(k)}" class="${cl}" ${extra} title="${esc(label)}" aria-label="${esc(label)}">${(ic==='Minus'?'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14"/></svg>':icon(ic))}${cl.includes('icon')?'':esc(label)}</button>`
function soundPage(){
 return title('Music & sound effects','Place sounds against spoken lines. Drag a cue to change its start.',btn('scanEffects','Scan for sound effects','ScanLine','primary')+picker()+btn('nav:master','Mastering','Disc3'))+
 '<section id="desk"><div class="card pad">Preparing narration…</div></section>'
}
function leaveDesk(){
 if(desk?.dirty&&!confirm('Discard unsaved sound changes?'))return false
 if(desk){desk.close();desk=null}
 return true
}
async function openDesk(){
 const panel=$('#desk'),chapter=ch,base=bookUrl(),ep=base+'/sound/'+chapter
 let data,library
 try{[data,library]=await Promise.all([api(ep,{}),api(base+'/sounds',{})])}
 catch(err){
   if(panel===$('#desk'))panel.innerHTML=empty('CircleAlert','Unable to open chapter',esc(err.message),btn('nav:sound','Retry','RefreshCw'))
   return
 }
 if(panel!==$('#desk'))return
 desk=makeDesk(panel,chapter,base,ep,data,library)
 desk.draw()
}

function makeDesk(panel,chapter,base,ep,data,library){

 const {markers,seconds,peaks,cues}=data
 let rev=data.rev,selected=null,kind='music',zoom=1,dirty=false,timer,observer,dirtyAt=0
 const self={get dirty(){return dirty},close,draw}
 const root=()=>desk===self
 let soundMap=new Map(library.sounds.map(s=>[s.id,s]))
 const sound=id=>soundMap.get(id)
 const lookup=new Map(markers.map(m=>[m.id,m]))
 const start=c=>lookup.get(c.clip)?.start+c.shift
 const mark=t=>markers.findLast(m=>m.start<=t)||markers[0]
 const anchor=t=>{
   t=Math.min(seconds-.001,Math.max(0,t))
   const m=mark(t)
   return {clip:m.id,shift:ms3(t-m.start)}
 }
 const missing=c=>!Number.isFinite(start(c))||start(c)>=seconds||sound(c.asset)?.sha!==c.sha
 const sorted=()=>[...cues].sort((a,b)=>start(a)-start(b))
 const color=k=>k==='music'?'#eeba72':'#b59af8'
 const duration=c=>Math.max(0,Math.min(seconds-start(c),c.duration,c.loop?Infinity:(sound(c.asset)?.length??Infinity)-c.trim))
 let audio,frame=0,ctx,serial=0,previewJob=null
 const active=new Map(),buffers=new Map(),failed=new Set()
 function close(){
   cancelAnimationFrame(frame);clearTimeout(timer);observer?.disconnect()
   audio?.pause();silence();ctx?.close()
   panel.querySelectorAll('audio').forEach(a=>a.pause())
 }
 function silence(){
   serial++
   for(const x of active.values())x?.stop()
   active.clear()
 }
 function decode(id){
   if(sound(id).length>1200)throw Error('Long tracks use rendered playback.')
   if(!buffers.has(id)){
     let total=sound(id).length
     for(const key of buffers.keys())total+=sound(key)?.length||0
     while(buffers.size&&(total>1250||buffers.size>=6)){
       const key=buffers.keys().next().value
       total-=sound(key)?.length||0;buffers.delete(key)
     }
     buffers.set(id,fetch(url('asset',id)).then(r=>{if(!r.ok)throw Error('Missing sound');return r.arrayBuffer()}).then(bytes=>ctx.decodeAudioData(bytes)))
   }
   return buffers.get(id)
 }
 async function schedule(c,token){
   active.set(c.id,null)
   try{
     const buffer=await decode(c.asset)
     if(token!==serial||!root()||audio.paused)return
     const delta=audio.currentTime-start(c),wait=Math.max(0,-delta),pos=Math.max(0,delta)
     const len=Math.min(duration(c),c.loop?Infinity:buffer.duration-c.trim)
     if(pos>=len)return
     const node=ctx.createBufferSource(),gain=ctx.createGain()
     node.buffer=buffer;node.loop=c.loop;node.loopStart=c.trim;node.loopEnd=buffer.duration
     node.connect(gain);gain.connect(ctx.destination)
     const at=ctx.currentTime+wait, g=10**(c.gain/20)*(c.duck ? .65 : 1)
     const scale=t=>Math.min(1,c.fade_in?t/c.fade_in:1,c.fade_out?(len-t)/c.fade_out:1)
     gain.gain.setValueAtTime(g*scale(pos),at)
     const cross=len*c.fade_in/(c.fade_in+c.fade_out||1)
     for(const t of [Math.min(c.fade_in,cross),Math.max(len-c.fade_out,cross),len]){
       if(t>pos)gain.gain.linearRampToValueAtTime(g*scale(t),at+t-pos)
     }
     node.start(at,c.trim+pos%(buffer.duration-c.trim),len-pos)
     active.set(c.id,node)
   }catch(e){
     if(token===serial&&root()){failed.add(c.asset);notify('Live audition unavailable for '+c.name+'. Use Render preview.',true)}
   }
 }
 function tick(){
   if(!root())return
   const t=audio.currentTime,m=mark(t)
   $('#sxTime').textContent=timecode(t)
   $('#sxLine').style.left=(100*t/seconds)+'%'
   if($('#sxText').dataset.current!==m.id){
     $('#sxText').dataset.current=m.id
     $('#sxText').innerHTML=`<b>${esc(speakerName(m.role))}</b> <small>${esc(m.id)}</small> ${esc(m.text)}`
   }
   const sc=$('#sxScroll'),x=sc.scrollWidth*t/seconds
   if(!audio.paused&&(x<sc.scrollLeft||x>sc.scrollLeft+sc.clientWidth-2))sc.scrollLeft=Math.max(0,x-sc.clientWidth*.15)
 }
 function playFrame(){
   if(!root()||audio.paused)return
   tick()
   for(const c of cues){
     const delta=audio.currentTime-start(c)
     if(!c.muted&&!missing(c)&&delta>=-2&&delta<duration(c)&&!failed.has(c.asset)){
       if(!active.has(c.id))schedule(c,serial)
     }else if(active.has(c.id)){
       active.get(c.id)?.stop();active.delete(c.id)
     }
   }
   frame=requestAnimationFrame(playFrame)
 }
 function seek(t){
   if(!Number.isFinite(t))return
   silence();audio.currentTime=Math.max(0,Math.min(seconds,t));tick()
   const sc=$('#sxScroll'),x=sc.scrollWidth*audio.currentTime/seconds
   if(x<sc.scrollLeft||x>sc.scrollLeft+sc.clientWidth)sc.scrollLeft=x-sc.clientWidth/2
 }
 function changed(){
   dirty=true;dirtyAt++;silence()
   if(!previewJob){$('#sxRender audio')?.pause();$('#sxRender').innerHTML=''}
   $('#sxStatus').textContent='Unsaved changes'
   $('#sxStatus').className='warn'
   $('#sxSave').disabled=false
   paint();list()
 }
 function lane(k){
   const rows=[]
   let html=''
   for(const c of sorted().filter(c=>c.kind===k&&Number.isFinite(start(c)))){
     const t=start(c),d=duration(c)
     let r=rows.findIndex(z=>z<=t)
     if(r<0)r=rows.length
     rows[r]=t+d
     html+=`<button type="button" class="sxBlock ${c===selected?'chosen':''} ${c.muted?'quiet':''}" data-cue="${esc(c.id)}" style="top:${r*34+4}px;left:${100*t/seconds}%;width:${100*d/seconds}%" title="${esc(c.name)} · ${timecode(t)} · ${ms3(d)}s">${esc(c.name)}</button>`
   }
   const h=Math.max(1,rows.length)*34+8
   $('#label'+k).style.height=h+'px'
   return `<div class="sxLane ${k}" style="height:${h}px;--tone:${color(k)}">${html||`<span>Click to position ${k==='music'?'music':'an effect'}</span>`}</div>`
 }
 function paint(){
   $('#sxLanes').innerHTML=lane('music')+lane('sfx')
 }
 function wave(){
   const canvas=$('#sxWave'),w=canvas.clientWidth
   if(!w)return
   const scale=Math.min(2,16000/w)
   canvas.width=Math.round(w*scale);canvas.height=100
   const g=canvas.getContext('2d')
   g.scale(scale,1)
   let i=0
   for(let x=0;x<w;x++){
     while(markers[i+1]?.start<=x*seconds/w)i++
     g.fillStyle=data.colors[markers[i].role]
     const h=Math.min(32,1+33*Math.sqrt(peaks[Math.floor(x*peaks.length/w)]||0))
     g.fillRect(x,62-h,1,h*2)
   }
   g.font='11px Inter, sans-serif';g.fillStyle='#8da2b7'
   const step=[.1,.25,.5,1,2,5,10,15,30,60,120,300,600,1200,3600,7200].find(v=>w*v/seconds>78)||14400
   for(let t=0;t<seconds;t+=step){
     const x=t*w/seconds
     g.fillText(step<1?timecode(t):clock(t),x+3,15);g.fillRect(x,19,1,6)
   }
 }


 function list(){
   $('#sxCount').textContent=cues.length+' placed'
   $('#sxList').innerHTML=sorted().map(c=>`<div class="sxRow ${c===selected?'picked':''}">
     <button class="sxPick" data-sx="select:${esc(c.id)}"><i style="background:${color(c.kind)}"></i><span>${esc(c.name)}<small>${missing(c)?'Check file or location':timecode(start(c))+' · '+ms3(duration(c))+' s'}</small></span></button>
     ${sb('mute:'+c.id,c.muted?'Unmute':'Mute',c.muted?'VolumeX':'Volume2','icon small')}</div>`).join('')||'<p class="sxBlank">Choose a sound from the library to add it at the playhead.</p>'
 }
 function files(){
   const q=$('#sxSearch').value.toLowerCase()
   const items=library.sounds.filter(a=>a.kind===kind&&a.name.toLowerCase().includes(q))
   $('#sxFiles').innerHTML=items.map(a=>`<div class="sxRow">${sb('hear:'+a.id,'Audition','Play','icon small')}<span>${esc(a.name)}<small>${ms3(a.length)} s</small></span>${sb('add:'+a.id,'Place at playhead','Plus','icon small')}</div>`).join('')+
     (items.length?'':`<p class="sxBlank">${q?'No matches.':'Import audio or put files in '+(kind==='music'?'music/':'sound_effects/')+' and rescan.'}</p>`)
   for(const el of panel.querySelectorAll('[data-kindtab]'))el.setAttribute('aria-pressed',String(el.dataset.kindtab===kind))
   $('#sxIssues').textContent=library.issues.join(' • ')
 }
 function inspector(){
   const c=selected,box=$('#sxFields')
   if(!c){box.innerHTML='<p class="sxBlank">Select a cue to change its start, volume, fades and playback.</p>';return}
   const at=start(c)
   box.innerHTML=`<div class="between wrap"><b class="sxName">${esc(c.name)}</b><div class="row">${sb('duplicate','Duplicate at playhead','Copy','icon small')}${sb('remove','Remove cue','Trash2','icon small')}</div></div>
    ${missing(c)?'<div class="notice">Missing or changed source or line. Reposition, mute or remove this cue.</div>':''}
    <label>Start · mm:ss.sss<input name="at" value="${Number.isFinite(at)?timecode(at):''}"></label>
    <div class="two">${sb('begin','Start here','SkipBack')}${sb('end','End here','SkipForward')}</div>
    <div class="two">${num('duration','Duration · s',c.duration,.001,86400,.001)}${num('trim','Start in file · s',c.trim,0,86400,.001)}</div>
    <div class="two">${num('fade_in','Fade in · s',c.fade_in,0,86400,.001)}${num('fade_out','Fade out · s',c.fade_out,0,86400,.001)}</div>
    <label>Volume <output id="sxGain">${c.gain} dB</output><input type="range" name="gain" min="-60" max="0" step="0.5" value="${c.gain}"></label>
    ${check('loop','Loop to fill duration',c.loop)}${check('duck','Lower under speech',c.duck)}
    <p class="hint" id="sxNote"></p>`
   note()
 }
 function note(){
   const c=selected
   if(c&&!missing(c))$('#sxNote').textContent='Line '+c.clip+' + '+ms3(c.shift)+' s · Ends at '+timecode(start(c)+duration(c))+(duration(c)+.001<c.duration?' (trimmed to file or chapter end)':'')
 }
 function field(e){
   const el=e.target,c=selected
   if(!el.name||!c)return
   const key=el.name
   if(!el.reportValidity()||el.value.trim()===''){inspector();return}
   if(key==='at'){
     const t=sec(el.value)
     if(!Number.isFinite(t)||t<0||t>=seconds){notify('Enter a time within the chapter.',true);inspector();return}
     Object.assign(c,anchor(t));seek(t)
   }else if(key==='trim'&&+el.value>=sound(c.asset)?.length){
     notify('Choose a start within the source recording.',true);inspector();return
   }else c[key]=el.type==='checkbox'?el.checked:+el.value
   changed();note()
   if(key==='gain')$('#sxGain').textContent=c.gain+' dB'
   if(key==='at')inspector()
 }
 async function save(){
   if(!dirty)return
   const token=dirtyAt
   const r=await api(ep+'/save',{rev,cues})
   rev=r.rev
   if(!root())return
   if(token===dirtyAt){
     dirty=false;$('#sxStatus').textContent='Saved';$('#sxStatus').className='muted';$('#sxSave').disabled=true
   }
   await refresh()
 }
 async function preview(){
   audio.pause()
   await save()
   if(!root()||dirty)return
   const vals=mixPreferences()
   delete vals.range;delete vals.previewChapter
   const requestedAt=dirtyAt,begin=Math.max(0,ms3(audio.currentTime)-3)
   const j=await api(base+'/jobs',{...vals,kind:'preview',placed:true,chapters:[chapter],headings:false,dry:false,start:begin,length:25})
   if(!root())return
   previewJob=j.id
   const result=$('#sxRender')
   result.textContent='Preparing 25-second preview…'
   $('#sxPreview').disabled=true
   async function wait(){
     if(!root())return
     try{
       const job=(await api('/api/jobs')).find(x=>x.id===previewJob)
       if(!job||live(job)){timer=setTimeout(wait,1200);return}
       if(job.state!=='complete')throw Error(job.error||'Preview '+job.state)
       const dashboard=await api(base)
       const a=dashboard.assets.find(x=>x.kind==='preview'&&x.meta.job===previewJob)
       if(!a)throw Error('Open Mastering to review this preview.')
       result.innerHTML=`<div class="between"><b>Rendered mix · ${timecode(begin)}${requestedAt===dirtyAt?'':' · earlier edit'}</b>${download('asset',a.id)}</div>${player('asset',a.id)}`
       previewJob=null;if(root())$('#sxPreview').disabled=false
     }catch(err){result.textContent=err.message;previewJob=null;if(root())$('#sxPreview').disabled=false}
   }
   wait()
 }
 function choose(c){
   selected=c
   if(c)seek(start(c))
   paint();list();inspector()
 }
 function add(a,clone){
   const music=a.kind==='music',len=Math.max(.001,ms3(Math.min(a.length,seconds-audio.currentTime)))
   if(audio.currentTime>=seconds)throw Error('Move the playhead inside the chapter.')
   const values=clone||{asset:a.id,kind:a.kind,name:a.name,sha:a.sha,duration:len,trim:0,fade_in:music?Math.min(1,len/4):0,fade_out:music?Math.min(2,len/4):0,gain:music?-22:-12,loop:false,muted:false,duck:music}
   const c={...values,...anchor(audio.currentTime),id:crypto.randomUUID().replaceAll('-','')}
   c.fade_in=ms3(c.fade_in);c.fade_out=ms3(c.fade_out)
   cues.push(c);choose(c);changed()
 }
 async function reload(){
   library=await api(base+'/sounds',{})
   soundMap=new Map(library.sounds.map(s=>[s.id,s]))
   if(!root())return
   files();list();inspector()
   $('#sxIssues').textContent=library.issues.join(' • ')
 }
 async function act(k,v){
   const c=cues.find(t=>t.id===v)||selected
   switch(k){
   case 'play':
     if(!audio.paused){audio.pause();break}
     if(!ctx)ctx=new AudioContext()
     await ctx.resume()
     if(audio.ended)seek(0)
     if(root())await audio.play()
     break
   case 'jump':{const t=sec($('#sxJump').value);if(!(t>=0&&t<seconds))throw Error('Enter a position within the chapter.');seek(t);break}
   case 'skip':seek(audio.currentTime+Number(v));break
   case 'save':await save();break
   case 'preview':await preview();break
   case 'select':choose(c);break
   case 'mute':c.muted=!c.muted;changed();break
   case 'kind':kind=v;$('#sxSearch').value='';files();break
   case 'add':add(sound(v));break
   case 'duplicate':if(missing(c))throw Error('Missing sound or line.');add(sound(c.asset),c);break
   case 'begin':Object.assign(c,anchor(audio.currentTime));changed();inspector();break
   case 'end':if(!(audio.currentTime>start(c)))throw Error('Move the playhead past the start.');c.duration=Math.max(.001,ms3(audio.currentTime-start(c)));changed();inspector();break
   case 'remove':cues.splice(cues.indexOf(c),1);choose(null);changed();break
   case 'hear':audio.pause();modal(esc(sound(v).name),player('asset',v));$('#modal audio').play().catch(fail);break
   case 'rescan':await reload();break
   case 'upload':$('#sxUpload').click();break
   case 'zoom':zoom=Math.min(32,Math.max(1,zoom*Number(v)));$('#sxStrip').style.width=zoom*100+'%';$('#sxZoom').textContent=zoom+'×';wave();seek(audio.currentTime);break
   }
 }


 function draw(){
   if(!seconds){
     soundJump=null
     panel.innerHTML=empty('Headphones','No narration available','Scan the script for effects now. Generate or approve clips to open the timeline.',btn('nav:review','Audio review','Headphones'))
     return
   }
   panel.innerHTML=`<div class="stack">
    ${data.missing.length?`<div class="notice">${data.missing.length} missing clips are skipped here. Resolve them in Audio review before rendering.</div>`:''}
    <section class="card pad stack">
    <div class="between wrap"><div class="row wrap">${sb('skip:-5','Back 5 seconds','SkipBack','icon')}${sb('play','Play','Play','primary circle icon','id="sxPlay"')}${sb('skip:5','Forward 5 seconds','SkipForward','icon')}<time id="sxTime"></time><small>/ ${clock(seconds)}</small>
    <input id="sxJump" aria-label="Jump to time" placeholder="3:56.5">${sb('jump','Jump','ArrowRight')}</div>
    <div class="row wrap">${sb('zoom:0.5','Zoom out','Minus','icon small')}<small id="sxZoom">1×</small>${sb('zoom:2','Zoom in','Plus','icon small')}
    <span id="sxStatus" class="muted">Saved</span>${sb('save','Save cues','Save','primary small','id="sxSave" disabled')}</div></div>
    <div class="sxTracks"><div class="sxLabels"><div>${icon('AudioLines')}Speech</div><div id="labelmusic">${icon('Music')}Music</div><div id="labelsfx">${icon('Waves')}Effects</div></div>
    <div id="sxScroll"><div id="sxStrip"><canvas id="sxWave" aria-label="Chapter waveform"></canvas><div id="sxLanes"></div><i id="sxLine"></i></div></div></div>
    <audio preload="auto" id="sxSpeech" src="${base}/listen/${chapter}?rev=${rev}"></audio>
    <div class="source" id="sxText"></div>
    <div class="between wrap"><p class="hint">Play checks timing with placed sounds. Render a mix preview for final levels, ducking and background tracks.</p>${sb('preview','Render 25 s preview','Headphones','small','id="sxPreview"')}</div>
    <div id="sxRender"></div></section>
    <div class="sxGrid">
    <section class="card pad stack">${head('Sound library',sb('rescan','Rescan folders','RefreshCw','icon small'))}
    <div class="sxTabs">${sb('kind:music','Music','Music','small','data-kindtab="music"')}${sb('kind:sfx','Effects','Waves','small','data-kindtab="sfx"')}</div>
    ${sb('upload','Import audio','Upload')}<input type="file" multiple accept="audio/*,.wav,.flac,.mp3,.m4a,.ogg" id="sxUpload" hidden>
    <input id="sxSearch" type="search" placeholder="Find a sound" aria-label="Find a sound">
    <div id="sxFiles"></div><small id="sxIssues" class="warn"></small></section>
    <section class="card pad stack">${head('Chapter cues','<small id="sxCount"></small>')}<div id="sxList"></div></section>
    <section class="card pad stack">${head('Cue settings')}<div class="stack" id="sxFields"></div></section>
    </div></div>`
   audio=$('#sxSpeech')
   const play=$('#sxPlay')
   audio.onplaying=()=>{if(!root())return;cancelAnimationFrame(frame);play.innerHTML=icon('Pause');play.title='Pause';play.setAttribute('aria-label','Pause');playFrame()}
   audio.onwaiting=()=>{cancelAnimationFrame(frame);silence()}
   audio.onpause=()=>{cancelAnimationFrame(frame);silence();play.innerHTML=icon('Play');play.title='Play';play.setAttribute('aria-label','Play');tick()}
   audio.onseeking=silence
   audio.onseeked=tick
   audio.onerror=()=>{if(root())notify('Playback failed. Reopen Music & SFX.',true)}
   $('#sxSearch').oninput=files
   $('#sxJump').onkeydown=e=>{if(e.key==='Enter')act('jump').catch(fail)}
   $('#sxFields').onchange=field
   $('#sxFields').oninput=e=>{if(e.target.name==='gain')field(e)}
   $('#sxUpload').onchange=async e=>{
     const input=e.target,group=kind
     input.disabled=true
     try{
       for(const f of input.files){
         const form=new FormData();form.append('file',f)
         await api(base+'/upload/'+group,form)
       }
       if(root()){$('#sxSearch').value='';kind=group;notify('Imported audio. Press + to place it.')}
     }catch(err){fail(err)}finally{input.disabled=false;input.value='';if(root())reload().catch(fail)}
   }
   panel.onclick=async e=>{
     const button=e.target.closest('[data-sx]')
     if(!button)return
     button.disabled=true
     try{await act(...button.dataset.sx.split(':'))}catch(err){fail(err)}
     finally{if(button.id!=='sxPreview'||!previewJob)button.disabled=button.id==='sxSave'&&!dirty}
   }
   const strip=$('#sxStrip')
   let drag=null
   strip.onpointerdown=e=>{
     if(e.button!==0)return
     const el=e.target.closest('[data-cue]')
     const p=strip.getBoundingClientRect()
     if(!el){
       seek((e.clientX-p.left)*seconds/p.width)
       if(e.target.closest('.sxLane'))act('kind',e.target.closest('.music')?'music':'sfx')
       return
     }
     const c=cues.find(t=>t.id===el.dataset.cue)
     drag={c,el,start:start(c),x:e.clientX,w:p.width}
     strip.setPointerCapture(e.pointerId)
   }
   strip.onpointermove=e=>{
     if(!drag)return
     const d=drag
     if(Math.abs(e.clientX-d.x)<3&&d.t===undefined)return
     d.t=Math.min(seconds-.001,Math.max(0,d.start+(e.clientX-d.x)*seconds/d.w))
     d.el.style.left=100*d.t/seconds+'%'
     d.el.textContent=timecode(d.t)
   }
   strip.onpointerup=()=>{
     if(!drag)return
     const d=drag;drag=null
     if(d.t!==undefined){Object.assign(d.c,anchor(d.t));changed()}
     choose(d.c)
   }
   strip.onpointercancel=()=>{drag=null;paint()}
   strip.onkeydown=e=>{if(e.target.dataset.cue&&['Enter',' '].includes(e.key))choose(cues.find(c=>c.id===e.target.dataset.cue))}
   paint();wave();list();files();inspector();tick()
   if(typeof ResizeObserver!=='undefined'){observer=new ResizeObserver(()=>{if(root())wave()});observer.observe(strip)}
   if(soundJump){
     const j=soundJump;soundJump=null
     seek((markers.find(m=>m.id===j.id)?.start||0)+j.offset)
   }
 }
 return self

}
