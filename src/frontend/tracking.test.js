import test from 'node:test'
import assert from 'node:assert/strict'
import {adaptiveFilter,collect,predictSample,project} from './tracking.js'
import {calibrate} from './calibration.js'

const viewport={width:1280,height:720}
const tick=()=>new Promise(resolve=>setImmediate(resolve))

test('projection preserves the existing ridge mapping and bounds',()=>{
  const calibration={center:[1,2],scale:[2,1],weights:[[1,0],[0,-1]],offset:[.5,.5]}
  assert.deepEqual(project([1.5,2.25],calibration),[.75,.25])
  assert.deepEqual(project([5,4],calibration),[1,0])
})

test('filter damps small noise, follows a jump and resets after gaps and pauses',()=>{
  const filter=adaptiveFilter(viewport)
  assert.deepEqual(filter(0,[.1,.2]),[.1,.2])
  const raw=[.12,.2]
  assert.ok(filter(33,raw)[0]<.11)
  assert.deepEqual(raw,[.12,.2])
  assert.ok(filter(66,[.9,.2])[0]>.87)
  assert.deepEqual(filter(350,[.7,.2]),[.7,.2])
  assert.deepEqual(filter(370,[.65,.3],1),[.65,.3])
})

test('short consistent steps settle by the third new sample without snapping to a single outlier',()=>{
  const filter=adaptiveFilter(viewport)
  filter(0,[.4,.5])
  assert.ok(filter(50,[.5,.5])[0]<.44)
  filter(100,[.5,.5])
  assert.ok(filter(150,[.5,.5])[0]>.495)
})

test('small-motion smoothing is invariant to frame count at short intervals',()=>{
  function at(dt){
    const filter=adaptiveFilter(viewport)
    let point=filter(0,[.3,.4])
    for(let t=dt;t<=120;t+=dt)point=filter(t,[.308,.4])
    return point[0]
  }
  assert.ok(Math.abs(at(30)-at(60))<1e-9)
})

test('timing is optional on legacy APIs and invalid z is recorded',async()=>{
  const eye={iris:[.1,.3]},info={}
  assert.deepEqual(await predictSample(eye,async()=>({vector:[1,2,-2]}),info),[.5,1,.1,.3])
  assert.ok(info.requestMs>=0&&!('inferenceMs' in info))
  assert.equal(await predictSample(eye,async()=>({vector:[1,2,0],inference_ms:3}),info),undefined)
  assert.equal(info.inferenceMs,3)
  assert.equal(info.reason,'invalid_vector')
})

function fixture(limit=2,local=false){
  let callback,time=0
  const controller=new AbortController()
  const video={
    requestVideoFrameCallback(cb){callback=cb;return 1},
    cancelVideoFrameCallback(){callback=null}
  }
  const diagnostics={skippedBusy:0,losses:[]}
  const clock={elapsed:()=>time,epoch:0}
  const jobs=[],live=[]
  const result=collect({video,clock,ms:1000,limit,diagnostics,local,signal:controller.signal,
    sample:info=>new Promise(resolve=>jobs.push({time,resolve,info})),
    onFrame:r=>live.push(r.t)})
  return {jobs,live,result,clock,diagnostics,controller,frame(t){time=t;callback(t,{mediaTime:t/1000})}}
}

test('the local worker never queues requests, even with a slow UI thread',async()=>{
  const f=fixture(3,true)
  f.frame(0)
  f.jobs[0].info.overheadMs=100
  f.jobs[0].resolve([1])
  await tick()
  f.frame(30);f.frame(60);f.frame(90)
  assert.equal(f.jobs.length,2)
  f.jobs[1].resolve([2])
  await tick()
  assert.equal(f.jobs[2].time,90)
  f.jobs[2].resolve([3])
  assert.equal((await f.result).length,3)
})

test('local calibration rejects duplicates, flat signals and invalid features',()=>{
  const grid=[[.5,.5],[.1,.1],[.1,.9],[.9,.1],[.9,.9]]
  const points=grid.map(([x,y])=>({x,y,features:[0,0,0,0]}))
  assert.throws(()=>calibrate(points,'p06'))
  assert.throws(()=>calibrate([...points.slice(1),points[1]],'p06'))
  points[0].features[0]=NaN
  assert.throws(()=>calibrate(points,'p06'))
})

test('duplicates are ignored and overload uses only the newest frame',async()=>{
  const f=fixture()
  f.frame(0);f.frame(0);f.frame(30);f.frame(60);f.frame(90)
  assert.equal(f.jobs.length,1)
  f.jobs[0].resolve([1])
  await tick()
  assert.equal(f.diagnostics.skippedBusy,2)
  assert.equal(f.jobs[1].time,90)
  f.jobs[1].resolve([2])
  assert.deepEqual((await f.result).map(r=>r.t),[0,90])
})

test('record losses, discard stale live output after pause and do not reuse a waiting frame',async()=>{
  const f=fixture()
  f.frame(0)
  f.jobs[0].info.reason='no_face'
  f.jobs[0].resolve()
  await tick()
  f.frame(30);f.frame(60)
  f.clock.epoch++
  f.jobs[1].resolve([1])
  await tick()
  assert.equal(f.jobs.length,2)
  f.frame(90)
  f.jobs[2].resolve([2])
  await f.result
  assert.deepEqual(f.live,[90])
  assert.deepEqual(f.diagnostics.losses,[[0,'no_face']])
})

test('bounds network concurrency, never overfills calibration and sorts late HTTP responses',async()=>{
  const f=fixture(4)
  f.frame(0)
  f.jobs[0].info.overheadMs=100
  f.jobs[0].resolve([0])
  await tick()
  for(const t of [30,60,90,120])f.frame(t)
  assert.equal(f.jobs.length,4)
  for(const i of [3,1,2])f.jobs[i].resolve([i])
  assert.deepEqual((await f.result).map(r=>r.t),[0,30,60,90])
  assert.equal(f.jobs.length,4)
})

test('a stalled camera still allows manual finish or cancellation',async()=>{
  const f=fixture()
  f.clock.done=true
  assert.deepEqual(await f.result,[])
  const cancelled=fixture()
  cancelled.controller.abort()
  await assert.rejects(cancelled.result,{name:'AbortError'})
})

test('fallback animation ticks only sample newly decoded frames',async t=>{
  let callback,decoded=1,now=0
  globalThis.requestAnimationFrame=cb=>{callback=cb;return 1}
  globalThis.cancelAnimationFrame=()=>{callback=null}
  t.after(()=>{
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })
  const video={getVideoPlaybackQuality:()=>({totalVideoFrames:decoded})}
  const result=collect({video,clock:{elapsed:()=>now},signal:new AbortController().signal,
    limit:2,ms:500,sample:async()=>[now]})
  callback()
  await tick()
  now=16
  callback()
  await tick()
  assert.ok(callback)
  now=33
  decoded++
  callback()
  assert.deepEqual((await result).map(r=>r.t),[0,33])
  assert.equal(callback,null)
})
