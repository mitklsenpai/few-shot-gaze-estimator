"""Serve only the static client build on loopback, with cross-origin isolation for WASM."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
HEADERS = json.loads((ROOT/'vercel.json').read_text(encoding='utf8'))['headers'][0]['headers']


for header in HEADERS:
    if header['key']=='Content-Security-Policy':
        header['value']=header['value'].replace('connect-src ', 'connect-src http://127.0.0.1:8787 ')


class StaticFiles(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.mjs':'text/javascript',
                      '.js':'text/javascript', '.wasm':'application/wasm'}

    def end_headers(self):
        for header in HEADERS:
            self.send_header(header['key'], header['value'])
        if self.path.startswith(('/p06-', '/ort-')):
            self.send_header('Cache-Control', 'public, max-age=31536000, immutable')
        super().end_headers()

    def log_message(self, *args):
        pass

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Cancelling the camera can terminate a worker during its download.
            pass


def static_server(port=5173):
    if not (ROOT/'dist-static/index.html').is_file():
        raise RuntimeError('Run npm run build:static in src/frontend first')
    return ThreadingHTTPServer(('127.0.0.1',port),partial(StaticFiles,directory=str(ROOT/'dist-static')))


if __name__ == '__main__':
    with static_server() as server:
        print('GazeLab http://127.0.0.1:5173')
        server.serve_forever()
