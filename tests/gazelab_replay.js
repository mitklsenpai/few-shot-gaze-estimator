// Browser-side benchmark only. The pre-change collector starts an async request,
// sleeps 80 ms after synchronous capture and allows three outstanding requests.
async function baseline({clock,ms,sample,onFrame}){
  const frames=[],pending=new Set()
  while(clock.elapsed()<ms){
    if(pending.size>=3){await Promise.race(pending);continue}
    const t=Math.floor(clock.elapsed()),start=performance.now(),info={}
    const job=sample(info).then(features=>{
      if(!features)throw Error('Unexpected invalid vector')
      const record={t,features,info}
      frames.push(record)
      if(clock.elapsed()<ms)onFrame(record,start)
      info.outputMs=performance.now()-start
    }).finally(()=>pending.delete(job))
    pending.add(job)
    await new Promise(resolve=>setTimeout(resolve,80))
  }
  await Promise.all(pending)
  return frames.sort((a,b)=>a.t-b.t)
}

function fixedFilter(){
  let prev
  return (t,point)=>prev=prev?point.map((v,i)=>.55*v+.45*prev[i]):point
}

export async function replay({base,pairs,calibration,viewport,runs,targets,sequence}){
  const {collect,project,adaptiveFilter,predictSample}=await import('./tracking.js')
  const {predictionChannel}=await import('./prediction.js')
  const {liveHeatmap}=await import('./live-heatmap.js')
  const {evaluateTargets}=await import('./targets.js')
  const pixels=pairs.map(s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)))
  const video=document.querySelector('video')
  video.srcObject=await navigator.mediaDevices.getUserMedia({video:{frameRate:30},audio:false})
  await video.play()
  const fps=video.srcObject.getVideoTracks()[0].getSettings().frameRate
  const controller=new AbortController(),{signal}=controller
  const predict=predictionChannel(base,signal,()=>{throw Error('Expected an open WebSocket')})
  await new Promise(resolve=>setTimeout(resolve,1500))
  for(const p of pixels.slice(0,10))await predict(p)
  const ms=targets.length*1000,results=[]
  for(const mode of runs){
    const before=mode==='before'
    const filter=before?fixedFilter():adaptiveFilter(viewport)
    const overlay=liveHeatmap(document.querySelector('canvas'),before?1200:250)
    const diagnostics={skippedBusy:0,losses:[]}
    const origin=performance.now()
    const clock={elapsed:()=>performance.now()-origin}
    function sample(info){
      const index=sequence[Math.min(sequence.length-1,Math.floor(clock.elapsed()*30/1000))]
      info.index=index
      return predictSample({pixels:pixels[index],iris:[0,0]},predict,info)
    }
    function onFrame(record,start){
      const pos=filter(record.t,project(record.features,calibration))
      overlay.add(pos,painted=>{record.info.paintMs=painted-start})
    }
    const frames=await (before?baseline:collect)({clock,video,ms,sample,onFrame,signal,diagnostics})
    overlay.clear()
    const ordered=before?fixedFilter():adaptiveFilter(viewport)
    const samples=frames.map(({t,features})=>[t,...ordered(t,project(features,calibration))])
    const score=evaluateTargets(structuredClone(targets),samples,viewport,ms)
    results.push({mode,ms,score,diagnostics,samples,timing:frames.map(f=>f.info)})
  }
  controller.abort()
  video.srcObject.getTracks().forEach(track=>track.stop())
  return {fps,results}
}

// Same exact inputs, separately from wall-clock scheduling. No camera or
// network timing is inferred here. Repeat a triplet at 30 Hz for each dwell.
export async function paired({features,calibration,viewport,targets,sequence}){
  const {project,adaptiveFilter}=await import('./tracking.js')
  const {evaluateTargets}=await import('./targets.js')
  const raw=features.map(f=>project(f,calibration))
  const ms=targets.length*1000
  return ['before','after'].map(mode=>{
    const filter=mode==='before'?fixedFilter():adaptiveFilter(viewport)
    const samples=Array.from({length:targets.length*30},(_,i)=>{
      const t=i*1000/30
      return [t,...filter(t,raw[sequence[i]])]
    })
    const score=evaluateTargets(structuredClone(targets),samples,viewport,ms)
    return {mode,ms,samples,score}
  })
}

// No resampling here. Each recorded group has three readings, at least 120 ms
// apart. Reset both filters between groups because intervening video is missing.
export async function triplets({features,calibration,viewport,targets}){
  const {project,adaptiveFilter}=await import('./tracking.js')
  const {evaluateTargets}=await import('./targets.js')
  const ms=targets.length*1000
  return ['before','after'].map(mode=>{
    const make=()=>mode==='before'?fixedFilter():adaptiveFilter(viewport)
    let filter
    const samples=features.map((f,i)=>{
      if(i%3===0)filter=make()
      const t=Math.floor(i/3)*1000+650+120*(i%3)
      return [t,...filter(t,project(f,calibration))]
    })
    const score=evaluateTargets(structuredClone(targets),samples,viewport,ms)
    const steps=[]
    for(const hz of [12,20,30]){
      for(const shift of [.05,.10,.20,.35]){
        const step=make()
        const distance=shift*Math.hypot(viewport.width,viewport.height)/viewport.width
        step(0,[.2,.5])
        for(let i=1;i<=hz*2;i++){
          const point=step(i*1000/hz,[.2+distance,.5])
          if(point[0]>=.2+.95*distance){
            steps.push({hz,shift,msFromFirstNewSample:(i-1)*1000/hz})
            break
          }
        }
      }
    }
    return {mode,ms,samples,score,steps}
  })
}
