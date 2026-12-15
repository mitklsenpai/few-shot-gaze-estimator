import {criteria,observations} from './targets.js'

export const grades=[['S+',95],['S',90],['A+',85],['A',80],['B+',70],['B',60],['C+',50],['C',40],['D+',20],['D',0]]
export const grade=score=>score==null?'—':grades.find(([,min])=>score>=min)[0]
const mean=values=>values.reduce((a,b)=>a+b,0)/values.length
const num=v=>v.toLocaleString('vi-VN',{maximumFractionDigits:2})

export function measure({targets,samples,seconds,viewport,missing=[],score,intervalMs=1000}){
  const result={intervalMs,reactions:[],spread:0,offset:0,holds:0,tracking:0,fast:0}
  if(!viewport?.width||!viewport.height||!samples.length)return result
  const rules={...criteria(viewport),...score}
  for(const o of observations(targets,samples,viewport,seconds*1000,missing,rules)){
    if(intervalMs<=800&&o.tracking!=null){
      result.fast++
      result.tracking+=o.tracking
    }
    if(!o.target.hit||o.reaction==null)continue
    result.reactions.push(o.reaction)
    const n=o.bestEnd-o.bestStart+1
    if(n<3)continue
    // Coordinates relative to the target, normalized by this session's hit radius.
    let x=0,y=0,squares=0
    for(let j=o.bestStart;j<=o.bestEnd;j++){
      const [,u,v]=samples[j]
      const dx=(u-o.target.x)*viewport.width/rules.radiusPx
      const dy=(v-o.target.y)*viewport.height/rules.radiusPx
      x+=dx
      y+=dy
      squares+=dx*dx+dy*dy
    }
    const offset=Math.hypot(x/n,y/n)
    result.spread+=Math.sqrt(Math.max(0,squares/n-offset*offset))
    result.offset+=offset
    result.holds++
  }
  return result
}

export function skills(rows,accuracy){
  const sum=key=>rows.reduce((a,r)=>a+r.measurement[key],0)
  const times=rows.flatMap(r=>r.measurement.reactions).sort((a,b)=>a-b)
  const k=Math.floor(times.length/2)
  const median=times.length%2?times[k]:(times[k-1]+times[k])/2
  const holds=sum('holds'),fast=sum('fast')
  const spread=sum('spread')/holds,offset=sum('offset')/holds
  const groups=new Map()
  for(const r of rows){
    const speed=r.measurement.intervalMs
    if(!groups.has(speed))groups.set(speed,[])
    groups.get(speed).push(r.rate*100)
  }
  let weighted=0,eligible=0
  for(const rates of groups.values()){
    if(rates.length<3)continue
    const avg=mean(rates)
    const sd=Math.sqrt(mean(rates.map(v=>(v-avg)**2)))
    weighted+=rates.length*Math.max(0,1-sd/30)
    eligible+=rates.length
  }
  const metric=(name,value,detail,description)=>{
    const score=value==null?null:Math.min(100,Math.max(0,Number((100*value).toFixed(10))))
    return {name,score,rank:grade(score),detail,description}
  }
  return [
    metric('Accuracy',accuracy,accuracy==null?'Cần ít nhất 1 chấm':num(100*accuracy)+'% trúng',
      'Tỷ lệ chấm bạn nhìn trúng trong tổng số chấm đã hiện. Mỗi chấm được tính một lần khi bạn nhìn vào vùng quanh tâm ít nhất 150 ms liên tục.'),
    metric('Reaction',times.length>=5?1-median/1000:null,
      times.length>=5?num(median)+' ms · '+times.length+' chấm':times.length+'/5 chấm trúng',
      'Đo thời gian từ lúc chấm xuất hiện đến khi bạn bắt đầu nhìn trúng. Thời gian trung vị càng ngắn, điểm càng cao.'),
    metric('Stability',holds>=5?1-spread:null,
      holds>=5?'Độ rung '+num(spread*100)+'% bán kính vùng trúng · '+holds+' chấm':holds+'/5 chấm đủ mẫu',
      'Xem ánh nhìn dao động bao nhiêu trong lần bạn giữ mắt trên mỗi chấm lâu nhất. Dao động càng ít, điểm càng cao.'),
    metric('Precision',holds>=5?1-offset:null,
      holds>=5?'Độ lệch '+num(offset*100)+'% bán kính vùng trúng · '+holds+' chấm':holds+'/5 chấm đủ mẫu',
      'Đo khoảng cách từ vị trí nhìn trung bình đến tâm chấm trong lần giữ mắt lâu nhất. Càng gần tâm, điểm càng cao.'),
    metric('Consistency',eligible?weighted/eligible:null,
      eligible?eligible+' phiên đủ điều kiện':'Cần 3 phiên cùng tốc độ',
      'So sánh tỷ lệ trúng giữa ít nhất 3 phiên cùng tốc độ. Kết quả càng ít thay đổi, điểm càng cao.'),
    metric('Tracking',fast>=10?sum('tracking')/fast:null,
      fast>=10?fast+' chấm nhanh':fast+'/10 chấm nhanh đủ mẫu',
      'Với các chấm hiện tối đa 0,8 giây, hệ thống xét nửa sau thời gian mỗi chấm xuất hiện. Bạn càng thường xuyên nhìn đúng vùng mục tiêu, điểm càng cao.')
  ]
}
