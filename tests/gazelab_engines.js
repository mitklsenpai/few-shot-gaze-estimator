import {collect,project,adaptiveFilter,predictSample} from './tracking.js'
import {predictionChannel} from './prediction.js'
import {localInference} from './local-inference.js'
import {liveHeatmap} from './live-heatmap.js'
import {evaluateTargets} from './targets.js'

// The inputs are pre-cropped. Drive the production collector with a virtual
// camera clock instead of depending on an unrelated test camera's lifetime.
function virtualCamera(clock,fps){
  const period=1000/fps
  let next=0
  return {
    requestVideoFrameCallback(cb){
      return setTimeout(()=>{
        const frame=Math.max(next,Math.floor(clock.elapsed()/period))
        next=frame+1
        cb(performance.now(),{mediaTime:frame/fps})
      },Math.max(0,Math.ceil(next*period-clock.elapsed())))
    },
    cancelVideoFrameCallback:id=>clearTimeout(id)
  }
}

export async function compare({pairs,targets,calibration,viewport,sequence,features,vectors}){
  const fps=30
  const pixels=pairs.map(p=>Uint8Array.from(atob(p),c=>c.charCodeAt(0)))
  const providers=['backend','webgpu','wasm'],intervals=[400,300,200]
  const engines={},details={},runs=[]
  const controller=new AbortController()
  const {signal}=controller
  try{
    for(const name of providers.slice(1)){
      const start=performance.now()
      const {predict,...meta}=await localInference(name,signal)
      if(meta.provider!==name)throw Error('Unexpected provider')
      details[name]={...meta,initMs:performance.now()-start}
      engines[name]=predict
    }
    // Rotate order between blocks. Every engine sees the same 50 labelled
    // targets at each interval. Only the capture schedule is engine dependent.
    for(let block=0;block<3;block++){
      const first=Math.floor(targets.length*block/3),end=Math.floor(targets.length*(block+1)/3)
      for(let i=0;i<3;i++){
        const name=providers[(i+block)%3]
        const connection=new AbortController()
        if(name==='backend'){
          engines.backend=predictionChannel(location.origin,connection.signal,()=>{throw Error('WebSocket unavailable')})
          await new Promise(resolve=>setTimeout(resolve,600))
        }
        const predict=engines[name]
        for(let j=0;j<5;j++)await predict(pixels[j])
        for(let k=0;k<3;k++){
          const interval=intervals[(k+block)%3]
          const dots=targets.slice(first,end).map((d,j)=>({...d,startMs:j*interval}))
          const ms=dots.length*interval
          const overlay=liveHeatmap(document.querySelector('canvas'))
          const diagnostics={skippedBusy:0,losses:[]}
          const filter=adaptiveFilter(viewport)
          const clock={elapsed:()=>performance.now()-origin}
          function sample(info,t){
            const target=first+Math.floor(t/interval)
            const index=sequence[30*target+Math.floor(t%interval*30/1000)]
            return predictSample({pixels:pixels[index],iris:[0,0]},predict,info)
          }
          function onFrame({t,features,info},start){
            overlay.add(filter(t,project(features,calibration)),at=>{info.paintMs=at-start})
          }
          const origin=performance.now()
          const video=virtualCamera(clock,fps)
          const frames=await collect({video,signal,clock,ms,sample,onFrame,diagnostics,local:name!=='backend'})
          overlay.clear()
          if(!frames.length||diagnostics.losses.length)throw Error('Missing or invalid eye crops')
          const ordered=adaptiveFilter(viewport)
          const samples=frames.map(({t,features})=>[t,...ordered(t,project(features,calibration))])
          const score=evaluateTargets(dots,samples,viewport,ms)
          const ideal=samples.map(([t])=>{
            const dot=dots[Math.floor(t/interval)]
            return [t,dot.x,dot.y]
          })
          const possible=evaluateTargets(structuredClone(dots),ideal,viewport,ms).hits
          runs.push({block,first,name,interval,ms,samples,timing:frames.map(r=>r.info),score,possible,
            skipped:diagnostics.skippedBusy})
          console.log(name,block,interval,samples.length,score.hits,possible,frames.filter(f=>f.info.paintMs).length)
        }
        connection.abort()
      }
    }
    // Verify on each unique image, without frame dropping or repeated inputs.
    for(const name of providers.slice(1)){
      let maxVectorDiff=0,maxPixelDiff=0
      const positions=[]
      for(const [i,p] of pixels.entries()){
        const {vector}=await engines[name](p)
        const reference=vectors[i]
        maxVectorDiff=Math.max(maxVectorDiff,...vector.map((n,j)=>Math.abs(n-reference[j])))
        const [x,y,z]=vector
        const a=project([x/-z,y/-z,0,0],calibration),b=project(features[i],calibration)
        positions.push(a)
        maxPixelDiff=Math.max(maxPixelDiff,Math.hypot((a[0]-b[0])*viewport.width,(a[1]-b[1])*viewport.height))
      }
      Object.assign(details[name],{maxVectorDiff,maxPixelDiff,positions})
    }
    details.backend={positions:features.map(f=>project(f,calibration))}
    return {fps,details,runs}
  }finally{
    controller.abort()
  }
}
