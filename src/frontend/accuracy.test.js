import test from 'node:test'
import assert from 'node:assert/strict'
import {band,bands,percent,summarize,aggregate} from './accuracy.js'

test('thresholds include their lower bound, including after formatting',()=>{
  assert.deepEqual(bands.map(b=>b.min),[.9,.8,.6,.4,0])
  for(const [i,b] of bands.entries()){
    assert.equal(band(b.min),b)
    if(!b.min)continue
    const below=b.min-.0001
    assert.equal(band(below),bands[i+1])
    for(const digits of [0,1])assert.equal(band(percent(below,digits)/100),bands[i+1])
  }
  assert.equal(percent(.9999),99.9)
  assert.equal(percent(1),100)
})

function session(hits){
  return summarize({samples:[],seconds:10,targets:hits.map(hit=>({hit,x:.5,y:.25}))})
}
test('only dynamic trials count, weighted by dots, streaks reset between trials',()=>{
  assert.equal(summarize({image:'/fuji.png'}),null)
  assert.equal(summarize({targets:[]}),null)
  const stats=aggregate([session([1,1]),session([1,0,0,1,1,0,0,0])])
  assert.equal(stats.streak,2)
  assert.equal(stats.rate,.5)
  assert.deepEqual(stats.bins,[1,0,0,0,1])
  assert.equal(aggregate([]).rate,null)
})

import {grade} from './skills.js'
import {evaluateTargets} from './targets.js'

test('each grade starts inclusively with no rank for missing data',()=>{
  const names=['D','D+','C','C+','B','B+','A','A+','S','S+']
  ;[0,20,40,50,60,70,80,85,90,95].forEach((min,i)=>{
    assert.equal(grade(min),names[i])
    if(i)assert.equal(grade(min-.0001),names[i-1])
  })
  assert.equal(grade(100),'S+')
  assert.ok(aggregate([]).metrics.every(m=>m.rank==='—'))
})

function trial(intervalMs=800){
  const targets=[],samples=[],viewport={width:800,height:600}
  for(let i=0;i<10;i++){
    const startMs=i*intervalMs
    targets.push({x:.5,y:.5,startMs})
    for(const t of [200,300,400,500,600,700])
      samples.push([startMs+t,t===700?.8:.5125,.5])
  }
  const score=evaluateTargets(targets,samples,viewport,intervalMs*10)
  return {targets,samples,viewport,intervalMs,score,seconds:intervalMs/100}
}
test('known latency, stable 10px offset, 3/4 tracking, repeated sessions',()=>{
  const row=summarize(trial())
  assert.deepEqual(aggregate([row]).metrics.map(m=>m.score),[100,80,100,80,null,75])
  assert.deepEqual(aggregate([row,row,row]).metrics.map(m=>m.rank),['S+','A','S+','A','S+','B+'])
  const slower=summarize(trial(900))
  assert.equal(aggregate([row,row,slower]).metrics[4].rank,'—')
  assert.equal(aggregate([slower]).metrics[5].rank,'—')
})
test('loss resets reaction, jitter changes stability independently of precision',()=>{
  const data=trial()
  data.missing=data.targets.map(t=>t.startMs+250)
  for(const sample of data.samples)if(sample[0]%800===300||sample[0]%800===500)sample[1]=.4875
  const m=aggregate([summarize(data)]).metrics
  assert.deepEqual(m.slice(1,4).map(m=>m.score),[70,80,100])
})
test('consistency uses population deviation and weights by eligible session count',()=>{
  const rows=[session([1]),session([1,0]),session([0]),...Array(6).fill(summarize(trial()))]
  assert.ok(Math.abs(aggregate(rows).metrics[4].score-200/3)<1e-8)
})
