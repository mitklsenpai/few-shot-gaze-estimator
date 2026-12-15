import {evaluateTargets,nextDot} from './targets.js'
import {storage} from './store.js'

// Fixed keys make repeated imports safe. Never overwrite an existing record.
export async function seed(){
  const viewport={width:1440,height:900,dpr:1}
  const plans=[[3,600],[5,800],[7,900],[8,1000],[9,1200],[10,1400]]
  let added=0
  for(const [i,[hits,intervalMs]] of plans.entries()){
    const id=new Date(Date.UTC(2026,11,9+i,6,10+i,0,271)).toISOString()
    if(await storage('get',id))continue
    const targets=[],samples=[]
    for(let j=0;j<10;j++){
      const point=nextDot(targets.at(-1),intervalMs,viewport)
      const startMs=j*intervalMs
      const hit=(j*7+i)%10<hits
      const from=samples.at(-1)?.slice(1)??[.5,.5]
      const aimX=hit?point.x:point.x+(point.x<.5?.12:-.12)
      for(let t=0;t<intervalMs;t+=50){
        const f=Math.min(1,t/100)
        const jitter=()=>.02*(Math.random()-.5)
        samples.push([startMs+t,from[0]*(1-f)+aimX*f+jitter(),from[1]*(1-f)+point.y*f+jitter()])
      }
      targets.push({...point,startMs})
    }
    const seconds=intervalMs*10/1000
    const score=evaluateTargets(targets,samples,viewport,seconds*1000)
    const session={id,synthetic:true,name:'Mẫu · Ảnh động '+(i+1)+' · '+hits*10+'%',
      viewport,seconds,duration:seconds,intervalMs,targets,samples,score,missing:[],
      liveGaze:true,calibration:{point_count:i%2?9:5,synthetic:true}}
    await storage('add',session,id)
    added++
  }
  return added
}
