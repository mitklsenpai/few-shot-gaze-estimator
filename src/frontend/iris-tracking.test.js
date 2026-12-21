import test from 'node:test'
import assert from 'node:assert/strict'
import {alignLivePoint,centerShiftX,irisCalibration,irisTracker,steadyFilter,pursuitFilter} from './iris-tracking.js'
import {project} from './tracking.js'
import {liveWindow,rollingHeat} from './live-heatmap.js'

const grid=[[.5,.5],[.08,.08],[.92,.08],[.92,.92],[.08,.92]]
const calibration={
  iris:{center:[0,0],scale:[1,1],weights:[[1,0],[0,1]],offset:[0,0]},
  center:[0,0,0,0],scale:[1,1,1,1],weights:[[1,0],[0,1],[0,0],[0,0]],offset:[0,0]
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))

const cue=x=>Array.from({length:30},(_,i)=>({t:i*100,features:[typeof x==='function'?x(i):x,.6]}))

test('live alignment corrects both directions while preserving raw coordinates and vertical gaze',()=>{
  const frames=cue(i=>i<7||i===13?1:.41)
  const raw=Object.freeze([.41,.6])
  assert.deepEqual(alignLivePoint(raw,centerShiftX(frames)),[.5,.6])
  assert.deepEqual(alignLivePoint([.58,.4],centerShiftX(cue(.58))),[.5,.4])
  assert.equal(centerShiftX(cue(.34)),.12)
  assert.equal(centerShiftX(cue(.66)),-.12)
  assert.deepEqual(alignLivePoint([.95,.6],.12),[1,.6])
  assert.deepEqual(alignLivePoint([.05,.6],-.12),[0,.6])
})

test('noisy center cues correct less than a steady cue, symmetrically',()=>{
  const noisy=sign=>cue(i=>.5+sign*(.06+[-.02,0,.02][i%3]))
  const correction=centerShiftX(noisy(1))
  assert.ok(correction<0&&correction>centerShiftX(cue(.56)))
  assert.ok(Math.abs(correction+centerShiftX(noisy(-1)))<1e-10)
})

test('insufficient, unstable, implausible or centered readings leave alignment unchanged',()=>{
  for(const frames of [[],cue(.42).slice(0,20),cue(.42).slice(17),cue(.505),cue(.18),
    cue(i=>i<19?.42:.56),cue(i=>i<19?.34:.45),cue(i=>[.31,.37,.43,.49][i%4])]){
    assert.equal(centerShiftX(frames),0)
  }
  assert.equal(centerShiftX([...cue(.41),...cue(.6).map(r=>({...r,t:r.t+3000}))]),centerShiftX(cue(.41)))
})

test('iris fit ignores p06 features and rejects absent iris motion',()=>{
  const points=grid.map(([x,y])=>({x,y,features:[y,x,(x-.5)*.1,(y-.5)*.2]}))
  const fit=irisCalibration(points)
  assert.deepEqual(project([0,0],fit),[.5,.5])
  assert.ok(project([.04,-.08],fit)[0]>.8)
  assert.throws(()=>irisCalibration(points.map(p=>({...p,features:[...p.features.slice(0,2),0,0]}))))
})

test('a busy p06 worker cannot stall tracking or pull a later gaze back',async()=>{
  let finish
  const diag={},controller=new AbortController()
  const track=irisTracker(calibration,()=>new Promise(r=>{finish=r}),diag,controller.signal)
  assert.deepEqual(track({iris:[.1,.1]},0,0,{}),[.1,.1])
  assert.deepEqual(track({iris:[.8,.8]},150,0,{}),[.8,.8])
  assert.equal(diag.anchors.sent,1)
  finish({vector:[.14,.1,-1]})
  await tick()
  assert.deepEqual(track({iris:[.8,.8]},180,0,{}),[.81,.8])
  controller.abort()
  assert.throws(()=>track({iris:[.8,.8]},190,0,{}))
})

test('ranked warmup keeps the tracker offset but isolates pending anchor statistics',async()=>{
  let finish
  const diag={},eye={iris:[.25,.5],pixels:[]}
  const track=irisTracker(calibration,()=>new Promise(r=>{finish=r}),diag,new AbortController().signal)
  track(eye,950,0,{})
  track.resetStats()
  finish({vector:[.29,.5,-1]})
  await tick()
  assert.deepEqual(track(eye,1000,0,{}),[.26,.5])
  assert.deepEqual(diag.anchors,{sent:0,used:0,discarded:0})
})

