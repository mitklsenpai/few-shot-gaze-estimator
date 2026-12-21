export const mean=xs=>xs.reduce((a,b)=>a+b,0)/xs.length
export const round=x=>Number.isFinite(x)?Math.round(x*100)/100:null
// Least-squares fit at the known 4-second period with a free constant bias.
// Phase differences separate the filter's contribution from human reaction.
export function fit(rows,key,axis){
  const signals=rows.map(row=>{
    const angle=row.t*Math.PI/2000
    return [Math.sin(angle),Math.cos(angle),row[key][axis]]
  })
  const [sin,cos,y]=[0,1,2].map(i=>{
    const avg=mean(signals.map(s=>s[i]))
    return signals.map(s=>s[i]-avg)
  })
  const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0)
  const ss=dot(sin,sin),cc=dot(cos,cos),sc=dot(sin,cos),det=ss*cc-sc*sc
  const a=(dot(y,sin)*cc-dot(y,cos)*sc)/det
  const b=(dot(y,cos)*ss-dot(y,sin)*sc)/det
  const r2=(a*dot(y,sin)+b*dot(y,cos))/dot(y,y)
  return {angle:Math.atan2(-b,a),r2,amplitude:Math.hypot(a,b)}
}
export const lag=(a,b)=>round(Math.atan2(Math.sin(a.angle-b.angle),Math.cos(a.angle-b.angle))*2000/Math.PI)
