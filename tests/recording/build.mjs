import {readFileSync,writeFileSync} from 'node:fs'

export async function buildBenchmark(build,outdir){
  const pages=[['benchmark','Test thủ công','motion'],['record','Test bằng video gốc','recording']]
  for(const [name,,folder] of pages){
    const links=pages.map(([id,title])=>`<a href="/${id}.html" ${id===name?'aria-current="page"':''}>${title}</a>`)
    let html=readFileSync(`../../tests/${folder}/index.html`,'utf8')
      .replace('<main>',`<main><nav><a href="/">← GazeLab</a>${links.join('')}</nav>`)
      .replace('</style>',`
      main{margin:4vh auto}
      nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:24px}
      nav a{border-radius:10px;padding:8px 12px;text-decoration:none;color:#c9c8df;font-size:15px}
      nav a:first-child{margin-right:auto}
      nav a[aria-current],nav a:hover{background:#35304e;color:white}
      #report{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}
      #report div{background:#222337;padding:14px;border-radius:12px}
      #report strong{display:block;font-size:21px;color:#8ae8c3}
      #report:not(:empty){margin:20px 0}
      #recordings{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:16px 0}
      #recordings button{font-size:14px;padding:9px 14px}
      #remove{background:transparent;border:1px solid #994951;color:#ffbfc6}
      #importBox{background:#222337;border-radius:14px;padding:16px;margin:16px 0}
      #importBox input{max-width:100%;margin-top:10px}
      select{max-width:100%;background:#25253b;color:white;padding:8px;border-radius:8px}
      summary{cursor:pointer;color:#b9abff}
      </style>`)
      .replace('</main>','<div id="report" aria-live="polite"></div></main>')
    const picker=`<div id="importBox"><label>Nhập bản ghi gốc (.gaze) · Chỉ lưu trong trình duyệt này<br>
      <input type="file" id="importFile" accept=".gaze"></label><div id="importStatus" role="status"></div></div>`
    if(name==='benchmark')html=html.replace('<option value="center-v4">',
      '<option value="pose-x-stable">Lọc theo độ nhiễu</option><option value="pose-x">Phản hồi nhanh</option><option value="center-v4">')
      .replace('<figure>',`<label>Hiệu chỉnh <select id="calibrationMode"><option value="">Tự hiệu chỉnh 9 điểm</option></select></label>
        ${picker}<label><input type="checkbox" id="autoRecord"> Tự động ghi video benchmark</label>
        <p><small>Ghi webcam không âm thanh sau hiệu chỉnh, 45 giây mỗi lượt. Chỉ lưu trong trình duyệt này. Esc để hủy.</small></p>
        <div id="savedVideos"></div><figure>`).replace('trong suốt 9 điểm hiệu chỉnh','khi tự hiệu chỉnh hoặc dùng lại hiệu chỉnh gốc')
      .replace('<div id="stage" hidden>','<div id="stage" hidden><strong id="recording" hidden style="position:absolute;top:12px;right:18px;color:#ff6779;z-index:2">● Đang ghi</strong>')
      .replace('Kết quả tự lưu trên máy gồm tọa độ, thời gian và thông số đo.', 'Kết quả hiển thị trên trang.')
    else html=html.replace(/<h1>.*?<figure>/s,`<h1>Test bằng video gốc</h1>
      <p>Chọn bản ghi để so sánh bản mới và bản đối chứng trên cùng lượt nhìn, không cần bật webcam.</p>
      ${picker}<section id="recordings" hidden>
      <select aria-label="Chọn lượt ghi"></select><button id="rerun">Chạy benchmark</button>
      <button id="remove">Xóa video</button></section>
      <div id="videoStatus" role="status"></div>
      <details><summary>Ghi video mới bằng webcam</summary>
      <p>Hiệu chỉnh 9 điểm, nhìn tâm 3 giây rồi bám chấm 42 giây.</p><figure>`)
      .replace('</main>','</main>').replace('<div id="report"', '</details><div id="report"')
    writeFileSync(outdir+'/'+name+'.html',html)
  }
  await build({entryPoints:{motion:'../../tests/motion/motion.mjs',record:'../../tests/recording/record.mjs'},
    bundle:true,minify:true,format:'esm',splitting:true,outdir,define:{BROWSER_BENCHMARK:'true'}})
}
