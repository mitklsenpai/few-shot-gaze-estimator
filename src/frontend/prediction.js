// One connection per camera session. The server replies in capture order.
export function predictionChannel(base,signal,post){
  const url=new URL('/stream',base)
  url.protocol=url.protocol==='https:'?'wss:':'ws:'
  let socket
  try{socket=new WebSocket(url)}
  catch{return post}

  const queue=[]
  function close(){
    if(socket.readyState<WebSocket.CLOSING)socket.close()
    for(const item of queue.splice(0)){
      clearTimeout(item.timer)
      item.resolve(null)
    }
  }
  signal.addEventListener('abort',close,{once:true})
  socket.onclose=socket.onerror=close
  socket.onmessage=event=>{
    const item=queue[0]
    if(!item)return
    let result
    try{result=JSON.parse(event.data)}
    catch{close();return}
    if(!Array.isArray(result?.vector)||result.vector.length!==3||!result.vector.every(Number.isFinite)){
      close()
      return
    }
    queue.shift()
    clearTimeout(item.timer)
    item.resolve(result)
  }
  return async pixels=>{
    signal.throwIfAborted()
    if(socket.readyState!==WebSocket.OPEN)return post(pixels)
    const result=await new Promise(resolve=>{
      queue.push({resolve,timer:setTimeout(close,2200)})
      try{socket.send(pixels)}
      catch{close()}
    })
    signal.throwIfAborted()
    return result??post(pixels)
  }
}
