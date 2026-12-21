import {capture,init} from '../../src/frontend/vision.js'
import {cachedInference} from '../../src/frontend/local-inference.js'
import {calibrate} from '../../src/frontend/calibration.js'
import {alignLivePoint,irisCalibration,irisTracker,steadyFilter,pursuitFilter} from '../../src/frontend/iris-tracking.js'
import {measureCenterX} from '../../src/frontend/live-center.js'
import {faceSlope} from '../../src/frontend/head-pose.js'
import {displayStrategy} from '../recording/strategies.mjs'
import {startRecording} from '../recording/auto-record.mjs'
import {collect,predictSample} from '../../src/frontend/tracking.js'
import {liveHeatmap,liveWindow,replayWindow} from '../../src/frontend/live-heatmap.js'

const $=s=>document.querySelector(s)
const video=$('video'),button=$('#go'),status=$('#status'),stage=$('#stage')
const dot=$('#redTarget'),hint=$('#hint'),progress=$('progress')
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const center=[.5,.5]
const grid=[center,[.08,.08],[.5,.08],[.92,.08],[.92,.5],[.92,.92],[.5,.92],[.08,.92],[.08,.5]]
const clock=start=>({epoch:0,done:false,elapsed:()=>performance.now()-start})
const duration=42000
const calibrationMode=$('#calibrationMode')
const autoRecord=$('#autoRecord')
if(calibrationMode)import('../recording/browser.mjs').then(m=>m.setupImport()).catch(e=>{status.textContent=e.message})
const versionSelect=$('#version')
const centerHint=$('#schedule').textContent
versionSelect.onchange=()=>{
  $('#schedule').textContent=versionSelect.value.startsWith('pose-x')||versionSelect.value==='center-v4'?centerHint:
    versionSelect.value==='paired'?'Hai lượt 42 giây, nghỉ 5 giây giữa hai lượt.':'Một lượt kéo dài 42 giây.'
}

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

async function measure(signal,runtime,calibration,version,label,recorder){
  const viewport={width:innerWidth,height:innerHeight,dpr:devicePixelRatio}
  const diagnostics={losses:[],skippedBusy:0}
  const track=irisTracker(calibration,runtime.predict,diagnostics,signal)
  const filter=version==='steady-v1'?steadyFilter(viewport):pursuitFilter(viewport)
  const aligned=version==='center-v4'
  const trail=version.startsWith('pose-x')
  const heat=liveHeatmap($('canvas'),trail?{...liveWindow,spatial:true}:aligned||version==='heat-v3'?liveWindow:replayWindow)
  let liveShiftX,strategy
  function observe(tracker,info,t){
    const eye=capture(video,info,tracker.needsPixels(t,0),undefined,
      trail?(...args)=>{info.pose=faceSlope(...args)}:undefined)
    return tracker(eye,t,0,info)
  }
  if(trail){
    hint.textContent='Nhìn vào tâm chấm đỏ trong 3 giây để căn vùng nhìn'
    const neutral=irisTracker(calibration,runtime.predict,{},signal)
    const frames=await collect({video,signal,clock:clock(performance.now()),ms:3000,local:true,
      sample:(info,t)=>observe(neutral,info,t)})
    const cue=frames.map(({t,features,info})=>({t,features,pose:info.pose}))
    strategy=displayStrategy({viewport,calibration,cue},
      {pose:'fixed',poseAxis:'x',fast:version==='pose-x',stable:version==='pose-x-stable'})
    liveShiftX=strategy.liveShiftX
  }else if(aligned){
    hint.textContent='Nhìn vào tâm chấm đỏ trong 3 giây để căn vùng nhìn'
    liveShiftX=await measureCenterX(video,signal,calibration,runtime.predict)
  }else if(recorder){
    hint.textContent='Nhìn vào tâm chấm đỏ trong 3 giây'
    await pause(3000)
    signal.throwIfAborted()
  }
  const targets=[],samples=[]
  const zero=performance.now(),timer=clock(zero)
  recorder?.beginScan(zero)
  let frame
  function present(){
    const t=timer.elapsed()
    if(t>=duration)return
    const [phase,point]=path(t)
    position(point)
    targets.push([t,...point,phase])
    progress.value=t
    frame=requestAnimationFrame(present)
  }
  hint.textContent=label+' · Nhìn theo chấm đỏ'
  progress.hidden=false
  present()
  try{
    await collect({video,signal,clock:timer,ms:duration,local:true,diagnostics,
      sample:(info,t)=>observe(track,info,t),
      onFrame({t,features,info}){
        const filtered=strategy?strategy.apply({t,raw:features,pose:info.pose}):filter(t,features)
        if(trail)delete info.pose
        const record={t,raw:features,filtered,info,added:timer.elapsed()}
        samples.push(record)
        heat.add(alignLivePoint(filtered,liveShiftX),painted=>{record.painted=painted-zero},t)
      }})
  }finally{
    cancelAnimationFrame(frame)
    heat.clear()
  }
  const {width,height,frameRate}=video.srcObject.getVideoTracks()[0].getSettings()
  return {version,trail,liveShiftX,duration,viewport,provider:runtime.provider,camera:{width,height,frameRate},
    calibrationError:calibration.iris.loo_error,targets,samples,diagnostics}
}

let session,runtime,pending
function stop(){
  if(autoRecord)$('#recording').hidden=true
  session?.abort()
  session=runtime=null
  video.srcObject?.getTracks().forEach(track=>track.stop())
  video.srcObject=null
  video.hidden=stage.hidden=true
  if(document.fullscreenElement)document.exitFullscreen().catch(()=>{})
  button.textContent='Bật webcam'
  button.disabled=false
}
function cancel(){
  if(!session)return
  stop()
  status.textContent='Đã dừng đo và tắt webcam.'
}
document.addEventListener('fullscreenchange',()=>{if(!stage.hidden&&!document.fullscreenElement)cancel()})
document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel()})
window.addEventListener('pagehide',cancel)
window.addEventListener('keydown',e=>{if(e.key==='Escape')cancel()})

