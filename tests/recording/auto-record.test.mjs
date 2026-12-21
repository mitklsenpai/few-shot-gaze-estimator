import test from 'node:test'
import assert from 'node:assert/strict'
import {startRecording} from './auto-record.mjs'

function fixture(t){
  const controller=new AbortController()
  let callback
  const video={
    videoWidth:320,videoHeight:180,
    requestVideoFrameCallback(fn){callback=fn;return 1},
    cancelVideoFrameCallback(){callback=null}
  }
  const canvas={
    getContext:()=>({drawImage(){}}),
    toBlob:done=>done(new Blob(['jpeg']))
  }
  globalThis.document={createElement:()=>canvas}
  t.after(()=>{delete globalThis.document})
  t.mock.method(performance,'now',()=>100)
  const recorder=startRecording(video,controller.signal)
  return {recorder,controller,active:()=>!!callback,
    frame:(at,i)=>callback(at,{captureTime:at,mediaTime:at/1000,presentedFrames:i})}
}

test('preserve the cue, remove transition time and align scan to target clock',async t=>{
  const {recorder,frame,active}=fixture(t)
  frame(110,1)
  frame(3090,2)
  frame(3110,3)
  recorder.beginScan(3200)
  frame(3210,4)
  frame(45190,6)
  const targets=[[0,.5,.5,'hold']]
  const {metadata,video}=await recorder.finish(targets)
  assert.deepEqual(metadata.frames.map(f=>f.t),[10,2990,3010,44990])
  assert.equal(metadata.skipped,1)
  assert.deepEqual(metadata.targets,targets)
  assert.equal(video.size,16)
  assert.equal(active(),false)
})

test('abort stops the capture loop and rejects partial video',async t=>{
  const {recorder,controller,active,frame}=fixture(t)
  frame(120,1)
  controller.abort()
  assert.equal(active(),false)
  await assert.rejects(recorder.finish([]),{name:'AbortError'})
})
