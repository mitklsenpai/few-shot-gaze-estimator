// Reference for the rolling sample window and density palette:
// https://app.gazerecorder.com/Study/heatmapLive.js?v=1.2
// Accumulate a Gaussian for each observation before applying any color.
export const hotMs=1000
export const replayWindow={lifetime:1200,hotMs}
export const liveWindow={lifetime:300,hotMs:250,recover:1400,jump:.12}
const palette=new Uint8ClampedArray(256*4)
const stops=[[0,0,70,255,0],[.12,0,94,255,88],[.28,0,172,255,139],
  [.48,0,239,126,173],[.66,180,255,0,196],[.78,255,225,0,212],
  [.89,255,101,0,229],[1,255,12,0,240]]
for(let i=0;i<256;i++){
  const t=i/255,j=stops.findIndex(s=>s[0]>=t)
  const a=stops[Math.max(0,j-1)],b=stops[j]
  const f=j?(t-a[0])/(b[0]-a[0]):0
  for(let k=0;k<4;k++)palette[4*i+k]=a[k+1]+(b[k+1]-a[k+1])*f
}

// Work on a reduced grid. A separable Gaussian needs only two short
// vectors of exponentials per sample, even for a large full-screen glow.
export function gaussianField(width,height){
  const data=new Float32Array(width*height)
  const sigma=Math.max(3,Math.min(17,width*.023))
  const radius=Math.ceil(3.5*sigma)
  const factor=-.5/(sigma*sigma)
  const row=new Float32Array(width)
  function stamp(u,v,weight){
    const x=u*(width-1),y=v*(height-1)
    const x0=Math.max(0,Math.ceil(x-radius)),x1=Math.min(width-1,Math.floor(x+radius))
    const y0=Math.max(0,Math.ceil(y-radius)),y1=Math.min(height-1,Math.floor(y+radius))
    for(let i=x0;i<=x1;i++)row[i]=Math.exp(factor*(i-x)**2)
    for(let j=y0;j<=y1;j++){
      const strength=weight*Math.exp(factor*(j-y)**2)
      const offset=j*width
      for(let i=x0;i<=x1;i++)data[offset+i]+=strength*row[i]
    }
  }
  function colorize(rgba,limit){
    const scale=255/limit
    for(let i=0;i<data.length;i++){
      const value=Math.min(255,Math.round(data[i]*scale))
      const p=i*4,k=value*4
      rgba[p]=palette[k]
      rgba[p+1]=palette[k+1]
      rgba[p+2]=palette[k+2]
      rgba[p+3]=palette[k+3]
    }
  }
  return {data,stamp,colorize}
}

// Use the capture interval as weight. Never assign a long gap or the
// flight between distant fixations to the newly observed location.
function mass(prev,t,x,y,w,h){
  if(!prev)return 48
  const dt=t-prev[0]
  if(dt<=0)return 0
  if(dt>450||Math.hypot((x-prev[1])*w,(y-prev[2])*h)>.052*Math.hypot(w,h))return 48
  return dt
}

export function rollingHeat(width,height,{lifetime,hotMs,recover=0,jump=0,spatial=false}=replayWindow){
  // Normalize by the integral of the decay curve rather than counting frames.
  const hotMass=hotMs*(1-(hotMs/lifetime)**2/3)
  const field=gaussianField(width,height)
  const samples=[]
  const jumpDistance=jump*Math.hypot(width,height)
  const spread=2*Math.max(3,Math.min(17,width*.023))
  const distance=(a,b)=>Math.hypot((a.x-b.x)*width,(a.y-b.y)*height)
  let previous,recentLoss=-Infinity
  function windowAt(now){
    if(!recover)return lifetime
    // After a tracking gap use the longer window, then taper back over
    // the same interval. Abruptly dropping half the trail shifts its center.
    const blend=Math.min(1,Math.max(0,2-(now-recentLoss)/recover))
    return lifetime+(replayWindow.lifetime-lifetime)*blend
  }
  function add([x,y],t,now=t){
    const cutoff=now-windowAt(now)
    while(samples.length&&samples[0].now<=cutoff)samples.shift()
    const gap=recover&&previous&&t-previous[0]>180
    if(gap)recentLoss=now
    // Missing time isn't a fixation at the first position after a blink.
    const weight=mass(gap?null:previous,t,x,y,width,height)
    if(!weight)return
    const current={x,y,now,weight}
    // Retire the old trail only when a second sample confirms a distant
    // landing. Keep both observations at the new fixation.
    if(jump&&!gap&&samples.length>=2){
      const before=samples.at(-2),landing=samples.at(-1)
      const step=distance(before,landing)
      if(step>jumpDistance&&distance(landing,current)<step/2)samples.splice(0,samples.length-1)
    }
    previous=[t,x,y]
    samples.push(current)
  }
  function render(now,rgba){
    const windowMs=windowAt(now)
    while(samples.length&&now-samples[0].now>=windowMs)samples.shift()
    field.data.fill(0)
    if(!samples.length){previous=null;return false}
    for(const s of samples){
      const age=Math.max(0,now-s.now)
      // Soften the entrance of new heat without moving earlier samples.
      const fadeIn=1-.55*Math.exp(-age/19)
      const proximity=spatial?1/(1+(distance(s,samples.at(-1))/spread)**2):1
      field.stamp(s.x,s.y,s.weight*Math.max(0,1-(age/windowMs)**2)*fadeIn*proximity)
    }
    if(rgba)field.colorize(rgba,hotMass*(windowMs/lifetime))
    return true
  }
  return {add,render,data:field.data}
}

export function heatLayer(canvas,w,h,profile=replayWindow){
  canvas.width=Math.ceil(w/4)
  canvas.height=Math.ceil(h/4)
  const ctx=canvas.getContext('2d')
  const pixels=ctx.createImageData(canvas.width,canvas.height)
  const heat=rollingHeat(canvas.width,canvas.height,profile)
  return {add:heat.add,draw(now){
    if(!heat.render(now,pixels.data))return false
    ctx.putImageData(pixels,0,0)
    return true
  }}
}

export function sessionHeat(canvas,w,h,samples){
  canvas.width=Math.ceil(w/4)
  canvas.height=Math.ceil(h/4)
  const ctx=canvas.getContext('2d')
  const pixels=ctx.createImageData(canvas.width,canvas.height)
  const field=gaussianField(canvas.width,canvas.height)
  for(let i=0;i<samples.length;i++){
    const [t,x,y]=samples[i]
    field.stamp(x,y,mass(samples[i-1],t,x,y,w,h))
  }
  field.colorize(pixels.data,hotMs)
  ctx.putImageData(pixels,0,0)
}

export function liveHeatmap(canvas,profile=liveWindow){
  let frame=0,layer
  const callbacks=[]
  function clear(){
    cancelAnimationFrame(frame)
    frame=0
    layer=null
    callbacks.length=0
    canvas.hidden=true
    canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height)
  }
  function paint(now){
    if(!layer.draw(now))return clear()
    canvas.hidden=false
    const painted=performance.now()
    for(const callback of callbacks)callback(painted)
    callbacks.length=0
    frame=requestAnimationFrame(paint)
  }
  function add(point,callback,t=performance.now()){
    if(!layer){
      layer=heatLayer(canvas,innerWidth,innerHeight,profile)
      frame=requestAnimationFrame(paint)
    }
    layer.add(point,t,performance.now())
    if(callback)callbacks.push(callback)
  }
  return {add,clear}
}