async function save(){
  button.disabled=true
  status.textContent='Đang lưu trên máy…'
  try{
    if(typeof BROWSER_BENCHMARK!=='undefined'&&BROWSER_BENCHMARK){
      const {showRuns}=await import('../recording/browser.mjs')
      showRuns(pending.runs)
      pending=null
      status.textContent='Đã đo xong. Kết quả chỉ hiển thị trong trang này.'
      button.textContent='Đo lại'
      return
    }
    while(pending.runs.length){
      const run=pending.runs[0]
      const response=await fetch('/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(run)})
      if(!response.ok)throw Error()
      pending.saved.push({name:await response.text(),fps:run.samples.length*1000/duration,
        shift:run.liveShiftX==null?null:Math.round(run.viewport.width*run.liveShiftX)})
      pending.runs.shift()
    }
    const rates=pending.saved.map(r=>r.fps.toFixed(1))
    status.textContent='Đã lưu '+rates.length+' lượt · '+rates.join(' và ')+' mẫu/giây. '+
      (pending.saved.some(r=>r.fps<10)?'Ít mẫu, hãy thử lại.':'Bạn có thể quay lại chat.')
    const shift=pending.saved[0].shift
    if(shift!=null)status.textContent+=shift?' Đã căn sang '+(shift>0?'phải ':'trái ')+Math.abs(shift)+' px.':' Giữ nguyên vị trí vùng nhìn.'
    pending=null
    button.textContent='Đo lại'
  }catch{
    status.textContent='Chưa lưu được. Giữ trang này mở và thử lưu lại.'
    button.textContent='Lưu lại'
  }finally{button.disabled=false}
}

button.onclick=async()=>{
  if(pending)return save()
  button.disabled=true
  session??=new AbortController()
  const {signal}=session
  try{
    if(!runtime){
      status.textContent='Đang mở webcam và nạp model…'
      const stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:960},height:{ideal:540}},audio:false})
      if(signal.aborted){stream.getTracks().forEach(track=>track.stop());return}
      video.srcObject=stream
      video.hidden=false
      const [engine]=await Promise.all([cachedInference(signal),init(),video.play()])
      signal.throwIfAborted()
      status.textContent='Đưa khuôn mặt vào giữa khung, nhìn thẳng vào camera.'
      while(!capture(video)){
        await pause(150)
        signal.throwIfAborted()
      }
      runtime=engine
      status.textContent='Đã nhận diện hai mắt. Giữ đầu yên và nhìn theo chấm đỏ.'
      button.textContent=calibrationMode?.value?'Bắt đầu benchmark':'Bắt đầu hiệu chỉnh'
      button.disabled=false
      return
    }
    await document.documentElement.requestFullscreen()
    signal.throwIfAborted()
    stage.hidden=false
    progress.hidden=true
    position(center)
    hint.textContent='Nhìn vào giữa chấm đỏ'
    await pause(1500)
    let calibration
    if(calibrationMode?.value){
      const {originalProfile}=await import('../recording/browser.mjs')
      const original=await originalProfile(calibrationMode.value)
      if(!original)throw Error('Không tìm thấy bản ghi gốc. Hãy nhập lại.')
      calibration=original.calibration
    }else calibration=await fit(signal,runtime.predict)
    signal.throwIfAborted()
    const versions=versionSelect.value==='paired'?['steady-v1','heat-v3']:[versionSelect.value]
    if(versions.length===2&&Math.random()<.5)versions.reverse()
    const pairId=crypto.randomUUID(),runs=[]
    if(autoRecord)$('#savedVideos').replaceChildren()
    for(const [i,version] of versions.entries()){
      const label='Lượt '+(i+1)+' / '+versions.length
      progress.hidden=true
      position(center)
      hint.textContent=i?'Nghỉ 5 giây · Giữ nguyên tư thế, nhìn lại vào tâm':'Sắp đo · '+label
      await pause(i?5000:1700)
      signal.throwIfAborted()
      const recorder=autoRecord?.checked?startRecording(video,signal):null
      if(recorder)$('#recording').hidden=false
      const result=await measure(signal,runtime,calibration,version,label,recorder)
      if(recorder){
        $('#recording').hidden=true
        hint.textContent='Đang lưu video…'
        const line=document.createElement('p')
        try{
          const {metadata,video:clip}=await recorder.finish(result.targets)
          const {saveVideo}=await import('../recording/browser.mjs')
          signal.throwIfAborted()
          const profile={id:crypto.randomUUID(),calibration,camera:result.camera,viewport:result.viewport}
          const id=await saveVideo(profile,{...metadata,version},clip)
          const link=document.createElement('a')
          link.href='/record.html?selected='+encodeURIComponent(id)
          link.style.color='#8ae8c3'
          link.textContent='Đã lưu '+label+' · Mở video để chạy lại →'
          line.append(link)
          calibrationMode.add(new Option(new Date(id).toLocaleString('vi-VN'),id))
        }catch(e){
          signal.throwIfAborted()
          line.textContent='Không lưu được video. '+e.message
        }
        $('#savedVideos').append(line)
      }
      signal.throwIfAborted()
      runs.push({...result,pairId,order:i+1})
    }
    pending={runs,saved:[]}
    stop()
    await save()
  }catch(error){
    if(signal.aborted)return
    stop()
    status.textContent=error.name==='NotAllowedError'?'Hãy cho phép dùng webcam và toàn màn hình.':error.message
  }
}
