import {gallery} from './gallery.js'
import {mountStudio} from './studio.jsx'
import './style.css'
import {dashboard} from './stats.js'
import {percent,tone} from './accuracy.js'
import {createIcons,X,RefreshCw} from 'lucide'
import {setupRanking,syncBoard,startRound,showAward} from './ranking.js'
import {storage,download} from './store.js'
import {init,capture} from './vision.js'
import {plot} from './plot.js'
import {liveHeatmap,liveWindow} from './live-heatmap.js'
import {faceSlope,headCompensation} from './head-pose.js'
import {fixation} from './fixation.js'
import {alignLivePoint,irisCalibration,irisTracker,steadyFilter,pursuitFilter} from './iris-tracking.js'
import {measureCenter} from './live-center.js'
import {predictionChannel} from './prediction.js'
import {cachedInference,modelReady,releaseModel} from './local-inference.js'
import {calibrate} from './calibration.js'
import {adaptiveFilter,collect,predictSample,project} from './tracking.js'
import {rankedIntervalMs,nextDot,positionDot,presentDots,evaluateTargets} from './targets.js'

mountStudio()
createIcons({icons:{X,RefreshCw}})
const $=id=>document.getElementById(id)
const video=document.querySelector('#ready video')
const slides=gallery($('image'))
let scene,sceneRequest
let dynamic=false,previewTimer
function syncScene(enter=false,fade=false){
  const visible=dynamic&&ranked&&!document.hidden&&!$('home').hidden&&$('stage').hidden&&!$('result').open
  if(scene)scene.display(visible,enter,fade)
  else if(visible&&!sceneRequest){
    sceneRequest=import('./rank-scene.js').then(module=>{
      scene=module
      syncScene(true)
    }).catch(()=>{sceneRequest=null;notify('Không tải được hiệu ứng 3D. Hãy chuyển chế độ để thử lại.')})
  }
}
document.addEventListener('visibilitychange',()=>syncScene())
function navigate(dir){
  if(dynamic)setRanked(!ranked)
  else slides.move(dir)
}
$('prevMode').onclick=()=>navigate(-1)
$('nextMode').onclick=()=>navigate(1)
$('previewFrame').onkeydown=e=>{
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault()
    navigate(e.key==='ArrowLeft'?-1:1)
  }
}
function modeLabels(){
  $('playMode').textContent=ranked?'Thi xếp hạng':'Luyện tập'
  $('playMode').classList.toggle('competition',ranked)
  const toggle=ranked?'Chuyển sang luyện tập':'Chuyển sang thi xếp hạng'
  $('prevMode').setAttribute('aria-label',dynamic?toggle:'Ảnh trước')
  $('nextMode').setAttribute('aria-label',dynamic?toggle:'Ảnh tiếp theo')
  $('previewDot').hidden=!dynamic||ranked
}
let ranked=false,practiceSettings
function setRanked(enabled){
  if(enabled===ranked)return
  if(enabled)practiceSettings={duration:$('duration').value,speed:$('dotSpeed').value}
  ranked=enabled
  $('duration').value=enabled?'18':practiceSettings.duration
  $('dotSpeed').value=enabled?rankedIntervalMs:practiceSettings.speed
  $('duration').disabled=$('dotSpeed').disabled=enabled
  modeLabels()
  syncScene(enabled,!enabled)
  if(dynamic&&!ranked)movePreview()
  readDuration()
  updateSpeed()
}
setupRanking(()=>{
  switchTab('studio')
  setMode(true)
  if(ranked)syncScene(true)
  else setRanked(true)
})
const livePreference=[true,false]
const dotTime=ms=>(ms/1000).toLocaleString('vi-VN')+' giây/chấm'
let previewPoint
function movePreview(){
  if(!$('home').hidden&&$('stage').hidden&&!$('result').open){
    previewPoint=nextDot(previewPoint,$('dotSpeed').valueAsNumber,$('previewDot').parentElement.getBoundingClientRect())
    positionDot($('previewDot'),previewPoint)
  }
}
function updateSpeed(){
  const ms=$('dotSpeed').valueAsNumber
  $('speedValue').value=dotTime(ms)
  $('dotSpeed').setAttribute('aria-valuetext',dotTime(ms))
  clearInterval(previewTimer)
  if(dynamic&&!ranked)previewTimer=setInterval(movePreview,ms)
}
$('dotSpeed').oninput=updateSpeed
function setMode(dots){
  if(!dots)setRanked(false)
  livePreference[Number(dynamic)]=$('live').checked
  dynamic=dots
  $('live').checked=livePreference[Number(dots)]
  $('stillMode').setAttribute('aria-pressed', String(!dots))
  $('dotMode').setAttribute('aria-pressed', String(dots))
  slides.stop()
  $('image').hidden=$('change').hidden=dots
  $('playMode').hidden=$('speedControl').hidden=!dots
  modeLabels()
  syncScene()
  if(dots&&!ranked)movePreview()
  updateSpeed()
}
$('stillMode').onclick=()=>setMode(false)
$('dotMode').onclick=()=>setMode(true)
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const viewport=()=>({width:innerWidth,height:innerHeight,dpr:devicePixelRatio})
const matches=v=>v.width===innerWidth&&v.height===innerHeight&&v.dpr===devicePixelRatio
const model='p06-eye-v1'
const heatOverlay=liveHeatmap($('gaze'),{...liveWindow,spatial:true})
const hybrid=()=>$('engine').value==='iris'
let calibration,current,active,timer,measurement,predictEyes,engine
if(API_URL)$('engineRow').hidden=false
else $('engine').querySelector('[value="backend"]').remove()
$('engine').onchange=()=>{
  showCameraAction(false)
  $('engineHint').hidden=hybrid()
  status()
}
const grids={
  5:[[.5,.5],[.08,.08],[.92,.08],[.92,.92],[.08,.92]],
  9:[[.5,.5],[.08,.08],[.5,.08],[.92,.08],[.92,.5],[.92,.92],[.5,.92],[.08,.92],[.08,.5]]
}
// Keep the original key for existing nine-point calibrations.
const calKeys={5:'cal5',9:'cal'}
const isSession=key=>!Object.values(calKeys).includes(key)
let pointCount=9
const profiles={}
const compatible=c=>c?.fullscreen && (c.point_count??9)===pointCount && c.viewport.dpr===devicePixelRatio && (!hybrid()||c.iris?.model==='iris-v1')
const options=[...$('points').children]
function preview(button){
  for(const option of options)option.classList.toggle('highlight',option===button)
  $('diagram').setAttribute('aria-label','Sơ đồ '+button.textContent)
  drawGrid($('diagram'),button.value)
}
function drawGrid(container,count){
  container.replaceChildren()
  for(const [x,y] of grids[count]){
    const dot=document.createElement('i')
    dot.style.left=x*100+'%'
    dot.style.top=y*100+'%'
    container.append(dot)
  }
}
function toggleMenu(open){
  $('pointMenu').hidden=!open
  $('pointChoice').setAttribute('aria-expanded',String(open))
  if(open){
    const rect=$('pointChoice').getBoundingClientRect()
    $('picker').classList.toggle('above',innerHeight-rect.bottom<130 && rect.top>130)
    options.find(option=>Number(option.value)===pointCount).focus({preventScroll:true})
  }
}
$('pointChoice').onclick=()=>toggleMenu($('pointMenu').hidden)
for(const option of options){
  option.onmouseenter=option.onfocus=()=>preview(option)
  option.onclick=()=>{
    pointCount=Number(option.value)
    for(const item of options)item.setAttribute('aria-selected',String(item===option))
    $('pointLabel').textContent=option.textContent
    calibration=profiles[pointCount]
    status()
    toggleMenu(false)
    $('pointChoice').focus()
  }
}
$('picker').onkeydown=e=>{
  if(e.key==='Escape'&&!$('pointMenu').hidden){
    e.stopPropagation()
    toggleMenu(false)
    $('pointChoice').focus()
  }else if(['ArrowUp','ArrowDown','Home','End'].includes(e.key)){
    e.preventDefault()
    if($('pointMenu').hidden)toggleMenu(true)
    else options[['ArrowUp','Home'].includes(e.key)?0:1].focus()
  }
}
document.addEventListener('pointerdown',e=>{
  if(!$('picker').contains(e.target))toggleMenu(false)
})
$('picker').onfocusout=e=>{
  if(e.relatedTarget&&!$('picker').contains(e.relatedTarget))toggleMenu(false)
}
function readDuration(){
  const input=$('duration')
  const raw=input.value.trim().replace(',','.')
  const value=Number(raw)
  const valid=/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(raw)&&Number.isFinite(value*1000)
  const invalid=raw!==''&&!valid
  input.setAttribute('aria-invalid',String(invalid))
  const unlimited=input.value==='0'
  $('durationUnit').classList.toggle('unlimited',unlimited)
  $('durationUnit').textContent=unlimited?'= Vô hạn':valid?'giây':''
  $('durationHint').hidden=!invalid
  $('durationHint').textContent=invalid?'Nhập số giây lớn hơn hoặc bằng 0.':''
  return valid?value:null
}
$('duration').oninput=readDuration
$('duration').onfocus=$('duration').onclick=event=>{
  if(event.target.value==='0')event.target.select()
}
$('duration').onblur=()=>{
  const raw=$('duration').value.trim().replace(',','.')
  if(!raw||/^(?:0+(?:\.0*)?|\.0+)$/.test(raw))$('duration').value='0'
  readDuration()
}
const fullscreen=()=>document.fullscreenElement===document.documentElement
async function enter(){
  try{
    await document.documentElement.requestFullscreen({navigationUI:'hide'})
  }catch{throw Error('Không thể mở toàn màn hình. Hãy cho phép toàn màn hình trên trình duyệt máy tính.')}
}
function leave(){
  if(fullscreen())document.exitFullscreen().catch(()=>{})
}
document.addEventListener('fullscreenchange',()=>{
  $('expand').textContent=fullscreen()?'Thu nhỏ':'Toàn màn hình'
  if(active&&!$('stage').hidden&&!fullscreen())interrupt()
})
$('expand').onclick=()=>fullscreen()?leave():enter().catch(e=>alert(e.message))
$('result').onclose=()=>{clearReplay();leave();syncScene()}
function notify(message){
  $('toast').textContent=message
  $('toast').hidden=false
  clearTimeout(timer)
  timer=setTimeout(()=>$('toast').hidden=true,6000)
}
async function reload(){
  const keys=await storage('getAllKeys')
  $('count').textContent=keys.filter(isSession).length
  for(const [n,key] of Object.entries(calKeys))profiles[n]=await storage('get',key)
  calibration=profiles[pointCount]
  status()
}
function status(){
  $('state').textContent=!calibration?'Chưa hiệu chỉnh':compatible(calibration)?'Đã lưu · toàn màn hình':'Cần hiệu chỉnh lại'
}
reload().catch(()=>notify('Không thể mở bộ nhớ trình duyệt. Hãy cho phép lưu dữ liệu trang.'))
if(location.hash==='#seed'){
  const dialog=document.createElement('dialog')
  dialog.innerHTML='<h2>Dữ liệu mẫu GazeLab</h2><p>6 phiên ảnh động mô phỏng sẽ được tính vào Chỉ số của tôi trên trình duyệt này. Giữ nguyên các phiên cũ và hiệu chỉnh.</p><button class="primary">Thêm 6 phiên mẫu</button><form method="dialog"><button>Hủy</button></form>'
  document.body.append(dialog)
  dialog.onclose=()=>{history.replaceState(null,'',location.pathname);dialog.remove()}
  const add=dialog.querySelector('.primary')
  add.onclick=async()=>{
    add.disabled=true
    try{
      const {seed}=await import('./seed.js')
      const added=await seed()
      await reload()
      dialog.close()
      await switchTab('metrics')
      notify('Đã thêm '+added+' phiên mẫu.')
    }catch{
      add.disabled=false
      add.textContent='Không thể lưu đủ phiên. Thử lại'
    }
  }
  dialog.showModal()
}
$('studio').onclick=$('new').onclick=()=>switchTab('studio')
$('history').onclick=()=>switchTab('history')
$('metrics').onclick=()=>switchTab('metrics')
$('ranks').onclick=()=>switchTab('ranks')
$('viewBoard').onclick=()=>{
  $('result').close()
  switchTab('ranks')
}
let revision=0
async function switchTab(tab){
  const version=++revision
  for(const [button,panel] of Object.entries({studio:'home',history:'library',metrics:'dashboard',ranks:'leaderboard'})){
    $(panel).hidden=tab!==button
    $(button).classList.toggle('active',tab===button)
    $(button).setAttribute('aria-current',tab===button?'page':'false')
  }
  syncBoard()
  syncScene()
  if(tab==='studio')return
  if(active)stop()
  if(tab==='ranks')return
  $('list').replaceChildren()
  const keys=(await storage('getAllKeys')).filter(isSession).reverse()
  if(version!==revision)return
  if(tab==='metrics')return dashboard($('dashboard'),keys,show,()=>version===revision)
  if(!keys.length)$('list').textContent='Chưa có phiên nào. Tạo phiên đầu tiên để xem kết quả tại đây.'
  for(const id of keys){
    const row=document.createElement('div')
    row.className='entry'
    const img=new Image(),label=document.createElement('span'),open=document.createElement('button')
    const session=await storage('get',id)
    if(version!==revision)return
    if(!session)continue
    if(session.targets){
      img.src=dotThumbnail(session.targets[0])
    }else img.src=session.image
    label.textContent=new Date(id).toLocaleString('vi-VN')+' · '+session.name+' · '+session.samples.length+' mẫu'
    open.textContent='Xem kết quả'
    open.className='link'
    open.onclick=async()=>show(await storage('get',id))
    row.append(img,label,open)
    $('list').append(row)
  }
}
function dotThumbnail(dot){
  const c=document.createElement('canvas')
  c.width=150
  c.height=90
  const ctx=c.getContext('2d')
  ctx.fillStyle='#0a111c'
  ctx.fillRect(0,0,150,90)
  ctx.fillStyle='#ff3045'
  ctx.beginPath()
  ctx.arc(dot.x*150,dot.y*90,5,0,Math.PI*2)
  ctx.fill()
  return c.toDataURL()
}
$('help').onclick=()=>$('info').showModal()
$('change').onclick=()=>$('file').click()
$('file').onchange=async e=>{
  const file=e.target.files[0]
  if(!file)return
  e.target.value=''
  if(!/^image\/(png|jpeg|webp)$/.test(file.type)||file.size>12000000)return notify('Dùng ảnh PNG, JPG hoặc WebP dưới 12 MB.')
  try{
    const bitmap=await createImageBitmap(file)
    const scale=Math.min(1,2400/Math.max(bitmap.width,bitmap.height))
    const c=document.createElement('canvas')
    c.width=Math.max(1,Math.round(bitmap.width*scale))
    c.height=Math.max(1,Math.round(bitmap.height*scale))
    c.getContext('2d').drawImage(bitmap,0,0,c.width,c.height)
    bitmap.close()
    slides.upload(c.toDataURL('image/webp',.93),file.name)
  }catch{notify('Không đọc được ảnh. Vui lòng chọn ảnh khác.')}
}
$('manage').onclick=()=>{
  $('settings').querySelector('h2').textContent='Hiệu chỉnh '+pointCount+' điểm'
  $('details').textContent=calibration?'Đã lưu trên thiết bị · '+new Date(calibration.date).toLocaleString('vi-VN'):'Bạn có thể nhập file đã tải từ GazeLab hoặc hiệu chỉnh khi bắt đầu.'
  $('exportCal').hidden=$('forget').hidden=!calibration
  $('settings').showModal()
}
$('exportCal').onclick=()=>download('calibration.json',calibration)
$('forget').onclick=async()=>{
  await storage('delete',calKeys[pointCount])
  await reload()
  $('settings').close()
}
$('importCal').onclick=()=>$('calfile').click()
$('calfile').onchange=async e=>{
  const file=e.target.files[0]
  if(!file)return
  e.target.value=''
  $('settings').close()
  const valid=(v,n)=>Array.isArray(v)&&v.length===n&&v.every(x=>Number.isFinite(x)&&Math.abs(x)<100)
  try{
    if(file.size>10000)throw Error()
    const c=JSON.parse(await file.text())
    if(c.iris&&(!valid(c.iris.center,2)||!valid(c.iris.scale,2)||c.iris.scale.some(x=>x<=0)||
      !valid(c.iris.offset,2)||!Array.isArray(c.iris.weights)||c.iris.weights.length!==2||!c.iris.weights.every(w=>valid(w,2))))throw Error()
    if((c.point_count??9)!==pointCount)return notify('File không khớp số điểm hiệu chỉnh đã chọn.')
    if(c.model!==model||!compatible(c)||!Number.isFinite(c.viewport.width)||!Number.isFinite(c.viewport.height)||!valid(c.center,4)||!valid(c.scale,4)||c.scale.some(x=>x<=0)||
      !valid(c.offset,2)||!Array.isArray(c.weights)||c.weights.length!==4||!c.weights.every(w=>valid(w,2)))throw Error()
    await storage('put',c,calKeys[pointCount])
    await reload()
    notify('Đã nhập hiệu chỉnh.')
  }catch{notify('File không hợp lệ hoặc kích thước màn hình đã thay đổi.')}
}

