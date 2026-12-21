import {capture,init} from '../../src/frontend/vision.js'
import {cachedInference} from '../../src/frontend/local-inference.js'
import {calibrate} from '../../src/frontend/calibration.js'
import {irisCalibration} from '../../src/frontend/iris-tracking.js'
import {collect,predictSample} from '../../src/frontend/tracking.js'

const $=s=>document.querySelector(s)
const video=$('video'),button=$('#go'),status=$('#status'),stage=$('#stage')
const dot=$('#redTarget'),hint=$('#hint'),progress=$('progress')
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const center=[.5,.5]
const grid=[center,[.08,.08],[.5,.08],[.92,.08],[.92,.5],[.92,.92],[.5,.92],[.08,.92],[.08,.5]]
const clock=start=>({epoch:0,done:false,elapsed:()=>performance.now()-start})
function position([x,y]){
  dot.style.left=x*100+'%'
  dot.style.top=y*100+'%'
}

// Two cycles per direction. The target is a reference only, never a tracker input.
function path(ms){
  const wave=Math.sin(ms*Math.PI/2000)
  if(ms<4000)return ['hold',center]
  if(ms<12000)return ['horizontal',[.5+.13*wave,.5]]
  if(ms<20000)return ['vertical',[.5,.5+.18*wave]]
  if(ms<28000)return ['diagonal',[.5+.10*wave,.5+.12*wave]]
  if(ms<34000)return ['near',[Math.floor(ms/1000)%2?.52:.48,.5]]
  if(ms<40000)return ['far',[Math.floor(ms/1000)%2?.76:.24,.5]]
  return ['hold',center]
}

async function fit(signal,predict){
  const points=[]
  for(const [x,y] of grid){
    signal.throwIfAborted()
    hint.textContent='Hiệu chỉnh  '+(points.length+1)+' / 9'
    position([x,y])
    await pause(650)
    const frames=await collect({video,signal,clock:clock(performance.now()),ms:8000,limit:5,local:true,
      sample:info=>predictSample(capture(video,info),predict,info)})
    if(frames.length<5)throw Error('Thiếu mẫu mắt. Kiểm tra ánh sáng và thử lại.')
    const features=frames[0].features.map((_,i)=>frames.map(f=>f.features[i]).sort((a,b)=>a-b)[2])
    points.push({x,y,features})
  }
  return {...calibrate(points,'p06-eye-v1'),iris:irisCalibration(points)}
}


const reset=$('#reset'),summary=$('#summary')
let profile,runtime,session,pending,latest
const browser=typeof BROWSER_BENCHMARK!=='undefined'&&BROWSER_BENCHMARK
async function api(path,body,headers={}){
  if(browser){
    const {local}=await import('./browser.mjs')
    return local(path,body,headers)
  }
  const response=await fetch(path,{method:body?'POST':'GET',body,headers:{'X-Gaze':'local',...headers}})
  if(!response.ok)throw Error('Không lưu hoặc đọc được dữ liệu local ('+response.status+').')
  return response.json()
}

function setup(){
  const {width,height,frameRate,deviceId}=video.srcObject.getVideoTracks()[0].getSettings()
  return {camera:{width,height,frameRate,deviceId},viewport:{width:innerWidth,height:innerHeight,dpr:devicePixelRatio}}
}

async function record(signal){
  const canvas=document.createElement('canvas')
  canvas.width=video.videoWidth
  canvas.height=video.videoHeight
  const ctx=canvas.getContext('2d',{alpha:false})
  const targets=[],frames=[],parts=[]
  let skipped=0,busy=0,frame,animation,last,bytes=0
  const start=performance.now()
  progress.hidden=false
  hint.textContent='Nhìn vào tâm chấm đỏ'
  try{
    await new Promise((resolve,reject)=>{
      signal.addEventListener('abort',()=>reject(signal.reason),{once:true})
      function present(){
        const t=performance.now()-start
        if(t>=45000){resolve();return}
        if(t>=3000){
          if(!targets.length)hint.textContent='Nhìn theo chấm đỏ'
          const [phase,point]=path(t-3000)
          position(point)
          targets.push([t-3000,...point,phase])
        }
        progress.value=t
        animation=requestAnimationFrame(present)
      }
      function take(now,meta){
        frame=video.requestVideoFrameCallback(take)
        const t=(meta.captureTime??now)-start
        if(t<0||t>=45000)return
        if(last)skipped+=Math.max(0,meta.presentedFrames-last-1)
        last=meta.presentedFrames
        if(busy>=4||t<=frames.at(-1)?.t){skipped++;return}
        ctx.drawImage(video,0,0)
        frames.push({t,mediaTime:meta.mediaTime})
        busy++
        parts.push(new Promise(done=>canvas.toBlob(blob=>{
          busy--
          bytes+=blob?.size??0
          if(!blob||bytes>590000000)reject(Error('Không đủ dung lượng để ghi video.'))
          done(blob)
        },'image/jpeg',.93)))
      }
      present()
      frame=video.requestVideoFrameCallback(take)
    })
  }finally{
    cancelAnimationFrame(animation)
    video.cancelVideoFrameCallback(frame)
    progress.hidden=true
  }
  const images=await Promise.all(parts)
  signal.throwIfAborted()
  if(!frames.length||frames[0].t>=1000||frames.at(-1).t<=44000||images.some(b=>!b))
    throw Error('Camera bị gián đoạn. Vui lòng ghi lại.')
  images.forEach((blob,i)=>{frames[i].size=blob.size})
  const manifest=new Blob([JSON.stringify({profileId:profile.id,frames,targets,skipped})])
  return {body:new Blob([manifest,...images]),size:String(manifest.size)}
}

