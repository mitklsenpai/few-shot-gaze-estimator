import test from 'node:test'
import assert from 'node:assert/strict'
import {evaluateTargets,nextDot} from './targets.js'

test('random steps stay on screen and shrink at higher speeds',()=>{
  for(const [width,height] of [[1920,1080],[390,844],[3440,1440],[800,800]]){
    for(const [ms,min,max] of [[200,.06,.10],[500,.066,.13],[1000,.077,.18],[2000,.10,.24]]){
      let prev
      for(let step=0;step<1000;step++){
        const dot=nextDot(prev,ms,{width,height})
        const {x,y}=prev??{x:.5,y:.5}
        const jump=Math.hypot((dot.x-x)*width,(dot.y-y)*height)/Math.hypot(width,height)
        assert.ok(jump>=min-1e-9&&jump<=max+1e-9)
        assert.ok(dot.x>=.06&&dot.x<=.94&&dot.y>=.07&&dot.y<=.89)
        prev=dot
      }
    }
  }
})

const screen={width:800,height:600}
const point=(startMs=0)=>({startMs,x:.5,y:.5})
test('50px inclusive radius and 150ms dwell count once',()=>{
  const targets=[point(),point(1000)]
  const result=evaluateTargets(targets,[[0,.5625,.5],[150,.5625,.5],[300,.5,.5],[1000,.5,.5],[1149,.5,.5]],screen,2000)
  assert.equal(result.radiusPx,50)
  assert.equal(result.hits,1)
  assert.equal(result.rate,.5)
  assert.equal(targets[0].maxDwellMs,300)
})
test('outside, missing and long gaps interrupt dwell',()=>{
  for(const [samples,loss] of [
    [[[0,.5,.5],[100,.5,.59],[200,.5,.5]],[]],
    [[[0,.5,.5],[200,.5,.5]],[120]],
    [[[0,.5,.5],[400,.5,.5]],[]]
  ])assert.equal(evaluateTargets([point()],samples,screen,1000,loss).hits,0)
})
test('no carry across targets, partial and empty targets counted',()=>{
  const targets=[point(),point(1000),point(2000),point(3000)]
  const score=evaluateTargets(targets,[[850,.5,.5],[1000,.5,.5],[3000,.5,.5],[3150,.5,.5]],screen,3200)
  assert.equal(score.hits,1)
  assert.equal(score.total,4)
  assert.equal(targets[2].sampleCount,0)
  assert.equal(targets[3].hit,true)
})