async function api(path,signal,body){
  const response=await fetch(API_URL+path,{method:body?'POST':'GET',body,signal:AbortSignal.any([signal,AbortSignal.timeout(8000)]),
    headers:typeof body==='string'?{'Content-Type':'application/json'}:{},cache:'no-store'})
  if(response.status===422)throw Error('Hiệu chỉnh chưa ổn định. Hãy giữ đầu yên và nhìn đúng từng chấm.')
  if(!response.ok)throw Error('Máy chủ đang bận. Vui lòng thử lại.')
  return response.json()
}
// One active-time clock drives capture, target changes, scoring and replay.
let observation
function createClock(limit,onResume){
  let origin=performance.now(),frozen=null
  return {
    get paused(){return frozen!==null},
    epoch:0,
    done:false,
    elapsed(){return Math.min(limit,(frozen??performance.now())-origin)},
    freeze(){frozen??=performance.now()},
    resume(){
      this.epoch++
      onResume?.(this.elapsed())
      origin+=performance.now()-frozen
      frozen=null
    }
  }
}
async function chooseCalibration(){
  const dialog=$('calChoice')
  drawGrid($('savedDiagram'),pointCount)
  $('savedPoints').textContent='Hiệu chỉnh '+pointCount+' điểm'
  const date=new Date(calibration.date)
  $('savedTime').textContent=Number.isFinite(date.getTime())
    ?'Đã lưu lúc '+date.toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit'})+' · '+date.toLocaleDateString('vi-VN')
    :'Đã lưu trên thiết bị'
  dialog.returnValue=''
  dialog.showModal()
  await new Promise(resolve=>dialog.addEventListener('close',resolve,{once:true}))
  return dialog.returnValue
}

