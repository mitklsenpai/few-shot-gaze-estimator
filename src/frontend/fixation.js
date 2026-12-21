const clamp=(v,lo=0,hi=1)=>Math.max(lo,Math.min(v,hi))
const mix=(a,b,f)=>a.map((v,i)=>v+f*(b[i]-v))
const gain=(dt,tau)=>1-Math.exp(-dt/tau)
const distance=({width,height})=>(a,b)=>Math.hypot((a[0]-b[0])*width,(a[1]-b[1])*height)/Math.hypot(width,height)

// Measure the uncertainty of a single frame during the unscored fixation.
// Only a repeated excursion outside the noise band speeds up the filter.
export function fixation(viewport,cue){
  const dist=distance(viewport)
  const steps=[]
  for(let i=1;i<cue.length;i++){
    const a=cue[i-1],b=cue[i]
    if(a.t>=700&&b.t<3000&&b.t-a.t<=180)steps.push(dist(a.features,b.features))
  }
  steps.sort((a,b)=>a-b)
  const band=clamp(steps[Math.floor(steps.length/2)]??.02,.01,.05)
  let last=-Infinity,position,previous,segment
  return (t,point,epoch=0)=>{
    const dt=t-last
    if(segment!==epoch||dt<=0||dt>180)position=point
    else{
      const step=dist(point,position),spread=dist(point,previous)
      const support=Math.min(step,dist(previous,position))-spread/2
      if(step>.12){
        if(spread<=step/2)position=point
      }else{
        const confidence=clamp((support-band)/(2*band))
        const tau=350*(1-confidence)+35*confidence
        position=mix(position,point,gain(dt,tau))
      }
    }
    segment=epoch
    last=t
    previous=point
    return position
  }
}
