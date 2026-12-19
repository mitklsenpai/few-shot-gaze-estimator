import {calibrate} from './calibration.js'
import {predictSample,project} from './tracking.js'

// Both regressions use the same calibration targets. No test target, screen
// image or previous score is used as an input during tracking.
export function irisCalibration(points){
  const iris=calibrate(points.map(({x,y,features})=>({x,y,features:[0,0,...features.slice(2)]})),'iris-v1')
  return {...iris,center:iris.center.slice(2),scale:iris.scale.slice(2),weights:iris.weights.slice(2)}
}

const clamp=(x,a,b)=>Math.min(b,Math.max(a,x))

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
export function steadyFilter({width,height}){
  const diagonal=Math.hypot(width,height)
  const distance=(a,b)=>Math.hypot((a[0]-b[0])*width,(a[1]-b[1])*height)/diagonal
  let prev,raw,last=-Infinity,segment
  return (t,point,epoch=0)=>{
    const dt=t-last
    if(epoch!==segment||dt>180||dt<=0)prev=point
    else{
      const step=distance(point,prev),spread=distance(point,raw)
      const agreement=clamp((step-spread-.04)/.105,0,1)
      const tau=185-172*agreement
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