test('loss and pause discard delayed corrections',async()=>{
  for(const pause of [true,false]){
    let finish
    const diag={},eye={iris:[.25,.5]}
    const track=irisTracker(calibration,()=>new Promise(r=>{finish=r}),diag,new AbortController().signal)
    track(eye,0,0,{})
    if(!pause)assert.equal(track(null,30,0,{}),undefined)
    track(eye,60,Number(pause),{})
    finish({vector:[.8,.8,-1]})
    await tick()
    assert.deepEqual(track(eye,90,Number(pause),{}),eye.iris)
    assert.equal(diag.anchors.discarded,1)
  }
})

test('isolated spike is suppressed, real jumps follow on second observation',()=>{
  const filter=steadyFilter({width:1280,height:720})
  filter(0,[.2,.5])
  assert.ok(filter(33,[.95,.7])[0]<.22)
  assert.ok(filter(66,[.2,.5])[0]<.22)
  filter(99,[.8,.5])
  assert.ok(filter(132,[.8,.5])[0]>.72)
  assert.deepEqual(filter(165,[.1,.1],1),[.1,.1])
  assert.deepEqual(filter(405,[.9,.9],1),[.9,.9])
})

const viewport={width:1280,height:720}
for(const [width,height] of [[1920,1080],[900,1440],[1024,1024]]){
  test(`live gaze rejects single-frame outliers and settles on sustained jumps at ${width}×${height}`,()=>{
    const w=96,h=Math.round(w*height/width)
    const distance=([x,y],[u,v])=>Math.hypot((x-u)*width,(y-v)*height)/Math.hypot(width,height)
    for(const fps of [15,24,60]){
      for(const [dx,dy] of [[.34,0],[0,-.34],[-.28,.26],[.29,-.24]]){
        const origin=[.47,.54],destination=[origin[0]+dx,origin[1]+dy]
        const filter=pursuitFilter({width,height})
        const heat=rollingHeat(w,h,liveWindow)
        let t=0
        function sample(point){
          t+=1000/fps
          const position=filter(t,point)
          heat.add(position,t)
          return position
        }
        for(let i=0;i<fps;i++)sample(origin)
        assert.ok(distance(sample(destination),origin)<.01)
        assert.ok(distance(sample(origin),origin)<.01)
        for(let i=0;i<fps;i++)sample(origin)
        sample(destination)
        sample([destination[0]+.003,destination[1]-.004])
        sample(destination)
        heat.render(t)
        let x=0,y=0,total=0
        heat.data.forEach((mass,i)=>{
          total+=mass
          x+=mass*(i%w)
          y+=mass*Math.floor(i/w)
        })
        assert.ok(distance([x/total/(w-1),y/total/(h-1)],destination)<.04)
      }
    }
  })
}

for(const fps of [15,30,60]){
  test(`live pursuit follows a slow sweep faster at ${fps} fps without amplifying fixation noise`,()=>{
    function evaluate(makeFilter){
      const filter=makeFilter(viewport)
      let jitter=0,error=0
      for(let i=0;i<fps*8;i++){
        const t=i*1000/fps
        const x=t<4000 ? .5 : .5+.08*Math.sin(t*Math.PI/2000)
        const point=filter(t,[x+(i%2 ? .008 : -.008),.5])
        if(t>=1000&&t<4000)jitter+=(point[0]-.5)**2
        if(t>=4000)error+=Math.abs(point[0]-x)
      }
      return {jitter,error}
    }
    const base=evaluate(steadyFilter),live=evaluate(pursuitFilter)
    assert.ok(live.jitter<=base.jitter*1.1)
    assert.ok(live.error<base.error*.8)
  })
}

test('noisy live tracking does not slow the next segment or a reacquired fixation',()=>{
  for(const [start,epoch] of [[990,1],[1300,0]]){
    const used=pursuitFilter(viewport),fresh=pursuitFilter(viewport)
    for(let i=0;i<30;i++)used(i*33,[i%2?.47:.53,.5])
    for(let i=0;i<20;i++){
      const t=start+i*33,point=[.5+.003*i,.5]
      assert.deepEqual(used(t,point,epoch),fresh(t,point,epoch))
    }
  }
})

test('pursuit rejects isolated spikes and resets on jumps, pauses and tracking gaps',()=>{
  const live=pursuitFilter(viewport)
  for(let i=0;i<20;i++)assert.deepEqual(live(i*33,[.15,.5]),[.15,.5])
  assert.ok(live(660,[.9,.5])[0]<.16)
  assert.ok(live(693,[.9,.5])[0]>.85)
  assert.deepEqual(live(726,[.2,.8],1),[.2,.8])
  assert.deepEqual(live(950,[.9,.1],1),[.9,.1])
  for(let i=1;i<=40;i++){
    const point=live(950+i*33,[Math.min(1,.9+i*.005),Math.max(0,.1-i*.005)],1)
    assert.ok(point.every(v=>Number.isFinite(v)&&v>=0&&v<=1))
  }
})
