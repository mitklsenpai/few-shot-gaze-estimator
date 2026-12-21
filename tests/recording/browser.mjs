import {analyzeRun} from '../motion/analyze-run.mjs'
import {extract} from './replay.mjs'
import {variant} from './strategies.mjs'

const el=id=>document.getElementById(id)
const label=id=>id.startsWith('original-')?'Gốc · '+id.slice(9):new Date(id).toLocaleString('vi-VN')
const db=new Promise((resolve,reject)=>{
  const open=indexedDB.open('gazelab-benchmark',1)
  open.onupgradeneeded=()=>open.result.createObjectStore('records')
  open.onsuccess=()=>resolve(open.result)
  open.onerror=()=>reject(open.error)
})

async function access(op,...args){
  const database=await db
  return new Promise((resolve,reject)=>{
    const tx=database.transaction('records',op.startsWith('get')?'readonly':'readwrite')
    const request=tx.objectStore('records')[op](...args)
    tx.oncomplete=()=>resolve(request.result)
    tx.onabort=()=>reject(tx.error)
  })
}

export async function saveVideo(profile,metadata,video){
  const id=new Date().toISOString()
  await access('put',{profile,metadata,video},id)
  return id
}

export async function local(path,body,headers){
  if(path==='/profile')return body?access('put',JSON.parse(body),'profile'):access('get','profile')
  if(path!=='/record')throw Error('Yêu cầu không hợp lệ.')
  const size=Number(headers['X-Manifest'])
  const metadata=JSON.parse(await body.slice(0,size).text())
  const profile=await access('get','profile')
  if(profile?.id!==metadata.profileId)throw Error('Hiệu chỉnh đã thay đổi.')
  return saveVideo(profile,metadata,body.slice(size))
}

async function importFile(file){
  const header=await file.slice(0,16).text()
  if(!/^GAZELAB1\d{8}$/.test(header))throw Error('Cần gói .gaze có video và hiệu chỉnh.')
  const end=16+Number(header.slice(8))
  const m=JSON.parse(await file.slice(16,end).text())
  if(m.schema!==1||m.centerMs!==3000||m.duration!==42000||!m.profile?.calibration?.iris||
     !m.frames?.length||!m.targets?.length||!m.frames.every(f=>Number.isInteger(f.size)&&f.size>0)||
     m.frames.reduce((n,f)=>n+f.size,end)!==file.size)throw Error('Dữ liệu benchmark không đầy đủ.')
  const bytes=await file.slice(end).arrayBuffer()
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),
    b=>b.toString(16).padStart(2,'0')).join('')
  if(hash!==m.videoHash)throw Error('Video không khớp dữ liệu gốc.')
  const id='original-'+hash.slice(0,12)
  await access('put',{profile:m.profile,metadata:m,video:new Blob([bytes])},id)
  return id
}

export async function setupImport(){
  const picker=el('importFile'),select=el('calibrationMode')
  picker.onchange=async()=>{
    if(!picker.files.length)return
    picker.disabled=true
    el('importStatus').textContent='Đang kiểm tra và lưu video…'
    try{
      const id=await importFile(picker.files[0])
      location.replace(location.pathname+'?selected='+id)
    }catch(e){el('importStatus').textContent=e.message;picker.disabled=false}
  }
  const ids=(await access('getAllKeys')).filter(key=>key!=='profile').reverse()
  if(select)for(const id of ids)select.add(new Option(label(id),id))
  const selected=new URLSearchParams(location.search).get('selected')
  if(ids.includes(selected)){
    if(select)select.value=selected
    el('importStatus').textContent='Đã nhập video và hiệu chỉnh gốc.'
  }
  return ids
}

export async function originalProfile(id){
  return (await access('get',id))?.profile
}

export function showRuns(runs){
  const root=el('report')
  root.replaceChildren()
  for(const run of runs){
    if(!run.samples.length)throw Error('Không nhận diện được mắt trong lượt này.')
    const m=analyzeRun(run,run.offline?'v4':undefined)
    const cells=[
      ['Sai số trung bình',m.displayCheck.errorPx,'px'],
      ['Lệch ngang',m.displayCheck.medianXPx,'px'],
      ['Rung giữa hai mẫu',m.errors[0].glowStepPx,'px'],
      ['Số mẫu mắt',m.n,''],
      ...['near','far'].map(k=>[k==='near'?'Bước gần':'Bước xa',
        m.steps[k].filter(t=>t!==null).length,'/ '+m.steps[k].length]),
      ...m.motion.map(r=>['Trễ '+({vertical:'dọc',horizontal:'ngang',diagonal:'chéo'}[r.phase])+
        ' · '+r.axis.toUpperCase(),r.displayAddedMs,'ms'])
    ]
    if(runs.length>1){
      const heading=document.createElement('h3')
      heading.style.gridColumn='1 / -1'
      heading.textContent=run.version
      root.append(heading)
    }
    for(const [label,value,unit] of cells){
      const cell=document.createElement('div'),number=document.createElement('strong')
      number.textContent=value==null?'—':value+' '+unit
      cell.append(label,number)
      root.append(cell)
    }
  }
}

export async function setupRecordings(){
  const select=document.querySelector('#recordings select')
  const ids=await setupImport()
  if(!ids.length)return false
  for(const id of ids)select.add(new Option(label(id),id))
  const selected=new URLSearchParams(location.search).get('selected')
  if(ids.includes(selected))select.value=selected
  el('recordings').hidden=false
  el('rerun').onclick=()=>location.assign('/record.html?run='+encodeURIComponent(select.value))
  el('remove').onclick=async()=>{
    if(!confirm('Xóa vĩnh viễn video và dữ liệu lượt này trong trình duyệt?'))return
    await access('delete',select.value)
    location.replace('/record.html')
  }
  const id=new URLSearchParams(location.search).get('run')
  if(!ids.includes(id))return false
  history.replaceState(null,'','/record.html')
  select.value=id
  const status=el('videoStatus')
  document.querySelector('details').hidden=true
  el('importBox').hidden=true
  el('recordings').hidden=true
  el('go').textContent='Ghi lượt mới'
  status.textContent='Đang nạp model và đọc video trong trình duyệt…'
  try{
    const {profile,metadata,video}=await access('get',id)
    const {frames,targets}=metadata
    const raw=await extract({profile,frames,video,centerMs:3000,signals:true,
      onProgress:t=>{status.textContent='Đang phân tích video · '+Math.floor(t/450)+'%'}})
    const {viewport,camera,calibration}=profile
    const inputs={viewport,calibration,cue:raw.centerFrames,samples:raw.samples}
    const runs=[['Lọc theo độ nhiễu',{pose:'fixed',poseAxis:'x',stable:true,trail:true}],
      ['Đối chứng',{pose:'off'}]].map(([version,options])=>{
      const result=variant(inputs,options)
      return {...result,version,offline:true,targets,duration:42000,viewport,camera,diagnostics:raw.diagnostics}
    })
    showRuns(runs)
    status.textContent='Đã chạy lại cùng video. Độ trễ hiển thị được mô phỏng theo thời gian ghi.'
  }catch(error){status.textContent=error.message}
  finally{
    el('recordings').hidden=false
    el('importBox').hidden=false
    document.querySelector('details').hidden=false
    el('go').disabled=false
    el('go').onclick=()=>location.reload()
  }
  return true
}
