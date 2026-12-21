"""Run after npm run build:static --prefix src/frontend. Loopback only."""
import json
import os
import subprocess
import sys
from datetime import datetime
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FRONTEND = ROOT / 'src/frontend'
BUILD = FRONTEND / 'dist-static'
CACHE = ROOT / '.cache/motion'
PUBLIC = CACHE / 'center'
sys.path.insert(0, str(FRONTEND))
from preview import StaticFiles


class Benchmark(StaticFiles):
    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path.startswith(('/wasm/', '/ort-', '/p06-')) or path in (
                '/inference-worker.js', '/face_landmarker.task'):
            self.directory = str(BUILD)
        else:
            self.directory = str(PUBLIC)
        super().do_GET()

    def do_POST(self):
        if (self.path != '/save' or self.headers.get('Host') != self.server.host
                or self.headers.get('Origin') != 'http://' + self.server.host
                or self.headers.get_content_type() != 'application/json'):
            return self.send_error(403)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 5_000_000:
                return self.send_error(413)
            data = json.loads(self.rfile.read(length))
            if (not isinstance(data, dict) or data.get('version') not in ('steady-v1', 'pursuit-v2', 'heat-v3', 'center-v4', 'pose-x', 'pose-x-stable')
                    or not isinstance(data.get('samples'), list) or not data.get('targets')):
                return self.send_error(400)
        except ValueError:
            return self.send_error(400)
        results = CACHE / 'results'
        results.mkdir(exist_ok=True)
        path = results / (data['version'] + datetime.now().strftime('-%Y%m%d-%H%M%S-%f.json'))
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, separators=(',', ':'), allow_nan=False), encoding='utf8')
        tmp.replace(path)
        body = path.name.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    preview = '--preview' in sys.argv
    iris = '--iris' in sys.argv
    port = 5195 if iris else 5194 if preview else 5191
    if iris:
        PUBLIC = CACHE / 'iris-5195'
    elif preview:
        CACHE = CACHE / 'pose-5194'
        PUBLIC = CACHE / 'public'
    if not (BUILD / 'inference-worker.js').is_file():
        sys.exit('Run npm run build:static --prefix src/frontend first')
    PUBLIC.mkdir(parents=True, exist_ok=True)
    binary = FRONTEND / 'node_modules/.bin' / ('esbuild.cmd' if os.name == 'nt' else 'esbuild')
    entry = 'iris' if iris else 'motion'
    subprocess.run([str(binary), str(HERE / (entry+'.mjs')), '--bundle', '--format=esm',
                    '--splitting', '--outdir=' + str(PUBLIC)], check=True, cwd=FRONTEND)
    html = (HERE / ('iris.html' if iris else 'index.html')).read_text(encoding='utf8')
    if preview:
        html = html.replace('<option value="center-v4">',
            '<option value="pose-x">Bù ngang · Phản hồi nhanh</option>'
            '<option value="pose-x-stable">Bù ngang · Lọc theo độ nhiễu</option>'
            '<option value="center-v4">').replace('Kiểm tra vị trí vùng nhìn', 'Thử bù ngang theo tư thế đầu')
    (PUBLIC / 'index.html').write_text(html, encoding='utf8')
    with ThreadingHTTPServer(('127.0.0.1', port), partial(Benchmark, directory=str(PUBLIC))) as server:
        server.host = f'127.0.0.1:{port}'
        print('http://' + server.host, flush=True)
        server.serve_forever()
