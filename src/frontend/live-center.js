import {centerShiftX,irisTracker} from './iris-tracking.js'
import {collect} from './tracking.js'
import {capture} from './vision.js'
import {faceSlope} from './head-pose.js'

// A separate tracker keeps calibration samples out of the session and its filter.
export async function measureCenter(video,signal,calibration,predict,pose=false){
  const track=irisTracker(calibration,predict,{},signal)
  const start=performance.now()
  const clock={epoch:0,elapsed:()=>performance.now()-start}
  const frames=await collect({video,signal,clock,ms:3000,local:true,
    sample:(info,t)=>track(capture(video,info,track.needsPixels(t,0),undefined,
      pose?(...args)=>{info.pose=faceSlope(...args)}:undefined),t,0,info)})
  signal.throwIfAborted()
  return {shift:centerShiftX(frames),cue:frames.map(({t,features,info})=>({t,features,pose:info.pose}))}
}

export async function measureCenterX(...args){
  return (await measureCenter(...args)).shift
}
