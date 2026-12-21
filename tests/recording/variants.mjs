import {readFileSync} from 'node:fs'
import {variant} from './strategies.mjs'
const input=JSON.parse(readFileSync(0,'utf8'))
const variants={}
for(const pose of ['off','fixed','adaptive']){
  for(const fusion of [false,true])for(const center of [false,true])for(const fast of [false,true]){
    const name=[pose!=='off'&&pose,fusion&&'fusion',center&&'centerY',fast&&'responsive'].filter(Boolean).join('-')
    variants[name||'control']=variant(input,{pose,fusion,center,fast})
  }
}
for(const pose of ['off','adaptive'])for(const fusion of [false,true]){
  for(const mode of ['pursuit','responsive','fixation']){
    for(const trail of [false,true]){
      if(!trail&&mode!=='fixation')continue
      const name=[pose!=='off'&&pose,fusion&&'fusion',mode,trail&&'trail'].filter(Boolean).join('-')
      variants[name]=variant(input,{pose,fusion,fast:mode==='responsive',stable:mode==='fixation',trail})
    }
  }
}
// Independent axis ablations, without changing model parameters.
for(const axis of ['x','y'])for(const method of ['adaptive','fixed','fusion']){
  for(const mode of ['responsive','fixation']){
    variants[[method,axis,mode,'trail'].join('-')]=variant(input,{
      pose:method,poseAxis:axis,fusion:method==='fusion'?axis:false,
      fast:mode==='responsive',stable:mode==='fixation',trail:true
    })
  }
}
process.stdout.write(JSON.stringify(variants))
