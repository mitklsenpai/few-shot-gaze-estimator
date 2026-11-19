const $ = selector => document.querySelector(selector);

const phases = {
  eye_calibration: "Mắt · nền xám",
  head_calibration: "Tư thế đầu · nền trắng",
  white_calibration: "Nền trắng",
  black_calibration: "Nền đen",
};
const arrows = {yaw_left: "←", yaw_right: "→", pitch_up: "↑", pitch_down: "↓"};
const statuses = {
  find_face: "Đưa cả khuôn mặt và hai mắt vào khung.",
  find_eyes: "Mở mắt và nhìn về màn hình.",
  nearer: "Ngồi gần camera hơn một chút.",
  farther: "Lùi xa camera một chút.",
  center: "Căn khuôn mặt vào giữa khung.",
  face_forward: "Đưa đầu về tư thế trung tính.",
  hold: "Giữ đầu ổn định.",
  too_dark: "Tăng ánh sáng chiếu vào khuôn mặt.",
  too_bright: "Giảm ánh sáng chiếu trực tiếp vào khuôn mặt.",
  framed: "Đã sẵn sàng.",
};
const names = {raw:"Gaze gốc", existing:"Screen Ridge", eye_only:"Chỉ hướng nhìn", eye_head:"Mắt + tư thế đầu"};

const center = [.5, .5];
const wait = duration => new Promise(resolve => setTimeout(resolve, duration));
const painted = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));

async function afterMotion(element) {
  await painted();
  await Promise.allSettled(element.getAnimations().map(animation => animation.finished));
}

function aim(dot, [x, y]) {
  dot.style.left = `${x * (Math.round(innerWidth * devicePixelRatio) - 1) / devicePixelRatio}px`;
  dot.style.top = `${y * (Math.round(innerHeight * devicePixelRatio) - 1) / devicePixelRatio}px`;
}

function targetDot() {
  const holder = $("#targets");
  const existing = holder.querySelector(".advanced-target");
  if (existing) return existing;
  const dot = document.createElement("span");
  dot.className = "target active advanced-target";
  dot.setAttribute("aria-hidden", "true");
  holder.replaceChildren(dot);
  return dot;
}

function cue(text = "", count = "") {
  $(".calibration-cue").hidden = !text && count === "";
  $("#calibration-instruction").textContent = text;
  $("#calibration-countdown").textContent = count;
}

export async function presentTarget(session, isCurrent) {
  const {role, position} = session;
  const point = session.points[position];
  const dot = targetDot();
  const arrow = arrows[session.advanced.direction];
  if (role === "black_calibration" && position === 0 && session.target_state === "intro") {
    // Keep the last white target visible until it reaches center.
    aim(dot, center);
    await afterMotion(dot);
    if (!isCurrent()) return;
    renderAdvanced(session);
    await afterMotion($("#stage"));
    if (!isCurrent()) return;
    dot.classList.add("small");
  } else {
    renderAdvanced(session);
  }

  if (role === "eye_calibration" && position === 0 && session.target_state === "intro") {
    aim(dot, center);
    const instruction = "Nhìn theo các điểm trên màn hình, giữ đầu tương đối cố định";
    cue(instruction, 4);
    await painted();
    const start = performance.now();
    for (let count = 3; count >= 0; count--) {
      await wait(Math.max(0, start + (4 - count) * 1000 - performance.now()));
      if (!isCurrent()) return;
      cue(count ? instruction : "", count || "");
    }
  }
  if (arrow) {
    const firstTurn = position === 0 && session.target_state === "intro";
    if (firstTurn) dot.style.transition = "none";
    aim(dot, center);
    dot.textContent = arrow;
    dot.classList.add("arrow-active");
    cue(firstTurn ? "Nghiêng nhẹ đầu theo hướng mũi tên và nhìn vào điểm trên màn hình" : "");
    await painted();
    dot.style.removeProperty("transition");
    await wait(firstTurn ? 2400 : 500);
    if (!isCurrent()) return;
    cue();
  }
  aim(dot, point);
  await afterMotion(dot);
  if (!isCurrent()) return;
  dot.classList.remove("arrow-active");
  dot.textContent = "";
}

