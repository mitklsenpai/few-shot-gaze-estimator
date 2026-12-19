import './ranking.css'
import {bands} from './accuracy.js'

const $=id=>document.getElementById(id)
const key='gazelab.player.d1.'+BOARD_URL
const aliasKey=key+'.alias'
const fmt=n=>n.toLocaleString('vi-VN')
const initials=name=>Array.from(name.includes(' ')?name.split(' ').map(s=>Array.from(s)[0]).join(''):name).slice(0,2).join('').toUpperCase()
function load(){
  try{return JSON.parse(localStorage.getItem(key))}catch{return null}
}
function generateAlias(){
  const names=['Mây Trắng','Sao Băng','Gió Biển','Nắng Mai','Mèo Mun','Cá Heo','Sóc Nâu','Gấu Trúc',
    'Trăng Non','Én Nhỏ','Hải Âu','Thỏ Ngọc','Mưa Hè','Cáo Đỏ','Đom Đóm','Chim Sẻ']
  const [pick,number]=crypto.getRandomValues(new Uint32Array(2))
  return names[pick%names.length]+' '+String(number%1000000).padStart(6,'0')
}

function localAlias(){
  const name=generateAlias()
  try{
    if(!localStorage.getItem(aliasKey))localStorage.setItem(aliasKey,name)
    return localStorage.getItem(aliasKey)||name
  }catch{return name}
}
let player=load(),alias=player?.me.name??localAlias(),revision=0

function display(){
  const me=player?.me
  const name=me?.name??alias
  const summary=name+' · '+fmt(me?.elo??0)+' Elo'
  $('avatar').textContent=initials(name)
  $('avatar').title=summary
  $('avatar').setAttribute('aria-label','Hồ sơ người chơi · '+summary)
  $('myName').textContent=summary
  $('myPlace').textContent=me?'Hạng của bạn · #'+me.rank:'Hạng của bạn · Chưa xếp hạng'
}

function persist(data){
  localStorage.setItem(key,JSON.stringify(data))
  player=data
  display()
}

async function request(path,body,token=player?.token,signal){
  if(!BOARD_URL)throw Error('Bản này chưa kết nối bảng xếp hạng.')
  const headers={}
  if(token)headers.Authorization='Bearer '+token
  if(body)headers['Content-Type']='application/json'
  const timeout=AbortSignal.timeout(9000)
  let res,data
  try{
    res=await fetch(BOARD_URL+path,{headers,method:body?'POST':'GET',body:JSON.stringify(body),
      signal:signal?AbortSignal.any([signal,timeout]):timeout,cache:'no-store',credentials:'omit',redirect:'error'})
    data=await res.json()
  }catch{
    throw Error('Không kết nối được bảng xếp hạng. Bạn vẫn có thể luyện tập.')
  }
  if(!res.ok)throw Object.assign(Error(typeof data.detail==='string'?data.detail:'Dữ liệu chưa hợp lệ. Hãy thử lại.'),{status:res.status})
  return data
}

function profile(){
  const me=player?.me
  $('playerSummary').textContent=me?'Hạng #'+me.rank+' · '+fmt(me.elo)+' Elo':'Tên mặc định · 0 Elo. Tên sẽ hiển thị công khai khi bạn lưu hoặc bắt đầu thi.'
  $('nickname').value=me?.name??alias
  $('profileError').hidden=true
  $('savePlayer').textContent=me?'Lưu thay đổi':'Lưu tên'
  $('player').showModal()
  $('nickname').select()
}

// Serialize first registration and renames across tabs of the same browser.
async function saveProfile(editedName,signal){
  async function save(){
    signal?.throwIfAborted()
    const current=load()
    if(current && editedName===undefined){
      player=current
      display()
      return
    }
    if(player?.token && player.token!==current?.token)throw Error('Hồ sơ đã thay đổi. Hãy tải lại trang.')
    try{
      localStorage.setItem(key+'.test','1')
      localStorage.removeItem(key+'.test')
    }catch{throw Error('Hãy cho phép lưu dữ liệu trang để giữ tên và Elo.')}
    let name=editedName??alias
    for(let attempt=0;;attempt++){
      try{
        persist(await request('/profile',{name},current?.token??null))
        return
      }catch(error){
        if(editedName!==undefined||error.status!==409||attempt>=3)throw error
        name=generateAlias()
      }
    }
  }
  return navigator.locks?navigator.locks.request(key,save):save()
}

