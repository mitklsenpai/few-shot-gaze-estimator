import {measure,skills} from './skills.js'
// Compare the original ratio before formatting any percentage.
export const bands=[
  {min:.9,color:'#ffda36',label:'≥90%'},
  {min:.8,color:'#c575ff',label:'80–<90%'},
  {min:.6,color:'#34ed9c',label:'60–<80%'},
  {min:.4,color:'#40caff',label:'40–<60%'},
  {min:0,color:'#bdc6d4',label:'<40%'}
]
export const band=rate=>bands.find(b=>rate>=b.min)
export const tone=rate=>band(rate).color
export function percent(rate,precision=1){
  // Rounding up must not display a score in the next tier or a false 100%.
  const rounded=Number((rate*100).toFixed(precision))
  return band(rounded/100)!==band(rate)||rounded===100&&rate<1
    ? rounded-1/10**precision : rounded
}
export function summarize(session){
  if(!session?.targets?.length)return null
  const {id,seconds,samples,targets,calibration}=session
  let hits=0,run=0,streak=0
  for(const {hit} of targets){
    if(hit){
      hits++
      streak=Math.max(streak,++run)
    }else run=0
  }
  return {id,seconds,synthetic:session.synthetic,count:samples.length,measurement:measure(session),hits,total:targets.length,
    rate:hits/targets.length,streak,points:calibration?.point_count??9}
}

export function aggregate(rows){
  const sum=key=>rows.reduce((a,r)=>a+r[key],0)
  const hits=sum('hits'),total=sum('total')
  const bins=bands.map(b=>rows.filter(r=>band(r.rate)===b).length)
  const rate=total?hits/total:null
  return {hits,total,rate,seconds:sum('seconds'),count:sum('count'),
    best:rows.length?Math.max(...rows.map(r=>r.rate)):null,
    streak:Math.max(0,...rows.map(r=>r.streak)),bins,metrics:skills(rows,rate)}
}
