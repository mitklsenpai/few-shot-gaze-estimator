import {GazeOverlay} from "./gaze_overlay.js";

const $ = (selector) => document.querySelector(selector);
const ADVANCED = "advanced_eye_head_pose";
const ADVANCED_PROTOCOL = 3;
const form = $("#settings-form");
let advancedUi;
let advancedCompatible = false;
let token = "", selection = null, session = null, loop = null, inFlight = false, stopping = false, heartbeat = null, pendingAction = null, epoch = 0;
const overlay = new GazeOverlay($("#gaze-overlay"));
const overlayEnabled = $("#gaze-enabled");
const overlayMode = $("#gaze-mode");
const stageOverlayMode = $("#stage-gaze-mode");
let demoActive = false;

function syncOverlayControls() {
  overlay.setEnabled(overlayEnabled.checked);
  const live = session?.phase === "live";
  $("#gaze-toggle").hidden = !live;
  stageOverlayMode.hidden = !live;
  $("#gaze-toggle").setAttribute("aria-pressed", overlayEnabled.checked);
  $("#stage").classList.toggle("gaze-tracking", live && overlayEnabled.checked);
  $("#stage").classList.toggle("gaze-light", live && overlay.mode === "glow");
  $("#workspace").classList.toggle("gaze-demo-active", demoActive && overlayEnabled.checked);
}

function activateOverlayMode(mode) {
  overlay.setMode(mode);
  overlayMode.value = stageOverlayMode.value = mode;
  $("#glow-settings").hidden = mode !== "glow";
  $("#heatmap-hint").hidden = mode !== "heatmap";
  syncOverlayControls();
}

for (const input of [overlayMode, stageOverlayMode]) {
  input.addEventListener("change", () => activateOverlayMode(input.value));
}

function setDemo(active) {
  if (demoActive === active) return;
  demoActive = active;
  if (active) overlayEnabled.checked = true;
  overlay.setDemo(active);
  const button = $("#gaze-demo");
  button.setAttribute("aria-pressed", active);
  button.textContent = active ? "Dừng thử bằng chuột" : "Thử bằng chuột";
  syncOverlayControls();
}

$("#gaze-demo").addEventListener("click", () => setDemo(!demoActive));
overlayEnabled.addEventListener("change", () => {
  if (!overlayEnabled.checked) setDemo(false);
  syncOverlayControls();
});
$("#gaze-toggle").addEventListener("click", () => {
  overlayEnabled.checked = !overlayEnabled.checked;
  syncOverlayControls();
});
document.addEventListener("pointermove", event => {
  if (demoActive && event.pointerType === "mouse") {
    overlay.updateGaze(event.clientX / Math.max(1, innerWidth - 1),
      event.clientY / Math.max(1, innerHeight - 1));
  }
});
document.addEventListener("pointerout", event => {
  if (demoActive && !event.relatedTarget) overlay.loseTracking();
});
for (const input of document.querySelectorAll("[data-gaze-setting]")) {
  input.addEventListener("input", () => {
    const value = input.type === "color" ? input.value : input.valueAsNumber;
    overlay.configure({[input.dataset.gazeSetting]: value});
    const output = input.closest("label").querySelector("output");
    if (output) output.value = input.dataset.unit ? `${value} ${input.dataset.unit}` : value;
  });
}