async function countdown(signal,resuming=false){
  const dialog=$('countdown')
  const duration=resuming?3000:5000
  $('countAction').textContent=resuming?'Tạm dừng':'Thoát'
  $('countTitle').textContent=resuming?'Sẵn sàng tiếp tục':'Chuẩn bị hiệu chỉnh '+pointCount+' điểm'
  $('countGuide').textContent=resuming?'Nhìn vào giữa màn hình để tiếp tục quan sát.':'Giữ đầu ổn định và nhìn thẳng vào màn hình.'
  dialog.showModal()
  const close=()=>dialog.close()
  signal.addEventListener('abort',close,{once:true})
  const start=performance.now()
  let previous
  try{
    while(true){
      signal.throwIfAborted()
      const remaining=duration-(performance.now()-start)
      if(remaining<=0)break
      $('countArc').style.strokeDashoffset=1-remaining/duration
      const seconds=Math.ceil(remaining/1000)
      if(previous!==seconds){
        previous=seconds
        const number=$('countNumber')
        number.textContent=seconds
        if(!matchMedia('(prefers-reduced-motion: reduce)').matches)
          number.animate([{opacity:.4,transform:'scale(.9)'},{opacity:1,transform:'scale(1)'}],200)
      }
      await new Promise(requestAnimationFrame)
    }
  }finally{
    signal.removeEventListener('abort',close)
    if(!signal.aborted)close()
  }
}
$('countdown').oncancel=e=>{e.preventDefault();interrupt()}
let resuming
function interrupt(){
  const clock=observation
  if(!clock){stop();return}
  if(clock.done||clock.paused&&!resuming)return
  resuming?.abort()
  resuming=null
  clock.freeze()
  heatOverlay.clear()
  $('pauseInfo').textContent='Đã quan sát '+Number((clock.elapsed()/1000).toFixed(1)).toLocaleString('vi-VN')+' giây'
  $('resume').disabled=false
  if(!$('paused').open)$('paused').showModal()
}
$('paused').oncancel=e=>e.preventDefault()
$('resume').onclick=async()=>{
  const clock=observation
  if(!clock?.paused||clock.done||resuming)return
  const attempt=resuming=new AbortController()
  $('resume').disabled=true
  try{
    if(!fullscreen())await enter()
    await new Promise(requestAnimationFrame)
    if(attempt.signal.aborted)return
    if(!fullscreen()||!matches(measurement))throw Error('Hãy khôi phục kích thước màn hình ban đầu để tiếp tục hoặc chọn kết thúc và lưu.')
    $('paused').close()
    await countdown(attempt.signal,true)
    attempt.signal.throwIfAborted()
    clock.resume()
  }catch(e){
    if(!attempt.signal.aborted){
      if(!$('paused').open)$('paused').showModal()
      $('pauseInfo').textContent=e.message
      $('resume').disabled=false
    }
  }finally{
    if(resuming===attempt)resuming=null
  }
}
function finishObservation(){
  if(!observation||observation.done)return
  resuming?.abort()
  resuming=null
  observation.freeze()
  observation.done=true
  $('finish').hidden=true
  $('paused').close()
}
$('endSession').onclick=finishObservation
function showCameraAction(ready){
  delete $('go').dataset.phase
  $('go').removeAttribute('aria-label')
  const cached=hybrid()&&modelReady()
  $('loadLabel').hidden=ready||cached
  $('cameraLabel').hidden=ready||!cached
  $('fullscreenLabel').hidden=!ready
}
function stop(keepScreen=false){
  observation=null
  resuming?.abort()
  resuming=null
  $('calChoice').close()
  $('paused').close()
  active?.abort()
  active=null
  predictEyes=null
  engine=null
  $('engine').disabled=false
  video.srcObject?.getTracks().forEach(t=>t.stop())
  video.srcObject=null
  $('stage').hidden=true
  $('finish').hidden=true
  $('finish').onclick=null
  for(const el of document.querySelectorAll("header,main"))el.inert=false
  $('start').disabled=false
  measurement=null
  heatOverlay.clear()
  $('start').hidden=false
  $('led').classList.remove('on')
  $('cancel').hidden=$('redo').hidden=true
  showCameraAction(false)
  $('go').disabled=false
  $('feedback').textContent='Bật webcam để kiểm tra vị trí khuôn mặt.'
  if(keepScreen!==true){leave();syncScene()}
}
$('cancel').onclick=stop

