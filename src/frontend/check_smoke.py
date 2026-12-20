"""Smoke-test the static build with a synthetic camera and local WASM inference."""
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from check_local import camera_fixture
from preview import ROOT, static_server


def check(browser, base):
    page = browser.new_page(reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(request):
        url = request.request.url
        if not url.startswith((base + "/", "blob:", "data:")):
            errors.append(f"Unexpected external request: {url}")
            return request.abort()
        if "/vision_bundle-" in url:
            return request.fulfill(path=ROOT / "test_landmarks.js", content_type="text/javascript")
        return request.continue_()

    page.route("**/*", route)
    page.goto(base)
    assert page.evaluate("crossOriginIsolated")
    page.click("#dotMode")
    page.click("#nextMode")
    expect(page.locator("#playMode")).to_have_text("Thi xếp hạng")
    expect(page.locator("#duration")).to_be_disabled()
    expect(page.locator("#dotSpeed")).to_have_value("600")
    expect(page.locator("#go")).to_have_text("Nạp model", use_inner_text=True)

    worker = None
    for _ in range(2):
        page.click("#go")
        expect(page.locator("#led.on")).to_be_visible(timeout=90000)
        workers = [w for w in page.workers if w.url.endswith("/inference-worker.js")]
        assert len(workers) == 1
        if worker is not None:
            assert worker == workers[0], "Model worker was recreated"
        worker = workers[0]
        page.click("#cancel")
        expect(page.locator("#cameraLabel")).to_be_visible()
        assert page.evaluate("document.querySelector('#ready video').srcObject === null")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with TemporaryDirectory() as temp, static_server(0) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with pw.chromium.launch(args=[
                "--disable-webgpu",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={camera_fixture(temp)}",
            ]) as browser:
                check(browser, f"http://127.0.0.1:{server.server_port}")
        finally:
            server.shutdown()
    print("Ranked mode, webcam lifecycle and model reuse passed")
