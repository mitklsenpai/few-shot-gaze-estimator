// Ridge regression with an unpenalized intercept, matching src/api/main.py.
const sum=a=>a.reduce((s,v)=>s+v,0)
const mean=a=>sum(a)/a.length
const dot=(a,b)=>sum(a.map((v,i)=>v*b[i]))
const transpose=a=>a[0].map((_,j)=>a.map(row=>row[j]))
const multiply=(a,b)=>{const cols=transpose(b);return a.map(row=>cols.map(col=>dot(row,col)))}

// Solve (X'X + I)B = X' by row reduction. The four pivots are positive
// because the unit ridge penalty makes the matrix positive definite.
function ridgeInverse(x){
  const xt=transpose(x)
  const a=multiply(xt,x).map((row,i)=>[...row,...xt[i]])
  for(let i=0;i<a.length;i++)a[i][i]++
  for(let i=0;i<a.length;i++){
    const pivot=a[i][i]
    a[i]=a[i].map(v=>v/pivot)
    for(let k=0;k<a.length;k++){
      if(k===i)continue
      const s=a[k][i]
      a[k]=a[k].map((v,j)=>v-s*a[i][j])
    }
  }
  return a.map(row=>row.slice(a.length))
}

export function calibrate(points,model){
  const invalid=()=>{throw Error('Hiệu chỉnh chưa ổn định. Hãy giữ đầu yên và nhìn đúng từng chấm.')}
  const n=points.length
  if(![5,9].includes(n)||new Set(points.map(p=>[p.x,p.y].join(','))).size!==n)invalid()
  for(const {x,y,features} of points){
    if(![x,y].every(v=>Number.isFinite(v)&&v>=0&&v<=1)||features.length!==4||
      !features.every(v=>Number.isFinite(v)&&Math.abs(v)<=10))invalid()
  }
  const features=points.map(p=>p.features)
  const center=transpose(features).map(mean)
  const scale=transpose(features).map((col,i)=>Math.max(.003,Math.sqrt(mean(col.map(v=>(v-center[i])**2)))))
  const design=features.map(row=>row.map((v,i)=>(v-center[i])/scale[i]))
  const targets=points.map(p=>[p.x,p.y])
  const offset=transpose(targets).map(mean)
  const centered=targets.map(([x,y])=>[x-offset[0],y-offset[1]])
  const [u,v]=transpose(centered)
  if(dot(u,u)*dot(v,v)-dot(u,v)**2<=1e-12)invalid()
  const inverse=ridgeInverse(design)
  const weights=multiply(inverse,centered)
  const columns=transpose(inverse)
  const errors=multiply(design,weights).map(([x,y],i)=>{
    const leverage=dot(design[i],columns[i])+1/n
    return Math.hypot(x-centered[i][0],y-centered[i][1])/(1-leverage)
  })
  const loo_error=mean(errors)
  if(!Number.isFinite(loo_error)||loo_error>.36)invalid()
  return {model,point_count:n,center,scale,weights,offset,loo_error}
}
