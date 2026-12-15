import './ranking.css'
import {bands} from './accuracy.js'

const $=id=>document.getElementById(id)
const key='gazelab.player.v1'
const aliasKey=key+'.alias'
const fmt=n=>n.toLocaleString('vi-VN')
const initials=name=>name.split(' ').map(s=>Array.from(s)[0]).slice(0,2).join('').toUpperCase()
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
  $('myPlace').textContent=me?'Hạng của bạn · #'+me.rank:'Chưa xếp hạng'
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

let socket,reconnect,watchdog,retry,loading=false,pending=false,backoff=1000
const visible=()=>!$('leaderboard').hidden&&!document.hidden

function stopBoard(){
  clearTimeout(reconnect)
  clearTimeout(watchdog)
  clearTimeout(retry)
  const old=socket
  socket=null
  old?.close()
  revision++
  pending=loading=false
  backoff=1000
  $('refreshBoard').disabled=false
}

function connect(){
  if(!visible()||socket)return
  if(!BOARD_URL)return refreshBoard()
  function disconnected(){
    socket=null
    clearTimeout(watchdog)
    refreshBoard()
    reconnect=setTimeout(connect,backoff)
    backoff=Math.min(backoff*2,30000)
  }
  try{
    const ws=socket=new WebSocket(BOARD_URL.replace(/^http/,'ws')+'/leaderboard/live')
    watchdog=setTimeout(()=>{if(socket===ws)ws.close()},5000)
    ws.onmessage=e=>{
      if(socket!==ws||e.data!=='changed')return
      clearTimeout(watchdog)
      backoff=1000
      refreshBoard()
    }
    ws.onclose=()=>{if(socket===ws)disconnected()}
  }catch{disconnected()}
}

export function syncBoard(){
  if(!visible())return stopBoard()
  if(socket)return
  clearTimeout(reconnect)
  if(!$('podium').childElementCount&&!$('standings').tBodies[0].rows.length)
    $('boardStatus').textContent='Đang tải bảng xếp hạng…'
  connect()
}

async function refreshBoard(){
  if(!visible())return
  if(loading){pending=true;return}
  clearTimeout(retry)
  loading=true
  let failed=false
  const version=++revision
  const status=$('boardStatus'),podium=$('podium'),table=$('standings')
  $('refreshBoard').disabled=true
  try{
    const current=player,token=current?.token
    const {players,me}=await request('/leaderboard',undefined,token)
    if(version!==revision||current!==player)return
    if(me)persist({me,token})
    const body=table.tBodies[0]
    body.replaceChildren()
    podium.replaceChildren()
    const featured=players.length>=3?3:0
    players.forEach(({name,elo,rank},i)=>{
      const mine=name===me?.name
      if(i<featured){
        const column=cell('div','','place')
        const icon=cell('span',initials(name),'face')
        column.append(icon,cell('strong',name),cell('span',fmt(elo)+' Elo'),cell('b','#'+rank))
        if(mine)column.classList.add('mine')
        podium.append(column)
      }else{
        const row=body.insertRow()
        if(mine)row.className='mine'
        row.insertCell().textContent='#'+rank
        row.insertCell().textContent=name+(mine?' · Bạn':'')
        row.insertCell().textContent=fmt(elo)
      }
    })
    table.hidden=body.rows.length===0
    status.textContent=players.length?'':'Chưa có người chơi. Hãy bắt đầu lượt thi đầu tiên.'
  }catch(e){
    if(version===revision){failed=true;status.textContent=e.message}
  }finally{
    if(version===revision){
      loading=false
      $('refreshBoard').disabled=false
      if(pending){pending=false;refreshBoard()}
      else if(BOARD_URL&&(failed||socket?.readyState!==1))retry=setTimeout(refreshBoard,6000)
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
