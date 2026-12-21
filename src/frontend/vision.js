let detector,initializing
const canvas=document.createElement('canvas')
canvas.width=60
canvas.height=36
const ctx=canvas.getContext('2d',{willReadFrequently:true})
export async function init(){
  if(detector)return
  initializing??=createDetector().finally(()=>{initializing=null})
  return initializing
}
async function createDetector(){
  const {FilesetResolver,FaceLandmarker}=await import('@mediapipe/tasks-vision')
  const files=await FilesetResolver.forVisionTasks('/wasm')
  detector=await FaceLandmarker.createFromOptions(files,{
    baseOptions:{modelAssetPath:'/face_landmarker.task'},runningMode:'VIDEO',numFaces:1
  })
}

// Align each crop to the eye corners, then equalize the grayscale histogram.
function crop(video,points,[a,b,top,bottom,iris],info,needPixels){
  const [x,y]=points[a], [u,v]=points[b]
  const width=Math.hypot(u-x,v-y)
  if(width<17){info.reason='eye_too_small';return}
  if(Math.hypot(points[top][0]-points[bottom][0],points[top][1]-points[bottom][1])/width<.13){
    info.reason='eye_closed'
    return
  }
  const cx=(x+u)/2,cy=(y+v)/2,angle=Math.atan2(v-y,u-x)
  const cos=Math.cos(angle),sin=Math.sin(angle)
  const dx=points[iris][0]-cx,dy=points[iris][1]-cy
  const position={x:(dx*cos+dy*sin)/width,y:(dy*cos-dx*sin)/width}
  if(!Number.isFinite(position.x)||!Number.isFinite(position.y)||Math.abs(position.x)>.5||Math.abs(position.y)>.4){
    info.reason='invalid_iris'
    return
  }
  if(!needPixels)return position
  ctx.resetTransform()
  ctx.clearRect(0,0,60,36)
  ctx.translate(30,18)
  ctx.scale(44/width,44/width)
  ctx.rotate(-angle)
  ctx.drawImage(video,-cx,-cy)
  const rgba=ctx.getImageData(0,0,60,36).data
  const gray=new Uint8Array(2160),hist=new Uint32Array(256)
  for(let i=0;i<gray.length;i++){
    const j=i*4
    if(!rgba[j+3]){info.reason='crop_outside';return}
    gray[i]=(77*rgba[j]+150*rgba[j+1]+29*rgba[j+2])>>8
    hist[gray[i]]++
  }
  const min=hist.find(n=>n)
  if(min===2160){info.reason='flat_crop';return}
  for(let i=1;i<256;i++)hist[i]+=hist[i-1]
  return {...position,pixels:gray.map(p=>Math.round(255*(hist[p]-min)/(2160-min)))}
}

export function capture(video,info={},needPixels=true,frameTime,observeFace){
  if(video.readyState<2){info.reason='video_unavailable';return}
  const start=performance.now()
  const face=detector.detectForVideo(video,frameTime??start).faceLandmarks[0]
  const detected=performance.now()
  info.detectMs=detected-start
  if(!face){info.reason='no_face';return}
  observeFace?.(face,video.videoWidth,video.videoHeight)
  const points=face.map(p=>[p.x*video.videoWidth,p.y*video.videoHeight])
  const left=crop(video,points,[362,263,386,374,473],info,needPixels)
  const right=left&&crop(video,points,[33,133,159,145,468],info,needPixels)
  info.cropMs=performance.now()-detected
  if(!left||!right)return
  const iris=[(left.x+right.x)/2,(left.y+right.y)/2]
  if(!needPixels)return {iris}
  const pixels=new Uint8Array(4320)
  pixels.set(left.pixels)
  pixels.set(right.pixels,2160)
  return {pixels,iris}
}
