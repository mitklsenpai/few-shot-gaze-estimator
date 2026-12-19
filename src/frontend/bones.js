import {
  AdditiveBlending,
  CanvasTexture,
  Float32BufferAttribute,
  Group,
  LatheGeometry,
  Mesh,
  MeshStandardMaterial,
  MeshBasicMaterial,
  PointLight,
  SphereGeometry,
  Sprite,
  SpriteMaterial,
  Vector2,
  Vector3,
  TubeGeometry,
  CatmullRomCurve3,
} from 'three'
import { MarchingCubes } from 'three/examples/jsm/objects/MarchingCubes.js'
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js'

const ivory = new MeshStandardMaterial({ color: 0xe7d0ae, roughness: 0.78 })
const enamel = new MeshStandardMaterial({ color: 0xf6e6cd, roughness: 0.47 })
const dark = new MeshStandardMaterial({ color: 0x140911, roughness: 1 })
const ball = new SphereGeometry(1, 20, 14)
function part(parent, geometry, material, x = 0, y = 0, z = 0) {
  const object = new Mesh(geometry, material)
  object.position.set(x, y, z)
  parent.add(object)
  return object
}

// Signed-distance sculpture. Union the cranium, cheekbones and maxilla,
// then subtract the orbits, nasal cavity and temples before triangulation.
function cranium() {
  const n = 68
  const skull = new MarchingCubes(
    n,
    new MeshStandardMaterial({ vertexColors: true, roughness: 0.83 }),
    false,
    false,
    42000,
  )
  skull.isolation = 0
  const oval = (x, y, z, a, b, c) =>
    1 - ((x * x) / (a * a) + (y * y) / (b * b) + (z * z) / (c * c))
  const join = (a, b, k = 0.22) =>
    Math.max(a, b) + Math.max(k - Math.abs(a - b), 0) ** 2 / (4 * k)
  function field(x, y, z) {
    x = Math.abs(x)
    let f = oval(x, y - 0.31, z + 0.075, 0.685, 0.59, 0.7)
    f = join(f, oval(x, y - 0.09, z - 0.21, 0.63, 0.42, 0.47))
    f = join(f, oval(x - 0.485, y + 0.16, z - 0.365, 0.176, 0.162, 0.2))
    f = join(f, oval(x, y + 0.285, z - 0.38, 0.382, 0.231, 0.27))
    f = join(f, oval(x, y + 0.01, z - 0.565, 0.123, 0.274, 0.18))
    f = join(
      f,
      oval(
        x - 0.277,
        y - 0.145 - 0.37 * (x - 0.28),
        z - 0.534 + 0.38 * (x - 0.28),
        0.315,
        0.107,
        0.153,
      ),
    )
    const socket = oval(
      x - 0.305,
      y + 0.022 - 0.28 * (x - 0.31),
      z - 0.557,
      0.225,
      0.184,
      0.26,
    )
    f = -join(-f, socket, 0.14)
    f = -join(
      -f,
      oval(x - 0.047, y + 0.242, z - 0.635, 0.063, 0.116, 0.168),
      0.12,
    )
    f = -join(-f, oval(x, y + 0.178, z - 0.655, 0.066, 0.126, 0.15), 0.1)
    f = -join(-f, oval(x - 0.703, y - 0.014, z - 0.15, 0.134, 0.176, 0.24))
    return f
  }
  let i = 0
  for (let z = 0; z < n; z++)
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++)
        skull.field[i++] = field(
          (x * 2) / n - 1,
          (y * 2) / n - 1,
          (z * 2) / n - 1,
        )
  skull.update()
  const g = skull.geometry
  const colors = new Float32Array(g.attributes.position.count * 3)
  const vertex = new Vector3()
  for (let j = 0; j < skull.count; j++) {
    const { x, y, z } = vertex.fromBufferAttribute(g.attributes.position, j)
    const depth = Math.max(0, Math.min(1, (0.58 - z) * 4.7))
    const cavity =
      Math.abs(x) < 0.12 && y < -0.1 && y > -0.35 && z < 0.58 && z > 0.35
        ? 0.06
        : Math.abs(x) < 0.54 && y > -0.22 && y < 0.18 && z > 0.2
          ? 1 - 0.96 * depth
          : 1
    const patina =
      0.89 +
      0.048 * Math.sin(x * 49 + y * 24) * Math.sin(z * 58) +
      0.045 * Math.cos(x * 176 - z * 38) * Math.sin(y * 129)
    const shade = patina * cavity
    colors.set([shade, shade * 0.8, shade * 0.59], j * 3)
  }
  g.setAttribute('color', new Float32BufferAttribute(colors, 3))
  g.setDrawRange(0, skull.count)
  // A normal mesh is sufficient once the field has been polygonized.
  return new Mesh(g, skull.material)
}

