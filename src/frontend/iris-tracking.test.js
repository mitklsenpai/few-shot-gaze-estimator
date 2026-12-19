import test from 'node:test'
import assert from 'node:assert/strict'
import {irisCalibration,irisTracker,steadyFilter} from './iris-tracking.js'
import {project} from './tracking.js'

const grid=[[.5,.5],[.08,.08],[.92,.08],[.92,.92],[.08,.92]]
const calibration={
  iris:{center:[0,0],scale:[1,1],weights:[[1,0],[0,1]],offset:[0,0]},
  center:[0,0,0,0],scale:[1,1,1,1],weights:[[1,0],[0,1],[0,0],[0,0]],offset:[0,0]
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))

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
