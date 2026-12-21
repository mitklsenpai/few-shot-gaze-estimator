import {fit,lag,mean,round} from './metrics.mjs'
import {rollingHeat,liveWindow,replayWindow} from '../../src/frontend/live-heatmap.js'
import {alignLivePoint,centerShiftX,steadyFilter,pursuitFilter} from '../../src/frontend/iris-tracking.js'

export function analyzeRun(run,modeOverride,lifetime){
  const {width,height}=run.viewport
  const {samples,targets}=run
  if(modeOverride){
    const filter={v1:steadyFilter,v2:pursuitFilter,v3:pursuitFilter,v4:pursuitFilter}[modeOverride](run.viewport)
    for(const row of samples)row.filtered=row.displayFiltered??filter(row.t,row.displayInput??row.raw)
  }

  const quantileRaw=(xs,q)=>xs.slice().sort((a,b)=>a-b)[Math.floor(q*xs.length)]
  const quantile=(xs,q)=>round(quantileRaw(xs,q))
  const distance=([x,y],[u,v])=>Math.hypot((x-u)*width,(y-v)*height)

  // Approximate the center of the visible glow at each paint using the same alpha
  // palette as the app. Do this offline to avoid extra work on the camera thread.
  const w=Math.ceil(width/4),h=Math.ceil(height/4)
  const mode=modeOverride||run.version
  const live=['v3','v4','heat-v3','center-v4'].includes(mode)
  const aligned=mode==='v4'||mode==='center-v4'||mode.startsWith('pose-x')
  const shift=aligned?(run.liveShiftX??centerShiftX(samples.map(s=>({t:s.t,features:s.raw})))):0
  const profile=lifetime?{lifetime:Number(lifetime),hotMs:Number(lifetime)*5/6}:
    run.trail?{...liveWindow,spatial:true}:live?liveWindow:replayWindow
  const heat=rollingHeat(w,h,profile),pixels=new Uint8ClampedArray(w*h*4)
  let targetIndex=0
  for(const sample of samples){
    while(targetIndex+1<targets.length&&targets[targetIndex+1][0]<=sample.t)targetIndex++
    const [,x,y,phase]=targets[targetIndex]
    sample.target=[x,y]
    sample.phase=phase
    heat.add(alignLivePoint(sample.filtered,shift),sample.t,sample.added)
    if(sample.painted==null||!heat.render(sample.painted,pixels))continue
    let total=0,sx=0,sy=0
    for(let i=0;i<w*h;i++){
      const alpha=pixels[4*i+3]
      if(!alpha)continue
      total+=alpha
      sx+=(i%w)*alpha
      sy+=Math.floor(i/w)*alpha
    }
    if(total)sample.glow=[sx/total/(w-1),sy/total/(h-1)]
  }

  const motion=[]
  for(const [phase,axis] of [['horizontal',0],['vertical',1],['diagonal',0],['diagonal',1]]){
    const rows=samples.filter(s=>s.phase===phase&&s.glow)
    if(rows.length<20)continue
    const [target,raw,filtered,glow]=['target','raw','filtered','glow'].map(k=>fit(rows,k,axis))
    if(!(raw.r2>=.3))continue
    motion.push({phase,axis:axis?'y':'x',n:rows.length,rawFit:round(raw.r2),
      rawGain:round(raw.amplitude/target.amplitude),rawVsTargetMs:lag(raw,target),
      displayAddedMs:lag(glow,raw),
      filterAddedMs:lag(filtered,raw),glowAddedMs:lag(glow,filtered)})
  }
  const errors=[]
  for(const phase of ['hold','horizontal','vertical','diagonal','near','far']){
    const rows=samples.filter(s=>s.phase===phase&&s.glow&&
      (phase!=='hold'||s.t>=800&&s.t<4000||s.t>=41000))
    const metrics={phase,n:rows.length}
    for(const key of ['raw','filtered','glow']){
      metrics[key+'ErrorPx']=round(mean(rows.map(s=>distance(s[key],s.target))))
      if(phase==='hold'){
        const center=[0,1].map(i=>mean(rows.map(s=>s[key][i])))
        metrics[key+'RmsPx']=round(Math.sqrt(mean(rows.map(s=>distance(s[key],center)**2))))
        const steps=rows.slice(1).flatMap((r,i)=>r.t-rows[i].t<180?[distance(r[key],rows[i][key])]:[])
        metrics[key+'StepPx']=round(Math.sqrt(mean(steps.map(v=>v*v))))
      }
    }
    errors.push(metrics)
  }
  const paint=samples.filter(s=>s.painted!=null).map(s=>s.painted-s.t)
  // Use the first center hold only to diagnose bias. Never feed this offset
  // into the application, the measured score, or the filter under test.
  function centerBias(start,end){
    const part=samples.filter(s=>s.t>=start&&s.t<end&&s.phase==='hold')
    if(part.length<5)return null
    return [width,height].map((side,i)=>round(side*(quantileRaw(part.map(s=>s.raw[i]),.5)-.5)))
  }
  const initial=centerBias(800,4000),final=centerBias(41000,42000)
  // A diagnostic counterfactual on held-out timestamps, not a live correction.
  const heldOut=samples.filter(s=>s.t>=4000)
  const visible=heldOut.filter(s=>s.glow)
  const end=visible.filter(s=>s.t>=41000)
  const displayCheck={
    shiftPx:round(width*shift),
    errorPx:round(mean(visible.map(s=>distance(s.glow,s.target)))),
    medianXPx:round(quantileRaw(visible.map(s=>(s.glow[0]-s.target[0])*width),.5)),
    finalXPx:round(quantileRaw(end.map(s=>(s.glow[0]-.5)*width),.5))
  }
  const biasCheck=initial?{
    rawPx:round(mean(heldOut.map(s=>distance(s.raw,s.target)))),
    centeredPx:round(mean(heldOut.map(s=>Math.hypot(
      (s.raw[0]-s.target[0])*width-initial[0],(s.raw[1]-s.target[1])*height-initial[1]))))
  }:null
  const far=[]
  const steps={near:[],far:[]}
  for(const [i,[start,x,,phase]] of targets.entries()){
    const prev=targets[i-1]
    if(!['near','far'].includes(phase)||prev?.[3]!==phase||prev[1]===x)continue
    const rows=samples.filter(r=>r.t>=start&&r.t<start+1000&&r.phase===phase&&r.target[0]===x&&r.glow)
    const side=r=>(r.glow[0]-.5)*(x-.5)>0
    const first=rows.find(side)
    if(phase==='far')far.push(first?round(first.painted-start):null)
    // Require a transition, not a preexisting bias on the destination side.
    // Confirm for two frames and count missed transitions as a full interval.
    const before=samples.findLast(r=>r.t<start&&r.glow)
    const hit=rows.find((r,j)=>side(r)&&rows[j+1]&&side(rows[j+1])&&
      (j||before)&&!side(j?rows[j-1]:before))
    steps[phase].push(hit?round(hit.painted-start):null)
  }
  return {viewport:run.viewport,provider:run.provider,camera:run.camera,
    version:run.version,pairId:run.pairId,order:run.order,n:samples.length,
    centerBiasPx:{initial,final},biasCheck,displayCheck,farCrossingsMs:far,steps,
    fps:round(samples.length*1000/run.duration),losses:run.diagnostics.losses.length,
    skipped:run.diagnostics.skippedBusy,anchors:run.diagnostics.anchors,
    glowError:round(mean(samples.filter(r=>r.glow).map(r=>distance(r.glow,r.target)))),
    paintP50:quantile(paint,.5),paintP95:quantile(paint,.95),motion,errors}
}
