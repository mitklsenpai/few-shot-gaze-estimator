// No remote fallback. Only an explicit backend selection can send eye crops.
async function start(provider,signal){
  signal.throwIfAborted()
  const worker=new Worker('/inference-worker.js',{type:'module'})
  let pending,closed
  function close(error){
    closed=error
    worker.terminate()
    signal.removeEventListener('abort',abort)
    if(pending){
      clearTimeout(pending.timer)
      pending.reject(error)
      pending=null
    }
  }
  function abort(){close(signal.reason)}
  signal.addEventListener('abort',abort,{once:true})
  worker.onerror=e=>close(Error(e.message||'Không thể mở bộ xử lý ảnh mắt.'))
  worker.onmessage=({data})=>{
    if(!pending)return
    if(data.error){close(Error(data.error));return}
    clearTimeout(pending.timer)
    pending.resolve(data)
    pending=null
  }
  function send(message,timeout){
    if(closed)return Promise.reject(closed)
    if(pending)return Promise.reject(Error('Bộ xử lý đang bận.'))
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>close(Error('Bộ xử lý ảnh mắt phản hồi quá chậm. Hãy thử lại.')),timeout)
      pending={resolve,reject,timer}
      worker.postMessage(message)
    })
  }
  const details=await send({provider},120000)
  return {...details,predict:pixels=>send({pixels},10000)}
}

export async function localInference(choice,signal){
  if(choice==='wasm'||choice==='webgpu')return start(choice,signal)
  if(choice!=='auto')throw Error('Chế độ suy luận không hợp lệ.')
  try{return await start('webgpu',signal)}
  catch(error){
    signal.throwIfAborted()
    console.warn('WebGPU unavailable, trying WASM.',error.message)
    return start('wasm',signal)
  }
}
