import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { moveMesh } from '../src/attitudeData.ts'
import assert from 'node:assert/strict'
import {
  BufferGeometry,
  Float32BufferAttribute,
  Mesh,
  MeshStandardMaterial,
  OrthographicCamera,
  Vector3,
} from 'three'
import { paintSoftware } from '../src/software.ts'

const width = 180,
  height = 134

function draw(triangles, edges = false) {
  let rgba
  const canvas = {
    width,
    height,
    getContext: () => ({
      createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
      putImageData: (image) => {
        rgba = image.data
      },
    }),
  }
  const cam = new OrthographicCamera(0, width, height, 0, 0.1, 1000)
  cam.position.z = 100
  cam.updateMatrixWorld(true)
  const meshes = triangles.map(([points, z, color]) => {
    const geometry = new BufferGeometry()
    geometry.setAttribute(
      'position',
      new Float32BufferAttribute(
        points.flatMap(([x, y]) => [x, height - y, z]),
        3
      )
    )
    geometry.setIndex([0, 1, 2])
    return new Mesh(geometry, new MeshStandardMaterial({ color }))
  })
  paintSoftware(canvas, cam, meshes, edges)
  return rgba
}

test('scan line clipping agrees with exhaustive inclusion for both windings, shallow edges and off-screen vertices', () => {
  const triangles = [
    [
      [-180, -95],
      [289, 215],
      [-180, -91],
    ],
    [
      [-80, 15],
      [90, 45],
      [280, 79],
    ],
    [
      [-32, 18],
      [260, 18],
      [4, 123],
    ],
    [
      [46, 2],
      [46, 148],
      [173, 81],
    ],
    [
      [0, 132],
      [160, 1],
      [159, 1],
    ],
    [
      [-1, 0],
      [180, 0],
      [40, 130],
    ],
    [
      [198, 10],
      [201, 135],
      [182, 50],
    ],
  ]
  for (const tri of triangles) {
    for (const points of [tri, [...tri].reverse()]) {
      const pixels = draw([[points, 1, 0xffffff]])
      const [[ax, ay], [bx, by], [cx, cy]] = points
      const cross = (x, y, u, v) => x * v - y * u
      const area = cross(bx - ax, by - ay, cx - ax, cy - ay)
      for (let y = 0; y < height; y++)
        for (let x = 0; x < width; x++) {
          const b = cross(x - ax, y - ay, cx - ax, cy - ay) / area
          const c = cross(bx - ax, by - ay, x - ax, y - ay) / area
          const inside = Math.min(b, c, 1 - b - c) >= -1e-6
          assert.equal(pixels[4 * (y * width + x) + 3], inside ? 255 : 0)
        }
    }
  }
})

test('clamped RGBA, holes, depth and explicit edge pixels survive the packed pixel path', () => {
  const near = [
    [
      [10, 10],
      [10, 120],
      [120, 10],
    ],
    8,
    0xff0000,
  ]
  const far = [
    [
      [15, 15],
      [15, 125],
      [150, 15],
    ],
    0,
    0x0000ff,
  ]
  const pixels = draw([near, far])
  const sample = (p, x, y) => Array.from(p.slice(4 * (width * y + x), 4 * (width * y + x) + 4))
  const red = new Uint8ClampedArray([
    255 * Math.max(0.48, 0.69 + 0.43 * new Vector3(0.45, 0.35, -0.82).normalize().z),
  ])[0]
  assert.deepEqual(sample(pixels, 45, 50), [red, 0, 0, 255])
  assert.deepEqual(sample(pixels, 18, 118), [0, 0, red, 255])
  assert.deepEqual(sample(pixels, 130, 115), [0, 0, 0, 0])
  assert.deepEqual(pixels, draw([far, near]))
  assert.deepEqual(sample(draw([near, far], true), 10, 10), [72, 88, 109, 255])
  const ring = [
    [
      [0, 0],
      [180, 0],
      [60, 40],
    ],
    [
      [180, 0],
      [120, 40],
      [60, 40],
    ],
    [
      [0, 0],
      [60, 40],
      [60, 94],
    ],
    [
      [0, 0],
      [60, 94],
      [0, 134],
    ],
    [
      [180, 0],
      [120, 40],
      [120, 94],
    ],
    [
      [180, 0],
      [120, 94],
      [180, 134],
    ],
    [
      [0, 134],
      [180, 134],
      [60, 94],
    ],
    [
      [180, 134],
      [120, 94],
      [60, 94],
    ],
  ].map((p) => [p, 4, 0x226699])
  const hole = draw(ring, true)
  assert.equal(sample(hole, 90, 64)[3], 0)
  assert.equal(sample(hole, 35, 64)[3], 255)
})
test('36 views of the two-point station match the reference CPU raster pixel for pixel', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../../' + path, import.meta.url), 'utf8'))
  const { head, shaft } = read('server/lessons/workcell.json')
  const { carrier } = read('server/lessons/previews.json').shapes['21']
  const meshes = { carrier, head, shaft }
  const { proof } = read('docs/evidence/data/v024/held-sight.json')
  const { points, width, height, total } = read('docs/evidence/data/v024/compare.json')
  assert.equal(points.length, 36)
  assert.equal(total, width * height * 36)
  const canvas = {
    width,
    height,
    getContext: () => ({
      createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
      putImageData: (i) => (canvas.image = i.data),
    }),
  }

  for (let angle = 0; angle < 360; angle += 10) {
    const n = angle / 10
    const frame = proof.frames[n % 7]
    const faces = []
    for (const [key, color] of [
      ['head', 0x21978c],
      ['carrier', 0x356cca],
      ['shaft', 0xb2bfcc],
    ]) {
      const part = key === 'shaft' ? meshes[key] : moveMesh(meshes[key], frame.matrix)
      for (const f of part.faces) {
        const geo = new BufferGeometry()
        geo.setAttribute('position', new Float32BufferAttribute(f.positions, 3))
        geo.setIndex(f.indices)
        const obj = new Mesh(geo, new MeshStandardMaterial({ color }))
        obj.position.set(-22.5, -2, -63)
        obj.updateMatrixWorld(true)
        faces.push(obj)
      }
    }
    let scale = [8, 14, 25][n % 3],
      e = n % 2 === 0
    let cam = new OrthographicCamera(
      -width / (2 * scale),
      width / (2 * scale),
      height / (2 * scale),
      -height / (2 * scale),
      0.1,
      2000
    )
    let a = (angle * Math.PI) / 180,
      b = (n % 5) * 0.325
    cam.position.set(Math.cos(a) * 300 * Math.cos(b), Math.sin(a) * 300 * Math.cos(b), 300 * Math.sin(b))
    cam.up.set(0, 0, 1)
    cam.lookAt(0, 0, 0)
    cam.updateProjectionMatrix()
    cam.updateMatrixWorld(true)

    paintSoftware(canvas, cam, faces, e)
    assert.equal(
      createHash('sha256').update(canvas.image).digest('hex'),
      points[n].hash,
      'angle ' + angle
    )
  }
})
