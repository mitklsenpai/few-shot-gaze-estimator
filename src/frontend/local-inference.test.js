import test from 'node:test'
import assert from 'node:assert/strict'
import {cachedInference,modelReady,releaseModel} from './local-inference.js'

function workers(t){
  const created=[]
  const original=globalThis.Worker
  globalThis.Worker=class {
    messages=[]
    constructor(){created.push(this)}
    postMessage(message){this.messages.push(message)}
    reply(data){this.onmessage({data})}
    terminate(){this.closed=true}
  }
  t.after(()=>{
    releaseModel()
    globalThis.Worker=original
  })
  return created
}

test('restarting during initialization shares one model',async t=>{
  const created=workers(t)
  const first=new AbortController()
  const loading=cachedInference(first.signal)
  first.abort()
  const next=cachedInference(new AbortController().signal)
  assert.equal(created.length,1)
  created[0].reply({provider:'webgpu'})
  await assert.rejects(loading,{name:'AbortError'})
  assert.equal((await next).provider,'webgpu')
  assert.ok(modelReady())
})

test('old frames cannot reach the next round and a broken worker is evicted',async t=>{
  const created=workers(t)
  const first=new AbortController()
  const loading=cachedInference(first.signal)
  const [worker]=created
  worker.reply({provider:'webgpu'})
  const old=(await loading).predict(1)
  await Promise.resolve()
  first.abort()
  const next=await cachedInference(new AbortController().signal)
  const frame=next.predict(2)
  assert.equal(created.length,1)
  assert.equal(worker.closed,undefined)
  worker.reply({vector:[1]})
  await assert.rejects(old,{name:'AbortError'})
  assert.deepEqual(worker.messages,[{provider:'webgpu'},{pixels:1},{pixels:2}])
  worker.reply({vector:[2]})
  assert.deepEqual(await frame,{vector:[2]})
  worker.onerror({message:'lost device'})
  assert.equal(modelReady(),false)
  const retry=cachedInference(new AbortController().signal)
  created[1].reply({provider:'webgpu'})
  await retry
  releaseModel()
  assert.ok(created[1].closed)
})
