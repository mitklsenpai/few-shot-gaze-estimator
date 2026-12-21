"""Replay the pinned or latest recording using current frontend code, without webcam access."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time
from server import DATA, HERE, serve


def extract(folder, manifest, configure=None, head_pose=False, signals=False):
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as public, serve(public, video=folder/'camera.mjpeg') as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='chromium', args=['--disable-webgpu'])
        try:
            page = browser.new_page()
            if configure:
                configure(page)
            page.goto('http://' + server.host)
            inputs = {k: manifest[k] for k in ('profile', 'frames', 'centerMs')}
            inputs['token'] = server.token
            inputs['headPose'] = head_pose
            inputs['signals'] = signals
            return page.evaluate("async args => (await import('/replay.js')).extract(args)", inputs)
        finally:
            browser.close()
            server.shutdown()


def summarize(metrics):
    n, losses = metrics['n'], metrics['losses']
    display = metrics['displayCheck']
    hold = next(row for row in metrics['errors'] if row['phase'] == 'hold')
    crossings = [t for t in metrics['farCrossingsMs'] if t is not None]
    summary = dict(samples=n, errorPx=display['errorPx'], biasXPx=display['medianXPx'],
                   jitterPx=hold['glowRmsPx'], stepPx=hold['glowStepPx'],
                   lossPct=round(100*losses/(n+losses), 2),
                   farCrossings=len(crossings), farMedianMs=median(crossings) if crossings else None)
    for row in metrics['errors']:
        summary[row['phase']+'_errorPx'] = row['glowErrorPx']
    for row in metrics['motion']:
        summary[row['phase']+'_'+row['axis']+'_displayAddedMs'] = row['displayAddedMs']
    return summary


def analyze(path, data):
    path.write_text(json.dumps(data))
    metrics = json.loads(subprocess.check_output(['node', str(HERE.parent/'motion/analyze.mjs'), str(path), 'v4']))
    for k in ('paintP50', 'paintP95', 'fps'):
        metrics.pop(k)
    metrics['camera'].pop('deviceId', None)
    return metrics


def difference(summary, original):
    return {k: round(v-original[k], 2) for k,v in summary.items()
            if v is not None and original.get(k) is not None}


def pose_comparison(data, result, summary):
    # Isolate head compensation from other changes since the original baseline.
    control = [{k: v for k, v in row.items() if k != 'displayInput'} for row in data['samples']]
    metrics = analyze(result/'control.json', dict(data, samples=control))
    original = summarize(metrics)
    return dict(withoutPose=original, poseDelta=difference(summary, original))


def evaluate(folder, fast=False, configure=None, head_pose=False):
    body = (folder/'manifest.json').read_bytes()
    manifest = json.loads(body)
    key = hashlib.sha256(body).hexdigest()
    baseline = folder/'baseline.json'
    reference = json.loads(baseline.read_bytes()) if baseline.exists() else None
    if head_pose and (fast or not reference):
        raise ValueError('Head pose requires an existing baseline and full video replay')
    if reference and reference['input'] != key:
        raise ValueError('Manifest changed since baseline')
    started = time.monotonic()
    result = folder/'runs'/str(time.time_ns())
    result.mkdir(parents=True)
    if fast:
        if not reference:
            raise ValueError('Run without --fast to create a baseline first')
        cached = folder/'runs'/reference['run']/'raw.json'
        raw = json.loads(cached.read_bytes())
    else:
        with (folder/'camera.mjpeg').open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != manifest['videoHash']:
                raise ValueError('Video changed or incomplete')
        raw = extract(folder, manifest, configure, head_pose)
        (result/'raw.json').write_text(json.dumps(raw))
    if not raw['samples']:
        raise ValueError('No usable eye samples. Check lighting and camera position.')
    # Recompute center alignment even when reusing baseline observations.
    raw['liveShiftX'] = json.loads(subprocess.check_output(
        ['node', '--input-type=module', '-e',
         "import {centerShiftX} from '../../src/frontend/iris-tracking.js';"
         "import {readFileSync} from 'node:fs';"
         "console.log(JSON.stringify(centerShiftX(JSON.parse(readFileSync(0,'utf8')))))"],
        cwd=HERE, input=json.dumps(raw['centerFrames']).encode()))
    data = dict(raw, version='center-v4', duration=manifest['duration'], targets=manifest['targets'],
                viewport=manifest['profile']['viewport'], camera=manifest['profile']['camera'])
    metrics = analyze(result/'analysis.json', data)
    summary = summarize(metrics)
    report = dict(recording=folder.name, input=key, run=result.name, fast=fast, summary=summary,
                  headPose=head_pose, poseSamples=raw['diagnostics'].get('poseSamples'),
                  processingSeconds=round(time.monotonic()-started, 2), captured=len(manifest['frames']),
                  skippedOnCapture=manifest['skipped'], centerSamples=len(raw['centerFrames']), metrics=metrics)
    if reference:
        report['baseline'] = reference['run']
        report['delta'] = difference(summary, summarize(reference['metrics']))
    if head_pose:
        report.update(pose_comparison(data, result, summary))
    output = result/'report.json'
    output.write_text(json.dumps(report, indent=2))
    if not reference:
        baseline.hardlink_to(output)
    print(json.dumps({k:v for k,v in report.items() if k != 'metrics'}, indent=2))
    print(output)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--id', help='Override the pinned recording for this run')
    parser.add_argument('--pin', action='store_true', help='Set the selected recording as the local default after success')
    parser.add_argument('--fast', action='store_true', help='Reuse baseline raw predictions to test filters only')
    parser.add_argument('--head-pose', action='store_true', help='Test face orientation compensation during replay')
    args = parser.parse_args()
    pin = DATA/'pinned.txt'
    selected = args.id or (pin.read_text().strip() if pin.exists() else None)
    records = sorted(p for p in (DATA/'recordings').glob('*') if re.fullmatch(r'\d{8}T\d{12}Z', p.name)
                     and (selected is None or selected == p.name))
    if not records:
        parser.error('No matching recording. Record at http://127.0.0.1:5192 first.')
    evaluate(records[-1], args.fast, head_pose=args.head_pose)
    if args.pin:
        pin.write_text(records[-1].name)
