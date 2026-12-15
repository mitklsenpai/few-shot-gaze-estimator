import test from 'node:test'
import assert from 'node:assert/strict'
import {gaussianField,rollingHeat} from './live-heatmap.js'

const w=321,h=181,index=(x,y=90)=>y*w+x
const center=index(160)

test('the kernel is a Gaussian, radial and additive, including at edges',()=>{
  const field=gaussianField(w,h)
  field.stamp(.5,.5,1)
  const value=field.data[center+7]
  assert.ok(Math.abs(value-Math.exp(-.5*(7/(w*.023))**2))<1e-6)
  assert.equal(field.data[center+w*7],value)
  field.stamp(174/320,.5,1)
  assert.equal(field.data[center+7],2*value)
  field.stamp(0,0,1)
  assert.equal(field.data[0],1)
  assert.equal(field.data[w-1],0)
})

test('fixations warm to red at different rates, repainting cannot add samples',()=>{
  for(const period of [16,33,66,125,333]){
    const heat=rollingHeat(w,h),rgba=new Uint8ClampedArray(w*h*4)
    const red=()=>rgba[4*center]>235&&rgba[4*center+1]<42&&rgba[4*center+3]>210
    heat.add([.5,.5],0)
    heat.render(35,rgba)
    assert.equal(red(),false)
    for(let t=period;t<=1200;t+=period){
      heat.add([.5+.005*Math.sin(t),.5],t)
      if(t<=600){
        heat.render(t,rgba)
        assert.equal(red(),false)
        assert.ok(rgba[4*center+1]>=rgba[4*center])
      }
    }
    heat.render(1200,rgba)
    assert.equal(red(),true)
    const value=heat.data[center]
    heat.render(1200,rgba)
    assert.equal(heat.data[center],value)
    assert.equal(heat.render(2400),false)
    assert.equal(heat.data[center],0)
  }
})

test('a moving gaze leaves a continuous, non-circular trail',()=>{
  const heat=rollingHeat(w,h)
  for(let i=0;i<=12;i++)heat.add([(100+i*8)/320,.5],33*i)
  heat.render(425)
  for(let x=100;x<=196;x++)assert.ok(heat.data[index(x)]>15)
  assert.ok(heat.data[index(148)]>4*heat.data[index(148,106)])
})

test('separate regions coexist and decay without a false bridge or heat transfer',()=>{
  const heat=rollingHeat(w,h)
  for(let t=0;t<=400;t+=40)heat.add([.25,.5],t)
  heat.render(435)
  const first=heat.data[index(80)]
  heat.add([.75,.5],440)
  heat.render(530)
  assert.ok(heat.data[index(80)]<first)
  assert.ok(heat.data[index(80)]>heat.data[index(240)])
  assert.ok(heat.data[index(240)]>0)
  assert.equal(heat.data[center],0)
  heat.render(1610)
  assert.equal(heat.data[index(80)],0)
  assert.ok(heat.data[index(240)]>0)
})
