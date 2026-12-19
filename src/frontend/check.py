"""Browser smoke test. Uses a synthetic camera and never opens a hardware device."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys
import tempfile

from playwright.sync_api import sync_playwright

def verify_tracking(session):
    samples = session['samples']
    raw = session['rawSamples']
    diagnostics = session['diagnostics']
    timings = diagnostics['timings']
    assert len(samples) == len(raw) == len(timings) > 0
    assert [s[0] for s in samples] == sorted(s[0] for s in raw)
    assert all(0 <= s[i] <= 1 for s in samples + raw for i in (1, 2))
    assert diagnostics['skippedBusy'] >= 0 and diagnostics['filter'] == 'adaptive-v1'
    assert all(t['outputMs'] >= t['requestMs'] >= 0 and t['detectMs'] >= 0 and t['cropMs'] >= 0
               for t in timings)
    assert any('paintMs' in t for t in timings) == session['liveGaze']
    assert all(t.get('paintMs', t['outputMs']) >= t['outputMs'] for t in timings)
    print('Tracking',len(samples),'valid,',len(diagnostics['losses']),'lost,',diagnostics['skippedBusy'],'busy')

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass

import json
dynamic='--dots' in sys.argv
if dynamic:
    sys.argv.remove('--dots')
if len(sys.argv)>1:
    url=sys.argv[1]
else:
    import uvicorn
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
    from main import app
    Thread(target=uvicorn.run,args=(app,),kwargs=dict(port=8791,access_log=False),daemon=True).start()
    server=ThreadingHTTPServer(('127.0.0.1',5173),partial(Quiet,directory=str(Path(__file__).parent/'dist')))
    Thread(target=server.serve_forever,daemon=True).start()
    url='http://127.0.0.1:5173'

with sync_playwright() as p:
    browser=p.chromium.launch(args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'])
    page=browser.new_page(viewport={'width':1360,'height':900})
    page.on("pageerror",lambda e:print("error",str(e)[:300]))
    page.on("console",lambda m:print(m.type,m.text[:260]) if m.type in ['warning','error'] else None)
    page.goto(url,wait_until='networkidle')
    print(page.locator('body').inner_text()[:200])
    page.screenshot(path=str(Path(tempfile.gettempdir())/'gaze-ui.png'))
    page.click('#start')
    page.wait_for_timeout(4500)
    print(page.locator('#feedback').text_content(),page.locator('#toast').text_content())
    assert page.locator("#ready").is_visible()
    page.click("#cancel")
    assert page.evaluate("document.querySelector('video').srcObject === null")
    # Use known landmarks for a repeatable end-to-end run through the real API.
    fake = Path(__file__).with_name('test_landmarks.js').read_text(encoding='utf8')
    page.route("**/vision_bundle-*.js",lambda r:r.fulfill(body=fake,content_type="text/javascript"))
    # Count real predictions, then interrupt the stream during a second run.
    replies=[]
    posts=[]
    def watch(socket):
        if socket.url.endswith('/stream'):
            socket.on('framereceived',lambda data:replies.append(len(data)))
    page.on('websocket',watch)
    page.on('response',lambda r:posts.append(r.status) if r.url.endswith('/predict') else None)
    page.add_init_script("""window.WebSocket=class extends WebSocket {
      constructor(...args){super(...args);window.testStream=this}
    }""")
    page.reload(wait_until="networkidle")
    page.select_option('#engine','backend')
    page.on("console",lambda m: print(m.text) if m.type=="log" else None)
    page.evaluate("""for(const id of ['toast','progress'])new MutationObserver(()=>console.log(id,document.getElementById(id).textContent)).observe(document.getElementById(id),{childList:true})""")
    assert page.input_value('#duration')=='0'
    for invalid in ['-2','abc','1e4']:
        page.fill('#duration',invalid)
        page.click('#go')
        assert page.get_attribute('#duration','aria-invalid')=='true'
        assert page.evaluate("document.querySelector('video').srcObject===null")
    page.fill('#duration','0')
    assert page.inner_text('#pointLabel')=='9 điểm'
    page.click('#pointChoice')
    for count in [5,9]:
        page.hover(f'#points button[value="{count}"]')
        assert page.locator('#diagram i').count()==count
        assert page.inner_text('#pointLabel')=='9 điểm'
        page.screenshot(path=str(Path(tempfile.gettempdir())/f'gaze-picker-{count}.png'))
    page.keyboard.press('ArrowUp')
    assert page.locator('#diagram i').count()==5
    page.keyboard.press('Escape')
    assert page.locator('#pointMenu').is_hidden()
    page.fill('#duration','10')
    if dynamic:
        assert page.is_hidden('#speedControl')
        page.click('#dotMode')
        assert page.is_visible('#previewDot') and not page.is_checked('#live')
        assert page.input_value('#dotSpeed')=='1000'
        page.press('#dotSpeed','Home')
        assert page.inner_text('#speedValue')=='0,2 giây/chấm'
        page.press('#dotSpeed','End')
        assert page.input_value('#dotSpeed')=='2000'
        page.click('#stillMode')
        assert page.is_visible('#image') and page.is_checked('#live') and page.is_hidden('#speedControl')
        page.click('#dotMode')
        assert page.inner_text('#speedValue')=='2 giây/chấm'
        page.screenshot(path=str(Path(tempfile.gettempdir())/'dots-setup.png'))
        page.click('#start')
        page.wait_for_selector('#led.on')
        page.click('#go')
        page.wait_for_selector('#redTarget',timeout=50000)
        page.screenshot(path=str(Path(tempfile.gettempdir())/'dots-screen.png'))
        page.wait_for_selector('#score',timeout=22000)
        print(page.inner_text('#score'))
        with page.expect_download() as event:
            page.click('#save')
        session=json.loads(event.value.path().read_text(encoding='utf-8'))
        verify_tracking(session)
        assert session['intervalMs']==2000
        assert session['score']['total']==len(session['targets'])==5
        assert sum(t['hit'] for t in session['targets'])==session['score']['hits']
        print('Target durations', [round(t['endMs']-t['startMs']) for t in session['targets']])
        page.screenshot(path=str(Path(tempfile.gettempdir())/'dots-heat.png'))
        page.click('#path')
        page.screenshot(path=str(Path(tempfile.gettempdir())/'dots-path.png'))
        page.click('#replay')
        page.wait_for_selector('#movie:not([hidden]), #legend:has-text("Không thể")',timeout=60000)
        assert page.is_visible('#movie'),page.inner_text('#legend')
        page.wait_for_timeout(900)
        print(page.eval_on_selector('#movie','v=>[v.duration,v.currentTime,v.videoWidth]'))
        assert page.eval_on_selector('#movie','v=>v.currentTime>0 && Math.abs(v.duration-10)<.1')
        page.screenshot(path=str(Path(tempfile.gettempdir())/'dots-replay.png'))
        with page.expect_download() as event:
            page.click('#saveMovie')
        assert event.value.path().read_bytes()[:4]==bytes.fromhex('1a45dfa3')
        print('WebM bytes',event.value.path().stat().st_size)
        event.value.save_as(str(Path(tempfile.gettempdir())/'dots-demo.webm'))
        page.reload(wait_until='networkidle')
        page.select_option('#engine','backend')
        page.click('#history')
        page.click('.entry button')
        page.wait_for_selector('#score')
        assert page.inner_text('#hits')==str(session['score']['hits'])+' / 5'
        page.click('#retry')
        page.wait_for_selector('#led.on')
        assert page.input_value('#dotSpeed')=='2000'
        page.fill('#duration','0')
        page.click('#go')
        page.click('#useSaved')
        page.wait_for_selector('#redTarget')
        page.wait_for_timeout(2500)
        page.click('#finish')
        page.wait_for_selector('#score')
        print('Manual stop',page.inner_text('#hits'))
        assert page.inner_text('#hits').endswith('/ 2')
        browser.close()
        sys.exit(0)
    page.click("#start")
    page.click("#go",timeout=10000)
    page.wait_for_selector("#countdown[open]",timeout=5000)
    assert page.evaluate("document.fullscreenElement === document.documentElement")
    page.evaluate("document.exitFullscreen()")
    page.wait_for_selector("#stage",state="hidden")
    assert page.evaluate("document.querySelector('video').srcObject === null")
    page.click("#start")
    page.wait_for_selector("#led.on")
    page.click("#go")
    for _ in range(80):
        page.wait_for_timeout(500)
        if page.locator('#gaze').is_visible():
            break
        if page.locator('#stage').is_hidden():
            raise AssertionError(page.locator('#toast').text_content())
    assert page.locator("#gaze").is_visible()
    assert page.locator("#finish").is_hidden()
    page.wait_for_timeout(1400)
    assert page.locator("#gaze").evaluate("""canvas=>{
        const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
        const levels=new Set()
        for(let i=3;i<pixels.length;i+=4)levels.add(pixels[i])
        return levels.size>20 && Math.max(...levels)>=225
    }""")
    page.screenshot(path=str(Path(tempfile.gettempdir())/'gaze-gradient.png'))
    assert page.evaluate("!!document.fullscreenElement && document.querySelector('#stage').getBoundingClientRect().width===innerWidth")
    page.wait_for_selector("#result[open], #toast:not([hidden])",timeout=90000)
    print(page.locator("#toast").text_content(),page.locator("#stats").text_content())
    assert page.locator("#result").is_visible()
    assert '10 giây' in page.locator('#stats').inner_text()
    print("WebSocket predictions",len(replies),"HTTP predictions",len(posts))
    assert len(replies)>=45
    assert page.evaluate("!!document.fullscreenElement")
    page.click("#path")
    for selector in ["#save","#cal","#csv","#png"]:
        with page.expect_download() as event:
            page.click(selector)
        print(event.value.suggested_filename,event.value.path().stat().st_size)
        if selector=='#save':
            session=json.loads(event.value.path().read_text(encoding='utf-8'))
            verify_tracking(session)
        if selector=='#csv':
            rows=event.value.path().read_text(encoding='utf-8').splitlines()
            assert len(rows)==len(session['samples'])+1
            assert rows[0].endswith('raw_x,raw_y,detectMs,cropMs,requestMs,inferenceMs,overheadMs,outputMs,paintMs')
    page.reload(wait_until="networkidle")
    page.select_option('#engine','backend')
    page.click("#history")
    page.click(".entry button")
    page.wait_for_selector("#plot",state="visible")
    page.once("dialog",lambda dialog:dialog.accept())
    page.click("#remove")
    page.wait_for_selector(".entry",state="detached")
    page.click("#studio")
    page.uncheck("#live")
    page.click("#start")
    page.wait_for_selector("#redo")
    page.wait_for_selector("#led.on")
    page.click("#go")
    page.click("#useSaved")
    page.wait_for_selector("#stimulus",timeout=5000)
    assert page.evaluate("!!document.fullscreenElement")
    before=len(posts)
    page.evaluate("window.testStream.close()")
    for _ in range(50):
        if len(posts)>before:break
        page.wait_for_timeout(100)
    assert len(posts)>before and posts[-1]==200
    print("HTTP fallback OK")
    assert page.locator("#gaze").is_hidden()
    page.keyboard.press("Escape")
    page.wait_for_selector("#paused[open]")
    page.click("#resume")
    page.wait_for_selector("#countdown[open]")
    page.wait_for_selector("#countdown",state="hidden")
    page.wait_for_timeout(500)
    page.evaluate("document.exitFullscreen()")
    page.wait_for_selector("#paused[open]")
    page.click("#endSession")
    page.wait_for_selector("#result[open]")
    page.click("#close")
    page.wait_for_selector("#stage",state="hidden")
    page.wait_for_selector("html:not(:fullscreen)")
    assert page.evaluate("!document.fullscreenElement && !document.querySelector('video').srcObject")
    assert page.locator("#count").inner_text() == '1'
    page.click('#pointChoice')
    page.click('#points button[value="5"]')
    assert page.locator('#state').inner_text()=='Chưa hiệu chỉnh'
    page.click("#start")
    page.wait_for_selector("#led.on")
    page.click("#go")
    page.get_by_text("5 / 5",exact=True).wait_for()
    page.wait_for_selector("#finish")
    page.wait_for_timeout(11000)
    assert page.locator("#stimulus").is_visible()
    page.click("#finish")
    page.wait_for_selector("#result[open]")
    with page.expect_download() as event:
        page.click("#save")
    import json
    session=json.loads(event.value.path().read_text(encoding='utf-8'))
    assert session["calibration"]["point_count"]==5
    assert 11<=session["seconds"]<20 and session["samples"]
    print("Unlimited saved",session["seconds"])
    page.click("#close")
    page.wait_for_selector("html:not(:fullscreen)")
    assert page.locator('#count').inner_text()=='2'
    for n in [9,5,9]:
        page.click('#pointChoice')
        page.click(f'#points button[value="{n}"]')
        assert 'Đã lưu' in page.locator('#state').inner_text()
        page.click('#manage')
        with page.expect_download() as event:
            page.click('#exportCal')
        assert json.loads(event.value.path().read_text(encoding='utf-8'))['point_count']==n
        page.keyboard.press('Escape')
    print('Both calibration profiles verified')
    page.fill('#duration','2,5')
    page.click("#start")
    page.wait_for_selector("#led.on")
    page.click("#go")
    page.click("#useSaved")
    page.wait_for_selector("#stimulus")
    assert page.locator("#finish").is_hidden()
    page.wait_for_selector("#result[open]",timeout=45000)
    assert "2.5 giây" in page.locator("#stats").inner_text()
    print(page.locator("#stats").inner_text())
    page.click("#close")
    page.wait_for_selector("html:not(:fullscreen)")
    page.set_viewport_size({"width":390,"height":844})
    page.click("#studio")
    page.click('#pointChoice')
    assert page.locator('#diagram').is_visible()
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    browser.close()
