// Use the camera clock for both phases. Omit the gap between center and scan.
export function startRecording(video,signal){
  const canvas=document.createElement('canvas')
  canvas.width=video.videoWidth
  canvas.height=video.videoHeight
  const ctx=canvas.getContext('2d',{alpha:false})
  const frames=[],parts=[]
  const start=performance.now()
  let scan=Infinity,handle,busy=0,bytes=0,skipped=0,previous,error
  function stop(){
    video.cancelVideoFrameCallback(handle)
    signal.removeEventListener('abort',stop)
  }
  function capture(now,meta){
    handle=video.requestVideoFrameCallback(capture)
    const at=meta.captureTime??now
    const t=at<scan?at-start:3000+at-scan
    if(t<0||t>=45000||(at<scan&&t>=3000))return
    if(previous)skipped+=Math.max(0,meta.presentedFrames-previous-1)
    previous=meta.presentedFrames
    if(busy>=4||t<=frames.at(-1)?.t){skipped++;return}
    ctx.drawImage(video,0,0)
    const frame={t,mediaTime:meta.mediaTime}
    frames.push(frame)
    busy++
    parts.push(new Promise(resolve=>canvas.toBlob(blob=>{
      busy--
      frame.size=blob?.size??0
      bytes+=frame.size
      if(!blob||bytes>590000000){
        error=Error('Không đủ dung lượng ghi video.')
        stop()
      }
      resolve(blob)
    },'image/jpeg',.93)))
  }
  signal.throwIfAborted()
  signal.addEventListener('abort',stop,{once:true})
  handle=video.requestVideoFrameCallback(capture)
  return {
    beginScan(time){
      scan=time
      previous=undefined
    },
    async finish(targets){
      stop()
      const images=await Promise.all(parts)
      signal.throwIfAborted()
      if(error)throw error
      if(!frames.length||frames[0].t>=1000||frames.at(-1).t<=44000)
        throw Error('Camera bị gián đoạn.')
      return {video:new Blob(images,{type:'video/x-motion-jpeg'}),metadata:{frames,targets,skipped}}
    }
  }
}
