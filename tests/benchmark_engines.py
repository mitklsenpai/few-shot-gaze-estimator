"""Compare localhost CPU inference with browser WebGPU and WASM on labelled eye crops."""
import hashlib
import json
import platform
import socket
import threading
import time
from pathlib import Path

import numpy as np
import uvicorn
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright

from benchmark_gazelab import ROOT, WEB, API, main, prepare

DATA = ROOT/'datasets/sage_desktop/user01/session_20261203_142813.npz'
OUT = ROOT/'reports/gazelab-engines'


def summarize(rows, data):
    interval = rows[0]['interval']
    errors, variances, timing = [], [], []
    count = empty = 0
    for row in rows:
        timing.extend(row['timing'])
        arr = np.asarray(row['samples']).reshape(-1, 3)
        for j in range(row['score']['total']):
            target = data['targets'][row['first']+j]
            group = arr[(arr[:, 0] >= j*interval) & (arr[:, 0] < (j+1)*interval)]
            count += 1
            empty += int(len(group) == 0)
            xy = (group[:, 1:] - [target['x'], target['y']]) * [data['viewport']['width'], data['viewport']['height']]
            errors.extend(np.linalg.norm(xy, axis=1))
            late = xy[group[:, 0] >= (j+.5)*interval]
            if len(late) >= 2:
                variances.append(np.var(late, axis=0).sum())
    assert count == len(data['targets']) and len(timing) == len(errors)
    summary = dict(engine=rows[0]['name'], interval_ms=interval, targets=count, empty=empty,
                   samples=len(timing), fps=len(timing)*1000/(interval*count),
                   hits=sum(r['score']['hits'] for r in rows), possible=sum(r['possible'] for r in rows),
                   skipped_busy=sum(r['skipped'] for r in rows), jitter_groups=len(variances),
                   jitter_rms_px=np.sqrt(np.mean(variances)) if variances else None,
                   mean_error_px=np.mean(errors) if errors else None)
    for key in ['outputMs', 'inferenceMs', 'paintMs', 'overheadMs']:
        values = [t[key] for t in timing if key in t]
        summary[key] = dict(n=len(values), p50=np.median(values), p95=np.percentile(values, 95)) if values else None
    return summary


def run():
    data = prepare(DATA)
    sha = hashlib.sha256((API/'p06.onnx').read_bytes()).hexdigest()
    assert hashlib.sha256((WEB/'dist'/f'p06-{sha[:16]}.onnx').read_bytes()).hexdigest() == sha
    app = main.app
    headers = {h['key']: h['value'] for h in json.loads((WEB/'vercel.json').read_text())['headers'][0]['headers']}

    @app.middleware('http')
    async def isolation(request, call_next):
        response = await call_next(request)
        response.headers.update(headers)
        return response

    app.add_api_route('/', lambda: HTMLResponse('<link rel="icon" href="data:,"><canvas hidden></canvas>'))
    paths = [Path(__file__).with_name('gazelab_engines.js')]
    paths += [WEB/name for name in ['tracking.js','prediction.js','local-inference.js','live-heatmap.js','targets.js']]
    for file in paths:
        app.add_api_route('/'+file.name, (lambda path: lambda: Response(path.read_bytes(), media_type='text/javascript'))(file))
    app.mount('/', StaticFiles(directory=WEB/'dist'))
    with socket.socket() as sock, sync_playwright() as pw:
        sock.bind(('127.0.0.1', 0))
        base = f'http://127.0.0.1:{sock.getsockname()[1]}'
        main.ORIGINS.append(base)
        server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets':[sock]}, daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        assert server.started
        browser = pw.chromium.launch(channel='chromium', args=['--enable-gpu','--disable-renderer-backgrounding',
            '--disable-background-timer-throttling','--disable-backgrounding-occluded-windows'])
        try:
            page = browser.new_page(viewport=data['viewport'])
            page.on('console', lambda m: print(m.type, m.text[:280], flush=True))
            page.goto(base, wait_until='networkidle')
            assert page.evaluate('crossOriginIsolated')
            result = page.evaluate("async d=>(await import('/gazelab_engines.js')).compare(d)", data)
            runs = result.pop('runs')
            for details in result['details'].values():
                xy = np.array(details.pop('positions')).reshape(-1,3,2)
                labels = np.array([[d['x'],d['y']] for d in data['targets']])
                delta = (xy-labels[:,None,:])*[data['viewport']['width'],data['viewport']['height']]
                details.update(raw_error_px=np.linalg.norm(delta,axis=-1).mean(),
                               raw_jitter_rms_px=np.sqrt(np.var(delta,axis=1).sum(axis=1).mean()))
            OUT.mkdir(exist_ok=True, parents=True)
            result.update(model_sha256=sha, data_sha256=hashlib.sha256(DATA.read_bytes()).hexdigest(),
                          chromium=browser.version, cpu=platform.processor(), viewport=data['viewport'],
                          ort=main.ort.__version__, ort_web=json.loads((WEB/'package.json').read_text())['dependencies']['onnxruntime-web'])
            result['summary'] = [summarize([r for r in runs if r['interval']==ms and r['name']==name], data)
                                 for ms in [400,300,200] for name in ['backend','webgpu','wasm']]
            result['blocks'] = [{k:v for k,v in r.items() if k not in ['samples','timing']} |
                                {'samples':len(r['samples'])} for r in runs]
            (OUT/'results.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n',encoding='utf8')
            print(result['details'])
        finally:
            browser.close()
            server.should_exit=True
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
