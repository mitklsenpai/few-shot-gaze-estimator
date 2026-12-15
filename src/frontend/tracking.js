// Calibrated screen position before temporal filtering. Keep calibration unchanged.
export function project(features,{center,scale,weights,offset}){
  return offset.map((b,j)=>{
    const value=features.reduce((sum,v,i)=>sum+(v-center[i])/scale[i]*weights[i][j],b)
    return Math.min(1,Math.max(0,value))
  })
}

// Residual in fractions of the screen diagonal. Smooth small fluctuations but
// let a large jump move immediately, even if the last frame was very recent.
export function adaptiveFilter({width,height}){
  const diagonal=Math.hypot(width,height)
  let previous,lastRaw,older,last=-Infinity,segment
  const distance=(a,b)=>Math.hypot((a[0]-b[0])*width,(a[1]-b[1])*height)/diagonal
  const ramp=(v,low,range)=>Math.min(1,Math.max(0,(v-low)/range))
  return (t,point,epoch=0)=>{
    const dt=t-last
    if(previous&&segment===epoch&&dt>0&&dt<=250){
      const displacement=distance(point,previous)
      // Large jumps pass immediately. Two agreeing readings confirm a
      // medium jump. For short steps require a tight cluster of three.
      const spread=distance(point,lastRaw)
      const confirmed=displacement-spread
      const cluster=older?Math.max(spread,distance(point,older)):Infinity
      const shortStep=ramp(displacement,.012,.01)*(1-ramp(displacement,.08,.055))
      const movement=Math.max(ramp(displacement,.22,.12),ramp(confirmed,.085,.095),
        shortStep*(1-ramp(cluster,.008,.016)))
      const slow=Math.min(.38,1-Math.exp(-dt/160))
      const alpha=slow+(.97-slow)*movement*movement
      previous=point.map((v,i)=>previous[i]+alpha*(v-previous[i]))
      older=lastRaw
    }else{
      previous=point
      older=undefined
    }
    lastRaw=point
    last=t
    segment=epoch
    return previous
  }
}

export async function predictSample(eye,predict,info){
  if(!eye)return
  const sent=performance.now()
  const {vector:[x,y,z],inference_ms}=await predict(eye.pixels)
  info.requestMs=performance.now()-sent
  if(Number.isFinite(inference_ms)){
    info.inferenceMs=inference_ms
    // Also includes server queueing, serialization and browser scheduling.
    info.overheadMs=Math.max(0,info.requestMs-inference_ms)
  }
  if(Math.abs(z)<.1){info.reason='invalid_vector';return}
  return [x/-z,y/-z,...eye.iris]
}

// A busy slot never owns a queued camera frame. When capacity returns, the
// next callback reads the current video. The watchdog also handles stalled video.
export function collect({video,signal,clock,ms,sample,limit=Infinity,onFrame,diagnostics,local=false}){
  return new Promise((resolve,reject)=>{
    const frames=[]
    const native=typeof video.requestVideoFrameCallback==='function'
    let handle,watchdog,lastFrame,waitingEpoch,closed=false,pending=0,capacity=1,waiting=false
    const overhead=[]
    function cleanup(){
      closed=true
      clearInterval(watchdog)
      if(native)video.cancelVideoFrameCallback(handle)
      else cancelAnimationFrame(handle)
      signal.removeEventListener('abort',abort)
    }
    function fail(error){
      if(closed)return
      cleanup()
      reject(error)
    }
    function abort(){fail(signal.reason)}
    function finished(){
      if(closed)return true
      if(!clock.done&&clock.elapsed()<ms&&frames.length<limit)return false
      clock.done=true
      if(!pending){
        cleanup()
        resolve(frames.sort((a,b)=>a.t-b.t))
      }
      return true
    }
    function schedule(){
      handle=native?video.requestVideoFrameCallback(next):requestAnimationFrame(next)
    }
    function next(now,meta){
      if(finished())return
      schedule()
      if(clock.paused){waiting=false;return}
      const id=meta?.mediaTime??(video.getVideoPlaybackQuality?.().totalVideoFrames||video.currentTime)
      if(id===lastFrame)return
      lastFrame=id
      if(waiting&&diagnostics)diagnostics.skippedBusy++
      waiting=true
      waitingEpoch=clock.epoch
      dispatch()
    }
    function dispatch(){
      if(!waiting||pending>=capacity||frames.length+pending>=limit)return
      waiting=false
      if(clock.paused||waitingEpoch!==clock.epoch)return
      const t=Math.floor(clock.elapsed()),epoch=clock.epoch
      const start=performance.now(),info={}
      pending++
      async function run(){
        const features=await sample(info,t)
        if(closed)return
        if(!features){
          diagnostics?.losses.push([t,info.reason??'unknown'])
          return
        }
        // The WebSocket server runs inference sequentially. Only overlap
        // requests when a persistent transport delay would leave it idle.
        overhead.push(info.overheadMs??info.requestMs)
        if(overhead.length>12)overhead.shift()
        const floor=Math.min(...overhead)
        capacity=local?1:floor>65?3:floor>20?2:1
        const record={t,features,epoch,info}
        frames.push(record)
        if(!clock.paused&&epoch===clock.epoch&&!clock.done&&clock.elapsed()<ms)onFrame?.(record,start)
        info.outputMs=performance.now()-start
      }
      run().catch(fail).finally(()=>{
        pending--
        if(!finished())dispatch()
      })
    }
    if(signal.aborted){abort();return}
    signal.addEventListener('abort',abort,{once:true})
    watchdog=setInterval(finished,50)
    schedule()
  })
}
