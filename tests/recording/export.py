"""Package the pinned recording for local browser import. Never upload this file."""
import json
import re
import shutil
from server import DATA

if __name__ == '__main__':
    name = (DATA/'pinned.txt').read_text().strip()
    if not re.fullmatch(r'\d{8}T\d{12}Z', name):
        raise ValueError('Invalid recording ID')
    folder = DATA/'recordings'/name
    manifest = json.loads((folder/'manifest.json').read_bytes())
    manifest['profile']['camera'].pop('deviceId', None)
    body = json.dumps(manifest).encode()
    destination = DATA/f'{name}.gaze'
    with destination.open('wb') as target, (folder/'camera.mjpeg').open('rb') as video:
        target.write(f'GAZELAB1{len(body):08d}'.encode())
        target.write(body)
        shutil.copyfileobj(video, target)
    print(destination)