window.addEventListener('keydown',e=>{
  if(e.key!=='Escape'||!active)return
  e.preventDefault()
  if(!e.repeat)interrupt()
})
window.addEventListener('pagehide',event=>{
  if(!event.persisted)releaseModel()
  stop()
})
document.addEventListener('visibilitychange',()=>{if(document.hidden&&active)stop()})
window.addEventListener('resize',()=>{
  status()
  if(measurement&&!matches(measurement)){
    if(observation){interrupt();return}
    stop()
    notify('Kích thước cửa sổ đã thay đổi. Hãy bắt đầu lại.')
  }
})
function fail(err,signal){
  if(signal.aborted)return
  stop()
  notify(err.name==='NotAllowedError'?'Hãy cấp quyền webcam trong trình duyệt.':
    ['NotFoundError','NotReadableError'].includes(err.name)?'Không mở được webcam. Hãy kiểm tra thiết bị.':
    err.name==='Error'?err.message:'Không kết nối được camera hoặc máy chủ. Hãy thử lại.')
}
const openCamera=()=>navigator.mediaDevices.getUserMedia({video:{width:{ideal:960},height:{ideal:540},facingMode:'user'},audio:false})
let initialCamera
async function requestCameraPermission(){
  if(!navigator.mediaDevices?.getUserMedia)return notify('Trình duyệt không hỗ trợ webcam. Hãy mở trang bằng HTTPS.')
  const permission=await navigator.permissions?.query({name:'camera'}).catch(()=>null)
  if(active||permission?.state==='granted')return
  if(permission?.state==='denied')return notify('Hãy cấp quyền webcam trong trình duyệt.')
  try{
    initialCamera=openCamera()
    const stream=await initialCamera
    // The start handler takes ownership if clicked while the prompt is open.
    if(initialCamera)stream.getTracks().forEach(track=>track.stop())
  }catch(error){
    if(initialCamera)notify(error.name==='NotAllowedError'?'Hãy cấp quyền webcam trong trình duyệt.':'Không mở được webcam. Hãy kiểm tra thiết bị.')
  }finally{
    initialCamera=null
  }
}
requestCameraPermission()
$('start').onclick=async()=>{
  active=new AbortController()
  const {signal}=active
  const choice=$('engine').value
  $('engine').disabled=true
  $('start').disabled=true
  $('go').disabled=$('redo').hidden=true
  $('feedback').textContent=''
  const cached=choice!=='backend'&&modelReady()
  $('goMessage').textContent=choice==='backend'?'Đang kết nối máy chủ':cached?'Đang bật webcam':'Đang tải model'
  $('go').dataset.phase='loading'
  const firstSpin=cached?null:pause(800)
  $('cancel').hidden=false
  try{
    const camera=initialCamera??openCamera()
    initialCamera=null
    const stream=await camera
    if(signal.aborted){stream.getTracks().forEach(t=>t.stop());return}
    video.srcObject=stream
    $('start').hidden=true
    const [runtime]=await Promise.all([choice==='backend'?api('/health',signal):cachedInference(signal),video.play(),init()])
    signal.throwIfAborted()
    if(choice==='backend'){
      if(runtime.model!==model)throw Error('Phiên bản model không tương thích.')
      const post=pixels=>api('/predict',signal,pixels)
      predictEyes=runtime.stream==='/stream'?predictionChannel(API_URL,signal,post):post
      engine={provider:'backend'}
    }else{
      predictEyes=runtime.predict
      engine={provider:runtime.provider,threads:runtime.threads,tracking:'iris'}
    }
    if(firstSpin){
      await firstSpin
      signal.throwIfAborted()
      $('go').dataset.phase='success'
      $('go').setAttribute('aria-label','Đã tải model')
      await pause(850)
      signal.throwIfAborted()
    }
    showCameraAction(true)
    while(!signal.aborted&&$('stage').hidden){
      const ok=!!capture(video)
      const reuse=compatible(calibration)
      $('feedback').textContent=ok?'Đã nhận diện hai mắt. Giữ yên đầu.':'Nhìn thẳng vào webcam, mở mắt và đưa mặt vào giữa khung hình.'
      $('led').classList.toggle('on',ok)
      $('go').disabled=!ok
      $('redo').hidden=!reuse||!ok
      await pause(150)
    }
  }catch(e){fail(e,signal)}
}
function begin(redo){
  if(!active)return $('start').click()
  if(ranked&&!BOARD_URL){
    notify('Bảng xếp hạng đang ngoại tuyến. Dùng mũi tên để chuyển về luyện tập.')
    return
  }
  const duration=ranked?18:readDuration()
  if(duration===null){$('duration').focus();return}
  run(redo,duration)
}
$('go').onclick=()=>begin(false)
$('redo').onclick=()=>begin(true)
const sample=info=>predictSample(capture(video,info),predictEyes,info)
async function fit(signal){
  const points=[]
  for(const [x,y] of grids[pointCount]){
    signal.throwIfAborted()
    $('target').style.left=x*100+'%'
    $('target').style.top=y*100+'%'
    $('progress').textContent=(points.length+1)+' / '+pointCount
    await pause(650)
    const frames=(await collect({video,signal,ms:8000,clock:createClock(8000),limit:5,sample,local:engine.provider!=='backend'})).map(r=>r.features)
    if(frames.length<5)throw Error('Không thu đủ mẫu mắt. Hãy kiểm tra ánh sáng và kết nối.')
    points.push({x,y,features:frames[0].map((_,i)=>frames.map(f=>f[i]).sort((a,b)=>a-b)[2])})
  }
  const result=engine.provider==='backend'?await api('/calibrate',signal,JSON.stringify(points)):calibrate(points,model)
  if(hybrid())result.iris=irisCalibration(points)
  signal.throwIfAborted()
  const next={...result,point_count:pointCount,fullscreen:true,viewport:measurement,date:new Date().toISOString()}
  await storage('put',next,calKeys[pointCount])
  profiles[next.point_count]=next
  calibration=profiles[pointCount]
  status()
}
async function waitForRankedStart(continuePractice){
  const button=$('startRanked')
  button.hidden=false
  button.focus()
  const listeners=new AbortController()
  try{
    const options={signal:listeners.signal}
    let clock,started=false
    function start(){
      started=true
      clock.done=true
    }
    button.addEventListener('click',start,options)
    window.addEventListener('keydown',event=>{
      if(event.key==='Escape'||event.repeat||event.isComposing)return
      event.preventDefault()
      start()
    },options)
    // Drain frames in short batches so waiting never builds an unbounded recording.
    while(!started){
      clock=createClock(1000)
      await continuePractice(1000,clock)
    }
  }finally{
    listeners.abort()
    button.hidden=true
  }
}
async function warmupRanked(signal,measure,prime,render){
  const screen=$('warmup'),dot=$('redTarget'),bar=$('warmupProgress')
  const center={x:.5,y:.5}
  const footer=screen.querySelector('.warmupFooter')
  let nextAt=0,point=center
  function moveDot(t){
    if(t<nextAt)return
    nextAt=t+rankedIntervalMs
    const top=screen.firstElementChild.getBoundingClientRect().bottom
    const bottom=footer.getBoundingClientRect().top
    const height=Math.max(1,bottom-top)
    point=nextDot(point,rankedIntervalMs,{width:innerWidth,height})
    positionDot(dot,{x:point.x,y:(top+point.y*height)/innerHeight})
  }
  const origin=performance.now()
  async function phase(ms,clock=createClock(ms)){
    const offset=performance.now()-origin
    const frames=await collect({video,signal,clock,ms,local:engine.provider!=='backend',
      onFrame:(frame,start)=>render(frame,start,offset),
      sample(info,t){
        moveDot(offset+t)
        bar.value=Math.min(bar.max,(offset+t)/1000)
        return measure(info,offset+t,0)
      }})
    signal.throwIfAborted()
    // Use actual camera observations only. The cue never enters the filter.
    for(const {t,features} of frames)prime(offset+t,features)
    return frames
  }
  $('target').hidden=true
  $('progress').textContent=''
  $('warmupHint').textContent='Nhìn theo chấm đỏ'
  $('warmupDetail').textContent='Phần này không tính điểm'
  $('warmupStatus').textContent='Giữ đầu ổn định · Esc để thoát'
  bar.value=0
  positionDot(dot,center)
  screen.hidden=dot.hidden=false
  try{
    const ms=bar.max*1000
    const frames=await phase(ms)
    const recent=frames.filter(frame=>frame.t>=ms-600)
    if(recent.length<5||ms-recent.at(-1).t>=180)
      throw Error('Chưa nhận diện mắt ổn định. Hãy nhìn thẳng vào webcam và thử lại.')
    bar.value=bar.max
    $('warmupHint').textContent='Đã ổn định'
    $('warmupDetail').textContent='30 chấm trong 18 giây'
    $('warmupStatus').textContent='Hoặc nhấn phím bất kỳ để bắt đầu · Esc để thoát'
    await waitForRankedStart(phase)
    signal.throwIfAborted()
    const filterOffset=performance.now()-origin
    heatOverlay.clear()
    positionDot(dot,center)
    $('warmupHint').textContent='Nhìn vào chấm giữa màn hình'
    $('warmupStatus').textContent='Đang kết nối lượt thi…'
    const submit=await startRound(signal)
    signal.throwIfAborted()
    return {submit,filterOffset}
  }finally{
    screen.hidden=dot.hidden=true
  }
}
async function run(redo,duration){
  const {signal}=active
  const selected=slides.current()
  try{
    $('go').disabled=true
    $('redo').hidden=true
    $('stage').hidden=false
    slides.stop()
    syncScene()
    for(const el of document.querySelectorAll("header,main"))el.inert=true
    $('stimulus').hidden=true
    $('progress').textContent=''
    $('target').hidden=true
    await enter()
    if(signal.aborted){leave();return}
    await pause(450)
    signal.throwIfAborted()
    if(!fullscreen())throw Error('Đã thoát toàn màn hình.')
    measurement=viewport()
    const canReuse=compatible(calibration)&&matches(calibration.viewport)
    let needsFit=redo||!canReuse
    if(!needsFit){
      const choice=await chooseCalibration()
      signal.throwIfAborted()
      if(!choice)return stop()
      needsFit=choice==='redo'
    }
    if(needsFit)await countdown(signal)
    signal.throwIfAborted()
    $('target').hidden=false
    if(needsFit)await fit(signal)
    signal.throwIfAborted()
    const img=$('stimulus')
    if(!dynamic){
      img.src=selected.src
      await img.decode()
    }
    signal.throwIfAborted()
    const samples=[],rawSamples=[]
    const fast=engine.tracking==='iris'
    const diagnostics={skippedBusy:0,losses:[],timings:[],filter:fast?'steady-v1':'adaptive-v1',engine}
    diagnostics.liveFilter=fast?'pursuit-v2':'adaptive-v1'
    diagnostics.liveHeatmap='spatial-300'
    let shiftX=0,correct,stable
    const poses=new WeakMap()
    if(fast&&$('live').checked){
      $('target').style.left=$('target').style.top='50%'
      $('progress').textContent='Nhìn vào tâm chấm trong 3 giây để căn vùng nhìn'
      const {shift,cue}=await measureCenter(video,signal,calibration,predictEyes,true)
      shiftX=shift
      correct=headCompensation(cue,calibration)
      if(correct){
        stable=fixation(measurement,cue)
        diagnostics.liveFilter='fixed-x-fixation-trail'
      }
      diagnostics.liveShiftX=shiftX
    }
    const locate=features=>fast?features:project(features,calibration)
    const liveFilter=stable??(fast?pursuitFilter(measurement):adaptiveFilter(measurement))
    const filter=fast?steadyFilter(measurement):adaptiveFilter(measurement)
    const track=fast?irisTracker(calibration,predictEyes,diagnostics,signal):null
    const measure=fast?(info,t,epoch)=>track(capture(video,info,track.needsPixels(t,epoch),undefined,
      correct?(...args)=>poses.set(info,faceSlope(...args)):undefined),t,epoch,info):sample
    let lastLive=-1
    function render({t,features,epoch,info},start,offset){
      const time=offset+t
      if(time<=lastLive||!$('live').checked)return
      lastLive=time
      const point=locate(features)
      const position=liveFilter(time,correct?[correct(time,point,poses.get(info))[0],point[1]]:point,epoch)
      heatOverlay.add(alignLivePoint(position,shiftX),painted=>{info.paintMs=painted-start},time)
    }
    let warmup
    if(ranked){
      warmup=await warmupRanked(signal,measure,(t,features)=>filter(t,locate(features)),render)
      track?.resetStats()
    }else{
      $('target').style.left=$('target').style.top='50%'
      const instruction=dynamic?'Nhìn theo chấm đỏ':'Quan sát ảnh'
      $('progress').textContent=instruction+(duration?' trong '+duration+' giây':' · Nhấn “Kết thúc và lưu” khi xong')
      await pause(1000)
    }
    signal.throwIfAborted()
    $('target').hidden=true
    $('progress').textContent=''
    img.hidden=dynamic
    // Freeze filter time during the server handshake.
    const offset=warmup?.filterOffset??0
    const submit=warmup?.submit
    const targets=[],missing=[]
    const ms=duration?duration*1000:Infinity
    // A pause interrupts a continuous fixation even though session time stops.
    const clock=observation=createClock(ms,t=>{if(dynamic)missing.push(t)})
    const intervalMs=ranked?rankedIntervalMs:$('dotSpeed').valueAsNumber
    const endDots=dynamic?presentDots($('stage'),$('redTarget'),targets,clock,ms,signal,intervalMs):null
    if(!duration){
      $('finish').hidden=false
      $('finish').onclick=finishObservation
    }
    const frames=await collect({video,signal,ms,sample:(info,t)=>measure(info,offset+t,clock.epoch),
      onFrame:(frame,start)=>render(frame,start,offset),clock,diagnostics,local:engine.provider!=='backend'})
    endDots?.()
    const seconds=clock.elapsed()/1000
    // HTTP fallback can resolve out of order. Replay in capture order for scoring.
    for(const {t,features,epoch,info} of frames){
      const raw=locate(features)
      rawSamples.push([t,...raw])
      samples.push([t,...filter(offset+t,raw,epoch)])
      diagnostics.timings.push(Object.fromEntries(Object.entries(info).map(([key,v])=>[key,Math.round(v*100)/100])))
    }
    diagnostics.losses.sort((a,b)=>a[0]-b[0])
    for(const [t] of diagnostics.losses)missing.push(t)
    signal.throwIfAborted()
    if(!samples.length&&!dynamic)throw Error('Không đủ mẫu để lập bản đồ. Hãy thử lại.')
    stop(true)
    const session={id:new Date().toISOString(),name:dynamic?'Ảnh động':selected.name,
      viewport:calibration.viewport,liveGaze:$('live').checked,seconds,calibration,samples,rawSamples,diagnostics}
    if(dynamic){
      session.duration=duration
      session.intervalMs=intervalMs
      session.targets=targets
      session.missing=missing.sort((a,b)=>a-b)
      session.score=evaluateTargets(targets,samples,session.viewport,seconds*1000,missing)
      if(submit){
        session.ranked=true
        if(seconds<18||targets.length!==30||!samples.length){
          session.rankMessage='Lượt thi chưa đủ 30 chấm, 18 giây hoặc thiếu dữ liệu mắt. Không cộng Elo.'
        }else{
          $('saving').showModal()
          try{session.award=await submit(session.score.hits)}
          catch{session.rankMessage='Chưa xác nhận được điểm. Hãy kiểm tra bảng xếp hạng.'}
          finally{$('saving').close()}
        }
      }
    }else session.image=selected.src
    try{await storage('put',session,session.id);await reload()}
    catch{session.unsaved=true}
    show(session)
  }catch(e){fail(e,signal)}
}

