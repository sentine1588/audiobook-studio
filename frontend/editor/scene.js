// Original procedural, print-textured landscape. Draw once per page load.
function landscape(){
 const c=document.createElement('canvas'),W=c.width=2100,H=c.height=540,g=c.getContext('2d')
 let seed=7129;function rand(){seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296}
 function gradient(x,y,u,v,stops){let a=g.createLinearGradient(x,y,u,v);stops.forEach(([t,color])=>a.addColorStop(t,color));return a}
 function dot(x,y,r,color){g.fillStyle=color;g.beginPath();g.arc(x,y,r,0,Math.PI*2);g.fill()}
 g.fillStyle=gradient(0,0,0,H,[[0,'#071626'],[.27,'#145163'],[.53,'#6fbbbd'],[.73,'#f8d699'],[1,'#091925']]);g.fillRect(0,0,W,H)
 let glow=g.createRadialGradient(1610,265,0,1610,265,610)
 glow.addColorStop(0,'#ffdf9dcb');glow.addColorStop(.4,'#93f7dd55');glow.addColorStop(1,'#4dc2cc00')
 g.fillStyle=glow;g.fillRect(0,0,W,H)
 for(let i=0;i<980;i++){let x=rand()*W,y=rand()*H*.53;dot(x,y,rand()**4*1.6+.35,'rgba(225,255,245,'+rand()*(1-y/310)+')')}
 g.save();g.beginPath();g.arc(1610,230,139,0,Math.PI*2);g.clip()
 g.fillStyle=gradient(1550,100,1680,360,[[0,'#fff7d2'],[.55,'#ffdfa7'],[1,'#e99e6e']]);g.fillRect(1400,0,400,420)
 for(let i=0;i<600;i++){g.fillStyle=i%2?'#cb835213':'#fffdd319';g.fillRect(1450+rand()*290,rand()*380,rand()*120,rand()*4)}
 g.restore()
 for(let i=0;i<110;i++){g.fillStyle=i%2?'#ffffca1a':'#42858128';g.fillRect(750+rand()*1400,185+rand()*142,rand()*240,rand()*3)}
 function pine(x,y,h,color){
  g.fillStyle=color;g.fillRect(x-h*.008,y-h,h*.016,h)
  for(let j=0;j<13;j++){let t=j/13,z=y-h*(1-t),w=(.023+.13*t)*h*(.65+.5*rand())
    g.beginPath();g.moveTo(x,z-h*.08);g.lineTo(x-w,z+h*.19);g.lineTo(x+.2*w,z+h*.13);g.lineTo(x+w,z+h*.165);g.fill()}
 }
 for(let i=0;i<7;i++){
  let colors=['#5c9693','#447e80','#286876','#185363','#103d50','#092936','#061923'],color=colors[i]
  let arr=[],a=0
  for(let x=0;x<W;x++){
   a=(a+(rand()-.5)*4)*.984
   let y=296+i*37-(Math.abs(x-1590)/530)*(185+i*6)+Math.sin(x/(81+i*4)+i*37)*38+Math.sin(x/36+i)*12+a+Math.sin(x/12+i)*4
   arr.push(y);g.fillStyle=color;g.fillRect(x,y,1,H-y)
  }
  if(i>=2)for(let x=0;x<W;x+=1+rand()*i*2)pine(x,arr[Math.floor(x)]+5,(.5+rand()**3)*((i-1)**2*2.7),color)
  if(i===5)for(let j=0;j<22;j++){let x=Math.floor(1890+rand()*205);pine(x,arr[x]+62,80+rand()*145,color)}
 }
 let pixels=g.getImageData(0,0,W,H),v=pixels.data
 for(let i=0;i<v.length;i+=4){let k=(rand()-.5)*15;v[i]+=k;v[i+1]+=k;v[i+2]+=k}
 g.putImageData(pixels,0,0)
 g.fillStyle=gradient(0,0,W,0,[[0,'#12222c'],[.31,'#12222cfa'],[.49,'#12222cce'],[.69,'#12222c11'],[1,'#12222c00']]);g.fillRect(0,0,W,H)
 document.documentElement.style.setProperty('--scene','url('+c.toDataURL('image/jpeg',.93)+')')
}
landscape()
