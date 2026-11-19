export const GAZE_DEFAULTS = Object.freeze({
  color: "#8175ff", radius: 100, blur: 25, opacity: .65, smoothing: .25,
  trailDuration: 300, fadeOut: 250, targetFps: 60,
});

const INPUT_TIMEOUT = 450;
const FRAME_60HZ = 1000 / 60;
const FADE_IN = 125;
const GLOW_WARMUP = 420;
const GLOW_SIZE = 160;
const GLOW_RAYS = 128;
const TRAIL_SLOTS = 48;
const HEAT_WINDOW = 500;
const HEAT_INTERVAL = 1000 / 30;
const HEAT_OPACITY = .30;
const HEAT_PALETTE = [[0, 70, 90, 220], [.45, 26, 199, 192], [.76, 255, 194, 92], [1, 245, 117, 58]];
const clip = (value, low, high) => Math.max(low, Math.min(value, high));

function heatColors() {
  const colors = new Uint8ClampedArray(4 * 256);
  let stop = 0;
  for (let i = 0; i < 256; i++) {
    const strength = i / 255;
    if (strength > HEAT_PALETTE[stop + 1][0]) stop++;
    const [from, ...cold] = HEAT_PALETTE[stop];
    const [to, ...warm] = HEAT_PALETTE[stop + 1];
    const mix = (strength - from) / (to - from);
    for (let channel = 0; channel < 3; channel++) {
      colors[4 * i + channel] = cold[channel] + (warm[channel] - cold[channel]) * mix;
    }
    colors[4 * i + 3] = 255 * HEAT_OPACITY * strength ** .65;
  }
  return colors;
}

// The view copies the four RGBA palette bytes together into ImageData.
const HEAT_COLORS = new Uint32Array(heatColors().buffer);

const glowDirections = Array.from({length: GLOW_RAYS}, (_, index) => {
  const angle = index * 2 * Math.PI / GLOW_RAYS;
  return [Math.cos(angle), Math.sin(angle)];
});
const glowPixels = GLOW_SIZE ** 2;
const glowDistance = new Float32Array(glowPixels);
const glowAngle = new Uint8Array(glowPixels);
for (let i = 0; i < glowPixels; i++) {
  const x = (i % GLOW_SIZE + .5) / (GLOW_SIZE / 2) - 1;
  const y = (Math.floor(i / GLOW_SIZE) + .5) / (GLOW_SIZE / 2) - 1;
  glowDistance[i] = Math.hypot(x, y);
  glowAngle[i] = (Math.round(Math.atan2(y, x) * GLOW_RAYS / (2 * Math.PI)) + GLOW_RAYS) % GLOW_RAYS;
}

export function smoothGaze(position, target, elapsed, smoothing) {
  if (smoothing === 0) return target;
  const amount = 1 - Math.pow(1 - smoothing, elapsed / FRAME_60HZ);
  return position + (target - position) * amount;
}

