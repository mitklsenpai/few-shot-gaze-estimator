import {radar,bindRadar} from './radar.js'
import './stats.css'
import {storage} from './store.js'

import {bands,percent,tone,summarize,aggregate} from './accuracy.js'

const layout=window.matchMedia('(max-width:620px)')
const pct=v=>v==null?'—':num(percent(v))+'%'
const num=v=>v==null?'—':v.toLocaleString('vi-VN',{maximumFractionDigits:1})
const fields=[
  ['Độ chính xác',r=>r.rate,pct],
  ['Mẫu/giây',r=>r.seconds?r.count/r.seconds:null,num],
  ['Thời gian',r=>r.seconds,v=>num(v)+' s'],
  ['Chấm trúng',r=>r.total?r.hits:null,num]
]
function chart(w,h,title,body){
  return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${title}">${body}</svg>`
}
function trend(rows,index){
  const [name,get,format]=fields[index]
  const data=rows.filter(r=>get(r)!=null).reverse()
  if(!data.length)return '<div class="no-chart">Chọn Ảnh động để đo số chấm nhìn trúng.</div>'
  const max=index===0?1:Math.max(4,Math.ceil(Math.max(...data.map(get))/4)*4)
  const compact=layout.matches
  const width=compact?390:748
  const x=i=>data.length===1?width/2:64+i*(width-98)/(data.length-1)
  const y=v=>230-210*v/max
  let grid='',dots=''
  for(let i=0;i<=4;i++){
    const v=i*max/4
    grid+=`<path d="M50 ${y(v)}H${width-22}"/><text x="43" y="${y(v)+4}" text-anchor="end">${format(v)}</text>`
  }
  const step=Math.ceil(data.length/(compact?5:10))
  data.forEach((r,i)=>{
    const v=get(r)
    const date=new Date(r.id)
    grid+=`<path stroke-dasharray="12 8" d="M${x(i)} 20V230"/>`
    if((data.length-1-i)%step===0)grid+=`<text x="${x(i)}" y="253" fill="#61c9ff">${date.getDate()}/${date.getMonth()+1}</text>`
    dots+=`<circle cx="${x(i)}" cy="${y(v)}" r="${compact&&data.length>30?2.5:4}" fill="${tone(r.rate)}"><title>${date.toLocaleString('vi-VN')} · ${name} · ${format(v)}${index?` · ${pct(r.rate)}`:""}</title></circle>`
  })
  return chart(width,268,name,grid+`<polyline points="${data.map((r,i)=>[x(i),y(get(r))].join(',')).join(' ')}" fill="none" stroke="#55bfff" stroke-width="1.7"/>`+dots)
}
function bars(bins){
  const max=Math.max(4,Math.ceil(Math.max(...bins)/4)*4)
  let body=''
  for(let i=0;i<=4;i++)body+=`<path d="M31 ${167-i*36}H377"/><text x="24" y="${171-i*36}" text-anchor="end">${max*i/4}</text>`
  bins.forEach((v,i)=>{
    const x=66+i*69,h=144*v/max
    const {color,label}=bands[i]
    body+=`<path d="M${x} 23V167"/><g fill="${color}"><title>${label} · ${v} phiên</title>
      <rect x="${x-16}" y="${167-h}" width="32" height="${h}"/><text y="${160-h}" x="${x}">${v}</text><text font-size="12" x="${x}" y="186">${label}</text></g>`
  })
  return chart(384,196,'Số phiên theo độ chính xác',body)
}
const tiles=items=>items.map(([k,v])=>`<div><strong>${v}</strong>${k}</div>`).join('')
export async function dashboard(root,keys,show,current){
  root.innerHTML=`<div class="profile"></div><div class="stats-body">
    <div class="ribbon"></div>
    <div class="stats-panel"><div class="stats-nav">
    ${fields.map(([name],i)=>`<button data-index="${i}">${name}</button>`).join('')}
    <select aria-label="Số phiên gần nhất">${[10,20,50].map(n=>`<option value="${n}" ${n===20?'selected':''}>${n} phiên</option>`).join('')}</select></div>
    <div class="graphs" aria-live="polite">Đang tải…</div></div></div>`
  const find=s=>root.querySelector(s)
  const cache=[]
  let index=0,version=0,nextKey=0
  layout.onchange=()=>{
    if(current())find('[aria-pressed=true]')?.click()
  }
  async function refresh(){
    const token=++version
    const limit=Math.min(keys.length,Number(find('select').value))
    // Static images do not consume a slot in the selected window.
    while(cache.length<limit&&nextKey<keys.length){
      const session=await storage('get',keys[nextKey])
      if(!current()||token!==version)return
      nextKey++
      const row=summarize(session)
      if(row)cache.push(row)
    }
    const rows=cache.slice(0,limit)
    const n=rows.length
    const {hits,total,seconds,count,rate,streak,best,bins,metrics}=aggregate(rows)
    const perfect=rows.filter(r=>r.rate===1).length
    const demos=rows.filter(r=>r.synthetic).length
    const average=n?num(seconds/n)+' s':'—'
    find('.profile').innerHTML=`<div class="shield" style="--accent:${rate==null?'#8498ac':tone(rate)}">
      <strong>Chỉ số của tôi</strong><span>${pct(rate)}</span>Độ chính xác
      <div>${num(seconds)} giây quan sát</div>${demos?`<div>Có ${demos} phiên mẫu</div>`:''}</div>
      <div class="stat-tiles">${tiles([['Số phiên',n],['Tổng chấm',total],['Nhìn trúng',hits],['Bỏ lỡ',total-hits],['Cao nhất',pct(best)],['Chuỗi trúng',streak]])}</div>`
    const scoreButton=(r,i,recent=false)=>`<button style="--accent:${tone(r.rate)}" title="${new Date(r.id).toLocaleString('vi-VN')} · ${pct(r.rate)} · ${r.hits}/${r.total} chấm" data-row="${i}">${percent(r.rate,0)}${recent?'%':''}</button>`
    find('.ribbon').innerHTML=`<div class="scores" aria-label="Điểm các phiên ảnh động gần nhất (%)">${Array.from({length:20},(_,i)=>rows[i]?scoreButton(rows[i],i):'<span></span>').join('')}</div>
      <div class="stat-tiles">${tiles([['Tỷ lệ trúng',pct(rate)],['Trúng hết',perfect],['Thời gian TB',average],['Mẫu nhìn',num(count)]])}</div>`
    const details=[['Số phiên',n],['Thời gian TB',average],['Trúng hết',perfect],['Hiệu chuẩn 5 điểm',rows.filter(r=>r.points===5).length],['Trúng',hits],['Hiệu chuẩn 9 điểm',rows.filter(r=>r.points===9).length],['Bỏ lỡ',total-hits],['Mẫu/giây',seconds?num(count/seconds):'—']]
    find('.graphs').innerHTML=n?`<div class="trend"></div><div class="stats-bottom"><div>${radar(metrics)}
      <h3>Phiên gần đây</h3><div class="recents">${rows.slice(0,5).map((r,i)=>scoreButton(r,i,true)).join('')}</div></div>
      <div><div class="details">${details.map(([k,v])=>`<div>${k}<strong>${v}</strong></div>`).join('')}</div>
      <h3>Số phiên theo độ chính xác</h3>${bars(bins)}</div></div>`:
      `<div class="no-chart">Chưa có điểm. Hãy hoàn thành một phiên ảnh động để xem chỉ số.</div>${radar(metrics)}`
    bindRadar(root)
    root.querySelectorAll('[data-row]').forEach(btn=>btn.onclick=async()=>{
      const session=await storage('get',rows[btn.dataset.row].id)
      if(current()&&session)show(session)
    })
    function select(i){
      index=i
      root.querySelectorAll('[data-index]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.index)===i))
      if(n)find('.trend').innerHTML=trend(rows,i)
    }
    root.querySelectorAll('[data-index]').forEach(btn=>btn.onclick=()=>select(Number(btn.dataset.index)))
    select(index)
  }
  find('select').onchange=refresh
  await refresh()
}
