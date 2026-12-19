const encoder = new TextEncoder()
const invalid = 'Mã người chơi hoặc lượt thi không hợp lệ.'
const profileSQL = 'SELECT name, elo, 2+(SELECT COUNT(*) FROM players WHERE elo>p.elo) AS rank FROM players p WHERE id=?'
const topSQL = 'SELECT name,elo,1+rank() OVER(ORDER BY elo DESC) AS rank FROM (SELECT name,elo FROM players WHERE id>0 ORDER BY elo DESC,name LIMIT 99) ORDER BY elo DESC,name'

function fail(status, message) {
  throw Object.assign(new Error(message), {status})
}

function bytes(hex) {
  return Uint8Array.from(hex.match(/../g), x => parseInt(x,16))
}

async function sign(key,kind,value) {
  const signature = await crypto.subtle.sign('HMAC',key,encoder.encode(kind+':'+value))
  return value+'.'+Array.from(new Uint8Array(signature),b=>b.toString(16).padStart(2,'0')).join('')
}

async function verify(key,kind,token,count) {
  if(typeof token!=='string' || token.length>180) fail(401,invalid)
  const parts=token.split('.')
  const mac=parts.pop()
  if(parts.length!==count || !/^[a-f0-9]{64}$/.test(mac) ||
    parts.some(p=>! /^\d+$/.test(p) || !Number.isSafeInteger(Number(p))) ||
    !await crypto.subtle.verify('HMAC',key,bytes(mac),encoder.encode(kind+':'+parts.join('.'))))
    fail(401,invalid)
  return parts.map(Number)
}

async function bodyOf(req) {
  if(Number(req.headers.get('content-length'))>1024) fail(413,'Yêu cầu quá lớn.')
  if(req.headers.get('content-type')?.split(';')[0]!=='application/json') fail(415,'Cần JSON.')
  const reader=req.body?.getReader()
  const data=new Uint8Array(1024)
  let offset=0
  while(reader){
    const {done,value}=await reader.read()
    if(done) break
    if(offset+value.length>1024) fail(413,'Yêu cầu quá lớn.')
    data.set(value,offset)
    offset+=value.length
  }
  let body
  try { body=JSON.parse(new TextDecoder().decode(data.subarray(0,offset))) } catch {}
  if(!body || typeof body!=='object' || Array.isArray(body)) fail(422,'JSON không hợp lệ.')
  return body
}

function requireProfile(me) {
  if(!me) fail(401,'Không tìm thấy hồ sơ.')
  return me
}

async function handle(req,env) {
  const path=new URL(req.url).pathname
  const auth=req.headers.get('authorization')
  const db=env.DB
  if(!/^[a-f0-9]{64}$/.test(env.SIGNING_KEY)) fail(503,'Chưa cấu hình khóa máy chủ.')
  const key=await crypto.subtle.importKey('raw',bytes(env.SIGNING_KEY),{name:'HMAC',hash:'SHA-256'},false,['sign','verify'])
  if(auth!==null && !auth.startsWith('Bearer ')) fail(401,invalid)
  const id=auth===null ? null : (await verify(key,'player',auth.slice(7),1))[0]
  const profile=pid=>db.prepare(profileSQL).bind(pid)
  if(req.method==='GET' && path==='/leaderboard'){
    const top=db.prepare(topSQL)
    const queries=[db.prepare('SELECT name FROM players WHERE id=0'),top]
    if(id) queries.push(profile(id))
    const [admin,rows,mine]=await db.batch(queries)
    const players=[{name:admin.results[0].name,rank:1,elo:null,infinite:true},...rows.results]
    return {players,me:id ? requireProfile(mine.results[0]) : null}
  }
  if(req.method!=='POST' || !['/profile','/start','/finish'].includes(path)) fail(404,'Không tìm thấy API.')
  const limiter=path==='/profile' && !id ? env.SIGNUPS : env.POSTS
  if(!(await limiter.limit({key:req.headers.get('cf-connecting-ip') || 'local'})).success)
    fail(429,'Thao tác quá nhanh. Hãy đợi một phút.')
  const body=await bodyOf(req)
  if(path==='/profile'){
    const name=typeof body.name==='string' ? body.name.normalize('NFC').trim().replace(/\s+/gu,' ') : ''
    if(Object.keys(body).length!==1 || !/^[\p{L}\p{N}\p{Mn} ._-]{2,24}$/u.test(name) || !/[\p{L}\p{N}]/u.test(name))
      fail(422,'Tên cần 2–24 ký tự gồm chữ, số, dấu cách, dấu chấm, gạch ngang hoặc gạch dưới.')
    const folded=name.toUpperCase().toLowerCase()
    const row=id ? await db.prepare('UPDATE OR IGNORE players SET name=?,name_key=? WHERE id=? RETURNING id').bind(name,folded,id).first()
        : await db.prepare('INSERT INTO players(name,name_key) VALUES(?,?) ON CONFLICT(name_key) DO NOTHING RETURNING id').bind(name,folded).first()
    if(!row){
      if(id) requireProfile(await profile(id).first())
      fail(409,'Tên đã có người dùng. Hãy chọn tên khác.')
    }
    return {me:requireProfile(await profile(row.id).first()),token:await sign(key,'player',row.id)}
  }
  if(!id) fail(401,invalid)
  if(path==='/start'){
    const me=requireProfile(await profile(id).first())
    return {ticket:await sign(key,'round',[id,me.elo,Date.now()].join('.')),me}
  }
  const {ticket,hits}=body
  if(Object.keys(body).length!==2 || !Number.isInteger(hits) || hits<0 || hits>30) fail(422,'Điểm không hợp lệ.')
  const [owner,elo,issued]=await verify(key,'round',ticket,3)
  const age=Date.now()-issued
  if(owner!==id || age<18000 || age>1800000) fail(409,'Lượt thi chưa hoàn thành hoặc đã hết hạn.')
  const index=[27,24,18,12,0].findIndex(min=>hits>=min)
  const points=[40,20,10,5,1][index]
  // One D1 transaction. A positive award invalidates every ticket for this Elo.
  const [before,update,after]=await db.batch([
    profile(id),
    db.prepare('UPDATE players SET elo=elo+? WHERE id=? AND elo=?').bind(points,id,elo),
    profile(id)
  ])
  const previousRank=requireProfile(before.results[0]).rank
  if(update.meta.changes!==1) fail(409,'Điểm đã thay đổi. Hãy kiểm tra bảng xếp hạng.')
  return {me:after.results[0],previousRank,tier:index+1,points}
}

export default {
  async fetch(req,env){
    const origin=req.headers.get('origin')
    const headers={'Cache-Control':'no-store','Vary':'Origin'}
    if(origin){
      if(!env.ORIGINS.split(',').includes(origin)) return new Response(null,{status:403,headers})
      headers['Access-Control-Allow-Origin']=origin
      headers['Access-Control-Allow-Headers']='Authorization, Content-Type'
      headers['Access-Control-Allow-Methods']='GET, POST'
      headers['Access-Control-Max-Age']='3600'
    }
    if(req.method==='OPTIONS') return new Response(null,{status:204,headers})
    try {
      return Response.json(await handle(req,env),{headers})
    } catch(error) {
      if(!error.status) console.error('Leaderboard request failed',error.name)
      return Response.json({detail:error.status ? error.message : 'Lỗi máy chủ bảng xếp hạng.'},{status:error.status || 500,headers})
    }
  }
}
