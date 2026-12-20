"""A real browser round against an isolated SQLite board. Never write demo names to production."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

import httpx
import uvicorn
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src/frontend'),str(ROOT/'src/leaderboard')]
from board import create_app
from preview import static_server, HEADERS


with TemporaryDirectory() as temp,static_server(0) as server,sync_playwright() as pw:
    base=f'http://127.0.0.1:{server.server_port}'
    os.environ['ORIGINS']=base
    sock=socket.socket()
    sock.bind(('127.0.0.1',0))
    board_url=f'http://127.0.0.1:{sock.getsockname()[1]}'
    backend=uvicorn.Server(uvicorn.Config(create_app(temp),log_level='error'))
    worker=Thread(target=backend.run,kwargs={'sockets':[sock]},daemon=True)
    worker.start()
    api=httpx.Client(base_url=board_url)
    for h in HEADERS:
        if h['key']=='Content-Security-Policy':
            h['value']=h['value'].replace('connect-src',f'connect-src {board_url}')
    bundle=(ROOT/'src/frontend/dist-static/app.js').read_text(encoding='utf8')
    bundle,count=re.subn(r'https://[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev|http://127\.0\.0\.1:8787',board_url,bundle)
    assert count, 'Build with GAZE_BOARD configured before testing'
    Thread(target=server.serve_forever,daemon=True).start()
    video=Path(temp)/'face.y4m'
    pixels=bytes(range(16,216))*288+bytes([128])*28800
    video.write_bytes(b'YUV4MPEG2 W320 H180 F30:1 Ip A1:1 C420jpeg\n'+(b'FRAME\n'+pixels)*30)
    browser=pw.chromium.launch(channel='chromium',args=['--enable-gpu','--use-fake-ui-for-media-stream',
        '--use-fake-device-for-media-stream','--use-file-for-fake-video-capture='+str(video)])
    try:
        context=browser.new_context(viewport={'width':1360,'height':900})
        page=context.new_page()
        errors,requests=[],[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        sockets=[]
        page.on('websocket',lambda s: sockets.append(s))
        def route(r):
            req=r.request
            path=urlsplit(req.url).path
            if req.url.startswith(base+'/'):
                if path=='/app.js':
                    return r.fulfill(body=bundle,content_type='text/javascript')
                if '/vision_bundle-' in path:
                    return r.fulfill(path=ROOT/'src/frontend/test_landmarks.js',content_type='text/javascript')
                return r.continue_()
            if not req.url.startswith(board_url+'/') or path not in ['/profile','/leaderboard','/start','/finish']:
                errors.append(path)
                return r.abort()
            requests.append((path,req.post_data_json))
            r.continue_()
        context.route('**/*',route)
        def snap(name):
            page.screenshot(path=str(ROOT/'.cache'/('board-'+name+'.png')))
        def save(name):
            page.click('#avatar')
            page.fill('#nickname',name)
            page.click('#savePlayer')
        page.goto(base,wait_until='networkidle')
        assert not page.is_visible('#engineHint')
        assert page.input_value('#duration')=='0' and page.inner_text('#durationUnit')=='= Vô hạn'
        assert not page.is_visible('#durationHint')
        page.click('#duration')
        page.keyboard.type('2,5')
        assert page.input_value('#duration')=='2,5' and page.inner_text('#durationUnit')=='giây'
        page.fill('#duration','-1')
        assert page.is_visible('#durationHint')
        page.fill('#duration','')
        page.press('#duration','Tab')
        assert page.input_value('#duration')=='0' and not page.is_visible('#durationHint')
        assert not page.inner_text('#help') and page.get_attribute('#help','aria-label')=='Hướng dẫn'
        page.click('#help')
        page.wait_for_selector('#info[open]')
        page.click('#info button')
        def nickname(tab):
            tab.click('#avatar')
            name=tab.input_value('#nickname')
            tab.click('#closePlayer')
            return name
        alias=nickname(page)
        assert alias and alias in page.get_attribute('#avatar','title')
        page.reload(wait_until='networkidle')
        assert nickname(page)==alias
        sibling=page.context.new_page()
        sibling.goto(base)
        assert nickname(sibling)==alias
        other=browser.new_page()
        other.route('**/*',route)
        other.goto(base)
        assert nickname(other)!=alias
        assert not requests
        other.click('#avatar')
        other.fill('#nickname','Hà An')
        other.click('#savePlayer')
        other.wait_for_selector('#player',state='hidden')
        assert other.inner_text('#avatar')=='HA'
        other.click('#ranks')
        other.wait_for_selector('#standings',timeout=5000)
        page.bring_to_front()
        snap('home')
        with closing(sqlite3.connect(Path(temp)/'leaderboard.sqlite3')) as con, con:
            con.executemany('INSERT INTO players VALUES (?,?)',[('Linh',80),('Hùng',65),('Mai Anh',50),('Thùy',12)])
        save('linh')
        page.wait_for_selector('#profileError')
        page.click('#closePlayer')
        assert nickname(page)==alias
        page.click('#ranks')
        page.wait_for_selector('.place')
        assert page.locator('.eloGuide p').count()==0 and page.locator('#tiers .tier').count()==5
        assert not sockets
        other.wait_for_selector('.place',timeout=20000)
        other.wait_for_function("()=>document.querySelector('#myPlace').innerText.includes('#5')",timeout=20000)
        snap('wide')
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        snap('mobile')
        page.set_viewport_size({'width':1360,'height':900})
        page.click('#playRanked')
        page.wait_for_selector('#leaderboard',state='hidden')
        assert not page.is_visible('#player')
        assert page.input_value('#duration')=='18' and page.is_disabled('#duration')
        assert page.inner_text('#durationUnit')=='giây' and not page.is_visible('#durationHint')
        assert page.input_value('#dotSpeed')=='600' and page.is_disabled('#dotSpeed')
        page.click('#prevMode')
        assert page.input_value('#duration')=='0' and page.is_enabled('#duration')
        assert page.inner_text('#durationUnit')=='= Vô hạn'
        page.click('#nextMode')
        page.click('#pointChoice')
        page.click('#points button[value="5"]')
        page.uncheck('#live')
        page.click('#start')
        page.wait_for_selector('#led.on',timeout=60000)
        page.click('#go')
        page.wait_for_selector('#warmup',timeout=90000)
        assert page.is_visible('#redTarget') and page.is_hidden('#gaze')
        assert not any(path=='/start' for path,_ in requests)
        page.wait_for_function("()=>document.querySelector('#warmupProgress').value >= 1")
        assert page.is_hidden('#gaze')
        assert page.is_visible('#warmup')
        snap('warmup')
        assert page.is_hidden('#startRanked')
        page.wait_for_selector('#startRanked')
        assert page.eval_on_selector('#warmupProgress','bar=>bar.value===bar.max')
        assert page.is_visible('#redTarget')
        bar=page.locator('#warmupProgress').bounding_box()
        button=page.locator('#startRanked').bounding_box()
        assert button['x']>bar['x']+bar['width']
        assert abs(button['y']+button['height']/2-bar['y']-bar['height']/2)<2
        previous=page.get_attribute('#redTarget','style')
        page.wait_for_function("old=>document.querySelector('#redTarget').getAttribute('style')!==old",
                               arg=previous,timeout=2000)
        assert page.is_hidden('#gaze')
        page.keyboard.press('Escape')
        page.wait_for_selector('#stage',state='hidden')
        assert not any(path in ('/start','/finish') for path,_ in requests)
        page.check('#live')
        page.click('#go')
        page.wait_for_selector('#led.on',timeout=60000)
        page.click('#go')
        page.click('#useSaved')
        page.wait_for_selector('#warmup')
        page.wait_for_selector('#gaze',timeout=4500)
        assert page.is_visible('#warmup') and page.is_visible('#redTarget')
        page.wait_for_selector('#startRanked')
        assert page.is_visible('#gaze') and page.is_visible('#redTarget')
        assert not any(path=='/start' for path,_ in requests)
        page.keyboard.press('a')
        page.wait_for_selector('#warmup',state='hidden')
        page.wait_for_selector('#gaze',timeout=5000)
        page.wait_for_selector('#result[open], #toast:not([hidden])',timeout=90000)
        assert page.is_visible('#result'),page.text_content('#toast')
        assert page.is_hidden('#remove')
        assert not page.evaluate("""() => {
            const original = window.confirm
            let asked = false
            window.confirm = () => { asked = true; return false }
            try { document.querySelector('#remove').click() }
            finally { window.confirm = original }
            return asked
        }""")
        assert page.is_visible('#result')
        text=page.inner_text('#eloResult')
        print(text)
        assert 'Top ' in text
        snap('score')
        with page.expect_download() as ev:
            page.click('#save')
        data=json.loads(ev.value.path().read_text(encoding='utf8'))
        assert not any(x in json.dumps(data) for x in ('ticket','token','Bearer'))
        assert len(data['targets'])==30 and data['ranked'] and data['award']['points']>0
        assert data['seconds']==18 and data['targets'][0]['startMs']==0
        assert all(0<=t<18000 for t,x,y in data['samples'])
        assert len(data['samples'])==len(data['rawSamples'])==len(data['diagnostics']['timings'])
        # Synthetic eyes jump instantly. The first scored sample still has filter history.
        assert data['samples'][0][1:]!=data['rawSamples'][0][1:]
        before=api.get('/leaderboard').json()['players']
        assert any(p['name']==alias and p['elo']==data['award']['points'] for p in before)
        assert not sockets
        other.wait_for_function("()=>document.querySelector('#myPlace').innerText.includes('#6')",timeout=20000)
        other.wait_for_function("([name,elo])=>[...document.querySelectorAll('#standings tr')].some(r=>r.innerText.includes(name)&&r.lastElementChild.innerText===String(elo))",arg=[alias,data['award']['points']],timeout=20000)
        page.click('#viewBoard')
        page.wait_for_selector('#standings')
        save('An Mới')
        page.wait_for_selector('#player',state='hidden')
        other.wait_for_function("()=>document.querySelector('#standings').innerText.includes('An Mới')",timeout=20000)
        assert alias not in other.inner_text('#standings')
        other.close()
        print('Live score, rank and rename across browsers OK')
        sibling.wait_for_function("()=>document.querySelector('#avatar').textContent==='AM'")
        assert nickname(sibling)=='An Mới'
        sibling.close()
        page.reload(wait_until='networkidle')
        assert page.inner_text('#avatar')=='AM'
        assert str(data['award']['points'])+' Elo' in page.get_attribute('#avatar','title')
        page.click('#history')
        page.click('.entry button')
        page.wait_for_selector('#eloResult')
        assert page.is_hidden('#remove')
        assert len([v for p,v in requests if p=='/finish'])==1
        assert all(set(v)=={'ticket','hits'} for p,v in requests if p=='/finish')
        after=api.get('/leaderboard').json()['players']
        assert len(before)==len(after) and all(p['name']!=alias for p in after)
        assert any(p['name']=='An Mới' and p['elo']==data['award']['points'] for p in after)
        assert not errors,errors
        print('Ranked round, rename, public standings and history OK')
    finally:
        browser.close()
        server.shutdown()
        api.close()
        backend.should_exit=True
        worker.join(5)
