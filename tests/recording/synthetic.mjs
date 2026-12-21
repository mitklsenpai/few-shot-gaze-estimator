// Run independently of webcam recordings. Distances are fractions of the diagonal.
import {pursuitFilter} from '../../src/frontend/iris-tracking.js'
import {rollingHeat,liveWindow} from '../../src/frontend/live-heatmap.js'
import {displayStrategy} from './strategies.mjs'

const seed=Number(process.argv[2]??818273)
const strategy=process.argv[3]??'control'
if(!['control','responsive','fixation'].includes(strategy))throw Error('Unknown strategy')
if(!Number.isSafeInteger(seed))throw Error('Expected an integer seed')
let state=seed
function random(){
  state=(Math.imul(1664525,state)+1013904223)>>>0
  return state/4294967296
}
const sample=()=>[.12+.76*random(),.12+.76*random()]

function centroid(data,w,h){
  let sx=0,sy=0,total=0
  for(let k=0;k<data.length;k++){
    const mass=data[k]
    if(!mass)continue
    total+=mass
    sx+=mass*(k%w)
    sy+=mass*Math.floor(k/w)
  }
  if(!total)throw Error('No heat for a valid observation')
  return [sx/total/(w-1),sy/total/(h-1)]
}

function trial(width,height,fps,mode,spikes){
  const w=64,h=Math.round(w*height/width)
  const preview=strategy!=='control'
  const heat=rollingHeat(w,h,{...liveWindow,spatial:preview})
  // Neutral simulated pose isolates the filter/trail without claiming to test
  // head tracking. Reuse identical trajectories and observation noise.
  const cue=Array.from({length:30},(_,i)=>({t:i*100,features:[.5+(i%2?.008:-.008),.5],pose:[0,0]}))
  const candidate=preview&&displayStrategy({cue,viewport:{width,height},
    calibration:{weights:[[-.1,0],[0,.1]],scale:[.1,.1]}},
  {pose:'fixed',poseAxis:'x',fast:strategy==='responsive',stable:strategy==='fixation'})
  const filter=preview?(t,raw)=>candidate.apply({t,raw,pose:[0,0]}):pursuitFilter({width,height})
  const a=sample(),b=sample(),frequency=.15+random()*.32
  let t=0,goal=a,next=450+600*random(),n=0,error=0
  while(t<3500){
    t+=(.8+.4*random())*1000/fps
    if(mode==='sweep'){
      const phase=(1-Math.cos(2*Math.PI*t*frequency/1000))/2
      goal=a.map((x,i)=>x+(b[i]-x)*phase)
    }
    if(mode==='jump'&&t>next){
      goal=sample()
      next=t+450+600*random()
    }
    const observation=random()<spikes?sample():goal.map(x=>x+(random()-random())*.03)
    heat.add(filter(t,observation),t)
    if(t<400)continue
    heat.render(t)
    const [x,y]=centroid(heat.data,w,h)
    error+=Math.hypot(width*(x-goal[0]),height*(y-goal[1]))/Math.hypot(width,height)
    n++
  }
  return error/n
}

const groups={}
for(const [width,height] of [[1366,768],[1440,900],[960,1280],[1080,1080]]){
  for(const fps of [18,25,48,72]){
    for(const mode of ['hold','sweep','jump']){
      for(const spikes of [0,.04]){
        const key=mode+(spikes?'WithOutliers':'')
        const errors=groups[key]??=[]
        for(let j=0;j<6;j++)errors.push(trial(width,height,fps,mode,spikes))
      }
    }
  }
}
const results=Object.entries(groups).map(([mode,errors])=>({
  mode,trials:errors.length,meanDiagonalPct:100*errors.reduce((a,b)=>a+b,0)/errors.length
}))
console.log(JSON.stringify({seed,strategy,results},null,2))
