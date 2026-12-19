export const rankedIntervalMs=600
export const background='#0a111c'
// Distances are fractions of the physical viewport diagonal, not separate
// percentages of each axis. The first move starts at the fixation cue.
export function nextDot(previous={x:.5,y:.5},intervalMs,{width,height}){
  const ms=Math.max(200,Math.min(2000,intervalMs))
  const min=.06+(ms-200)/45000
  const max=ms<=1000 ? .10+(ms-200)/10000 : .18+(ms-1000)*.00006
  const distance=(min+Math.random()*(max-min))*Math.hypot(width,height)
  for(let attempt=0;attempt<32;attempt++){
    const angle=Math.random()*2*Math.PI
    const x=previous.x+Math.cos(angle)*distance/width
    const y=previous.y+Math.sin(angle)*distance/height
    if(x>=.06&&x<=.94&&y>=.07&&y<=.89)return {x,y}
  }
  // A step toward the opposite side along the longer axis always fits.
  if(width>=height)return {x:previous.x+(previous.x<.5?1:-1)*distance/width,y:previous.y}
  return {x:previous.x,y:previous.y+(previous.y<.48?1:-1)*distance/height}
}

export function positionDot(element,{x,y}){
  element.style.left=x*100+'%'
  element.style.top=y*100+'%'
}

// Timestamp each actual display change, even when a frame is rendered late.
export function presentDots(stage,dot,targets,clock,ms,signal,intervalMs){
  let frame
  stage.classList.add('tracking')
  const bounds=stage.getBoundingClientRect()
  let nextAt=0
  function end(){
    cancelAnimationFrame(frame)
    dot.hidden=true
    stage.classList.remove('tracking')
    signal.removeEventListener('abort',end)
  }
  function advance(){
    const elapsed=clock.elapsed()
    if(elapsed>=ms||clock.done){end();return}
    if(!clock.paused&&elapsed>=nextAt){
      const point=nextDot(targets.at(-1),intervalMs,bounds)
      targets.push({...point,startMs:targets.length?elapsed:0})
      // Skip missed ticks instead of flashing several targets back-to-back.
      nextAt=Math.max(nextAt+intervalMs,elapsed+intervalMs*.9)
      positionDot(dot,point)
      dot.hidden=false
    }
    frame=requestAnimationFrame(advance)
  }
  signal.addEventListener('abort',end,{once:true})
  advance()
  return end
}

// All times are relative to observation start, in capture order.
export function criteria({width,height}){
  return {radiusPx:.05*Math.hypot(width,height),dwellMs:150,maxGapMs:300}
}

// Share fixation boundaries between live scoring and read-only session analytics.
export function* observations(targets,samples,{width,height},endMs,missing,{radiusPx,dwellMs,maxGapMs}){
  let index=0,loss=0
  for(const [i,target] of targets.entries()){
    const end=targets[i+1]?.startMs??endMs
    const midpoint=(target.startMs+end)/2
    let first=-1,reaction=null,bestStart=-1,bestEnd=-1,maxDwellMs=0
    let sampleCount=0,late=0,inside=0
    while(index<samples.length && samples[index][0]<end){
      const j=index++
      const [t,x,y]=samples[j]
      if(t<target.startMs||![t,x,y].every(Number.isFinite))continue
      sampleCount++
      while(loss<missing.length && missing[loss]<=t){
        first=-1
        loss++
      }
      const near=Math.hypot((x-target.x)*width,(y-target.y)*height)<=radiusPx
      if(t>=midpoint){
        late++
        if(near)inside++
      }
      if(!near){
        first=-1
        continue
      }
      if(first<0||t-samples[j-1][0]>maxGapMs)first=j
      const dwell=t-samples[first][0]
      if(dwell>=dwellMs&&reaction===null)reaction=samples[first][0]-target.startMs
      if(dwell>maxDwellMs||dwell===maxDwellMs&&j-first>bestEnd-bestStart){
        maxDwellMs=dwell
        bestStart=first
        bestEnd=j
      }
    }
    yield {target,end,reaction,maxDwellMs,sampleCount,bestStart,bestEnd,tracking:late?inside/late:null}
  }
}

export function evaluateTargets(targets,samples,viewport,endMs,missing=[]){
  const rules=criteria(viewport)
  let hits=0
  for(const {target,end,reaction,maxDwellMs,sampleCount} of observations(targets,samples,viewport,endMs,missing,rules)){
    target.endMs=end
    target.hit=reaction!==null
    target.maxDwellMs=maxDwellMs
    target.sampleCount=sampleCount
    if(target.hit)hits++
  }
  return {hits,total:targets.length,rate:targets.length?hits/targets.length:0,...rules}
}