function cell(tag,text,cls){
  const el=document.createElement(tag)
  el.textContent=text
  if(cls)el.className=cls
  return el
}

const flames=new WeakMap()
function flameAvatar(index){
  const badge=cell('div','','flameAvatar')
  badge.setAttribute('aria-hidden','true')
  const fire=cell('div','','risingFire')
  badge.append(fire,cell('div','','monogram'))
  import('./podium-fire.js').then(({mountFire})=>mountFire(fire,index))
    .then(dispose=>{if(dispose)flames.set(badge,dispose)})
    .catch(error=>{console.warn('Using animated flame fallback',error);fire.replaceChildren();fire.classList.add('spriteFire')})
  return badge
}

function infiniteElo(){
  const score=cell('span','','infiniteElo')
  score.setAttribute('role','img')
  score.setAttribute('aria-label','Elo vô hạn')
  score.innerHTML=`<svg viewBox="0 0 64 32" aria-hidden="true">
    <path d="M32 16C24 6 21 4 16 4a12 12 0 0 0 0 24C27 28 37 4 48 4a12 12 0 0 1 0 24C43 28 40 26 32 16Z"
      fill="none" stroke="currentColor" stroke-width="5" stroke-linejoin="round"/>
  </svg>`
  return score
}

let retry,loading=false,pending=false
const visible=()=>!$('leaderboard').hidden&&!document.hidden

function stopBoard(){
  clearTimeout(retry)
  revision++
  pending=loading=false
  $('refreshBoard').disabled=false
}

export function syncBoard(){
  if(!visible())return stopBoard()
  if(!$('podium').childElementCount&&!$('standings').tBodies[0].rows.length)
    $('boardStatus').textContent='Đang tải bảng xếp hạng…'
  refreshBoard()
}

async function refreshBoard(){
  if(!visible())return
  if(loading){pending=true;return}
  clearTimeout(retry)
  loading=true
  const version=++revision
  const status=$('boardStatus'),podium=$('podium'),table=$('standings')
  $('refreshBoard').disabled=true
  try{
    const current=player,token=current?.token
    // An expired local credential must not hide the public standings.
    const {players,me}=await request('/leaderboard',undefined,token).catch(error=>{
      if(!token||error.status!==401)throw error
      return request('/leaderboard',undefined,null)
    })
    if(version!==revision||current!==player)return
    if(me)persist({me,token})
    const body=table.tBodies[0]
    body.replaceChildren()
    // Retain the three flames when standings refresh.
    const featured=players[0]?.infinite||players.length>=3 ? Math.min(3,players.length) : 0
    while(podium.childElementCount>featured){
      flames.get(podium.lastElementChild.firstElementChild)?.()
      podium.lastElementChild.remove()
    }
    function addRow({name,elo,rank},outside=false){
      const row=body.insertRow()
      row.insertCell().textContent='#'+rank
      const label=row.insertCell()
      label.textContent=name
      row.insertCell().textContent=fmt(elo)
      if(name===me?.name){
        row.classList.add('mine')
        if(outside)row.classList.add('outsideTop')
        label.append(cell('small','Bạn','youTag'))
      }
    }
    players.forEach(({name,elo,rank,infinite},i)=>{
      const mine=name===me?.name
      if(i<featured){
        let column=podium.children[i]
        if(!column){
          column=cell('div','','place')
          column.append(flameAvatar(i),cell('strong'),cell('span'),cell('b'))
          podium.append(column)
        }
        column.classList.toggle('mine',mine)
        column.querySelector('.monogram').textContent=initials(name)
        const label=column.querySelector('strong')
        label.textContent=name
        if(mine)label.append(cell('small','Bạn','youTag'))
        column.querySelector('span').replaceWith(infinite?infiniteElo():cell('span',fmt(elo)+' Elo'))
        column.querySelector('b').textContent='#'+rank
      }else addRow({name,elo,rank})
    })
    if(me&&!players.some(p=>p.name===me.name))addRow(me,true)
    table.hidden=body.rows.length===0
    status.textContent=token&&!me?'Hồ sơ không hợp lệ. Đang xem bảng công khai.':
      players.length?'':'Chưa có người chơi. Hãy bắt đầu lượt thi đầu tiên.'
  }catch(e){
    if(version===revision){status.textContent=e.message}
  }finally{
    if(version===revision){
      loading=false
      $('refreshBoard').disabled=false
      if(pending){pending=false;refreshBoard()}
      else if(BOARD_URL&&visible())retry=setTimeout(refreshBoard,15000)
    }
  }
}

