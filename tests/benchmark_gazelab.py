"""Local, no hardware camera. Replay labelled binocular crops through p06 and Chromium."""
import argparse
import base64
import hashlib
import json
import platform
import socket
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import uvicorn
from fastapi.responses import HTMLResponse
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / 'src/api'
WEB = ROOT / 'src/frontend'
sys.path.insert(0, str(API))
import main


def prepare(path):
    with np.load(path) as data:
        xy, size = data['xy'], data['screen_size']
        assert int(data['calibration_count']) == 15 and len(xy) % 3 == 0
        assert np.all(xy.reshape(-1, 3, 2) == xy[::3, None, :])
        pairs = []
        for eyes, lm in zip(data['eyes'], data['landmarks']):
            pair = []
            for eye, corners in zip(eyes, lm.reshape(2, 2, 2)):
                # SAGE recorded 80x80 crops spanning 2.4 eye widths. Approximate
                # the browser's 44 px corner spacing assuming 16:9 camera frames.
                dx, dy = (corners[1] - corners[0]) * [16, 9]
                mat = cv2.getRotationMatrix2D((39.5, 39.5), np.degrees(np.arctan2(dy, dx)), 44*2.4/80)
                mat[:, 2] += [-10, -22]
                gray = cv2.cvtColor(eye, cv2.COLOR_RGB2GRAY)
                pair.append(cv2.equalizeHist(cv2.warpAffine(gray, mat, (60, 36))))
            pairs.append(np.stack(pair).tobytes())
    vec = np.array([main.predict(p) for p in pairs])
    assert np.min(np.abs(vec[:, 2])) >= .1
    features = np.pad(vec[:, :2] / -vec[:, 2:], ((0, 0), (0, 2)))  # no recorded iris
    support = np.median(features[:15].reshape(5, 3, 4), axis=1)
    calibration = main.calibrate([main.Target(x=x, y=y, features=f.tolist())
                                  for (x, y), f in zip(xy[:15:3], support)])
    targets = [dict(x=float(x), y=float(y), startMs=i*1000) for i, (x, y) in enumerate(xy[15::3])]
    rng = np.random.default_rng(20261215)
    sequence = np.concatenate([3*i + rng.permutation(np.tile(np.arange(3), 10))
                               for i in range(len(targets))])
    return dict(calibration=calibration, viewport=dict(width=int(size[0]), height=int(size[1])),
                targets=targets, features=features[15:].tolist(), vectors=vec[15:].tolist(), sequence=sequence.tolist(),
                pairs=[base64.b64encode(p).decode() for p in pairs[15:]])


def metrics(row, data):
    samples = np.array(row['samples'])
    size = [data['viewport']['width'], data['viewport']['height']]
    jitter, errors, settled = [], [], []
    for i, target in enumerate(data['targets']):
        group = samples[(samples[:, 0] >= i*1000) & (samples[:, 0] < (i+1)*1000)]
        xy = (group[:, 1:] - [target['x'], target['y']]) * size
        stable = xy[group[:, 0] >= i*1000+500]
        errors.extend(np.linalg.norm(xy, axis=1))
        settled.extend(np.linalg.norm(stable, axis=1))
        if len(stable) > 1:
            jitter.append(np.mean(np.sum((stable-stable.mean(0))**2, axis=1)))
    result = dict(mode=row['mode'], samples=len(samples), hits=row['score']['hits'],
                  targets=row['score']['total'], jitter_groups=len(jitter),
                  jitter_rms_px=np.sqrt(np.mean(jitter)), mean_error_px=np.mean(errors),
                  settled_error_px=np.mean(settled))
    if 'timing' in row:
        result.update(fps=len(samples)*1000/row['ms'], skipped_busy=row['diagnostics']['skippedBusy'])
        first_paint = []
        for i in range(1, len(data['targets'])):
            delays = [s[0]+r['paintMs']-1000*i for s, r in zip(samples, row['timing'])
                      if 1000*i <= s[0] < 1000*(i+1) and 'paintMs' in r]
            if delays:
                first_paint.append(min(delays))
        if first_paint:
            result['first_paint_after_change_ms'] = dict(n=len(first_paint), p50=np.median(first_paint),
                                                         p95=np.percentile(first_paint, 95))
        for name in ['outputMs', 'paintMs', 'requestMs', 'inferenceMs', 'overheadMs']:
            values = [r[name] for r in row['timing'] if name in r]
            assert values, name
            result[name] = dict(n=len(values), p50=np.median(values), p95=np.percentile(values, 95))
    return result


def run(args):
    data = prepare(args.data)
    report = dict(model_sha256=hashlib.sha256((API/'p06.onnx').read_bytes()).hexdigest(),
                  data_sha256=hashlib.sha256(args.data.read_bytes()).hexdigest(),
                  cpu=platform.processor(), ort=main.ort.__version__, viewport=data['viewport'],
                  calibration_loo=data['calibration']['loo_error'])
    with socket.socket() as sock, sync_playwright() as playwright:
        sock.bind(('127.0.0.1', 0))
        base = f'http://127.0.0.1:{sock.getsockname()[1]}'
        main.ORIGINS.append(base)
        main.app.add_api_route('/', lambda: HTMLResponse('<video muted playsinline></video><canvas></canvas>'))
        server = uvicorn.Server(uvicorn.Config(main.app, log_level='info'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        assert server.started
        browser = playwright.chromium.launch(args=['--use-fake-device-for-media-stream=fps=30',
                                                   '--use-fake-ui-for-media-stream'])
        try:
            report['chromium'] = browser.version
            page = browser.new_page(viewport=data['viewport'])
            page.on('console', lambda m: print(m.type, m.text[:250]) if m.type == 'error' else None)
            url = base+'/'
            for file in [Path(__file__).with_name('gazelab_replay.js'),
                         *(WEB/name for name in ['prediction.js', 'live-heatmap.js', 'targets.js', 'tracking.js'])]:
                page.route(url+file.name, lambda r, request, f=file: r.fulfill(path=f, content_type='text/javascript'))
            page.goto(url, wait_until='networkidle')
            offline = {k: v for k, v in data.items() if k != 'pairs'}
            triplets = page.evaluate("async d=>(await import('/gazelab_replay.js')).triplets(d)", offline)
            report['triplets'] = [metrics(r, data) for r in triplets]
            report['steps'] = {r['mode']: r['steps'] for r in triplets}
            paired = page.evaluate("async d=>(await import('/gazelab_replay.js')).paired(d)",
                                   offline)
            report['paired'] = [metrics(r, data) for r in paired]
            print('Same input at 30 Hz', report['paired'], flush=True)
            if args.runs:
                n = min(args.targets, len(data['targets']))
                data['targets'] = data['targets'][:n]
                runs = ['before', 'after', 'after', 'before'][:args.runs]
                out = page.evaluate("async d=>(await import('/gazelab_replay.js')).replay(d)",
                                    dict(**data, base=base, runs=runs))
                report.update(camera_fps=out['fps'], browser=[metrics(r, data) for r in out['results']])
                print(json.dumps(report['browser'], indent=2))
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', encoding='utf8')
        finally:
            browser.close()
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT/'datasets/sage_desktop/user01/session_20261203_142813.npz')
    parser.add_argument('--targets', type=int, default=50)
    parser.add_argument('--runs', type=int, choices=[0, 2, 4], default=4, help='0 for offline filters only')
    parser.add_argument('--output', type=Path, default=ROOT/'reports/gazelab-tracking/results.json')
    run(parser.parse_args())
