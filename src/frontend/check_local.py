"""Exercise both browser engines without starting an API or using a hardware camera."""
import json
from statistics import median
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright
from preview import static_server, ROOT


def check(browser, base, expected, count, deny_gpu=False):
    page = browser.new_page(viewport={'width':1360, 'height':900})
    errors, unexpected = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('websocket', lambda ws: unexpected.append(ws.url))
    page.on('request', lambda r: unexpected.append(r.url) if r.method != 'GET' or
            not r.url.startswith((base+'/', 'data:', 'blob:')) or
            r.url.endswith(('/health', '/predict', '/calibrate')) else None)
    page.route('**/vision_bundle-*.js', lambda r: r.fulfill(
        path=ROOT/'test_landmarks.js', content_type='text/javascript'))
    if deny_gpu:
        page.route('**/ort.webgpu.bundle.min.mjs', lambda r: r.abort())
    page.goto(base, wait_until='networkidle')
    assert page.evaluate('crossOriginIsolated')
    assert page.input_value('#engine')=='iris' and not page.is_visible('#engine')
    assert not page.locator('#engine option[value=webgpu], #engine option[value=wasm]').count()
    page.click('#nextMode')
    page.click('#pointChoice')
    page.click(f'#points button[value="{count}"]')
    page.fill('#duration','2')
    page.press('#dotSpeed','Home')
    check_heat=count==9
    if check_heat:
        for _ in range(14):
            page.press('#dotSpeed','ArrowRight')
    page.check('#live')
    page.click('#start')
    page.wait_for_selector('#led.on, #toast:not([hidden])',timeout=90000)
    assert page.is_visible('#led.on'), page.text_content('#toast')
    assert all(label not in page.inner_text('body') for label in ['WebGPU','WASM'])
    page.click('#go')
    page.wait_for_selector('#gaze:not([hidden]), #toast:not([hidden])',timeout=90000)
    assert page.is_visible('#gaze'),page.text_content('#toast')
    if check_heat:
        page.wait_for_function("""()=>{
            const c=document.querySelector('#gaze')
            const rgba=c.getContext('2d').getImageData(0,0,c.width,c.height).data
            let hot=0
            for(let i=0;i<rgba.length;i+=4)
                if(rgba[i]>235&&rgba[i+1]<42&&rgba[i+2]<40&&rgba[i+3]>210)hot++
            // Require a red core, not a large area of saturated red.
            return hot>=4
        }""",timeout=5000)
        print('Confirmed hot red live fixation')
    page.wait_for_selector('#result[open], #toast:not([hidden])',timeout=100000)
    assert page.is_visible('#result'), page.text_content('#toast')
    with page.expect_download() as event:
        page.click('#save')
    data=json.loads(event.value.path().read_text(encoding='utf8'))
    assert data['calibration']['point_count']==count and data['intervalMs']==(1600 if check_heat else 200)
    if check_heat:
        page.click('#replay')
        page.wait_for_selector('#movie:not([hidden])',timeout=45000)
        page.wait_for_function("()=>document.querySelector('#movie').currentTime>0")
        assert page.eval_on_selector('#movie','v=>Math.abs(v.duration-2)<.1')
    assert data['diagnostics']['engine']['provider']==expected
    diag=data['diagnostics']
    timings=diag['timings']
    assert data['samples'] and len(data['samples'])==len(timings)
    assert diag['engine']['tracking']=='iris' and diag['anchors']['used']>0
    assert diag['anchors']['sent']<len(timings)
    assert not page.is_visible('#gaze')
    print(diag['engine'],count,'points,',len(data['samples']),'samples',
          diag.get('anchors'), 'P50 ms', {k:round(median(t[k] for t in timings if k in t),2)
          for k in ['outputMs','paintMs']})
    assert all(label not in page.inner_text('#stats') for label in ['WebGPU','WASM'])
    assert page.evaluate("document.querySelector('video').srcObject===null")
    assert not errors and not unexpected,(errors,unexpected)
    page.close()


if __name__=='__main__':
    with TemporaryDirectory() as temp, static_server(0) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        video=Path(temp)/'test.y4m'
        # Constant texture makes the real crop and normalization repeatable.
        pixels=bytes(range(16,216))*288 + bytes([128])*28800
        video.write_bytes(b'YUV4MPEG2 W320 H180 F30:1 Ip A1:1 C420jpeg\n'+(b'FRAME\n'+pixels)*30)
        browser=pw.chromium.launch(channel='chromium',args=['--enable-gpu','--use-fake-ui-for-media-stream',
            '--use-fake-device-for-media-stream','--use-file-for-fake-video-capture='+str(video)])
        try:
            check(browser,base,'webgpu',9)
            check(browser,base,'wasm',5,deny_gpu=True)
            print('No API calls. WebGPU to WASM fallback passed.')
        finally:
            browser.close()
            server.shutdown()