let movieBlob,encoding
function clearReplay(){
  encoding?.abort()
  encoding=null
  movieBlob=null
  const player=$('movie')
  player.pause()
  if(player.hasAttribute('src')){
    URL.revokeObjectURL(player.src)
    player.removeAttribute('src')
    player.load()
  }
}
function show(session){
  clearReplay()
  showAward(session)
  $('remove').hidden=!!session.ranked
  $('cal').hidden=!!session.synthetic
  current=session
  const score=session.score
  $('score').hidden=$('criteria').hidden=$('retry').hidden=$('replay').hidden=!score
  $('result').classList.toggle('scored',!!score)
  if(score){
    $('rate').textContent=percent(score.rate)+'%'
    $('rate').style.setProperty('--percent',score.rate*100+'%')
    $('score').style.setProperty('--accuracy',tone(score.rate))
    $('hits').textContent=score.hits+' / '+score.total
    $('misses').textContent=score.total-score.hits
    const empty=session.targets.filter(t=>!t.sampleCount).length
    $('criteria').textContent='Tính trúng khi nhìn trong bán kính '+Math.round(score.radiusPx)+' px ít nhất '+score.dwellMs+' ms liên tục.'+
      (empty?' Có '+empty+' chấm không thu được mẫu mắt, tính là bỏ lỡ.':'')
  }
  $('stats').textContent=(session.unsaved?'Bộ nhớ đầy, hãy tải phiên xuống. ':'')+session.name+' · '+Number(session.seconds.toFixed(3))+' giây · '+session.samples.length+' mẫu · '+(session.samples.length/session.seconds).toFixed(1)+' mẫu/s'
  if(score)$('stats').textContent+=' · '+dotTime(session.intervalMs??1000)
  if(session.diagnostics?.engine?.provider==='backend')$('stats').textContent+=' · Máy chủ'
  $('result').showModal()
  syncScene()
  draw(true)
}
function draw(heat){
  $('movie').pause()
  $('movie').hidden=$('saveMovie').hidden=true
  $('replay').classList.remove('chosen')
  $('plot').hidden=$('png').hidden=false
  $('heat').classList.toggle('chosen',heat)
  $('path').classList.toggle('chosen',!heat)
  $('legend').textContent=heat?'Xanh → vàng → đỏ biểu thị thời gian nhìn tích lũy tăng dần.':'Chấm xanh là điểm đầu. Đường trắng nối các mẫu theo thời gian.'
  if(current.targets)$('legend').textContent+=' Vòng tròn đánh số theo thứ tự xuất hiện. Xanh ngọc là trúng, đỏ là bỏ lỡ.'
  plot($('plot'),current,heat)
}
$('replay').onclick=async()=>{
  for(const tab of ['heat','path','replay'])$(tab).classList.toggle('chosen',tab==='replay')
  $('plot').hidden=$('png').hidden=true
  $('legend').textContent='Đang dựng video trên thiết bị…'
  if(encoding)return
  if(!movieBlob){
    const controller=encoding=new AbortController()
    const {signal}=controller
    try{
      const {encodeReplay}=await import('./replay.js')
      signal.throwIfAborted()
      const blob=await encodeReplay(current,signal,percent=>{
        if(!signal.aborted&&$('plot').hidden)$('legend').textContent='Đang dựng video · '+percent+'%'
      })
      if(signal.aborted)return
      movieBlob=blob
      $('movie').src=URL.createObjectURL(blob)
    }catch{
      if(!signal.aborted&&$('plot').hidden)$('legend').textContent='Không thể tạo video. Hãy mở phiên bằng Chrome hoặc Edge có hỗ trợ WebCodecs.'
      return
    }finally{
      if(encoding===controller)encoding=null
    }
  }
  if(!$('plot').hidden)return
  $('movie').hidden=$('saveMovie').hidden=false
  $('legend').textContent='Chấm đỏ là mục tiêu. Vùng màu mô phỏng ánh nhìn theo thời gian lấy mẫu.'
  $('movie').play().catch(()=>{})
}
$('saveMovie').onclick=()=>download('gazelab.webm',movieBlob,'video/webm')
$('retry').onclick=()=>{
  $('result').close()
  switchTab('studio')
  setRanked(false)
  $('dotSpeed').value=current.intervalMs??1000
  setMode(true)
  if(current.ranked)setRanked(true)
  $('points').querySelector('[value="'+(current.calibration.point_count??9)+'"]').click()
  $('duration').value=current.duration
  readDuration()
  $('live').checked=current.liveGaze
  $('start').click()
}
$('heat').onclick=()=>draw(true)
$('path').onclick=()=>draw(false)
$('close').onclick=()=>$('result').close()
$('save').onclick=()=>download('session.json',current)
$('cal').onclick=()=>download('calibration.json',current.calibration)
$('png').onclick=()=>$('plot').toBlob(blob=>download('gaze.png',blob,'image/png'))
$('csv').onclick=()=>{
  const header='time_ms,x_normalized,y_normalized'
  if(!current.rawSamples)return download('gaze.csv',header+'\n'+current.samples.join('\n'),'text/csv')
  const columns=['detectMs','cropMs','requestMs','inferenceMs','overheadMs','outputMs','paintMs']
  const rows=current.samples.map((s,i)=>[...s,...current.rawSamples[i].slice(1),
    ...columns.map(key=>current.diagnostics.timings[i][key])])
  download('gaze.csv',[header+',raw_x,raw_y,'+columns.join(','),...rows].join('\n'),'text/csv')
}
$('remove').onclick=async()=>{
  if(!current||current.ranked)return
  if(!confirm('Xóa phiên này khỏi thiết bị?'))return
  await storage('delete',current.id)
  $('result').close()
  await reload()
  if(!$('library').hidden)switchTab('history')
  if(!$('dashboard').hidden)switchTab('metrics')
}

if(new URLSearchParams(location.search).get('tab')==='ranks')switchTab('ranks')
