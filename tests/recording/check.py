"""End-to-end check with a synthetic camera and synthetic eye landmarks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright
from server import FRONT, serve
from check_local import camera_fixture


def capture_fixture(data):
    with TemporaryDirectory() as temp, serve(Path(temp)/'web', data=data, auto=False) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='chromium', args=['--disable-webgpu', '--use-fake-ui-for-media-stream',
            '--use-fake-device-for-media-stream', '--use-file-for-fake-video-capture='+str(camera_fixture(temp))])
        page = browser.new_page(viewport={'width': 960, 'height': 540})
        page.on('pageerror', lambda e: print(e))
        page.route('**/vision_bundle-*.js', lambda r: r.fulfill(
            path=FRONT/'test_landmarks.js', content_type='text/javascript'))
        page.goto('http://' + server.host)
        assert page.request.get(page.url+'profile').status == 404
        assert page.request.get(page.url+'camera.mjpeg').status == 404
        def click():
            page.click('#go')
            page.wait_for_selector('#go:enabled', timeout=100000)
            print(page.inner_text('#status'), flush=True)
        click()
        click()
        assert (data/'calibration.json').exists()
        page.reload()
        click()
        assert '45' in page.inner_text('#go')
        click()
        assert page.evaluate("document.querySelector('video').srcObject===null")
        browser.close()
        server.shutdown()
        return next((data/'recordings').iterdir())


def replay_fixture(folder):
    from run import evaluate

    def configure(page):
        # No target on the replay page. Keep simulated gaze at a constant midpoint.
        landmarks = (FRONT/'test_landmarks.js').read_text().replace(
            "document.querySelector('#redTarget')", "{style:{}}")
        page.route('**/vision_bundle-*.js', lambda r: r.fulfill(body=landmarks, content_type='text/javascript'))

    first = evaluate(folder, configure=configure)
    second = evaluate(folder, configure=configure)
    cached = evaluate(folder, fast=True)
    assert first['metrics'] == second['metrics'] == cached['metrics']
    assert first['summary']['samples'] > 400 and first['metrics']['anchors']['used'] > 0
    print('Replay and cached metrics match.')


if __name__ == '__main__':
    with TemporaryDirectory() as directory:
        replay_fixture(capture_fixture(Path(directory)))
