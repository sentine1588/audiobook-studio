// DOM-light frontend test. Executes the shipped controller and templates against the actual local API.
// Run only with tests/ui_check.py, against the disposable project created there.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const base=process.argv[2], elements={}, listeners={}
const el=(id)=>elements[id]??=({id,innerHTML:'',dataset:{},style:{},classList:{contains(){return false},remove(){},toggle(){}},value:id==='#scope'?'All chapters':'',closest(){},remove(){},close(){},pause(){},scrollIntoView(){},getContext(){return {fillRect(){},fillText(){}}}})
// The two-chapter fixture updates individual cells and progress controls
// without serializing them back into the parent template.
el('#chapterRows').rows=[1,2].map(n=>({cells:[
 {firstElementChild:el('select-'+n)}, {}, el('state-'+n),
 {firstElementChild:el('count-'+n)}, {querySelector:q=>el('progress-'+n+q)}
]}))
Object.assign(el('#jobbox'),{
 isConnected:true, replaceChildren(){this.innerHTML=''},
 querySelector:q=>el('#jobbox '+q)
})
el('#jobbox .bar').firstElementChild=el('#jobbox .bar span')
el('#jobProgress').querySelector=q=>el('#jobProgress '+q)
const c=vm.createContext({console,URL,FormData,confirm:()=>true,localStorage:{},fetch:(p,o)=>fetch(base+p,o),setTimeout:()=>1,setInterval:()=>1,clearTimeout(){},window:{scrollTo(){},addEventListener(){}},document:{documentElement:el('html'),addEventListener:(ev,fn)=>listeners[ev]=fn,querySelector:q=>q==='#mix'?null:q==='#track'&&!el('#page').innerHTML.includes('id="track"')?null:el(q),querySelectorAll:()=>[]}})
const run=x=>vm.runInContext(x,c)
run(fs.readFileSync('frontend/editor/icons.js','utf8'))
run(fs.readFileSync('frontend/editor/sound.js','utf8'))
run(fs.readFileSync('frontend/editor/studio.js','utf8').replace('boot().catch(fail)',''))
async function test(){
 await run('refresh()');await run('go("library")')
 el('#modal').showModal=()=>{}
 await run("action('folder')")
 for(const key of ['voices','output','scripts'])assert.ok(el('#modal').innerHTML.includes('copyfolder:'+key))
 assert.match(el('#page').innerHTML,/Import existing project/)
 await run("action('existing')")
 assert.match(el('#page').innerHTML,/Generate selected/)
 async function wait(){
  for(let i=0;i<120;i++){
   await new Promise(r=>setTimeout(r,150))

   const jobs=await run("api('/api/jobs')")
   if(!['queued','running','pausing','stopping'].includes(jobs[0].state)){
    assert.equal(jobs[0].state,'complete',jobs[0].error)
    await run('refresh()');return
   }
  }throw Error('Timeout')
 }
 await wait()
 await run("action('nav:overview')")
 assert.match(el('state-1').innerHTML,/Needs review/)
 assert.match(el('state-2').innerHTML,/Needs review/)
 await run("action('chapter:1')")
 await run("action('qualityStart')")
 assert.equal(run('cid'),'002-01')
 assert.equal(run('ch'),1)
 assert.match(el('#takes').innerHTML,/transcript mismatch/)
 assert.equal(run('quality.issues.length'),2)
 await run("action('qualityNext')")
 assert.equal(run('ch'),2)
 assert.equal(run('cid'),'002-01')
 await run("action('qualityPrev')")
 assert.equal(run('ch'),1)
 await run("action('approve:'+Number(document.querySelector('#takes').innerHTML.match(/approve:(\\d+)/)[1]))")
 assert.equal(run('ch'),2)
 assert.equal(run('cid'),'002-01')
 assert.equal(run('quality.issues.length'),1)
 await run("action('qualityStop')")
 await run("action('chapter:1')")
 await run("action('partial')")
 await wait()
 const entries=['narrator','iris','rowan'].map(speaker=>({dataset:{speaker},setAttribute(k,v){this[k]=v}}))
 c.document.querySelectorAll=q=>q==='#speakerLegend li'?entries:[]
 const painted=[]
 el('#ruler').clientWidth=600
 el('#ruler').clientHeight=65
 el('#ruler').getContext=()=>({fillRect(){painted.push(this.fillStyle)},fillText(){}})
 await run("go('review')")
 assert.equal(run('marks.length'),5)
 const legend=el('#speakerLegend').innerHTML
 assert.equal(legend.match(/data-speaker=/g).length,3)
 assert.match(legend,/Narrator.*Iris.*Rowan/)
 el('#track').currentTime=0;el('#track').onseeked()
 assert.equal(entries[0]['aria-current'],'true')
 el('#track').duration=6.5;el('#track').onloadedmetadata()
 const key=Object.fromEntries([...legend.matchAll(/data-speaker="([^"]+)".*?background:(#[A-Fa-f0-9]{6})/g)].map(m=>[m[1],m[2]]))
 assert.deepEqual(painted.slice(-5),Array.from(run('marks'),m=>key[m.role]))
 el('#track').duration=6.5;el('#seek').value='0:02';await run("action('seek')");el('#track').onseeked()
 assert.equal(run('cid'),'002-01')
 assert.equal(entries[1]['aria-current'],'true')
 assert.equal(entries[0]['aria-current'],'false')
 // Work against indexed takes and real streamed WAVs. Mock only the DOM and playback clock.
 el('#sxRender audio').pause=()=>{}
 c.crypto=require('node:crypto').webcrypto
 c.cancelAnimationFrame=()=>{}
 el('#desk').querySelectorAll=()=>[]
 el('#sxWave').clientWidth=600
 el('#sxWave').getContext=()=>({scale(){},fillRect(){},fillText(){}})
 el('#sxSpeech').currentTime=0;el('#sxSpeech').paused=true;el('#sxSpeech').pause=()=>{}
 const source=await fetch(base+run("url('voice',b.voices[0].id)"))
 const form=new FormData()
 form.append('file',await source.blob(),'Door.wav')
 const fxRes=await fetch(base+'/api/books/existing/upload/sfx',{method:'POST',headers:{'x-studio':'local'},body:form})
 assert.equal(fxRes.status,200)
 const fxId=await fxRes.json()
 await run("action('placeSound')")
 assert.match(el('#desk').innerHTML,/Cue settings/)
 assert.equal(run('view'),'sound')
 assert.ok(Math.abs(el('#sxSpeech').currentTime-2)<.002)
 const command=async sx=>{const button={dataset:{sx}};await el('#desk').onclick({target:{closest:()=>button}})}
 await command('kind:sfx')
 assert.match(el('#sxFiles').innerHTML,/Door.wav/)
 await command('add:'+fxId)
 assert.ok(run('desk.dirty'))
 assert.match(el('#sxLanes').innerHTML,/Door.wav/)
 assert.match(el('#sxFields').innerHTML,/Start here/)
 await command('save')
 assert.ok(!run('desk.dirty'))
 let scheduled=[]
 c.AudioContext=class{
    currentTime=1
    resume(){} close(){}
    async decodeAudioData(){return {duration:1.5}}
    createBufferSource(){return {connect(){},start(...values){scheduled.push(values)},stop(){}}}
    createGain(){return {gain:{setValueAtTime(){},linearRampToValueAtTime(){}},connect(){}}}
 }
 c.requestAnimationFrame=()=>1
 const speech=el('#sxSpeech')
 el('#sxPlay').setAttribute=()=>{}
 speech.play=()=>{speech.paused=false;speech.onplaying()}
 speech.pause=()=>{speech.paused=true;speech.onpause()}
 await command('play')
 for(let i=0;i<50&&!scheduled.length;i++)await new Promise(r=>setTimeout(r,20))
 assert.equal(scheduled.length,1)
 assert.ok(scheduled[0][2]>1)
 await command('play')
 await command('preview')
 await wait()
 assert.equal(run("b.assets.filter(a=>a.kind==='preview').length"),1)
 assert.equal(run("b.soundtrack['1'][0].clip"),'002-01')
 const guide=await fetch(base+'/api/books/existing/listen/1',{headers:{Range:'bytes=0-60'}})
 assert.equal(guide.status,206)
 assert.equal(Buffer.from(await guide.arrayBuffer()).toString('ascii',0,4),'RIFF')
 await run("go('sound')")
 assert.match(el('#sxList').innerHTML,/Door.wav/)
 await command('select:'+run("b.soundtrack['1'][0].id"))
 await command('duplicate')
 await command('remove')
 await command('save')
 assert.equal(run("b.soundtrack['1'].length"),1)
 for(const tab of ['script','voices','pace','master','settings','generate']){
  await run("go('"+tab+"')")
   if(tab==='pace')assert.equal(el('#speakerLegend').innerHTML,legend)
  assert.ok(el('#page').innerHTML.length>180)
  assert.doesNotMatch(el('#page').innerHTML,/undefined|NaN/)
 }
 await run("action('chapter:2')")
 await run("selectClip('002-01')")
 await run("action('approve:'+Number(document.querySelector('#takes').innerHTML.match(/approve:(\\d+)/)[1]))")
 await run("action('render')");await wait()
 await run("queue('master',{chapters:chapters()})");await wait()
 await run("go('master')")
 assert.match(el('#page').innerHTML,/Audiobook.m4b/)
 const plan=JSON.parse(fs.readFileSync('examples/Night_Crossing.json','utf8'))
 const newBook=new FormData()
 newBook.append('file',new Blob([JSON.stringify(plan)],{type:'application/json'}),'sequel.json')
 newBook.append('title','Sequel')
 const target=await run('api')('/api/import',newBook)
 await run('refresh()')
 await run('openBook('+JSON.stringify(target.id)+',"voices")')
 await run("action('reuseCast')")
 assert.match(el('#modal').innerHTML,/Source book/)
 await run("previewCast('existing')")
 assert.match(el('#modal').innerHTML,/3 exact matches/)
 const sourceRev=Number(el('#modal').innerHTML.match(/name="source_rev" value="(\d+)"/)[1])
 await run("applyCast('existing',"+sourceRev+",['narrator','rowan'])")
 assert.deepEqual(Array.from(run('Object.keys(b.cast).sort()')),['narrator','rowan'])
 await run('refresh()')
 assert.deepEqual(Array.from(run('Object.keys(b.cast).sort()')),['narrator','rowan'])
 console.log('UI controller + localhost worker flow passed')
}
test().catch(e=>{console.error(e);process.exitCode=1})

