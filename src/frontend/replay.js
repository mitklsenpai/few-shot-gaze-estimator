import {Output,WebMOutputFormat,BufferTarget,CanvasSource} from 'mediabunny'
import {background} from './targets.js'
import {heatLayer} from './live-heatmap.js'

// Reconstruct a seekable video from the saved timeline, without recording a webcam.
export async function encodeReplay(session,signal,progress){
  const {targets,samples,viewport,seconds}=session
  const scale=Math.min(1,1280/viewport.width,900/viewport.height)
  const surface=document.createElement('canvas')
  const w=surface.width=Math.round(viewport.width*scale/2)*2
  const h=surface.height=Math.round(viewport.height*scale/2)*2
  const ctx=surface.getContext('2d',{alpha:false})
  const output=new Output({format:new WebMOutputFormat(),target:new BufferTarget()})
  const source=new CanvasSource(surface,{codec:'vp8',bitrate:1800000})
  const fps=30
  const layer=document.createElement('canvas')
  const heat=heatLayer(layer,w,h)
  output.addVideoTrack(source,{frameRate:fps})
  await output.start()
  let targetIndex=0,nextSample=0
  try{
    for(let frame=0;frame<Math.ceil(seconds*fps);frame++){
      signal.throwIfAborted()
      const t=frame*1000/fps
      while(targets[targetIndex+1]?.startMs<=t)targetIndex++
      while(nextSample<samples.length&&samples[nextSample][0]<=t){
        const [time,x,y]=samples[nextSample++]
        heat.add([x,y],time)
      }
      ctx.fillStyle=background
      ctx.fillRect(0,0,w,h)
      if(heat.draw(t))ctx.drawImage(layer,0,0,w,h)
      const target=targets[targetIndex]
      ctx.shadowBlur=18*scale
      ctx.shadowColor='#ff243e'
      ctx.fillStyle='#ff3045'
      ctx.beginPath()
      ctx.arc(target.x*w,target.y*h,16.8*scale,0,Math.PI*2)
      ctx.fill()
      ctx.shadowBlur=0
      ctx.strokeStyle='#fff'
      ctx.lineWidth=2*scale
      ctx.stroke()
      await source.add(frame/fps,Math.min(1/fps,seconds-frame/fps))
      if(frame%fps===0)progress(Math.floor(frame*100/(seconds*fps)))
    }
    await output.finalize()
    return new Blob([output.target.buffer],{type:'video/webm'})
  }catch(error){
    await output.cancel().catch(()=>{})
    throw error
  }
}
