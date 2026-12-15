// Controlled 30 Hz positions, not an eye-tracking accuracy measurement.
import {adaptiveFilter,project} from '../src/frontend/tracking.js'
import {steadyFilter} from '../src/frontend/iris-tracking.js'
import {execFileSync} from 'node:child_process'
const screen={width:1280,height:720}
const distance=(a,b)=>Math.hypot((a[0]-b[0])*screen.width,(a[1]-b[1])*screen.height)
const mean=values=>values.reduce((a,b)=>a+b,0)/values.length
const rms=values=>Math.sqrt(mean(values.map(x=>x*x)))
const round=n=>Math.round(n*100)/100
function simulate(makeFilter,interval,spikes){
  const filter=makeFilter(screen)
  let state=17
  function random(){
    state=(Math.imul(1664525,state)+1013904223)>>>0
    return state/2**32
  }
  const noise=()=>Array.from({length:12},random).reduce((a,b)=>a+b,0)-6
  const jitter=[],settle=[],errors=[]
  let t=0,missed=0
  for(let n=0;n<100;n++){
    const target=[n%2?.62:.38,n%4<2?.4:.6],tail=[]
    let first
    for(let i=0;i<interval*30/1000;i++){
      const raw=[target[0]+noise()*18/1280,target[1]+noise()*18/720]
      if(spikes&&n%5===0&&i===Math.floor(interval*30/2000))raw[0]=n%2?.05:.95
      const pos=filter(t++*1000/30,raw)
      const error=distance(pos,target)
      if(i>=interval*30/2000){tail.push(pos);errors.push(error)}
      if(error<45)first??=i*1000/30
    }
    const center=[0,1].map(j=>mean(tail.map(p=>p[j])))
    jitter.push(...tail.map(p=>distance(p,center)))
    if(n&&first!=null)settle.push(first)
    else if(n)missed++
  }
  return {interval,spikes,filter:makeFilter.name,jitterPx:round(rms(jitter)),
    lateMAEPx:round(mean(errors)),firstWithin45pxMs:round(mean(settle)),missed}
}
for(const interval of [400,300,200])for(const spikes of [false,true]){
  for(const f of [adaptiveFilter,steadyFilter])console.log(JSON.stringify(simulate(f,interval,spikes)))
}

// SAGE has no iris landmarks, so this isolates filtering of identical p06
// positions. Only the existing three eye pairs per target are replayed.
if(process.argv.includes('--sage')){
  const data=JSON.parse(execFileSync(process.env.PYTHON||'python',['-c',
    "import sys,json;sys.path.insert(0,'tests');from benchmark_engines import prepare,DATA; d=prepare(DATA);del d['pairs'];print(json.dumps(d))"]))
  const points=data.features.map(f=>project(f,data.calibration))
  for(const interval of [400,300,200])for(const makeFilter of [adaptiveFilter,steadyFilter]){
    const filter=makeFilter(data.viewport),errors=[],jitter=[]
    for(const [n,{x,y}] of data.targets.entries()){
      const tail=[]
      for(let i=0;i<interval*30/1000;i++){
        const pos=filter(n*interval+i*1000/30,points[data.sequence[n*30+i]])
        errors.push(distance(pos,[x,y]))
        if(i>=interval*30/2000)tail.push(pos)
      }
      const center=[0,1].map(j=>mean(tail.map(p=>p[j])))
      jitter.push(...tail.map(p=>distance(p,center)))
    }
    console.log({interval,filter:makeFilter.name,jitterPx:round(rms(jitter)),errorPx:round(mean(errors))})
  }
}
