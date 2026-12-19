import {
  WebGLRenderer,
  Scene,
  PerspectiveCamera,
  HemisphereLight,
  DirectionalLight,
  MathUtils,
} from 'three'
import { createSkull, createHand } from './bones.js'
import { rankedIntervalMs } from './targets.js'
import { createFire } from './fire.js'

const root = document.getElementById('rankScene')
const motion = matchMedia('(prefers-reduced-motion: reduce)')
const canvas = document.createElement('canvas')
root.append(canvas)
const clamp = (t) => MathUtils.clamp(t, 0, 1)
const smooth = (t) => MathUtils.smoothstep(t, 0, 1)
const idleStart = 2.2
// Ten gaze targets form the seamless six-second idle loop in the fallback video.
const directions = [
  [-1, 0.25],
  [0.75, 0.85],
  [0.35, -1],
  [-0.85, 0.65],
  [1, -0.15],
  [-0.55, -0.95],
  [0.15, 1],
  [0.95, -0.7],
  [-1, -0.4],
  [0.55, 0.6],
]
const beat = rankedIntervalMs / 1000
const loop = directions.length * beat

function makeStage(context) {
  const renderer = new WebGLRenderer({
    canvas,
    context,
    alpha: true,
    antialias: true,
  })
  const world = new Scene()
  const camera = new PerspectiveCamera(52, 1, 0.1, 40)
  camera.position.z = 6
  const { head, jaw, eyes } = createSkull()
  const hands = [createHand(-1), createHand(1)]
  const fire = createFire()
  world.add(
    head,
    fire,
    ...hands.map((h) => h.hand),
    new HemisphereLight(0xdedaff, 0xa42716, 0.53),
  )
  const light = (color, power, x, y, z) => {
    const lamp = new DirectionalLight(color, power)
    lamp.position.set(x, y, z)
    world.add(lamp)
    return lamp
  }
  light(0xffe2bd, 2.1, -3, 5, 3)
  light(0xff4520, 3.7, 4, 1, -2)
  light(0xff7b32, 3, -3, -2, -2)
  light(0xb1bbff, 0.6, 4, -2, 2)
  let width, height
  function draw(time) {
    if (width !== root.clientWidth || height !== root.clientHeight) {
      width = root.clientWidth
      height = root.clientHeight
      if (!width || !height) return
      const ratio = Math.min(devicePixelRatio, 1320 / width, 920 / height)
      renderer.setSize(
        Math.round(width * ratio),
        Math.round(height * ratio),
        false,
      )
      camera.aspect = width / height
      camera.updateProjectionMatrix()
    }
    const phase = ((time - idleStart) * Math.PI * 2) / loop
    const halfWidth = 6 * Math.tan((26 * Math.PI) / 180) * camera.aspect
    const size = Math.min(1, camera.aspect / 1.38)
    fire.material.uniforms.time.value = time
    for (const { hand, digits, side } of hands) {
      const reach = 1 - (1 - clamp((time - 0.06) / 0.54)) ** 3
      const grip = smooth((time - 0.46) / 0.39)
      const impact = Math.sin(Math.PI * clamp((time - 0.85) / 0.14))
      hand.position.set(
        side * (halfWidth + 2.4 * (1 - reach) + impact * 0.08),
        0.52 * (1 - reach),
        -2.8 * (1 - reach),
      )
      hand.rotation.z = side * (1 - reach) * 0.46
      hand.scale.set(-side * size, 1, 1)
      digits.forEach((joints, i) => {
        const curl = smooth((time - 0.36 - i * 0.05) / 0.34)
        const flex = 0.046 * Math.sin(phase * 3 + i) * grip
        joints[0].rotation.x = 0.58 + 0.32 * (1 - grip)
        joints[1].rotation.x = 0.34 - curl * 1.05 + flex
        joints[2].rotation.x = -0.18 - curl * 0.67 + flex
        joints[2].rotation.z = -0.08 - 0.28 * curl
      })
    }
    // Leave a beat after all fingers close. Move toward the camera along Z,
    // then retreat while the jaw closes and the skull starts tracking.
    const jump = clamp((time - 1.14) / 0.32)
    const settle = clamp((time - 1.53) / 0.67)
    const ease = 1 - (1 - settle) ** 3
    const rush = jump * jump * (1 - ease)
    const idle = smooth((time - 1.68) / 0.52)
    head.visible = time > 1.14
    head.scale.setScalar(size * (0.1 + 1.58 * smooth(jump)))
    head.position.set(
      0.12 * Math.sin(phase * 2) * idle,
      0.07 + 0.145 * Math.sin(phase * 3) * idle,
      -4 * (1 - jump) + 3.03 * rush,
    )
    head.rotation.set(
      0.42 * (1 - jump) - 0.13 * rush + 0.115 * Math.cos(phase * 2) * idle,
      -0.67 * (1 - jump) + 0.36 * Math.sin(phase * 2) * idle,
      0.17 * rush + 0.072 * Math.sin(phase * 3) * idle,
    )
    jaw.rotation.x = 0.64 * rush + 0.075 + 0.055 * Math.cos(phase * 4)
    const step = (time - idleStart + loop) / beat
    const index = Math.floor(step) % directions.length
    const from = directions[index]
    const to = directions[(index + 1) % directions.length]
    const t = smooth(step - Math.floor(step))
    const x = 0.115 * MathUtils.lerp(from[0], to[0], t)
    const y = 0.078 * MathUtils.lerp(from[1], to[1], t)
    eyes.forEach((eye, i) =>
      eye.position.set((i ? 1 : -1) * 0.3 + x, -0.023 + y, 0.573),
    )
    const stage = time < 1.14 ? 'grip' : time < idleStart ? 'jump' : 'idle'
    if (root.dataset.phase !== stage) root.dataset.phase = stage
    renderer.render(world, camera)
  }
  return draw
}

let draw,
  video,
  raf,
  active = false,
  epoch = 0
function fallback() {
  if (video) return
  canvas.hidden = true
  video = document.createElement('video')
  video.muted = true
  video.playsInline = true
  video.src = '/specter.mp4'
  root.dataset.phase = 'video'
  video.onended = () => {
    if (active) {
      video.currentTime = idleStart
      video.play().catch(() => {})
    }
  }
  root.append(video)
}
const context = canvas.getContext('webgl2', { alpha: true, antialias: true })
if (context) {
  try {
    draw = makeStage(context)
  } catch (error) {
    console.warn('3D preview', error)
  }
}
if (!draw) fallback()
canvas.addEventListener('webglcontextlost', () => {
  draw = null
  fallback()
  if (active) display(true)
})

function render(ms) {
  if (!active || !draw) return
  const elapsed = (ms - epoch) * 0.001
  draw(Math.max(0, elapsed))
  raf = requestAnimationFrame(render)
}

export function display(visible, enter = false, fade = false) {
  active = visible
  cancelAnimationFrame(raf)
  video?.pause()
  root.getAnimations().forEach((a) => a.cancel())
  if (!visible) {
    if (fade && !motion.matches && !root.hidden) {
      const exit = root.animate([{ opacity: 1 }, { opacity: 0 }], {
        duration: 250,
      })
      exit.onfinish = () => {
        if (!active) root.hidden = true
      }
    } else root.hidden = true
    return
  }
  root.hidden = false
  const offset = enter ? 0 : idleStart
  if (video) {
    video.currentTime = offset
    video.play().catch(() => {})
    return
  }
  draw(offset)
  epoch = performance.now() - offset * 1000
  raf = requestAnimationFrame(render)
}
