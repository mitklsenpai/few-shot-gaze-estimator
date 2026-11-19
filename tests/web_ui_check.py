"""Headless UI contract test with mocked model APIs; never accesses the webcam.

Run against a local server: python tests/web_ui_check.py http://127.0.0.1:8765
"""
import json
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect


def check_glow_warmup(page):
    page.evaluate("""async () => {
      const {GazeOverlay} = await import('/gaze_overlay.js');
      const canvas = document.createElement('canvas');
      canvas.hidden = true;
      const overlay = new GazeOverlay(canvas);
      const pixel = () => canvas.getContext('2d').getImageData(
        Math.round((overlay.x * (overlay.width - 1)) * canvas.width / overlay.width),
        Math.round((overlay.y * (overlay.height - 1)) * canvas.height / overlay.height), 1, 1).data;
      const until = async condition => {
        const limit = performance.now() + 1800;
        while (!condition() && performance.now() < limit) await new Promise(requestAnimationFrame);
        if (!condition()) throw Error('Glow warmup timed out');
      };
      try {
        overlay.setDemo(true);
        const started = performance.now();
        overlay.updateGaze(.3, .5);
        await until(() => overlay.opacity > .55);
        const [coldRed, , coldBlue, coldAlpha] = pixel();
        if (!(coldBlue > coldRed && coldAlpha > 0 && coldAlpha < 85)) throw Error('New gaze is not pale and cool');
        await until(() => overlay.warmth > .95);
        if (performance.now() - started > 650) throw Error('Glow warmed too slowly');
        const [warmRed, , warmBlue, warmAlpha] = pixel();
        if (!(warmRed > warmBlue && warmAlpha > coldAlpha)) throw Error('Held gaze did not warm and brighten');
        const center = [overlay.x, overlay.y];
        const readHalo = () => canvas.getContext('2d').getImageData(
          Math.round(canvas.width * overlay.x) + 40, Math.round(canvas.height * overlay.y) - 55, 65, 110
        ).data;
        const now = 1000;  // Compare the same two halo animation phases on every run.
        overlay.draw(now);
        const halo = readHalo();
        const context = canvas.getContext('2d');
        const drawImage = context.drawImage.bind(context);
        let layers = 0;
        context.drawImage = (...args) => { layers++; drawImage(...args); };
        try {
          overlay.draw(now + 700);
        } finally {
          context.drawImage = drawImage;
        }
        if (layers !== 1) throw Error('Overlapping halo lobes were drawn as separate layers');
        if (!readHalo().some((channel, index) => index % 4 === 3 && Math.abs(halo[index] - channel) > 3)) {
          throw Error('Halo shape did not drift under a stationary gaze');
        }
        if (overlay.x !== center[0] || overlay.y !== center[1]) throw Error('Halo changed the gaze position');
        overlay.updateGaze(.3 + 12 / overlay.width, .5);
        if (overlay.warmth < .95) throw Error('Small gaze changes reset warmup');
        overlay.updateGaze(.7, .5);
        if (overlay.warmth !== 0) throw Error('Moving to a new region retained old warmth');
        await until(() => overlay.x > .62);
        const [nextRed, , nextBlue] = pixel();
        if (nextBlue <= nextRed) throw Error('New gaze region did not cool');
      } finally {
        overlay.destroy();
      }
    }""")


def check_heatmap(page):
    page.evaluate("""async () => {
      const {GazeOverlay} = await import('/gaze_overlay.js');
      const canvas = document.createElement('canvas');
      canvas.hidden = true;
      const overlay = new GazeOverlay(canvas);
      const alpha = (x, y) => canvas.getContext('2d')
        .getImageData(Math.round(x * canvas.width), Math.round(y * canvas.height), 1, 1).data[3];
      try {
        overlay.setMode('heatmap');
        overlay.addHeatSample(.2, .45, 1, 1000);
        overlay.drawHeatmap(1040);
        const first = alpha(.2, .45);
        for (let time = 1040; time <= 1280; time += 40) overlay.addHeatSample(.2, .45, 1, time);
        overlay.drawHeatmap(1320);
        if (!(first > 0 && alpha(.2, .45) > first && alpha(.2, .45) <= 77)) {
          throw Error('Heatmap should intensify at a fixation within the opacity cap');
        }
        const beforeSwitch = alpha(.2, .45);
        overlay.addHeatSample(.8, .55, 1, 1320);
        overlay.drawHeatmap(1400);
        if (!(alpha(.8, .55) > 0 && alpha(.2, .45) < beforeSwitch && alpha(.5, .5) === 0)) {
          throw Error('Heatmap should show two decaying clusters with no interpolated bridge');
        }
        overlay.drawHeatmap(1790);
        if (alpha(.2, .45) !== 0) throw Error('Expired gaze cluster remained visible');
        if (overlay.drawHeatmap(1821)) throw Error('Heatmap did not become idle after 500 ms');
        overlay.addHeatSample(.8, .55, 1, 1900);
        overlay.setMode('glow');
        if (overlay.heatSamples.length || !canvas.hidden) throw Error('Mode switch retained heat history');
      } finally {
        overlay.destroy();
      }
    }""")


