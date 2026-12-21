import test from 'node:test'
import assert from 'node:assert/strict'
import {faceSlope,headCompensation} from './head-pose.js'

const calibration={weights:[[-.2,0],[0,.2]],scale:[.1,.1]}
const cue=Array.from({length:30},(_,i)=>({t:i*100,pose:[0,0]}))
const center=[.5,.5]

test('camera plane slopes are invariant to roll, distance, position and frame shape',()=>{
  for(const [width,height] of [[960,540],[720,960],[640,640]]){
    for(const angle of [-.4,0,.65]){
      for(const size of [.05,.1]){
        const face=[]
        for(const [index,u,v] of [[33,-1,0],[263,1,0],[10,0,-1.2],[152,0,1.2]]){
          const x=size*(u*Math.cos(angle)-v*Math.sin(angle))
          const y=size*(u*Math.sin(angle)+v*Math.cos(angle))
          face[index]={x:.4+x,y:.55+y*width/height,z:.1+.15*x-.08*y}
        }
        const [yaw,pitch]=faceSlope(face,width,height)
        assert.ok(Math.abs(yaw-.15)<1e-10&&Math.abs(pitch+.08)<1e-10)
      }
    }
  }
})

test('ignore missing depth, degenerate geometry and incomplete neutral cue',()=>{
  assert.equal(faceSlope([],640,480),undefined)
  const face=Array(478).fill({x:0,y:0,z:0})
  assert.equal(faceSlope(face,640,480),undefined)
  face[263]={x:.5,y:0}
  face[152]={x:0,y:.8}
  assert.equal(faceSlope(face,640,480),undefined)
  assert.equal(headCompensation(cue.slice(0,12),calibration),undefined)
})

test('only center pose defines neutral and a gap resets smoothing',()=>{
  const extra=cue.map(({t})=>({t:t+3000,pose:[.1,.2]}))
  const correct=headCompensation([...cue,...extra],calibration)
  assert.deepEqual(correct(0,center,[0,0]),center)
  assert.deepEqual(correct(40,center,undefined),center)
  assert.deepEqual(correct(80,center,[1,0]),center)
  const [x,y]=correct(500,center,[.025,.025])
  assert.ok(Math.abs(x-.45)<1e-10&&Math.abs(y-.55)<1e-10)
  assert.deepEqual(correct(900,[.05,.95],[.2,.1]),[0,1])
})
