import {background} from './targets.js'
import {sessionHeat} from './live-heatmap.js'

export async function plot(canvas,session,heat){
  const {width:w,height:h}=session.viewport
  canvas.width=w
  canvas.height=h
  const ctx=canvas.getContext('2d')
  ctx.fillStyle=session.targets?background:'#142943'
  ctx.fillRect(0,0,w,h)
  if(session.image){
    const image=new Image()
    image.src=session.image
    await image.decode()
    const ratio=Math.min(w/image.width,h/image.height)
    const iw=image.width*ratio,ih=image.height*ratio
    ctx.drawImage(image,(w-iw)/2,(h-ih)/2,iw,ih)
  }
  const points=session.samples.map(([t,x,y])=>[x*w,y*h])
  if(heat&&points.length){
    const layer=document.createElement('canvas')
    sessionHeat(layer,w,h,session.samples)
    ctx.drawImage(layer,0,0,w,h)
  }
  if(!heat){
    ctx.strokeStyle='#fff'
    ctx.lineWidth=2
    ctx.beginPath()
    for(const p of points)ctx.lineTo(...p)
    ctx.stroke()
    for(const [i,p] of points.entries()){
      ctx.beginPath()
      ctx.arc(...p,i===0?9:4,0,Math.PI*2)
      ctx.fillStyle=i===0?'#00a999':'#ff713d'
      ctx.fill()
      ctx.stroke()
    }
  }
  ctx.font='bold 15px sans-serif'
  ctx.textAlign='center'
  ctx.textBaseline='middle'
  for(const [i,target] of (session.targets??[]).entries()){
    const x=target.x*w,y=target.y*h
    ctx.beginPath()
    ctx.arc(x,y,16,0,Math.PI*2)
    ctx.fillStyle='#0a111cbb'
    ctx.fill()
    ctx.lineWidth=3
    ctx.strokeStyle=target.hit?'#43efda':'#ff5967'
    ctx.stroke()
    ctx.fillStyle='#fff'
    ctx.fillText(i+1,x,y)
  }
}
