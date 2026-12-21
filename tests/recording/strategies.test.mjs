import test from 'node:test'
import assert from 'node:assert/strict'
import {fuse,adaptivePose,responsive,variant,fixation} from './strategies.mjs'
import {rollingHeat,liveWindow} from '../../src/frontend/live-heatmap.js'
import {pursuitFilter} from '../../src/frontend/iris-tracking.js'

const viewport={width:1440,height:900}
const calibration={weights:[[-.1,0],[0,.1]],scale:[.1,.1]}
const cue=Array.from({length:30},(_,i)=>({t:i*100,pose:[0,0],features:[.5,.5]}))

test('anchors never affect their own frame or cross a gap',()=>{
  const scan=fuse()
  const raw=[.5,.5],iris=[.45,.55],anchor=[.55,.45]
  assert.deepEqual(scan({t:0,iris,anchor,raw}),raw)
  assert.deepEqual(scan({t:30,iris,raw}),anchor)
  assert.deepEqual(scan({t:300,iris,raw}),raw)
})

test('adaptive pose reduces correction in motion and resets after a gap',()=>{
  const adapt=adaptivePose(cue,calibration,viewport)
  const pose=[.08,0]
  let last
  for(let i=0;i<40;i++)last=adapt(i*33,[.5,.5],pose)
  assert.ok(last[0]<.44)
  assert.ok(adapt(1320,[.8,.5],pose)[0]>.75)
  assert.deepEqual(adapt(1700,[.8,.5],pose),[.8,.5])
})

test('control matches live pursuit and maintains the original coordinates',()=>{
  const filter=pursuitFilter(viewport)
  const samples=Array.from({length:100},(_,i)=>({t:i*30,raw:[.4+.12*Math.cos(i/10),.46]}))
  const result=variant({calibration,viewport,cue,samples},{pose:'off'})
  for(const [i,row] of result.samples.entries()){
    assert.deepEqual(row.displayFiltered,filter(row.t,samples[i].raw))
    assert.deepEqual(row.raw,samples[i].raw)
  }
})

test('responsive tracking rejects an isolated spike, follows sustained jumps and resets',()=>{
  const filter=responsive(viewport)
  filter(0,[.3,.5])
  assert.deepEqual(filter(30,[.8,.5]),[.3,.5])
  assert.deepEqual(filter(60,[.3,.5]),[.3,.5])
  filter(90,[.8,.5])
  assert.deepEqual(filter(120,[.8,.5]),[.8,.5])
  assert.deepEqual(filter(350,[.2,.2]),[.2,.2])
})

test('fixation uses only cue noise and ignores a single excursion',()=>{
  const a=fixation(viewport,cue)
  const b=fixation(viewport,cue.concat(cue.map(row=>({...row,t:row.t+3000,features:[1,0]}))))
  for(const filter of [a,b]){
    assert.deepEqual(filter(0,[.4,.6]),[.4,.6])
    assert.deepEqual(filter(33,[.8,.6]),[.4,.6])
    assert.deepEqual(filter(66,[.4,.6]),[.4,.6])
  }
  for(let i=3;i<25;i++){
    const p=[.4+.004*i,.6]
    assert.deepEqual(a(i*33,p),b(i*33,p))
  }
})

test('spatial weighting attenuates a distant trail while preserving fixation heat',()=>{
  const base=rollingHeat(320,180,liveWindow)
  const trail=rollingHeat(320,180,{...liveWindow,spatial:true})
  for(const heat of [base,trail]){
    for(let i=0;i<6;i++)heat.add([.5,.5],i*33)
    heat.render(165)
  }
  assert.deepEqual(trail.data,base.data)
  for(const heat of [base,trail]){
    heat.add([.6,.5],200)
    heat.render(200)
  }
  assert.ok(trail.data[90*320+160]<base.data[90*320+160])
})
