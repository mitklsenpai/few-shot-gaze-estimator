const db=new Promise((resolve,reject)=>{
  const req=indexedDB.open('gaze-lab',1)
  req.onupgradeneeded=()=>req.result.createObjectStore('data')
  req.onsuccess=()=>resolve(req.result)
  req.onerror=()=>reject(req.error)
})
export async function storage(action,...args){
  const database=await db
  return new Promise((resolve,reject)=>{
    const tx=database.transaction('data',action.startsWith('get')?'readonly':'readwrite')
    const request=tx.objectStore('data')[action](...args)
    tx.oncomplete=()=>resolve(request.result)
    tx.onabort=()=>reject(tx.error)
  })
}
export function download(name,data,type='application/json'){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([type==='application/json'?JSON.stringify(data):data],{type}))
  a.download=name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
