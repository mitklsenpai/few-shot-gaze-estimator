import {capture,init} from '../../src/frontend/vision.js'

const el=id=>document.getElementById(id)
const video=document.querySelector('video')
const frame=document.createElement('canvas')
const ctx=frame.getContext('2d',{alpha:false})
const eyes=[[473,362,263,386,374],[468,33,133,159,145]]
let face,paused=false,callback

function render(id,eye){
  const canvas=el(id),c=canvas.getContext('2d'),w=canvas.width,h=canvas.height
  c.clearRect(0,0,w,h)
  if(!frame.width||eye&&!face)return
  let x=frame.width/2,y=frame.height/2,scale=Math.min(w/frame.width,h/frame.height)
  if(eye){
    const a=face[eye[1]],b=face[eye[2]]
    x=(a.x+b.x)*frame.width/2
    y=(a.y+b.y)*frame.height/2
    scale=w/Math.max(40,2.4*Math.hypot((a.x-b.x)*frame.width,(a.y-b.y)*frame.height))
  }
  c.save()
  c.translate(w/2,h/2)
  c.scale(-scale,scale)
  c.drawImage(frame,-x,-y)
  c.restore()
  if(!face||!el('marks').checked)return
  for(const [center,...lids] of eye?[eye]:eyes){
    for(const i of [center,center+1,center+2,center+3,center+4,...lids]){
      const u=w/2-(face[i].x*frame.width-x)*scale,v=h/2+(face[i].y*frame.height-y)*scale
      c.fillStyle=c.strokeStyle=lids.includes(i)?'#ffbb54':'#56f6bc'
      c.beginPath()
      if(i===center){
        const r=eye?10:4
        c.lineWidth=eye?2:1
        c.moveTo(u-r,v);c.lineTo(u+r,v);c.moveTo(u,v-r);c.lineTo(u,v+r);c.stroke()
      }else{
        c.arc(u,v,eye?3:1.4,0,2*Math.PI)
        c.fill()
      }
    }
  }
}
function draw(){
  render('full')
  render('left',eyes[0])
  render('right',eyes[1])
}
function stop(){
  video.cancelVideoFrameCallback(callback)
  video.srcObject?.getTracks().forEach(t=>t.stop())
  video.srcObject=null
  face=null
  frame.width=0
  paused=false
  draw()
  el('pause').disabled=true
  el('pause').textContent='Tạm dừng'
  el('start').textContent='Bật webcam'
  el('status').textContent='Đã tắt webcam.'
}
function tick(){
  if(paused||!video.srcObject)return
  try{
    ctx.drawImage(video,0,0)
    face=null
    const info={}
    const result=capture(frame,info,false,undefined,points=>{face=points})
    const reasons={no_face:'Chưa thấy khuôn mặt',eye_closed:'Mắt nhắm hoặc mí mắt che khuất',
      eye_too_small:'Hãy ngồi gần camera hơn',invalid_iris:'Vị trí mống mắt ngoài vùng hợp lệ'}
    el('status').textContent=(result?'Hai mắt qua kiểm tra hình học':reasons[info.reason]??'Chưa đủ dữ liệu')+
      ' · '+Math.round(info.detectMs)+' ms'
    draw()
    el('pause').disabled=false
    callback=video.requestVideoFrameCallback(tick)
  }catch(e){stop();el('status').textContent=e.message}
}
el('marks').onchange=draw
el('pause').onclick=()=>{
  paused=!paused
  el('pause').textContent=paused?'Tiếp tục':'Tạm dừng'
  if(paused)video.cancelVideoFrameCallback(callback)
  else tick()
}
el('start').onclick=async()=>{
  if(video.srcObject)return stop()
  el('start').disabled=true
  el('status').textContent='Đang mở webcam và nạp MediaPipe…'
  try{
    video.srcObject=await navigator.mediaDevices.getUserMedia({audio:false,video:{width:{ideal:960},height:{ideal:540}}})
    await Promise.all([video.play(),init()])
    Object.assign(frame,{width:video.videoWidth,height:video.videoHeight,
      videoWidth:video.videoWidth,videoHeight:video.videoHeight,readyState:4})
    el('start').textContent='Tắt webcam'
    tick()
  }catch(e){stop();el('status').textContent=e.message}
  finally{el('start').disabled=false}
}
window.onpagehide=stop
