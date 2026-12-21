"""Local recorder. Only the generated client and model assets are public."""
from datetime import datetime, timezone
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FRONT = ROOT / 'src/frontend'
BUILD = FRONT / 'dist-static'
DATA = ROOT / '.cache/gaze-replay'
sys.path.insert(0, str(FRONT))
from preview import StaticFiles, HEADERS

for header in HEADERS:
    if header['key'] == 'Content-Security-Policy':
        header['value'] = re.sub('connect-src [^;]+', "connect-src 'self'", header['value'])


def require(ok):
    if not ok:
        raise ValueError('Invalid recording')


def save_profile(root, body):
    profile = json.loads(body)
    cal = profile['calibration']
    require(cal['model'] == 'p06-eye-v1' and cal['point_count'] == 9 and len(cal['iris']['center']) == 2)
    require(profile['viewport']['width'] > 0 and profile['camera']['width'] > 0)
    tmp = root / (uuid.uuid4().hex + '.tmp')
    tmp.write_bytes(body)
    tmp.replace(root / 'calibration.json')


def store_record(root, stream, length, size):
    require(0 < size < min(length, 4_000_000))
    meta = json.loads(stream.read(size))
    profile = json.loads((root / 'calibration.json').read_bytes())
    require(profile['id'] == meta['profileId'])
    frames, targets = meta['frames'], meta['targets']
    for times, end in (([f['t'] for f in frames], 45000), ([p[0] for p in targets], 42000)):
        require(len(times) > 10 and 0 <= times[0] < 1000 and end-1000 < times[-1] < end)
        require(all(a < b for a, b in zip(times, times[1:])))
    require(sum(f['size'] for f in frames) == length-size)
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    records = root / 'recordings'
    records.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        digest = hashlib.sha256()
        with (folder / 'camera.mjpeg').open('wb') as video:
            for f in frames:
                n = f['size']
                require(0 < n <= 8_000_000)
                frame = stream.read(n)
                require(len(frame) == n and frame.startswith(b'\xff\xd8') and frame.endswith(b'\xff\xd9'))
                video.write(frame)
                digest.update(frame)
        manifest = dict(schema=1, profile=profile, frames=frames, targets=targets, skipped=meta['skipped'],
                        videoHash=digest.hexdigest(), centerMs=3000, duration=42000)
        (folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')
        folder.rename(records / name)
    return records / name


def baseline(folder):
    with (folder / 'baseline.log').open('w', encoding='utf8') as log:
        result = subprocess.run([sys.executable, str(HERE / 'run.py'), '--id', folder.name],
                                stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        (folder / 'failed').touch()


class Recorder(StaticFiles):
    def allowed(self):
        return self.headers.get('Host') == self.server.host and self.headers.get('X-Gaze') == 'local'

    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            return self.send_error(403)
        if self.path == '/input' and self.server.video and self.headers.get('X-Input') == self.server.token:
            with self.server.video.open('rb') as source:
                self.send_response(200)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Length', str(self.server.video.stat().st_size))
                self.end_headers()
                self.copyfile(source, self.wfile)
            return
        if self.server.data and self.allowed():
            if self.path == '/profile':
                file = self.server.data / 'calibration.json'
                return self.reply(json.loads(file.read_bytes()) if file.exists() else None)
            if re.fullmatch(r'/status/\d{8}T\d{12}Z', self.path):
                folder = self.server.data / 'recordings' / self.path.split('/')[-1]
                report = folder / 'baseline.json'
                return self.reply(json.loads(report.read_bytes())['summary'] if report.exists()
                                  else {'failed': (folder / 'failed').exists()})
        if self.path.startswith(('/wasm/', '/ort-', '/p06-')) or self.path in ('/inference-worker.js', '/face_landmarker.task'):
            self.directory = str(BUILD)
        super().do_GET()

    def do_POST(self):
        if not self.server.data or not self.allowed() or self.headers.get('Origin') != 'http://' + self.server.host:
            return self.send_error(403)
        try:
            length = int(self.headers['Content-Length'])
            if self.path == '/profile':
                require(0 < length < 100_000)
                save_profile(self.server.data, self.rfile.read(length))
                return self.reply(True)
            require(self.path == '/record' and 0 < length <= 600_000_000)
            folder = store_record(self.server.data, self.rfile, length, int(self.headers['X-Manifest']))
        except (TypeError, KeyError, ValueError, IndexError, FileNotFoundError):
            return self.send_error(400)
        if self.server.auto:
            threading.Thread(target=baseline, args=(folder,), daemon=True).start()
        self.reply(folder.name)


def serve(public, port=0, data=None, auto=True, video=None):
    if data:
        data.mkdir(parents=True, exist_ok=True)
    binary = FRONT / 'node_modules/.bin' / ('esbuild.cmd' if os.name == 'nt' else 'esbuild')
    entry = 'record.mjs' if data else 'replay.mjs'
    subprocess.run([str(binary), str(HERE / entry), '--bundle', '--format=esm', '--splitting',
                    '--outdir=' + str(public)], check=True, cwd=FRONT)
    (Path(public) / 'index.html').write_bytes((HERE / 'index.html').read_bytes() if data else b'<!doctype html>')
    server = ThreadingHTTPServer(('127.0.0.1', port), partial(Recorder, directory=str(public)))
    server.host = '127.0.0.1:' + str(server.server_port)
    server.data, server.auto = data, auto
    server.video, server.token = video, uuid.uuid4().hex
    return server


if __name__ == '__main__':
    with TemporaryDirectory() as public, serve(public, 5192, DATA) as server:
        print('http://' + server.host, flush=True)
        server.serve_forever()