function glowTexture() {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const ctx = c.getContext('2d')
  const radial = ctx.createRadialGradient(64, 64, 0, 64, 64, 64)
  for (const [r, color] of [
    [0, '#fffce9'],
    [0.09, '#ffddd3'],
    [0.21, '#ff3115'],
    [0.46, '#ff001188'],
    [1, '#ff001100'],
  ])
    radial.addColorStop(r, color)
  ctx.fillStyle = radial
  ctx.fillRect(0, 0, 128, 128)
  return new CanvasTexture(c)
}

export function createSkull() {
  const head = new Group(),
    jaw = new Group(),
    eyes = []
  head.add(cranium(), jaw)
  jaw.position.set(0, -0.17, -0.06)
  const chin = new CatmullRomCurve3(
    [
      [-0.46, 0, 0],
      [-0.41, -0.38, 0.19],
      [-0.265, -0.558, 0.5],
      [0, -0.597, 0.57],
      [0.265, -0.558, 0.5],
      [0.41, -0.38, 0.19],
      [0.46, 0, 0],
    ].map((p) => new Vector3(...p)),
  )
  part(jaw, new TubeGeometry(chin, 48, 0.089, 12, false), ivory)
  part(jaw, ball, ivory, 0, -0.59, 0.55).scale.set(0.245, 0.113, 0.117)
  part(head, ball, dark, 0, -0.52, 0.2).scale.set(0.325, 0.19, 0.255)
  const tooth = new RoundedBoxGeometry(0.093, 0.16, 0.13, 2, 0.032)
  const glow = glowTexture()
  for (const side of [-1, 1]) {
    for (let j = 0; j < 6; j++) {
      const a = (j + 0.5) * 0.29
      for (const bottom of [false, true]) {
        const t = part(
          bottom ? jaw : head,
          tooth,
          enamel,
          side * 0.32 * Math.sin(a),
          bottom ? -0.456 : -0.474,
          (bottom ? 0.431 : 0.377) + 0.2 * Math.cos(a),
        )
        t.rotation.y = side * a * 0.79
        t.scale.set(1 - j * 0.045, j === 2 ? 1.26 : 0.9, 1)
      }
    }
    const eye = new Group()
    head.add(eye)
    eyes.push(eye)
    part(eye, ball, new MeshBasicMaterial({ color: 0xfff3d1 })).scale.set(
      0.048,
      0.041,
      0.045,
    )
    const light = new PointLight(0xff170b, 0.24, 0.61, 1.6)
    light.position.z = 0.045
    eye.add(light)
    for (const [width, height] of [
      [0.46, 0.4],
      [0.96, 0.04],
    ]) {
      const halo = new Sprite(
        new SpriteMaterial({
          map: glow,
          blending: AdditiveBlending,
          depthWrite: false,
        }),
      )
      halo.scale.set(width, height, 1)
      halo.position.z = 0.052
      eye.add(halo)
    }
  }
  return { head, jaw, eyes }
}

const phalanx = new LatheGeometry(
  [
    [0, 0],
    [0.31, 0.03],
    [0.35, 0.11],
    [0.23, 0.24],
    [0.19, 0.58],
    [0.25, 0.8],
    [0.32, 0.88],
    [0.3, 0.967],
    [0, 1],
  ].map((p) => new Vector2(...p)),
  14,
)
const tip = new CatmullRomCurve3([
  new Vector3(),
  new Vector3(0.02, 0.14, -0.025),
  new Vector3(0.03, 0.25, -0.13),
  new Vector3(0.02, 0.4, -0.32),
])
const nail = new TubeGeometry(tip, 15, 0.078, 10, false)
for (let i = 0; i < nail.attributes.position.count; i++) {
  const p = new Vector3().fromBufferAttribute(nail.attributes.position, i)
  const u = nail.attributes.uv.getX(i)
  p.lerp(tip.getPointAt(u), u ** 1.6)
  nail.attributes.position.setXYZ(i, p.x, p.y, p.z)
}
nail.computeVertexNormals()

export function createHand(side) {
  const hand = new Group(),
    digits = []
  hand.scale.x = -side
  for (const [i, y] of [1.53, 0.85, 0.21, -0.9].entries()) {
    const finger = new Group()
    hand.add(finger)
    finger.position.set(-0.28, y, -0.24)
    finger.rotation.z = -Math.PI / 2 - [0.26, 0.13, 0.06, 0.36][i]
    finger.scale.setScalar([0.92, 1.02, 0.98, 0.83][i])
    let parent = finger
    const joints = []
    for (const [j, length] of [0.88, 0.57, 0.46].entries()) {
      const hinge = new Group()
      parent.add(hinge)
      joints.push(hinge)
      const radius = 0.56 - j * 0.066
      part(hinge, phalanx, ivory).scale.set(radius, length, radius)
      part(hinge, ball, ivory).scale.set(
        0.166 - j * 0.016,
        0.119,
        0.165 - j * 0.02,
      )
      const end = new Group()
      hinge.add(end)
      end.position.y = length
      parent = end
    }
    part(parent, nail, enamel)
    digits.push(joints)
  }
  return { hand, digits, side }
}
