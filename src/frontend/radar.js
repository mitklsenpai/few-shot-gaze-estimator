import {tone} from './accuracy.js'
import {grades,grade} from './skills.js'

const color=score=>score==null?'#a7b8cc':tone(score/100)
function summary(m){
  if(m.score==null)return 'Chưa đủ dữ liệu · '+m.detail
  let value=Number(m.score.toFixed(1))
  if(grade(value)!==m.rank)value-=.1
  return value.toLocaleString('vi-VN',{maximumFractionDigits:1})+'/100 · '+m.detail
}

function help(metrics){
  const rows=metrics.map(m=>`<div class="rule"><strong>${m.name}</strong>
    <span style="color:${color(m.score)}">${m.rank}</span>
    <div>${summary(m)}</div><p>${m.description}</p></div>`).join('')
  const table=grades.map(([rank,min],i)=>`<div><strong style="color:${color(min)}">${rank}</strong>
    ${min}${i?' – &lt;'+grades[i-1][1]:' – 100'}</div>`).join('')
  return `<section id="rank-help" popover="auto" aria-labelledby="rank-title">
    <div class="row"><h2 id="rank-title">Cách tính và xếp hạng</h2>
      <button popovertarget="rank-help" popovertargetaction="hide" aria-label="Đóng chú thích">×</button></div>
    <h4>Bảng quy đổi hạng</h4><div class="rank-table">${table}</div>
    <p>Dấu — nghĩa là chưa đủ dữ liệu để xếp hạng.</p>
    ${rows}
  </section>`
}

export function radar(metrics){
  const point=(i,r)=>[180+r*Math.sin(Math.PI*i/3),135-r*Math.cos(Math.PI*i/3)]
  const poly=scale=>metrics.map((m,i)=>point(i,85*scale(m)).join(',')).join(' ')
  let body=''
  for(let i=5;i>0;i--)body+=`<polygon points="${poly(()=>i/5)}" stroke="#7396ba" fill="#ffffff05"/>`
  const complete=metrics.every(m=>m.score!=null)
  for(let i=0;i<6;i++)body+=`<path d="M180 135L${point(i,85)}"/>`
  if(complete)body+=`<polygon points="${poly(m=>m.score/100)}" stroke="#31e3c1" fill="#14dbb64d" stroke-width="2"/>`
  // Leave a gap on missing axes instead of plotting an artificial zero.
  else metrics.forEach((m,i)=>{
    const next=metrics[(i+1)%6]
    if(m.score==null||next.score==null)return
    const edge=point(i,m.score*.85)+' '+point(i+1,next.score*.85)
    body+=`<polygon points="180,135 ${edge}" fill="#14dbb64d"/><polyline points="${edge}" fill="none" stroke="#31e3c1" stroke-width="2"/>`
  })
  metrics.forEach((m,i)=>{
    const [x,y]=point(i,121)
    const tint=color(m.score)
    const label=m.name+' · '+m.rank+' · '+summary(m)
    body+=`<g tabindex="0" role="img" aria-label="${label}" data-axis="${i}">`
    if(m.score!=null){
      const [cx,cy]=point(i,m.score*.85)
      if(metrics[(i+5)%6].score==null&&metrics[(i+1)%6].score==null)
        body+=`<line x1="180" y1="135" x2="${cx}" y2="${cy}" stroke="${tint}" stroke-width="2.5"/>`
      body+=`<circle cx="${cx}" cy="${cy}" r="4" fill="${tint}"/>`
    }
    body+=`<text x="${x}" y="${y}" font-weight="600">${m.name}</text><text x="${x}" y="${y+20}" fill="${tint}" font-weight="700" font-size="18">${m.rank}</text></g>`
  })
  return `<div class="radar">
    <h3>Chỉ số ánh nhìn <button class="rank-info" aria-label="Xem cách tính và bảng quy đổi hạng" aria-controls="rank-help" aria-expanded="false"><span>?</span></button></h3>
    ${help(metrics)}
    <svg viewBox="0 0 360 280" aria-label="Sáu chỉ số ánh nhìn">${body}</svg>
    <div class="axis-readout"></div></div>`
}

export function bindRadar(root){
  const btn=root.querySelector('.rank-info')
  const panel=root.querySelector('#rank-help')
  let pinned=false,timer
  const cancel=()=>clearTimeout(timer)
  function open(){
    cancel()
    if(!btn.isConnected)return
    panel.showPopover()
    const box=btn.getBoundingClientRect()
    const left=Math.min(root.querySelector('.radar').getBoundingClientRect().right+4,innerWidth-panel.offsetWidth-14)
    panel.style.left=Math.max(10,left)+'px'
    panel.style.top=Math.max(10,Math.min(box.top-40,innerHeight-panel.offsetHeight-12))+'px'
  }
  function closeSoon(){
    cancel()
    if(!pinned)timer=setTimeout(()=>panel.hidePopover(),450)
  }
  btn.onpointerenter=e=>{
    if(e.pointerType==='mouse')timer=setTimeout(open,220)
  }
  btn.onpointerleave=closeSoon
  btn.onclick=()=>{
    if(pinned){panel.hidePopover();return}
    pinned=true
    open()
    panel.querySelector('button').focus({preventScroll:true})
  }
  panel.onpointerenter=cancel
  panel.onpointerleave=closeSoon
  panel.ontoggle=e=>{
    const visible=e.newState==='open'
    btn.setAttribute('aria-expanded',visible)
    if(!visible){pinned=false;cancel()}
  }
  const readout=root.querySelector('.axis-readout')
  for(const axis of root.querySelectorAll('[data-axis]')){
    axis.onpointerenter=axis.onfocus=axis.onclick=()=>readout.textContent=axis.getAttribute('aria-label')
    axis.onpointerleave=axis.onblur=()=>readout.textContent=''
  }
}
