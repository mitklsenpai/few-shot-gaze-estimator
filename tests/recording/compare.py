"""Compare display strategies using one video extraction and a shared control."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import subprocess
import time
from run import DATA, HERE, analyze, difference, extract, summarize


def passes(stats, control):
    lower = ['stepPx', 'jitterPx', 'lossPct', 'farMedianMs']
    lower.extend(k for k in control if k.endswith('_displayAddedMs'))
    for phase in ['near', 'far']:
        lower.extend([phase+'_errorPx', phase+'ResponseMs'])
        if not stats[phase+'Hits'] or stats[phase+'Hits'] < control[phase+'Hits']:
            return False
    return (stats['errorPx'] < control['errorPx'] and
            all(stats.get(k) is not None and control[k] is not None and stats[k] <= control[k] for k in lower))


def observations(folder, source, cached):
    key = hashlib.sha256(source).hexdigest()
    manifest = json.loads(source)
    if json.loads((folder/'baseline.json').read_bytes())['input'] != key:
        raise ValueError('Manifest differs from the original recording')
    with (folder/'camera.mjpeg').open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != manifest['videoHash']:
            raise ValueError('Video changed or incomplete')
    path = folder/'signals.json'
    if cached:
        record = json.loads(path.read_bytes())
        if record['input'] != key:
            raise ValueError('Wrong signals for this recording')
    else:
        raw = extract(folder, manifest, signals=True)
        if not raw['samples'] or not any(s.get('pose') for s in raw['samples']):
            raise ValueError('Missing gaze or pose observations')
        record = dict(input=key, raw=raw)
        tmp = folder/f'{time.time_ns()}.tmp'
        tmp.write_text(json.dumps(record))
        tmp.replace(path)
    return record


def compare(folder, cached=False, extract_only=False):
    source = (folder/'manifest.json').read_bytes()
    record = observations(folder, source, cached)
    raw = record['raw']
    print(folder.name, len(raw['samples']), raw['diagnostics']['anchors'], flush=True)
    if extract_only:
        return
    manifest = json.loads(source)
    profile = manifest['profile']
    inputs = dict(calibration=profile['calibration'], viewport=profile['viewport'],
                  cue=raw['centerFrames'], samples=raw['samples'])
    # The variants never receive the target trajectory.
    variants = json.loads(subprocess.check_output(['node', str(HERE/'variants.mjs')],
                                                 input=json.dumps(inputs).encode()))
    result = folder/'comparisons'/str(time.time_ns())
    result.mkdir(parents=True)

    def measure(name):
        data = dict(version='center-v4', duration=manifest['duration'], targets=manifest['targets'],
                    viewport=profile['viewport'], camera=profile['camera'], provider=raw['provider'],
                    diagnostics=raw['diagnostics'], **variants[name])
        metrics = analyze(result/(name+'.json'), data)
        stats = summarize(metrics)
        stats['finalXPx'] = metrics['displayCheck']['finalXPx']
        for phase, times in metrics['steps'].items():
            stats[phase+'Hits'] = sum(t is not None for t in times)
            if not times:
                raise ValueError('No target transitions for '+phase)
            stats[phase+'ResponseMs'] = round(sum(t if t is not None else 1000 for t in times)/len(times), 2)
        return name, dict(summary=stats, metrics=metrics)

    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = dict(pool.map(measure, variants))
    for name, report in reports.items():
        report['delta'] = difference(report['summary'], reports['control']['summary'])
        report['passes'] = passes(report['summary'], reports['control']['summary'])
        print(name, report['passes'], report['summary']['errorPx'])
    output = result/'report.json'
    output.write_text(json.dumps(dict(input=record['input'], recording=folder.name, reports=reports), indent=2))
    print(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cached', action='store_true')
    parser.add_argument('--extract-only', action='store_true')
    args = parser.parse_args()
    pin = (DATA/'pinned.txt').read_text().strip()
    if not re.fullmatch(r'\d{8}T\d{12}Z', pin):
        parser.error('Invalid recording ID')
    compare(DATA/'recordings'/pin, args.cached, args.extract_only)
