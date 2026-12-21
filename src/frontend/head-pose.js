// Estimate the slope of the face plane in camera axes. Landmark depth
// uses the same scale as normalized x. The two chords also handle roll.
export function faceSlope(face,width,height){
  const left=face[33],right=face[263],top=face[10],bottom=face[152]
  if(!left||!right||!top||!bottom)return
  const aspect=height/width
  const dx=right.x-left.x,dy=(right.y-left.y)*aspect,dz=right.z-left.z
  const ux=bottom.x-top.x,uy=(bottom.y-top.y)*aspect,uz=bottom.z-top.z
  const det=dx*uy-dy*ux
  if(!(det>0))return
  const slope=[(dz*uy-uz*dy)/det,(uz*dx-dz*ux)/det]
  if(slope.every(Number.isFinite))return slope
}

function median(values){
  const sorted=values.slice().sort((a,b)=>a-b)
  const mid=Math.floor(sorted.length/2)
  return (sorted[mid]+sorted[sorted.length-1-mid])/2
}

// Use only the unscored center cue for the reference. Approximate a small
// rotation by a change in the gaze ray, mapped by the existing P06 weights.
export function headCompensation(cue,{weights,scale}){
  const poses=cue.filter(({t,pose})=>t>=700&&t<3000&&pose).map(row=>row.pose)
  if(poses.length<12)return
  const origin=[0,1].map(i=>median(poses.map(p=>Math.atan(p[i]))))
  let last=-Infinity,smoothed
  return (t,point,pose)=>{
    if(!pose)return point
    const delta=pose.map((s,i)=>Math.atan(s)-origin[i])
    if(!delta.every(Number.isFinite)||Math.hypot(...delta)>Math.PI/6)return point
    const dt=t-last
    last=t
    if(dt<=0||dt>180)smoothed=delta
    else smoothed=delta.map((v,i)=>v+(smoothed[i]-v)*Math.exp(-dt/100))
    const correction=point.map((_,axis)=>smoothed.reduce((sum,v,i)=>
      sum+Math.tan(v)*weights[i][axis]/scale[i],0))
    // Bound the correction like the tracker's anchor offset.
    return point.map((v,i)=>Math.min(1,Math.max(0,v+Math.max(-.12,Math.min(.12,correction[i])))))
  }
}
