import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {randomBytes} from 'node:crypto'
import {getPlatformProxy} from 'wrangler'
import worker from './worker.mjs'

test('D1 profiles, tied ranks and single-use awards', async t=>{
  const {env,dispose}=await getPlatformProxy({persist:false})
  t.after(dispose)
  env.SIGNING_KEY=randomBytes(32).toString('hex')
  for(const file of ['0001_players.sql','0002_admin.sql']){
    for(const sql of readFileSync('migrations/'+file,'utf8').split(';')){
      if(sql.trim()) await env.DB.prepare(sql).run()
    }
  }
  async function call(path,body,token,status=200){
    const headers={'Content-Type':'application/json',Origin:'http://localhost:5173'}
    if(token) headers.Authorization='Bearer '+token
    const req=new Request('https://example.org/'+path,{headers,method:body?'POST':'GET',body:body ? JSON.stringify(body) : undefined})
    const res=await worker.fetch(req,env)
    const result=await res.json()
    assert.equal(res.status,status,JSON.stringify(result))
    return result
  }
  await call('profile',{name:'ADMIN'},null,409)
  const a=await call('profile',{name:'Hà An'})
  await call('profile',{name:'HÀ AN'},null,409)
  const b=await call('profile',{name:'Bảo'})
  await call('profile',{name:'Mây'},a.token)
  await call('leaderboard',null,a.token+'0',401)
  const {ticket}=await call('start',{},a.token)
  const body={ticket,hits:27}
  await call('finish',body,a.token,409)
  t.mock.timers.enable({apis:['Date'],now:Date.now()+19000})
  await call('finish',body,b.token,409)
  await call('finish',{ticket,hits:31},a.token,422)
  const results=await Promise.all([1,2].map(()=>worker.fetch(new Request('https://example.org/finish',{
    method:'POST',headers:{Authorization:'Bearer '+a.token,'Content-Type':'application/json'},body:JSON.stringify(body)
  }),env)))
  assert.deepEqual(results.map(r=>r.status).sort(),[200,409])
  const board=await call('leaderboard',null,b.token)
  assert.deepEqual(board.players,[{name:'admin',rank:1,elo:null,infinite:true},{name:'Mây',rank:2,elo:40},{name:'Bảo',rank:3,elo:0}])
  assert.equal(board.me.rank,3)
  const round=await call('start',{},b.token)
  t.mock.timers.tick(19000)
  const award=await call('finish',{ticket:round.ticket,hits:30},b.token)
  assert.equal(award.previousRank,3)
  assert.equal(award.me.rank,2)
  assert.deepEqual((await call('leaderboard')).players.map(p=>p.rank),[1,2,2])
})
