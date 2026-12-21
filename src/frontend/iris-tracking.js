import {calibrate} from './calibration.js'
import {predictSample,project} from './tracking.js'

// Both regressions use the same calibration targets. No test target, screen
// image or previous score is used as an input during tracking.
export function irisCalibration(points){
  const iris=calibrate(points.map(({x,y,features})=>({x,y,features:[0,0,...features.slice(2)]})),'iris-v1')
  return {...iris,center:iris.center.slice(2),scale:iris.scale.slice(2),weights:iris.weights.slice(2)}
}

const clamp=(x,a,b)=>Math.min(b,Math.max(a,x))

// Only use samples from the explicit, unscored center cue. No moving targets
// or scored samples are available to this estimator.
export function centerShiftX(frames){
  const usable=frames.filter(({t,features})=>t>=700&&t<3000&&Number.isFinite(features[0]))
  const median=values=>{
    values.sort((a,b)=>a-b)
    const mid=Math.floor(values.length/2)
    return values.length%2?values[mid]:(values[mid-1]+values[mid])/2
  }
  const first=usable.filter(r=>r.t<1850).map(r=>r.features[0])
  const second=usable.filter(r=>r.t>=1850).map(r=>r.features[0])
  if(first.length<6||second.length<6)return 0
  const a=median(first),b=median(second)
  if((a-.5)*(b-.5)<=0||Math.abs(a-b)>.06)return 0
  const xs=first.concat(second),center=median(xs)
  const shift=.5-center
  const mad=median(xs.map(x=>Math.abs(x-center)))
  if(Math.abs(shift)<.012||Math.abs(shift)>.2||mad>.04)return 0
  // Discount one robust estimate of fixation noise before correcting the screen.
  const reliable=Math.max(0,Math.abs(shift)-1.4826*mad)
  return reliable===0?0:Math.sign(shift)*Math.min(reliable,.12)
}

export function alignLivePoint(point,shift){
  return shift?[clamp(point[0]+shift,0,1),point[1]]:point
}

// Update a bounded, slow offset from a matched pair of observations. Never
// replace the latest position with a late prediction from an earlier frame.
export function irisTracker(calibration,predict,diagnostics,signal){
  const resetStats=()=>{diagnostics.anchors={sent:0,used:0,discarded:0}}
  resetStats()
  let busy=false,submitted=-Infinity,last=-Infinity,epoch,generation=0,offset=[0,0],failure
  function track(eye,t,segment,info){
    signal.throwIfAborted()
    if(failure)throw failure
    if(segment!==epoch||t-last>180||!eye){
      generation++
      epoch=segment
      offset=[0,0]
      submitted=-Infinity
    }
    if(!eye)return
    last=t
    const pos=project(eye.iris,calibration.iris)
    if(track.needsPixels(t,segment)){
      // Late predictions belong to the phase that requested them.
      const stats=diagnostics.anchors
      submitted=t
      stats.sent++
      busy=true
      const ticket=generation,start=performance.now(),timing={}
      predictSample(eye,predict,timing).then(features=>{
        if(signal.aborted)return
        if(!features||generation!==ticket||performance.now()-start>600){stats.discarded++;return}
        const anchor=project(features,calibration)
        offset=offset.map((prior,i)=>prior+.25*(clamp(anchor[i]-pos[i],-.12,.12)-prior))
        stats.used++
        Object.assign(info,timing)
      }).catch(e=>{failure=e}).finally(()=>{busy=false})
    }
    return pos.map((x,i)=>clamp(x+offset[i],0,1))
  }
  track.needsPixels=(t,segment)=>!busy&&(segment!==epoch||t-submitted>=120)
  track.resetStats=resetStats
  return track
}

// Confirm extreme jumps. Follow clear medium steps faster than fixations.
// Use the capture clock, never the display refresh rate, for smoothing.
export function steadyFilter({width,height},adaptive=false){
  const diagonal=Math.hypot(width,height)
  const distance=(a,b)=>Math.hypot((a[0]-b[0])*width,(a[1]-b[1])*height)/diagonal
  let prev,raw,last=-Infinity,segment,noise=0
  return (t,point,epoch=0)=>{
    const dt=t-last
    if(epoch!==segment||dt>180||dt<=0){
      prev=point
      noise=0
    }
    else{
      const step=distance(point,prev),spread=distance(point,raw)
      // For a large live jump require two observations closer to each
      // other than to the old fixation. Leave the scoring filter untouched.
      if(adaptive&&step>.12){
        if(spread<=step/2)prev=point
        raw=point
        last=t
        return prev
      }
      const agreement=clamp((step-spread-.04)/.105,0,1)
      // Smooth inconsistent steps on the live overlay only. A confirmed
      // saccade still takes the fast path even when recent samples were noisy.
      if(adaptive){
        const unstable=clamp((spread-.02)/.02,0,1)*(1-agreement)
        noise+=(1-Math.exp(-dt/300))*(unstable-noise)
      }
      const tau=185-172*agreement+Math.min(150,noise*900)*(1-agreement)
      const alpha=1-Math.exp(-dt/tau)
      const jump=.97*clamp((step-.2)/.14,0,1)**2
      const gain=step>.55&&spread>.55 ? .01 : Math.max(alpha,jump)
      prev=prev.map((v,i)=>v+gain*(point[i]-v))
    }
    raw=point
    last=t
    segment=epoch
    return prev
  }
}

// Display only. Keep the original steady estimate independent of prediction.
export function pursuitFilter(viewport){
  const {width,height}=viewport
  const diagonal=Math.hypot(width,height)
  const length=(x,y)=>Math.hypot(x*width,y*height)/diagonal
  const steady=steadyFilter(viewport,true)
  let slow,velocity,output,last=-Infinity,segment
  return (t,point,epoch=0)=>{
    const pos=steady(t,point,epoch)
    const dt=t-last
    const reset=epoch!==segment||dt>180||dt<=0
    last=t
    segment=epoch
    // Never extrapolate a jump, an isolated extreme reading or a tracking gap.
    if(reset||length(pos[0]-slow[0],pos[1]-slow[1])>.12||
      length(point[0]-pos[0],point[1]-pos[1])>.55){
      slow=output=pos
      velocity=[0,0]
      return pos
    }
    // Smooth the vector before taking its magnitude so reversals cancel.
    const gain=1-Math.exp(-dt/100)
    const delta=pos.map((v,i)=>v-slow[i])
    slow=slow.map((v,i)=>v+gain*delta[i])
    velocity=velocity.map((v,i)=>v+gain*(delta[i]*gain/dt-v))
    const speed=length(...velocity) // screen diagonals per millisecond
    const confidence=clamp((speed*1000-.018)/.045,0,1)
    // Limit lead to 180 ms and 1.6% of the diagonal. Dampen frame jitter.
    const lead=speed>0?Math.min(180,.016/speed)*confidence:0
    const retain=Math.exp(-dt/50)
    output=pos.map((v,i)=>clamp(retain*output[i]+(1-retain)*(v+lead*velocity[i]),0,1))
    return output
  }
}