async function report(id){
  latest=id
  summary.textContent='Đang chạy benchmark tự động…'
  for(let i=0;i<600;i++){
    await pause(2000)
    const result=await api('/status/'+id)
    if(latest!==id)return
    if(result.failed)break
    if(result.samples){
      summary.textContent='Sai số '+result.errorPx+' px · Lệch ngang '+result.biasXPx+
        ' px · Mất mẫu '+result.lossPct+'% · '+result.samples+' mẫu'
      return
    }
  }
  summary.textContent='Chưa có báo cáo. Bản ghi vẫn còn trên máy để chạy lại.'
}

async function save(){
  status.textContent='Đang lưu video trên máy…'
  const id=await api('/record',pending.body,{'X-Manifest':pending.size})
  pending=null
  if(browser){
    location.replace('/record.html?run='+id)
    return
  }
  status.textContent='Đã lưu lượt '+id
  report(id).catch(()=>{summary.textContent='Chưa đọc được báo cáo.'})
}

function stop(){
  session?.abort()
  session=null
  runtime=null
  video.srcObject?.getTracks().forEach(track=>track.stop())
  video.srcObject=null
  video.hidden=true
}
function refresh(){
  button.disabled=false
  button.textContent=pending?'Lưu lại':!video.srcObject?'Bật webcam':profile?'Ghi 45 giây':'Hiệu chỉnh 9 điểm'
  reset.hidden=!profile||!video.srcObject||!!pending
}

async function perform(recalibrate){
  if(browser)$('#recordings').hidden=true
  reset.hidden=true
  button.disabled=true
  try{
    if(pending)return await save()
    if(!video.srcObject){
      session=new AbortController()
      const {signal}=session
      status.textContent='Đang mở camera và nạp model…'
      const stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:960},height:{ideal:540}},audio:false})
      if(signal.aborted){stream.getTracks().forEach(t=>t.stop());return}
      video.srcObject=stream
      stream.getVideoTracks()[0].onended=()=>{stop();refresh();status.textContent='Camera đã ngắt kết nối.'}
      video.hidden=false
      const [engine]=await Promise.all([cachedInference(signal),init(),video.play()])
      signal.throwIfAborted()
      runtime=engine
      status.textContent='Đưa khuôn mặt vào giữa khung hình…'
      while(!capture(video)){
        signal.throwIfAborted()
        await pause(150)
      }
      status.textContent=profile?'Đã có hiệu chỉnh. Giữ nguyên tư thế khi ghi.':'Đã thấy mắt. Sẵn sàng hiệu chỉnh.'
      return
    }
    const {signal}=session
    await document.documentElement.requestFullscreen()
    await pause(250)
    signal.throwIfAborted()
    if(!document.fullscreenElement)throw new DOMException('Đã hủy','AbortError')
    stage.hidden=false
    const {camera,viewport}=setup()
    position(center)
    if(!profile||recalibrate){
      hint.textContent='Nhìn vào giữa chấm đỏ'
      await pause(1200)
      const calibration=await fit(signal,runtime.predict)
      signal.throwIfAborted()
      const next={id:crypto.randomUUID(),camera,viewport,calibration}
      await api('/profile',JSON.stringify(next))
      profile=next
      status.textContent='Đã lưu hiệu chỉnh. Giữ nguyên tư thế và bấm ghi khi sẵn sàng.'
    }else{
      if(JSON.stringify(viewport)!==JSON.stringify(profile.viewport)||camera.deviceId!==profile.camera.deviceId||
         camera.width!==profile.camera.width||camera.height!==profile.camera.height)
        throw Error('Camera hoặc màn hình đã đổi. Hãy hiệu chỉnh lại.')
      pending=await record(signal)
      stop()
      stage.hidden=true
      if(document.fullscreenElement)await document.exitFullscreen()
      await save()
    }
  }catch(e){
    status.textContent=pending?'Chưa lưu được. Giữ trang mở và bấm lưu lại.':
      e.name==='AbortError'?'Đã hủy.':e.message
    if(!runtime||session?.signal.aborted)stop()
  }finally{
    stage.hidden=true
    if(document.fullscreenElement)await document.exitFullscreen()
    refresh()
  }
}
button.onclick=()=>perform(false)
reset.onclick=()=>perform(true)
document.onfullscreenchange=()=>{if(!stage.hidden&&!document.fullscreenElement)stop()}
document.onvisibilitychange=()=>{if(document.hidden&&!stage.hidden)stop()}
window.onresize=()=>{if(!stage.hidden)stop()}
window.onpagehide=stop
document.onkeydown=e=>{
  if(e.key==='Escape'&&video.srcObject){stop();if(!button.disabled)refresh()}
}
api('/profile').then(async saved=>{
  profile=saved
  status.textContent=saved?'Đã tải hiệu chỉnh đã lưu.':'Bật webcam để kiểm tra vị trí khuôn mặt.'
  if(browser){
    const {setupRecordings}=await import('./browser.mjs')
    if(await setupRecordings())return
  }
  refresh()
}).catch(e=>{status.textContent=e.message})
