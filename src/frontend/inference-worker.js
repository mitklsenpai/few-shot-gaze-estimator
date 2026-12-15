// One ONNX session per worker. Both providers use the exact same p06 bytes.
let ort,session
async function initialize(provider){
  let gpu
  if(provider==='webgpu'){
    gpu=await navigator.gpu?.requestAdapter({powerPreference:'high-performance'})
    if(!gpu||gpu.info?.isFallbackAdapter)throw Error('Không tìm thấy WebGPU phần cứng.')
  }
  const root=new URL(ORT_DIR,self.location).href
  const [module,response]=await Promise.all([
    import(root+'ort.'+provider+'.bundle.min.mjs'),
    fetch(MODEL_PATH,{cache:'force-cache',integrity:MODEL_INTEGRITY})
  ])
  if(!response.ok)throw Error('Không tải được model p06.')
  ort=module
  const threads=!gpu&&self.crossOriginIsolated?Math.min(4,navigator.hardwareConcurrency||1):1
  ort.env.wasm.numThreads=threads
  if(gpu)ort.env.webgpu.adapter=gpu
  session=await ort.InferenceSession.create(new Uint8Array(await response.arrayBuffer()),{
    executionProviders:[provider],graphOptimizationLevel:'all'
  })
  await infer(new Uint8Array(4320))
  return {provider,threads,adapter:gpu?[gpu.info.vendor,gpu.info.architecture].join(' '):null}
}

async function infer(pixels){
  if(pixels.length!==4320)throw Error('Kích thước ảnh mắt không hợp lệ.')
  const start=performance.now()
  const values=new Float32Array(4320)
  for(let i=0;i<4320;i++)values[i]=pixels[i]/255
  const eye=i=>new ort.Tensor('float32',values.subarray(i,i+2160),[1,1,36,60])
  const outputs=await session.run({left:eye(0),right:eye(2160)})
  const output=outputs[session.outputNames[0]]
  const vector=Array.from(output.data)
  output.dispose()
  if(vector.length!==3||!vector.every(Number.isFinite))throw Error('Dự đoán không hợp lệ.')
  return {vector,inference_ms:performance.now()-start}
}

self.onmessage=async({data})=>{
  try{
    self.postMessage(data.provider?await initialize(data.provider):await infer(data.pixels))
  }catch(error){
    self.postMessage({error:error.message||String(error)})
  }
}
