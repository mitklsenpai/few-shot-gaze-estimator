import {capture,init} from '../../src/frontend/vision.js'
import {localInference} from '../../src/frontend/local-inference.js'
import {irisTracker} from '../../src/frontend/iris-tracking.js'
import {faceSlope,headCompensation} from '../../src/frontend/head-pose.js'
import {project} from '../../src/frontend/tracking.js'

// The isolated runner receives no target positions or screen content.
export async function extract({profile,frames,centerMs,token,headPose,signals,video,onProgress}){
  const session=new AbortController()
  const {signal}=session
  try{
  const [engine]=await Promise.all([localInference('wasm',signal),init()])
  const canvas=document.createElement('canvas')
  const {width,height}=profile.camera
  Object.assign(canvas,{width,height,videoWidth:width,videoHeight:height,readyState:4})
  const context=canvas.getContext('2d',{alpha:false})
  if(!video){
    const response=await fetch('/input',{headers:{'X-Input':token}})
    if(!response.ok)throw Error('Missing recording')
    video=await response.blob()
  }
  let offset=0,prediction,correct
  const diagnostics={losses:[],skippedBusy:0}
  const tracker=stats=>irisTracker(profile.calibration,async()=>prediction,stats,signal)
  const center=tracker({}),scan=tracker(diagnostics)
  const centerFrames=[],samples=[]
  for(const frame of frames){
    onProgress?.(frame.t)
    const bitmap=await createImageBitmap(video.slice(offset,offset+frame.size,'image/jpeg'))
    offset+=frame.size
    context.drawImage(bitmap,0,0)
    bitmap.close()
    const cue=frame.t<centerMs
    const t=cue?frame.t:frame.t-centerMs
    const track=cue?center:scan
    const info={}
    let pose
    const eye=capture(canvas,info,track.needsPixels(t,0),frame.t,
      headPose||signals?(...args)=>{pose=faceSlope(...args)}:undefined)
    // Predict before submitting. The async tracker applies this anchor from
    // the next frame onwards, independently of offline inference throughput.
    if(eye?.pixels)prediction=await engine.predict(eye.pixels)
    let observation
    if(signals&&eye){
      const iris=project(eye.iris,profile.calibration.iris)
      let anchor
      if(eye.pixels){
        const [x,y,z]=prediction.vector
        if(Math.abs(z)>=.1)anchor=project([x/-z,y/-z,...eye.iris],profile.calibration)
      }
      observation={pose,iris,anchor}
    }
    const raw=track(eye,t,0,info)
    if(cue){
      if(raw)centerFrames.push({t,features:raw,pose,...observation})
    }else if(raw){
      if(headPose&&!correct){
        correct=headCompensation(centerFrames,profile.calibration)
        if(!correct)throw Error('Insufficient head pose observations in center cue')
        diagnostics.poseSamples=0
      }
      const displayInput=correct?.(t,raw,pose)
      if(displayInput&&displayInput!==raw)diagnostics.poseSamples++
      samples.push({t,raw,displayInput,added:t,painted:t,...observation})
    }
    else diagnostics.losses.push({t,reason:info.reason})
  }
  return {provider:engine.provider,centerFrames,samples,diagnostics}
  }finally{session.abort()}
}