def check_advanced_version_mismatch(browser, url):
    page = browser.new_page()

    def stale_defaults(route):
        response = route.fetch()
        data = response.json()
        data.update(advanced_enabled=True)
        data.pop("advanced_protocol", None)
        route.fulfill(response=response, json=data)

    try:
        page.route("**/api/defaults", stale_defaults)
        page.goto(url)
        expect(page.locator("#continue")).to_be_enabled()
        page.locator("#method").select_option("advanced_eye_head_pose")
        page.locator("#continue").click()
        expect(page.locator("#error")).to_contain_text("khởi động lại server")
        expect(page.locator("#stage")).to_be_hidden()
        page.locator("#method").select_option("screen_ridge")
        page.locator("#continue").click()
        expect(page.locator("#ready")).to_be_visible()
    finally:
        page.close()


def check_advanced_flow(browser, url):
    page = browser.new_page(viewport={"width": 1366, "height": 900}, screen={"width": 1366, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    preview = (
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nIC"
        "IsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIy"
        "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAADAAQDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAA"
        "AAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAAAAAAAAAAAAAAAwT/xAAUEQEAAAAAAAAA"
        "AAAAAAAAAAAA/9oADAMBAAIRAxEAPwCjgDTP/9k="
    )
    guide = dict(ready=False, status="center", bounds=[.20, .06, .80, .89], preview=preview)
    advanced = dict(status="hold", guide=guide)
    state = dict(phase="head_alignment", role="head_alignment", files=[], advanced=advanced)
    corners = [[.1, .1], [.9, .1], [.9, .9], [.1, .9]]
    turns = [([.2, .5], "yaw_left"), ([.8, .5], "yaw_right"), ([.5, .2], "pitch_up"), ([.5, .8], "pitch_down")]
    phases = {
        "eye_calibration": [([.03, .05], "neutral"), ([.97, .95], "neutral")],
        "head_calibration": [point for turn in turns for point in (turn, ([.5, .5], "neutral"))],
        "white_calibration": [(p, "neutral") for p in corners],
        "black_calibration": [(p, "neutral") for p in corners],
    }
    entered = []
    can_align, eye_state = False, "framed"
    alignment_clicks = 0

    def target(role, index):
        points, directions = zip(*phases[role])
        advanced.pop("guide", None)
        advanced.update(direction=directions[index], paused=False)
        state.update(phase="target", role=role, points=points, position=index, valid_frames=0,
                     total=len(points), target_token=f"{role}:{index}", target_state="next" if index else "intro")

    def response(route):
        nonlocal alignment_clicks
        action = route.request.url.rsplit("/", 1)[-1]
        payload = route.request.post_data_json
        if action == "start":
            assert payload["settings"]["method"] == "advanced_eye_head_pose"
            assert payload["settings"]["debug_gaze"]
            state["run_id"] = payload["run_id"]
        elif action == "advanced_continue":
            assert guide["ready"]
            alignment_clicks += 1
            del advanced["guide"]
            target("eye_calibration", 0)
        elif action == "target":
            assert payload["target_token"] == state["target_token"]
            assert state["target_state"] in ("intro", "next")
            entered.append(state["target_token"])
            state["target_state"] = "target"
        elif action == "frame":
            role = state["role"]
            if role == "head_alignment" and can_align:
                guide.update(ready=True, status="framed")
            elif state["phase"] == "target":
                if role == "eye_calibration" and eye_state != "resume":
                    if eye_state == "out":
                        advanced.update(paused=True, guide=guide | {"ready": False, "status": "center"})
                elif state["position"] + 1 < len(phases[role]):
                    target(role, state["position"] + 1)
                elif role == "black_calibration":
                    state.update(phase="advanced_fitting", role="advanced_fitting")
                else:
                    target(list(phases)[list(phases).index(role) + 1], 0)
            elif state["phase"] == "advanced_fitting":
                advanced["report"] = dict(accepted=True, can_continue=True, message="Đã lưu", metrics=[
                    dict(method="eye_head", phase=phase, mean=10., median=9., p90=12., rms=2., samples=6, expected=6)
                    for phase in phases])
                state.update(phase="advanced_review", role=None, files=["profile.json", "samples.json"])
        elif action == "accept_advanced":
            state.update(phase="live", role=None, gaze=[.4, .4], valid=True)
            advanced["debug"] = dict(raw=[.3, .3], corrected=[.4, .4], target=None)
        elif action == "stop":
            state["phase"] = "stopped"
        route.fulfill(content_type="application/json", body=json.dumps(state))

    try:
        page.goto(url)
        page.wait_for_load_state("networkidle")
        page.route("**/api/*", lambda route: response(route) if route.request.method == "POST" else route.continue_())
        page.locator("#method").select_option("advanced_eye_head_pose")
        expect(page.locator("#geometry-field")).to_be_visible()
        page.get_by_label("Debug điểm nhìn gốc").check()
        page.locator("#continue").click()
        page.locator("#start").click()
        expect(page.locator("#advanced-guide")).to_be_visible()
        page.wait_for_function("document.querySelector('#advanced-preview').naturalWidth === 4")
        button = page.get_by_role("button", name="Start Calibration")
        expect(button).to_be_disabled()
        oval = page.locator(".guide-preview ellipse")
        expect(oval).to_have_css("stroke", "rgb(243, 76, 85)")
        can_align = True
        expect(button).to_be_enabled()
        expect(oval).to_have_css("stroke", "rgb(80, 218, 139)")
        button.click()
        stage = page.locator("#stage")
        dot = page.locator(".advanced-target")
        expect(stage).to_have_css("background-color", "rgb(118, 118, 118)")
        expect(page.locator("#calibration-countdown")).to_have_text("4")
        assert not entered
        expect(page.locator("#calibration-countdown")).to_be_hidden(timeout=7000)
        bounds = dot.bounding_box()
        assert bounds["x"] >= 0 and bounds["y"] >= 0
        eye_state = "out"
        expect(page.locator("#advanced-preview")).to_be_visible()
        expect(button).to_be_hidden()
        expect(dot).to_be_hidden()
        eye_state = "resume"
        expect(page.locator("#advanced-guide")).to_be_hidden()
        expect(dot).to_be_visible()

        expect(dot).to_have_text("←", timeout=5000)
        expect(stage).to_have_css("background-color", "rgb(255, 255, 255)")
        for arrow in ("→", "↑", "↓"):
            expect(dot).to_have_text(arrow, timeout=5000)

        stage_black = page.locator('#stage[data-calibration="black_calibration"]')
        expect(stage_black).to_be_visible(timeout=7000)
        center = dot.bounding_box()
        assert abs(center["x"] + center["width"] / 2 - 683) < 2
        assert abs(center["y"] + center["height"] / 2 - 450) < 2
        assert not any(item.startswith("black_calibration:") for item in entered)
        expect(stage_black).to_have_css("background-color", "rgb(0, 0, 0)")
        expect(page.locator(".advanced-target.small")).to_be_visible()
        expect(page.locator("#advanced-review")).to_be_visible(timeout=15000)
        expect(page.locator("#advanced-review tbody tr")).to_have_count(4)
        expect(page.locator("#advanced-downloads a")).to_have_count(2)
        assert entered == [f"{role}:{i}" for role, targets in phases.items() for i in range(len(targets))]
        assert alignment_clicks == 1
        page.locator("#accept-advanced").click()
        expect(page.locator("#gaze-overlay")).to_be_visible()
        expect(page.locator("#advanced-debug span[title='Gaze hiệu chỉnh']")).to_be_visible()
        page.locator("#stop").click()
        expect(page.locator("#setup")).to_be_visible()
        assert not errors, errors
        print("PASS: readiness, eye countdown, head arrows, white-to-black fade, fitting, report and live tracking")
    finally:
        page.close()


def run(url):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 900}, screen={"width": 1366, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.wait_for_load_state("networkidle")
            expect(page.locator("#continue")).to_be_enabled()
            expect(page.locator("#setup")).to_be_visible()
            check_glow_warmup(page)
            check_heatmap(page)
            page.locator(".gaze-settings summary").click()
            demo = page.locator("#gaze-demo")
            demo.click()
            page.mouse.move(580, 400)
            canvas = page.locator("#gaze-overlay")
            expect(canvas).to_be_visible()
            expect(canvas).to_have_css("pointer-events", "none")
            assert canvas.evaluate("""async canvas => {
              const context = canvas.getContext('2d');
              const cutoff = performance.now() + 2000;
              while (performance.now() < cutoff) {
                if (context.getImageData(580, 400, 1, 1).data[3] > 30) return true;
                await new Promise(requestAnimationFrame);
              }
              return false;
            }""")
            demo.click()
            expect(canvas).to_be_hidden()
            mode = page.locator("#gaze-mode")
            expect(mode).to_have_value("glow")
            mode.select_option("heatmap")
            expect(page.locator("#glow-settings")).to_be_hidden()
            demo.click()
            page.mouse.move(620, 440)
            expect(canvas).to_be_visible()
            page.set_viewport_size({"width": 1024, "height": 768})
            page.mouse.move(580, 420)
            expect(canvas).to_be_visible()
            assert canvas.evaluate("element => element.width === 1024 && element.height === 768")
            page.locator("#gaze-overlay").evaluate("""element => {
              element.dispatchEvent(new PointerEvent('pointerout', {bubbles: true}));
            }""")
            expect(canvas).to_be_hidden(timeout=2000)
            demo.click()
            mode.select_option("glow")
            page.set_viewport_size({"width": 1366, "height": 900})
            page.locator(".gaze-settings summary").click()
            page.locator("input[name=k][value='5']").check()
            page.locator("input[name=smoother][value='none']").check()
            expect(page.locator("#ema")).to_be_disabled()
            page.locator("#method").select_option("bias_3d")
            expect(page.locator("#geometry-field")).to_be_visible()
            page.locator("#method").select_option("screen_ridge")
            expect(page.locator("#geometry-field")).to_be_hidden()
            for width, height in ((1366, 900), (390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"
                page.locator("#continue").scroll_into_view_if_needed()
                expect(page.locator("#continue")).to_be_in_viewport()
            page.set_viewport_size({"width": 1366, "height": 900})
            captures = []
            state = {"run_id": None, "phase": "target", "role": "calibration", "position": 0, "total": 9,
                     "target_state": "intro", "target_token": "c0", "points": [[.1+i*.08, .5] for i in range(9)],
                     "completed": [], "summary": None, "files": []}
            acknowledged = []

            def response(route):
                action = route.request.url.rsplit("/", 1)[-1]
                payload = route.request.post_data_json
                captures.append(action)
                if action == "start":
                    assert payload["settings"]["k"] == 5
                    assert payload["settings"]["smoother"] == "none"
                    assert payload["display"]["fullscreen"]
                    state["run_id"] = payload["run_id"]
                elif action == "target":
                    assert payload["target_token"] == state["target_token"]
                    acknowledged.append((state["role"], state["position"]))
                    state["target_state"] = "target"
                elif action == "frame":
                    if state["phase"] == "target":
                        assert state["target_state"] == "target", "frame requested before target paint acknowledgment"
                        state["completed"].append(state["position"])
                        state["position"] += 1
                        if state["position"] == state["total"]:
                            if state["role"] == "calibration":
                                state.update(phase="live", role=None, target_state=None, gaze=[.5, .5], valid=True)
                            else:
                                state.update(phase="report", target_state="done", files=["summary.json", "point_metrics.csv"],
                                             summary={"status": "complete", "method": "screen_ridge", "K": 5,
                                                      "n_expected_targets": 20, "saved_path": "fixture-only/no-results-written",
                                                      "calibrated_uv": {"mean_error_px": 10., "n_scored_targets": 20},
                                                      "fewshot_summary": [{"K": k, "mean_mean_error_after_px": float(k),
                                                                           "mean_pixel_improvement_percent": 0.} for k in (0, 5, 9)]})
                        else:
                            state["target_state"] = "next"
                            state["target_token"] = state["role"]+str(state["position"])
                    else:
                        state.update(gaze=[.52, .45], valid=True)
                elif action == "evaluate":
                    state.update(phase="target", role="evaluation", position=0, total=20, target_state="intro",
                                 target_token="e0", completed=[], points=[[.1+(i%5)*.17, .2+(i//5)*.18] for i in range(20)])
                elif action == "resume":
                    state.update(phase="live", role=None, target_state=None, gaze=[.5, .5], valid=True)
                elif action == "stop":
                    state["phase"] = "stopped"
                route.fulfill(content_type="application/json", body=json.dumps(state))

            page.route("**/api/*", lambda route: response(route) if route.request.method == "POST" else route.continue_())
            page.locator("#continue").click()
            expect(page.locator("#ready")).to_be_visible()
            assert "start" not in captures
            page.keyboard.press("Space")
            expect(page.locator("#evaluate")).to_be_visible(timeout=15000)
            expect(page.locator("#stage")).to_have_css("background-color", "rgb(255, 255, 255)")
            expect(canvas).to_be_visible()
            gaze_toggle = page.locator("#gaze-toggle")
            gaze_toggle.click()
            expect(canvas).to_be_hidden()
            gaze_toggle.click()
            expect(canvas).to_be_visible()
            stage_mode = page.locator("#stage-gaze-mode")
            stage_mode.select_option("heatmap")
            expect(mode).to_have_value("heatmap")
            expect(canvas).to_be_visible()
            expect(page.locator("#stage")).to_have_css("background-color", "rgb(0, 0, 0)")
            stage_mode.focus()
            page.keyboard.press("f")
            expect(page.locator("#report")).to_be_visible(timeout=15000)
            expect(canvas).to_be_hidden()
            expect(page.locator("#comparison tbody tr")).to_have_count(3)
            expect(page.locator("#downloads a")).to_have_count(2)
            assert len([a for a in acknowledged if a[0] == "calibration"]) == 9
            assert len([a for a in acknowledged if a[0] == "evaluation"]) == 20
            page.locator("#resume").click()
            expect(page.locator("#evaluate")).to_be_visible()
            expect(stage_mode).to_have_value("heatmap")
            page.locator("#stop").click()
            expect(page.locator("#setup")).to_be_visible()
            assert captures.count("stop") == 1
            # A slow frame must keep the target visible; a stopped response must not restart polling.
            page.locator("#continue").click()
            state.update(phase="target", role="calibration", position=0, total=9, target_state="intro",
                         target_token="slow0", points=[[.1+i*.08, .5] for i in range(9)], completed=[], summary=None, files=[])
            pending_frames = []
            page.route("**/api/frame", lambda route: pending_frames.append(route))
            page.locator("#start").click()
            expect(page.locator("#stage-status")).to_contain_text("tiếp tục nhìn", timeout=5000)
            expect(page.locator("#busy")).to_be_hidden()
            expect(page.locator(".target.active")).to_be_visible()
            assert pending_frames
            late_state = dict(state, phase="live", target_state=None, gaze=[.5, .5], valid=True)
            page.locator("#stop").click()
            expect(page.locator("#setup")).to_be_visible()
            for route in pending_frames:
                route.fulfill(content_type="application/json", body=json.dumps(late_state))
            expect(page.locator("#stage")).to_be_hidden()
            page.unroute("**/api/frame")
            page.route("**/api/start", lambda route: route.fulfill(status=400, content_type="application/json",
                                                                   body=json.dumps({"error": "Camera fixture unavailable"})))
            page.locator("#continue").click()
            page.locator("#start").click()
            expect(page.locator("#error")).to_contain_text("Camera fixture unavailable")
            expect(page.locator("#setup")).to_be_visible()
            page.set_viewport_size({"width": 1366, "height": 900})
            page.locator("#error").evaluate("node => node.hidden = true")
            screenshot = Path(tempfile.gettempdir()) / "opencode" / "eye_tracking_web.png"
            screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshot), full_page=True)
            assert not errors, errors
            # Real /api/start validation, with unequal viewport/screen units at page zoom.
            # A nonexistent checkpoint guarantees this never opens the webcam.
            zoomed = browser.new_page(viewport={"width": 1024, "height": 576},
                                      screen={"width": 1280, "height": 720}, device_scale_factor=1.875)
            zoomed.goto(url)
            zoomed.wait_for_load_state("networkidle")
            zoomed.locator("#paths").evaluate("node => node.open = true")
            missing = Path(tempfile.gettempdir()) / "opencode" / "fullscreen-test-missing-checkpoint.pth"
            assert not missing.exists()
            zoomed.locator("input[name=checkpoint]").fill(str(missing))
            zoomed.locator("#continue").click()
            with zoomed.expect_request("**/api/start") as start_request:
                zoomed.keyboard.press("Space")
            display = start_request.value.post_data_json["display"]
            assert display["fullscreen"] and display["visible"]
            assert display["width"] != display["screen_width"], display
            expect(zoomed.locator("#error")).to_contain_text("Không tìm thấy checkpoint")
            expect(zoomed.locator("#setup")).to_be_visible()
            zoomed.close()
            print(f"PASS: responsive setup, settings, SPACE, 9 + 20 targets, F, report, slow frame visibility, stop race, API error. Screenshot: {screenshot}")
            print(f"PASS: real fullscreen API at 150% display scaling / 125% page zoom: {display}")
            check_advanced_version_mismatch(browser, url)
            check_advanced_flow(browser, url)
        finally:
            browser.close()


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765")