const methodHints = {
  screen_ridge: "Ánh xạ hướng nhìn thành tọa độ màn hình. Dùng được với webcam hiện có; đánh giá bằng sai số pixel.",
  bias_3d: "Bù độ lệch trung bình của vector nhìn. Cần file hình học camera–màn hình và nhãn gaze 3D tương ứng.",
  feature_residual_ridge: "Hiệu chỉnh trên đặc trưng mắt. Phương pháp thử nghiệm; cần file hình học và chưa bảo đảm tốt hơn Bias 3D.",
  [ADVANCED]: "Hiệu chuẩn nâng cao bằng chuyển động mắt và tư thế đầu, giúp cải thiện độ ổn định của dự đoán gaze khi người dùng di chuyển đầu."
};
const filterNames = {none:"Không lọc", kalman:"Kalman", kalman_ema:"Kalman + EMA"};
function hints() {
  const data = new FormData(form), k = Number(data.get("k")), method = data.get("method");
  const advanced = method === ADVANCED;
  $("#shot-hint").textContent = advanced ? `Hiệu chuẩn nâng cao thu nhiều mẫu qua bốn pha. Screen Ridge đối chiếu dùng ${k || 9} mẫu.` : k === 0 ? "K=0: không hiệu chuẩn, mở baseline để so sánh. Nhấn F vẫn đo được 20 điểm." : `K=${k}: chọn đúng ${k} ảnh từ lượt thu tại 9 vị trí, không phải ${k} vị trí × nhiều ảnh.`;
  $("#method-hint").textContent = methodHints[method];
  $("#geometry-field").hidden = !advanced && (k === 0 || method === "screen_ridge");
  form.elements.geometry.required = !advanced && k > 0 && method !== "screen_ridge";
  $("#advanced-settings").hidden = !advanced;
  $("#ema").disabled = data.get("smoother") !== "kalman_ema";
  $("#ema-value").textContent = Number($("#ema").value).toFixed(2);
}
form.addEventListener("input", hints);
function setBusy(text = "") { $("#busy").hidden = !text; $("#busy-text").textContent = text; }
function error(message) { $("#error").textContent = message; $("#error").hidden = false; }
function view(name) {
  if (name !== "setup") setDemo(false);
  if (name !== "stage" || session?.phase !== "live") overlay.clear();
  syncOverlayControls();
  $("#workspace").hidden = name === "stage";
  $("#stage").hidden = name !== "stage";
  for (const page of ["setup", "ready", "report"]) $("#" + page).hidden = page !== name;
  if (name !== "stage") advancedUi?.renderAdvanced(null);
}
function display() { return {width:innerWidth, height:innerHeight, dpr:devicePixelRatio,
  screen_width:screen.width, screen_height:screen.height, fullscreen:!!document.fullscreenElement, visible:!document.hidden}; }