function renderGuide(guide, status, aligning) {
  const panel = $("#advanced-guide");
  panel.hidden = !guide;
  const preview = $("#advanced-preview");
  preview.hidden = !guide?.preview;
  if (preview.hidden) preview.removeAttribute("src");
  else preview.src = `data:image/jpeg;base64,${guide.preview}`;
  if (!guide) return;

  panel.dataset.framed = guide.ready;
  $("#advanced-guide-title").textContent = aligning ? "Căn chỉnh webcam" : "Căn lại khuôn mặt";
  $("#advanced-guide-instruction").textContent = aligning
    ? "Đưa khuôn mặt vào khung oval và nhìn về màn hình."
    : "Đưa mặt trở lại khung oval. Điểm ngắm sẽ hiện lại để tiếp tục thu.";
  const message = statuses[guide.ready ? "framed" : guide.status === "framed" ? status : guide.status]
    || statuses.hold;
  const feedback = $("#advanced-guide-status");
  if (feedback.textContent !== message) feedback.textContent = message;
  const button = $("#advanced-continue");
  button.hidden = !aligning;
  button.disabled = !guide.ready;

  const [left, top, right, bottom] = guide.bounds.map(value => value * 100);
  const cx = (left + right) / 2, cy = (top + bottom) / 2;
  const rx = (right - left) / 2, ry = (bottom - top) / 2;
  const oval = panel.querySelector("ellipse");
  for (const [attr, value] of Object.entries({cx, cy, rx, ry})) oval.setAttribute(attr, value);
  panel.querySelector(".guide-shade").setAttribute("d",
    `M0 0H100V100H0Z M${left} ${cy}a${rx} ${ry} 0 1 0 ${2 * rx} 0a${rx} ${ry} 0 1 0 ${-2 * rx} 0Z`);
}

export function renderAdvanced(session) {
  const data = session?.advanced;
  const phase = session?.phase === "target" ? session.role : session?.phase;
  const target = !!data && session.phase === "target" && Object.hasOwn(phases, phase);
  const stage = $("#stage");
  const alignment = phase === "head_alignment";
  const fitting = phase === "advanced_fitting";
  const review = $("#advanced-review");
  review.hidden = phase !== "advanced_review";
  if (!target) cue();
  if (target || (data && (alignment || fitting || !review.hidden))) stage.dataset.calibration = phase;
  else delete stage.dataset.calibration;
  $("#advanced-fitting").hidden = !fitting;
  renderGuide(data?.guide, data?.status, alignment);

  const debug = $("#advanced-debug");
  debug.hidden = !data?.debug || target;
  if (!debug.hidden) {
    for (const [i, dot] of [...debug.querySelectorAll("span")].entries()) {
      const point = data.debug[["raw", "corrected", "target"][i]];
      dot.hidden = !point?.every(value => Number.isFinite(value) && value >= 0 && value <= 1);
      if (!dot.hidden) {
        dot.style.left = `${point[0] * 100}%`;
        dot.style.top = `${point[1] * 100}%`;
      }
    }
  }
  if (!data || !(target || alignment || fitting || !review.hidden)) return;

  $("#stage-title").textContent = "";
  $("#stage-status").textContent = "";
  $("#stage-help").textContent = target && session.target_state === "retry" ? "Chưa đủ mẫu hợp lệ. Nhấn R để thu lại điểm."
    : target && data.paused && !data.guide ? "Đưa mặt trở lại vùng camera và tiếp tục nhìn vào điểm."
    : alignment ? data.notice || "" : "";
  if (target) {
    const dot = targetDot();
    dot.hidden = !!data.guide;
    dot.classList.toggle("settled", session.valid_frames > 0);
  }

  if (review.hidden) return;
  const report = data.report;
  $("#advanced-verdict").textContent = report.message;
  $("#accept-advanced").hidden = !report.can_continue;
  review.querySelector("tbody").replaceChildren(...report.metrics.map(row => {
    const tr = document.createElement("tr");
    for (const value of [names[row.method], phases[row.phase], row.mean.toFixed(1), row.median.toFixed(1),
      row.p90.toFixed(1), row.rms.toFixed(1), `${row.samples}/${row.expected}`]) {
      tr.insertCell().textContent = value;
    }
    return tr;
  }));
  $("#advanced-downloads").replaceChildren(...session.files.map(name => {
    const link = document.createElement("a");
    link.href = `/api/file?name=${encodeURIComponent(name)}`;
    link.download = name;
    link.textContent = name;
    return link;
  }));
}
