export const FilesetResolver={forVisionTasks:async()=>({})}
export const FaceLandmarker={createFromOptions:async()=>({
  detectForVideo(video){
    const red=document.querySelector('#redTarget')
    const target=red.hidden?document.querySelector('#target'):red
    const x=(parseFloat(target.style.left)||50)/100
    const y=(parseFloat(target.style.top)||50)/100
    const f=Array.from({length:478},()=>({x:.5,y:.5}))
    for(const [a,b,t,d,i,h] of [[362,263,386,374,473,.65],[33,133,159,145,468,.35]]){
      f[a].x=h-.06;f[b].x=h+.06;f[t].y=.46;f[d].y=.54
      f[i]={x:h+(x-.5)*.035,y:.5+(y-.5)*.027}
    }
    return {faceLandmarks:[f]}
  }
})}