async function api(action, data = {}) {
  const response = await fetch(`/api/${action}`, {method:"POST", headers:{"Content-Type":"application/json", "X-Gaze-Token":token},
    body:JSON.stringify({run_id:session?.run_id, display:display(), ...data})});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Không kết nối được server.");
  return result;
}
function readSettings() {
  const data = Object.fromEntries(new FormData(form));
  data.k = Number(data.k); data.camera = Number(data.camera); data.ema_alpha = Number($("#ema").value);
  if (data.method === ADVANCED) {
    data.reuse_advanced = form.elements.reuse_advanced.checked;
    data.debug_gaze = form.elements.debug_gaze.checked;
  } else {
    delete data.reuse_advanced;
    delete data.debug_gaze;
  }
  return data;
}
form.addEventListener("submit", (event) => {
  event.preventDefault(); selection = readSettings(); $("#error").hidden = true;
  if (selection.method === ADVANCED && !advancedCompatible) {
    error("Giao diện và server đang chạy hai phiên bản hiệu chuẩn khác nhau. Hãy khởi động lại server rồi tải lại trang.");
    return;
  }
  $("#ready-settings").textContent = `K=${selection.k} · ${$("#method").selectedOptions[0].textContent} · ${filterNames[selection.smoother]}`;
  $("#ready-path").textContent = selection.output_root;
  $("#ready-instructions").textContent = selection.method === ADVANCED ? "Căn mặt vào khung webcam, nhìn theo 16 điểm, rồi di chuyển đầu theo mũi tên. Tiếp tục theo điểm ngắm khi nền chuyển từ trắng sang đen." : selection.k ? "Nhìn theo chấm sáng: ở giữa trước, rồi 8 điểm theo chiều kim đồng hồ. Không cần bấm ở mỗi điểm." : "Bạn chọn baseline K=0. Ứng dụng mở theo dõi trực tiếp; nhấn F để đánh giá 20 điểm.";
  view("ready"); $("#start").focus();
});
$("#back").addEventListener("click", () => view("setup"));
async function enterFullscreen() {
  if (!document.fullscreenElement) await $("#app").requestFullscreen();
  // Fullscreen can resolve before the browser finishes resizing the viewport.
  let previous = display(), unchangedSince = performance.now();
  const deadline = unchangedSince + 2000;
  while (performance.now() < deadline) {
    await painted();
    const current = display();
    if (!current.fullscreen || !current.visible) throw new Error("Giữ tab hiển thị và toàn màn hình để bắt đầu.");
    if (current.width !== previous.width || current.height !== previous.height || current.dpr !== previous.dpr) {
      previous = current;
      unchangedSince = performance.now();
    } else if (performance.now() - unchangedSince >= 150) {
      return;
    }
  }
  throw new Error("Trình duyệt đang thay đổi kích thước. Đợi cửa sổ ổn định rồi nhấn Bắt đầu lại.");
}
function painted() { return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))); }
async function start() {
  if (inFlight || session) return;
  const current = ++epoch;
  inFlight = true; stopping = false; $("#error").hidden = true;
  try {
    await enterFullscreen();
    if (current !== epoch) return;
    session = {run_id:crypto.randomUUID(), phase:"starting"};
    view("stage"); setBusy("Đang nạp mô hình và mở webcam…");
    heartbeat = setInterval(() => { if (session) api("heartbeat").catch(() => {}); }, 4000);
    const result = await api("start", {settings:selection});
    if (current !== epoch) return;
    session = result;
    setBusy(); inFlight = false; await applyState();
  } catch (err) { if (current === epoch) { inFlight = false; await fail(err); } }
}
$("#start").addEventListener("click", start);
function clearLoop() { if (loop !== null) clearTimeout(loop); loop = null; }
function drawTargets() {
  const holder = $("#targets"); holder.replaceChildren();
  for (const [index, point] of session.points.entries()) {
    const dot = document.createElement("span"); dot.className = "target";
    if (session.completed.includes(index)) dot.classList.add("done");
    if (index === session.position) dot.classList.add("active");
    dot.style.left = `${point[0]*(Math.round(innerWidth*devicePixelRatio)-1)/devicePixelRatio}px`;
    dot.style.top = `${point[1]*(Math.round(innerHeight*devicePixelRatio)-1)/devicePixelRatio}px`;
    holder.append(dot);
  }
}
async function applyState() {
  if (stopping || !session) return;
  if (pendingAction) { const next=pendingAction; pendingAction=null; if (canAct(next)) return action(next); }
  $("#retry").hidden = true; $("#evaluate").hidden = true;
  if (session.phase === "report") { renderReport(); return; }
  view("stage");
  const advancedTarget = session.advanced && session.phase === "target" && session.role !== "evaluation";
  if (session.phase !== "target" && session.phase !== "live") $("#targets").replaceChildren();
  if (session.phase === "live") {
    $("#targets").replaceChildren(); $("#stage-title").textContent = "Theo dõi điểm nhìn";
    $("#stage-help").textContent = "Nhấn F để bắt đầu đánh giá 20 điểm · Esc để dừng";
    $("#evaluate").hidden = false;
    if (session.valid && session.gaze?.length === 2 && session.gaze.every(Number.isFinite)) {
      const [x, y] = overlay.mode === "glow"
        ? session.gaze.map(value => Math.max(0, Math.min(1, value))) : session.gaze;
      overlay.updateGaze(x, y, session.confidence ?? undefined);
    } else {
      overlay.loseTracking();
    }
    $("#stage-status").textContent = session.valid ? "Đang theo dõi" : "Đang tìm mắt / hướng nhìn hợp lệ";
    if (session.advanced?.notice) $("#stage-help").textContent += ` · ${session.advanced.notice}`;
  } else if (session.phase === "target") {
    $("#stage-title").textContent = `${session.role === "calibration" ? "Hiệu chuẩn" : "Đánh giá"} · ${session.position+1}/${session.total}`;
    $("#stage-help").textContent = "Nhìn vào chấm sáng. Các điểm tự chuyển theo chiều kim đồng hồ.";
    if (!advancedTarget) drawTargets();
    if (session.target_state === "retry") {
      $("#stage-status").textContent = "Chưa đủ ảnh hợp lệ. Chỉnh tư thế rồi nhấn R để thu lại.";
      $("#retry").hidden = false; advancedUi?.renderAdvanced(session); return;
    }
    $("#stage-status").textContent = `Đang thu · ${session.valid_frames || 0} ảnh hợp lệ`;
    $(".target.active")?.style.setProperty("--progress", session.progress || 0);
    if (["intro", "next"].includes(session.target_state)) {
      const current = epoch;
      inFlight = true;
      try {
        if (advancedTarget) await advancedUi.presentTarget(session, () => current === epoch && !stopping);
        await painted(); if (current !== epoch) return;
        const result = await api("target", {target_token:session.target_token});
        if (current !== epoch) return;
        session = result;
      } catch (err) { if (current === epoch) { inFlight = false; return fail(err); } return; }
      inFlight = false;
    }
  }
  advancedUi?.renderAdvanced(session);
  if (session.phase === "advanced_review") return;
  const aligning = session.phase === "head_alignment" || session.advanced?.paused;
  clearLoop(); loop = setTimeout(pump, aligning ? 85 : advancedTarget ? 12 : 40);
}
async function pump() {
  loop = null;
  if (!session || stopping || inFlight) return;
  const current = epoch;
  inFlight = true;
  const delayed = setTimeout(() => {
    if (current === epoch && !stopping) {
      $("#stage-status").textContent = session.phase === "target" ? "Đang xử lý… tiếp tục nhìn chấm sáng." : "Đang xử lý frame…";
    }
  }, 1000);
  try {
    const result = await api("frame", {target_token:session.target_token});
    clearTimeout(delayed); if (current !== epoch) return;
    session = result; setBusy(); inFlight = false;
    await applyState();
  } catch (err) { clearTimeout(delayed); if (current === epoch) { inFlight = false; await fail(err); } }
}
function canAct(name) { return (name === "evaluate" && session?.phase === "live") ||
  (name === "resume" && session?.phase === "report") || (name === "retry" && session?.target_state === "retry") ||
  (name === "advanced_continue" && session?.phase === "head_alignment" && session.advanced?.guide?.ready) ||
  (["recalibrate", "accept_advanced"].includes(name) && session?.phase === "advanced_review"); }
