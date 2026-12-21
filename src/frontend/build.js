import {build} from 'esbuild'
import {cpSync, existsSync, mkdirSync, readFileSync, writeFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import art from './scene.js'
const standalone=process.argv.includes('--static')
const benchmark=process.argv.includes('--staging')
const outdir=standalone?'dist-static':'dist'
const api=standalone||process.env.GAZE_CLIENT_ONLY==='1'?'':process.env.GAZE_API??(process.env.VERCEL?'':'http://127.0.0.1:8791')
const board=process.env.GAZE_BOARD??'https://gazelab-ranking.few-shot-gaze-estimator.workers.dev'
if(board && !/^https:\/\/[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev$/.test(board) &&
  !(board==='http://127.0.0.1:8787' && !process.env.VERCEL))throw Error('Expected a Workers URL for GAZE_BOARD')
mkdirSync(outdir,{recursive:true})
const source=existsSync('../api/p06.onnx')?'../api/p06.onnx':'p06.onnx'
const sha=createHash('sha256').update(readFileSync(source)).digest('hex')
if(sha!=='1658bfd7e46d546c85b7ccd7fbb9d5be3f8529f6bc51a3cd5faf0fbc2172992e')throw Error('Expected unmodified p06.onnx')
const modelFile='p06-'+sha.slice(0,16)+'.onnx'
cpSync(source,outdir+'/'+modelFile)
const version=JSON.parse(readFileSync('node_modules/onnxruntime-web/package.json')).version
const runtime='ort-'+version
for(const file of ['ort.webgpu.bundle.min.mjs','ort.wasm.bundle.min.mjs',
  'ort-wasm-simd-threaded.asyncify.wasm','ort-wasm-simd-threaded.wasm']){
  cpSync('node_modules/onnxruntime-web/dist/'+file,outdir+'/'+runtime+'/'+file)
}
await build({entryPoints:['inference-worker.js'],bundle:true,format:'esm',outdir,
  define:{ORT_DIR:JSON.stringify('/'+runtime+'/'),MODEL_PATH:JSON.stringify('/'+modelFile),
    MODEL_INTEGRITY:JSON.stringify('sha256-'+Buffer.from(sha,'hex').toString('base64'))}})
for (const file of ['index.html','flame-1.webp','flame-2.webp','flame-3.webp','fuji.png','anime.png','tet-9.jpg','specter.mp4','face_landmarker.task']) cpSync(file,outdir+'/'+file)
cpSync('node_modules/@mediapipe/tasks-vision/wasm',outdir+'/wasm',{recursive:true})
writeFileSync(outdir+'/lake.svg',art)
for(const file of ['LICENSE','NOTICE'])cpSync('node_modules/@paper-design/shaders/'+file,outdir+'/paper-shaders-'+file+'.txt')
await build({entryPoints:['app.js'],external:['/flame-*.webp'],bundle:true,minify:true,outdir,format:'esm',splitting:true,
  loader:{'.woff2':'file','.woff':'file'},define:{API_URL:JSON.stringify(api),BOARD_URL:JSON.stringify(board),
    BENCHMARK_ENABLED:JSON.stringify(benchmark)}})
if(benchmark){
  const {buildBenchmark}=await import('../../tests/recording/build.mjs')
  await buildBenchmark(build,outdir)
}