export class GazeOverlay {
  constructor(canvas) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    this.sprite = document.createElement("canvas");
    this.paletteSprite = document.createElement("canvas");
    this.glowCanvas = document.createElement("canvas");
    this.glowCanvas.width = this.glowCanvas.height = GLOW_SIZE;
    this.glowContext = this.glowCanvas.getContext("2d");
    this.glowImage = this.glowContext.createImageData(GLOW_SIZE, GLOW_SIZE);
    this.glowBuffer = new Uint32Array(this.glowImage.data.buffer);
    this.glowEnvelope = new Float32Array(GLOW_RAYS);
    this.options = {...GAZE_DEFAULTS};
    this.mode = "glow";
    this.heatSamples = [];
    this.trail = Array.from({length: TRAIL_SLOTS}, () => ({x: 0, y: 0, time: -Infinity}));
    this.enabled = true;
    this.inputTimeout = INPUT_TIMEOUT;
    this.frame = null;
    this.opacity = 0;
    this.positioned = false;
    this.validUntil = -Infinity;
    this.fixationStarted = -Infinity;
    this.warmth = 0;
    this.trailIndex = 0;
    this.lastTrailTime = -Infinity;
    this.render = this.render.bind(this);
    this.resize = this.resize.bind(this);
    window.addEventListener("resize", this.resize);
    this.resize();
  }

  configure(options) {
    const spriteChanged = ["color", "radius", "blur"].some(
      key => key in options && options[key] !== this.options[key]
    );
    Object.assign(this.options, options);
    if (spriteChanged) this.buildSprite();
  }

  setEnabled(enabled) {
    if (enabled === this.enabled) return;
    this.enabled = enabled;
    if (!enabled) this.clear();
  }

  setMode(mode) {
    if (mode === this.mode) return;
    this.clear();
    this.mode = mode;
    if (mode === "heatmap") {
      if (!this.heatCanvas) this.initHeatmap();
      this.resizeHeatmap();
    }
  }

  setDemo(active) {
    this.clear();
    this.inputTimeout = active ? Infinity : INPUT_TIMEOUT;
  }

  updateGaze(x, y, confidence = 1) {
    if (!this.enabled) return;
    if (![x, y, confidence].every(Number.isFinite) || x < 0 || x > 1 || y < 0 || y > 1 || confidence <= 0) {
      this.loseTracking();
      return;
    }
    const now = performance.now();
    if (this.mode === "heatmap") {
      this.addHeatSample(x, y, clip(confidence, 0, 1), now);
      this.startRender(now);
      return;
    }
    const fixationRadius = clip(this.options.radius * .4, 24, 48);
    if (now >= this.validUntil ||
        Math.hypot((x - this.fixationX) * this.width, (y - this.fixationY) * this.height) > fixationRadius) {
      this.fixationX = x;
      this.fixationY = y;
      this.fixationStarted = now;
      this.warmth = 0;
    }
    this.lastValidAt = now;
    this.targetX = x;
    this.targetY = y;
    this.confidence = clip(confidence, 0, 1);
    this.validUntil = now + this.inputTimeout;
    if (!this.positioned) {
      this.x = this.lastTrailX = x;
      this.y = this.lastTrailY = y;
      this.positioned = true;
    }
    this.startRender(now);
  }

  startRender(now) {
    if (this.frame === null) {
      this.canvas.hidden = false;
      this.lastRender = now;
      this.nextRender = now;
      this.frame = requestAnimationFrame(this.render);
    }
  }

  loseTracking() {
    this.validUntil = -Infinity;
    const last = this.heatSamples.at(-1);
    if (last?.end === Infinity) last.end = performance.now();
  }

  clear() {
    if (!this.canvas.hidden) this.context.clearRect(0, 0, this.width, this.height);
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.frame = null;
    this.opacity = 0;
    this.positioned = false;
    this.validUntil = -Infinity;
    this.lastTrailTime = -Infinity;
    this.warmth = 0;
    this.heatSamples.length = 0;
    for (const sample of this.trail) sample.time = -Infinity;
    this.canvas.hidden = true;
  }

  resize() {
    this.width = Math.max(1, window.innerWidth);
    this.height = Math.max(1, window.innerHeight);
    // Cap the render surface on high-DPI displays. The glow contains no sharp edges.
    const ratio = Math.min(window.devicePixelRatio || 1, 1.5, Math.sqrt(3_000_000 / (this.width * this.height)));
    this.canvas.width = Math.max(1, Math.round(this.width * ratio));
    this.canvas.height = Math.max(1, Math.round(this.height * ratio));
    this.context.setTransform(this.canvas.width / this.width, 0, 0, this.canvas.height / this.height, 0, 0);
    if (!this.spriteReady) this.buildSprite();
    if (this.mode === "heatmap") this.resizeHeatmap();
  }

  initHeatmap() {
    this.heatCanvas = document.createElement("canvas");
    this.heatContext = this.heatCanvas.getContext("2d", {willReadFrequently: true});
    this.heatKernel = document.createElement("canvas");
    this.heatKernel.width = this.heatKernel.height = 64;
    const context = this.heatKernel.getContext("2d");
    const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
    for (const [distance, alpha] of [[0, 1], [.35, .79], [.64, .32], [.85, .08], [1, 0]]) {
      gradient.addColorStop(distance, `rgba(255,255,255,${alpha})`);
    }
    context.fillStyle = gradient;
    context.fillRect(0, 0, 64, 64);
  }

  resizeHeatmap() {
    const scale = Math.min(.5, Math.sqrt(180_000 / (this.width * this.height)));
    this.heatCanvas.width = Math.max(1, Math.round(this.width * scale));
    this.heatCanvas.height = Math.max(1, Math.round(this.height * scale));
    this.heatRadius = clip(Math.min(this.width, this.height) / 12, 40, 200);
  }

  addHeatSample(x, y, confidence, time) {
    const samples = this.heatSamples;
    const last = samples.at(-1);
    // Coalesce very fast pointer events while retaining actual measured positions.
    if (last?.end === Infinity && time - last.time < 8) Object.assign(last, {x, y, confidence});
    else samples.push({x, y, confidence, time, end: Infinity});
    if (samples.length > 96) samples.shift();
  }

  drawHeatmap(now) {
    const samples = this.heatSamples;
    const last = samples.at(-1);
    if (this.inputTimeout === Infinity && last?.end === Infinity) {
      const {x, y, confidence, time} = last;
      if (now - time >= HEAT_INTERVAL) this.addHeatSample(x, y, confidence, now);
    }
    while (samples.length && now - samples[0].time >= HEAT_WINDOW) samples.shift();
    if (!samples.length) return false;

    const context = this.heatContext;
    const {width, height} = this.heatCanvas;
    const rx = this.heatRadius * width / this.width;
    const ry = this.heatRadius * height / this.height;
    context.clearRect(0, 0, width, height);
    context.globalCompositeOperation = "lighter";
    for (const [i, sample] of samples.entries()) {
      const end = Math.min(samples[i + 1]?.time ?? now, sample.end, now);
      // A slow webcam frame contributes proportionally, up to 200 ms.
      const dwell = clip(end - sample.time, 0, 200) / 100;
      context.globalAlpha = .37 * sample.confidence * dwell * (1 - (now - sample.time) / HEAT_WINDOW);
      context.drawImage(this.heatKernel, sample.x * width - rx, sample.y * height - ry, rx * 2, ry * 2);
    }
    const image = context.getImageData(0, 0, width, height);
    const pixels = new Uint32Array(image.data.buffer);
    for (let i = 0; i < pixels.length; i++) pixels[i] = HEAT_COLORS[image.data[i * 4 + 3]];
    context.putImageData(image, 0, 0);
    this.context.clearRect(0, 0, this.width, this.height);
    this.context.globalAlpha = 1;
    this.context.drawImage(this.heatCanvas, 0, 0, this.width, this.height);
    return true;
  }

  buildSprite() {
    const {radius, blur, color} = this.options;
    const half = Math.ceil(radius + 3 * blur);
    const size = 2 * half;
    const palettes = [
      ["#dddcff48", "#dce6ff52", "#b9c9ff55", `${color}59`, `${color}64`],
      ["#cdfee457", "#d6ffd95b", "#b7ffc16f", "#aacff06b", `${color}68`],
      ["#ff806a79", "#ffd89865", "#bcff9d66", "#a4f3d26b", `${color}5c`],
    ];
    this.glowPalettes = palettes.map((palette, index) => {
      const sprite = index === 0 ? this.sprite : this.paletteSprite;
      sprite.width = sprite.height = size;
      const context = sprite.getContext("2d");
      const gradient = context.createRadialGradient(half, half, 0, half, half, radius);
      for (const [stop, offset] of [0, .32, .55, .68, .83].entries()) {
        gradient.addColorStop(offset, palette[stop]);
      }
      gradient.addColorStop(.97, `${color}00`);
      context.filter = blur ? `blur(${blur * .22}px)` : "none";
      context.fillStyle = gradient;
      context.fillRect(0, 0, size, size);
      return context.getImageData(half, half, half, 1).data;
    });
    this.glowPalette = new Uint8ClampedArray(half * 4);
    this.glowPalettePixels = new Uint32Array(this.glowPalette.buffer);
    this.glowExtent = radius * 1.42 + blur * .44;
    this.spriteReady = true;
  }

  render(now) {
    if (now < this.nextRender - 1) {
      this.frame = requestAnimationFrame(this.render);
      return;
    }
    const elapsed = Math.max(0, now - this.lastRender);
    const interval = this.mode === "heatmap" ? HEAT_INTERVAL : 1000 / this.options.targetFps;
    this.nextRender += interval * Math.max(1, Math.floor((now - this.nextRender) / interval) + 1);
    this.lastRender = now;
    if (this.mode === "heatmap") {
      if (this.drawHeatmap(now)) this.frame = requestAnimationFrame(this.render);
      else this.clear();
      return;
    }
    const tracking = now < this.validUntil;
    if (tracking) {
      this.move(now, elapsed);
      const observedUntil = this.inputTimeout === Infinity ? now : Math.min(now, this.lastValidAt + 120);
      const progress = clip((observedUntil - this.fixationStarted) / GLOW_WARMUP, 0, 1);
      this.warmth = smoothGaze(this.warmth, progress, elapsed, .28);
    }
    const targetOpacity = tracking ? this.confidence : 0;
    const fade = targetOpacity > this.opacity ? FADE_IN : this.options.fadeOut;
    const step = elapsed / fade;
    this.opacity += clip(targetOpacity - this.opacity, -step, step);
    if (!tracking && this.opacity <= 0) {
      this.clear();
      return;
    }
    this.draw(now);
    this.frame = requestAnimationFrame(this.render);
  }

  move(now, elapsed) {
    const x = smoothGaze(this.x, this.targetX, elapsed, this.options.smoothing);
    const y = smoothGaze(this.y, this.targetY, elapsed, this.options.smoothing);
    const distance = Math.hypot((x - this.lastTrailX) * this.width, (y - this.lastTrailY) * this.height);
    if (this.options.trailDuration && now - this.lastTrailTime >= FRAME_60HZ && distance >= 7) {
      const count = Math.min(4, Math.ceil(distance / (this.options.radius * .45)));
      for (let i = 0; i < count; i++) {
        const fraction = i / count;
        const sample = this.trail[this.trailIndex];
        sample.x = this.lastTrailX + (x - this.lastTrailX) * fraction;
        sample.y = this.lastTrailY + (y - this.lastTrailY) * fraction;
        sample.time = now;
        this.trailIndex = (this.trailIndex + 1) % this.trail.length;
      }
      this.lastTrailTime = now;
      this.lastTrailX = x;
      this.lastTrailY = y;
    }
    this.x = x;
    this.y = y;
  }

  draw(now) {
    const context = this.context;
    const alpha = this.opacity * this.options.opacity;
    const duration = this.options.trailDuration;
    context.clearRect(0, 0, this.width, this.height);
    for (const sample of this.trail) {
      const age = now - sample.time;
      if (age < duration) this.stamp(sample.x, sample.y, alpha * .13 * (1 - age / duration) ** 2, .68);
    }
    this.drawMergedGlow(now, alpha * (.34 + .66 * this.warmth));
  }

  drawMergedGlow(now, intensity) {
    const phase = this.warmth * (this.glowPalettes.length - 1);
    const lower = Math.floor(phase);
    const mix = phase - lower;
    const cold = this.glowPalettes[lower];
    const warm = this.glowPalettes[Math.min(lower + 1, this.glowPalettes.length - 1)];
    for (let i = 0; i < this.glowPalette.length; i++) {
      this.glowPalette[i] = cold[i] + (warm[i] - cold[i]) * mix;
    }

    // Take the farthest contour on each ray and shade the merged region once.
    const time = now / 1000;
    this.glowEnvelope.fill(1);
    for (let i = 0; i < 3; i++) {
      const angle = time * (i % 2 ? -.77 : .91) + i * 2.4;
      const offset = .55 + .13 * Math.sin(time * 1.7 + i);
      const x = Math.cos(angle) * offset;
      const y = Math.sin(angle) * offset;
      const radius = .55 + .09 * Math.sin(time * 1.3 + i);
      for (let ray = 0; ray < GLOW_RAYS; ray++) {
        const [dx, dy] = glowDirections[ray];
        const projection = dx * x + dy * y;
        const intersection = projection ** 2 + radius ** 2 - offset ** 2;
        if (intersection >= 0) {
          this.glowEnvelope[ray] = Math.max(this.glowEnvelope[ray], projection + Math.sqrt(intersection));
        }
      }
    }

    for (let i = 0; i < glowPixels; i++) {
      const distance = Math.floor(glowDistance[i] * this.glowExtent / this.glowEnvelope[glowAngle[i]]);
      this.glowBuffer[i] = this.glowPalettePixels[distance] ?? 0;
    }
    this.glowContext.putImageData(this.glowImage, 0, 0);
    this.context.globalAlpha = intensity;
    this.context.drawImage(this.glowCanvas, this.x * (this.width - 1) - this.glowExtent,
      this.y * (this.height - 1) - this.glowExtent, this.glowExtent * 2, this.glowExtent * 2);
  }

  stamp(x, y, alpha, scale) {
    const size = this.sprite.width * scale;
    this.context.globalAlpha = alpha;
    this.context.drawImage(this.sprite, x * Math.max(0, this.width - 1) - size / 2,
      y * Math.max(0, this.height - 1) - size / 2, size, size);
  }

  destroy() {
    this.clear();
    window.removeEventListener("resize", this.resize);
  }
}