async function action(name) {
  if (!session || stopping || !canAct(name)) return;
  if (inFlight) { pendingAction=name; return; }
  const current = epoch;
  clearLoop(); inFlight = true;
  try { const result = await api(name); if (current !== epoch) return; session = result; inFlight = false; await applyState(); }
  catch (err) { if (current === epoch) { inFlight = false; await fail(err); } }
}
$("#evaluate").addEventListener("click", () => action("evaluate"));
$("#retry").addEventListener("click", () => action("retry"));
$("#resume").addEventListener("click", () => action("resume"));
$("#advanced-continue").addEventListener("click", () => action("advanced_continue"));
$("#recalibrate").addEventListener("click", () => action("recalibrate"));
$("#accept-advanced").addEventListener("click", () => action("accept_advanced"));
async function stop(message = "") {
  if (stopping) return;
  epoch++;
  overlay.clear();
  stopping = true; pendingAction=null; clearLoop(); clearInterval(heartbeat);
  setBusy("Đang đóng camera và lưu dữ liệu…");
  try { if (session) await api("stop"); } catch (err) { message ||= err.message; }
  session = null; setBusy(); inFlight = false;
  if (document.fullscreenElement) await document.exitFullscreen().catch(() => {});
  view("setup"); stopping = false;
  if (message) error(message);
}
async function fail(err) { await stop(err.message || String(err)); }
$("#stop").addEventListener("click", () => stop());
$("#finish").addEventListener("click", () => stop());
function number(value, unit="") { return typeof value === "number" && Number.isFinite(value) ? `${value.toFixed(2)}${unit}` : "Chưa có"; }
function renderReport() {
  clearLoop(); view("report");
  const data = session.summary, cal = data.calibrated_uv || {}, raw = data.raw_uv || {}, smooth = data.smoothed_uv || {};
  const method = data.method === ADVANCED ? "Advanced Calibration (Eye + Head Pose)" : `${data.method} · K=${data.K}`;
  $("#report-status").textContent = `${cal.n_scored_targets || 0}/${data.n_expected_targets || 20} điểm đã chấm · ${method}`;
  const cards = [
    ["Sai số sau hiệu chuẩn", number(cal.mean_error_px," px"), "Trung bình từng điểm, sau đó trung bình giữa các điểm."],
    ["Trước hiệu chuẩn", number(raw.mean_error_px," px"), "Mốc baseline trên cùng dữ liệu."],
    ["Sau lọc nhiễu", number(smooth.mean_error_px," px"), "Sai số của chấm đã làm mượt."],
    ["Median / P90", `${number(cal.median_error_px)} / ${number(cal.p90_error_px)} px`, "Giá trị theo từng điểm rồi lấy trung bình."],
    ["Lệch X / Y", `${number(cal.bias_x_px)} / ${number(cal.bias_y_px)} px`, "Độ lệch có dấu theo ngang và dọc."],
    ["Độ rung RMS", number(cal.precision_rms_px," px"), "Độ phân tán khi nhìn cố định."],
    ["Tracking hợp lệ", number(data.valid_tracking_percent,"%"), "Frame nhận diện mắt thành công."],
    ["Dự đoán hợp lệ", number(cal.valid_prediction_percent,"%"), "Tỷ lệ frame có tọa độ màn hình hữu hạn; xem cùng với sai số."],
    ["FPS / thời gian xử lý", `${number(data.processed_fps)} / ${number(data.mean_processing_ms)} ms`, "Tốc độ và thời gian xử lý frame."],
    ["Thời gian calibration", number(data.calibration_time_ms," ms"), "Suy luận K ảnh và fit hiệu chuẩn."]
  ];
  $("#metrics").replaceChildren(...cards.map(([title,value,description]) => {
    const dl=document.createElement("dl"); dl.className="metric";
    for (const [tag,text] of [["dt",title],["dd",value],["small",description]]) { const item=document.createElement(tag); item.textContent=text; dl.append(item); }
    return dl;
  }));
  $("#comparison").hidden = !data.fewshot_summary?.length;
  $("#comparison tbody").replaceChildren(...(data.fewshot_summary || []).map(row => {
    const tr=document.createElement("tr");
    for (const text of [row.K,number(row.mean_mean_error_after_px),number(row.mean_pixel_improvement_percent,"%")]) { const td=document.createElement("td"); td.textContent=text; tr.append(td); }
    return tr;
  }));
  const variants = data.method_filter_comparison || [];
  const methodLabels = {zero_shot:"Không hiệu chuẩn", screen_ridge:"Screen Ridge", bias_3d:"Bias 3D",
    feature_residual_ridge:"Residual Ridge"};
  $("#method-filter-wrap").hidden = !variants.length;
  $("#method-filter-comparison tbody").replaceChildren(...variants.map(row => {
    const tr = document.createElement("tr");
    const filter = filterNames[row.filter] + (row.ema_alpha == null ? "" : ` (${row.ema_alpha})`);
    for (const text of [methodLabels[row.method], row.K, filter, number(row.mean_error_px),
      number(row.precision_rms_px), number(row.valid_projection_percent,"%"), `${row.n_success}/${row.n_seeds}`]) {
      const td = document.createElement("td"); td.textContent = text; tr.append(td);
    }
    return tr;
  }));
  $("#comparison-error").textContent = data.fewshot_error || "";
  $("#report-path").textContent = data.saved_path;
  $("#downloads").replaceChildren(...session.files.filter(name => name.endsWith(".csv") || name === "summary.json" || name.endsWith(".png")).map(name => {
    const a=document.createElement("a"); a.href=`/api/file?name=${encodeURIComponent(name)}`; a.textContent=name; a.download=name.split("/").pop(); return a;
  }));
  $("#resume").focus();
}
document.addEventListener("keydown", event => {
  if (event.repeat || (event.target !== stageOverlayMode && /INPUT|SELECT|TEXTAREA/.test(event.target.tagName))) return;
  if (event.code === "Space" && !$("#ready").hidden) { event.preventDefault(); start(); }
  if (event.key.toLowerCase() === "f" && session?.phase === "live") { event.preventDefault(); action("evaluate"); }
  if (event.key.toLowerCase() === "r" && session?.target_state === "retry") action("retry");
  if (event.key === "Escape" && session) stop();
});
document.addEventListener("fullscreenchange", () => { if (session && !document.fullscreenElement && !stopping) stop("Đã thoát toàn màn hình. Phiên đã dừng để giữ đúng tọa độ."); });
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) return;
  overlay.clear();
  if (session && !stopping) stop("Tab đã bị ẩn. Phiên đã dừng và camera đã đóng.");
});
window.addEventListener("pagehide", () => { epoch++; stopping=true; clearLoop(); clearInterval(heartbeat); if (session) fetch("/api/stop", {method:"POST",headers:{"Content-Type":"application/json","X-Gaze-Token":token},body:JSON.stringify({run_id:session.run_id}),keepalive:true}).catch(() => {}); });
async function init() {
  try {
    const response=await fetch("/api/defaults"); if (!response.ok) throw new Error("Không tải được cấu hình server.");
    const data=await response.json(); token=data.token;
    advancedCompatible = data.advanced_protocol === ADVANCED_PROTOCOL;
    if (data.advanced_enabled === true) advancedUi = await import("./advanced_ui.js");
    $("#advanced-option").hidden = $("#advanced-option").disabled = !advancedUi;
    for (const [key,value] of Object.entries(data.settings)) if (form.elements.namedItem(key)) form.elements.namedItem(key).value=value;
    hints(); $("#continue").disabled=false;
  } catch (err) { error(err.message); }
}
init();
