import {headCompensation} from '../../src/frontend/head-pose.js'
import {fixation} from '../../src/frontend/fixation.js'
export {fixation}
import {centerShiftX,pursuitFilter} from '../../src/frontend/iris-tracking.js'

const clamp=(v,lo=0,hi=1)=>Math.max(lo,Math.min(v,hi))
const mix=(a,b,f)=>a.map((v,i)=>v+f*(b[i]-v))
const gain=(dt,tau)=>1-Math.exp(-dt/tau)
const distance=({width,height})=>(a,b)=>Math.hypot((a[0]-b[0])*width,(a[1]-b[1])*height)/Math.hypot(width,height)

// Track the residual, never hold the old gaze position. The current anchor
// becomes available on the following frame, as in the replay tracker.
export function fuse(){
  let offset,last=-Infinity,anchorTime
  return ({t,raw,iris,anchor})=>{
    if(t<=last||t-last>180)offset=null
    last=t
    const estimate=offset&&t-anchorTime<=300?
      iris.map((v,i)=>clamp(v+offset[i])):raw
    if(anchor){
      const residual=anchor.map((v,i)=>clamp(v-iris[i],-.12,.12))
      offset=offset&&t-anchorTime<=300?mix(offset,residual,gain(t-anchorTime,120)):residual
      anchorTime=t
    }
    return estimate
  }
}

// An eye-only displacement reduces confidence in head correction.
// Restore it gradually once successive estimates agree again.
export function adaptivePose(cue,calibration,viewport){
  const correct=headCompensation(cue,calibration),dist=distance(viewport)
  if(!correct)throw Error('Missing neutral pose')
  let last=-Infinity,previous,confidence=0
  return (t,point,pose)=>{
    const corrected=correct(t,point,pose),dt=t-last
    if(dt<=0||dt>180||corrected===point)confidence=0
    else{
      // Opposing eye and head rotations can preserve a fixation.
      const motion=dist(corrected,previous)
      const stable=1-clamp(motion/.052)
      confidence+=(stable-confidence)*gain(dt,stable<confidence?50:300)
    }
    previous=corrected
    last=t
    return mix(point,corrected,confidence)
  }
}

// Compare a time-based adaptive low-pass filter against live pursuit.
// Wait for confirmation of large jumps, then follow coherent motion.
export function responsive(viewport){
  const dist=distance(viewport)
  let last=-Infinity,position,previous
  return (t,point)=>{
    const dt=t-last
    if(dt<=0||dt>180)position=point
    else{
      const error=dist(position,point),spread=dist(previous,point)
      if(error>.12){
        if(spread<=error/2)position=point
      }else{
        const coherent=Math.max(0,error-spread)
        const weight=clamp(coherent/.052)
        position=mix(position,point,gain(dt,300*(1-weight)+50*weight))
      }
    }
    last=t
    previous=point
    return position
  }
}


function selectAxes(raw,estimate,axis){
  if(axis==='x')return [estimate[0],raw[1]]
  if(axis==='y')return [raw[0],estimate[1]]
  return estimate
}

export function displayStrategy({calibration,viewport,cue},{pose,fusion,center,fast,stable,poseAxis}){
  const centerFuse=fuse(),scanFuse=fuse()
  const centerFrames=fusion?cue.map(row=>({...row,
    features:selectAxes(row.features,centerFuse({...row,raw:row.features}),fusion)})):cue
  const shiftY=center?centerShiftX(centerFrames.map(({t,features})=>({t,features:[features[1]]}))):0
  const compensate=pose==='adaptive'?adaptivePose(cue,calibration,viewport):
    pose==='fixed'?headCompensation(cue,calibration):null
  if(pose==='fixed'&&!compensate)throw Error('Thiếu mẫu tư thế đầu. Hãy thử căn tâm lại.')
  const filter=stable?fixation(viewport,centerFrames):fast?responsive(viewport):pursuitFilter(viewport)
  function apply(row){
    const {t,raw}=row
    let point=fusion?selectAxes(raw,scanFuse(row),fusion):raw
    if(compensate)point=selectAxes(point,compensate(t,point,row.pose),poseAxis)
    const [x,y]=filter(t,point)
    return [x,clamp(y+shiftY)]
  }
  return {apply,liveShiftX:centerShiftX(centerFrames)}
}

export function variant(input,options){
  const {liveShiftX,apply}=displayStrategy(input,options)
  const output=input.samples.map(row=>{
    const {t,raw,added,painted}=row
    return {t,raw,added,painted,displayFiltered:apply(row)}
  })
  return {liveShiftX,samples:output,trail:options.trail}
}