export function setupRanking(play){
  for(const [i,band] of bands.entries()){
    const line=cell('div','','tier')
    line.style.setProperty('--level',band.color)
    line.append(cell('b','Top '+(i+1)),cell('span',band.label),cell('strong','+'+[40,20,10,5,1][i]+' Elo'))
    $('tiers').append(line)
  }
  display()
  $('saving').oncancel=e=>e.preventDefault()
  $('avatar').onclick=()=>profile()
  $('closePlayer').onclick=()=>$('player').close()
  $('player').oncancel=e=>{if($('savePlayer').disabled)e.preventDefault()}
  const toggle=$('toggleFire')
  function setMotion(enabled){
    toggle.setAttribute('aria-pressed',String(enabled))
    toggle.textContent=enabled?'Tạm dừng lửa':'Bật lửa động'
    $('podium').classList.toggle('paused',!enabled)
    toggle.dispatchEvent(new Event('firechange'))
  }
  const motionKey='gazelab.podium.motion'
  let preference=new URLSearchParams(location.search).get('fire')
  if(preference!=='on'&&preference!=='off'){
    try{preference=localStorage.getItem(motionKey)}catch{}
  }
  setMotion(preference==='on'||(preference!=='off'&&!matchMedia('(prefers-reduced-motion: reduce)').matches))
  toggle.onclick=()=>{
    const enabled=toggle.getAttribute('aria-pressed')!=='true'
    setMotion(enabled)
    try{localStorage.setItem(motionKey,enabled?'on':'off')}catch{}
    const url=new URL(location.href)
    if(url.searchParams.has('fire')){
      url.searchParams.delete('fire')
      history.replaceState(history.state,'',url)
    }
  }
  $('refreshBoard').onclick=refreshBoard
  document.addEventListener('visibilitychange',syncBoard)
  window.addEventListener('pagehide',stopBoard)
  window.addEventListener('pageshow',syncBoard)
  window.addEventListener('online',syncBoard)
  $('playRanked').onclick=play
  $('profileForm').onsubmit=async e=>{
    e.preventDefault()
    if($('savePlayer').disabled)return
    $('savePlayer').disabled=$('closePlayer').disabled=true
    $('profileError').hidden=true
    try{
      await saveProfile($('nickname').value.trim())
      $('player').close()
      refreshBoard()
    }catch(error){
      $('profileError').textContent=error.message
      $('profileError').hidden=false
    }finally{$('savePlayer').disabled=$('closePlayer').disabled=false}
  }
  window.addEventListener('storage',event=>{
    if(event.key===key||event.key===null){
      player=load()
      if(!player)alias=localAlias()
      display()
      refreshBoard()
    }else if(!player&&event.key===aliasKey){
      alias=localAlias()
      display()
    }
  })
}

export async function startRound(signal){
  await saveProfile(undefined,signal)
  signal.throwIfAborted()
  const token=player.token
  const {ticket,me}=await request('/start',{},token,signal)
  persist({me,token})
  // The ticket and player credential never go into a session or export.
  return async hits=>{
    const result=await request('/finish',{ticket,hits},token)
    if(player?.token===token)persist({me:result.me,token})
    return {tier:result.tier,points:result.points,previousRank:result.previousRank,
      rank:result.me.rank,elo:result.me.elo}
  }
}

export function showAward(session){
  const box=$('eloResult')
  box.hidden=!session.ranked
  if(box.hidden)return
  const a=session.award
  const label=box.querySelector('span')
  label.style.color=a?bands[a.tier-1].color:''
  label.textContent=a?'Top '+a.tier+' · +'+a.points+' Elo · '+fmt(a.elo-a.points)+' → '+fmt(a.elo)+
    ' Elo · Hạng #'+a.previousRank+' → #'+a.rank:session.rankMessage
}
