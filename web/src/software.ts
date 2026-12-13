import { Matrix4, Mesh, MeshStandardMaterial, OrthographicCamera, Vector3 } from 'three'

// A z-buffered orthographic fallback for our small fixtures. Uses the same STEP
// triangles and IDs as WebGL, including the material behind each opening.
export function paintSoftware(
  canvas: HTMLCanvasElement,
  camera: OrthographicCamera,
  faces: Mesh[],
  edges: boolean
) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const w = canvas.width,
    h = canvas.height
  const image = ctx.createImageData(w, h)
  // Pack clamped RGBA once per triangle, in the same native byte order as the canvas.
  const pixels = new Uint32Array(image.data.buffer, image.data.byteOffset, w * h)
  const rgba = new Uint8ClampedArray([72, 88, 109, 255])
  const packed = new Uint32Array(rgba.buffer)
  const edgeColor = packed[0]
  const ids = new Uint16Array(w * h)
  const depth = new Float32Array(w * h).fill(Infinity)
  const dir = (
    camera.up.z > 0 ? new Vector3(-0.35, -0.4, 0.84) : new Vector3(0.45, 0.35, -0.82)
  ).normalize()
  const view = new Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
  const project = (x: Vector3, matrix: Matrix4) => {
    const p = x.clone().applyMatrix4(matrix)
    p.x = ((p.x + 1) * w) / 2
    p.y = ((1 - p.y) * h) / 2
    return p
  }
  faces.forEach((mesh, id) => {
    const geo = mesh.geometry,
      pos = geo.getAttribute('position')
    const matrix = new Matrix4().multiplyMatrices(view, mesh.matrixWorld)
    const points = Array.from({ length: pos.count }, (_, i) => new Vector3().fromBufferAttribute(pos, i))
    const screen = points.map((point) => project(point, matrix))
    const indices = geo.getIndex()!.array
    const rgb = (mesh.material as MeshStandardMaterial).color.clone().convertLinearToSRGB()
    for (let i = 0; i < indices.length; i += 3) {
      const [a, b, c] = [indices[i], indices[i + 1], indices[i + 2]]
      const normal = points[b].clone().sub(points[a]).cross(points[c].clone().sub(points[a])).normalize()
      const light = Math.max(0.48, Math.min(1.13, 0.69 + normal.dot(dir) * 0.43))
      const u = screen[a],
        v = screen[b],
        s = screen[c]
      const area = (v.y - s.y) * (u.x - s.x) + (s.x - v.x) * (u.y - s.y)
      if (Math.abs(area) < 1e-9) continue
      const startX = Math.max(0, Math.floor(Math.min(u.x, v.x, s.x)))
      const endX = Math.min(w - 1, Math.ceil(Math.max(u.x, v.x, s.x)))
      const startY = Math.max(0, Math.floor(Math.min(u.y, v.y, s.y)))
      const endY = Math.min(h - 1, Math.ceil(Math.max(u.y, v.y, s.y)))
      if (startX > endX || startY > endY) continue
      rgba[0] = rgb.r * 255 * light
      rgba[1] = rgb.g * 255 * light
      rgba[2] = rgb.b * 255 * light
      const color = packed[0]
      // Long, thin STEP triangles can have a bounding box thousands of
      // times larger than the covered area. Clip each row to the three
      // edge half-planes before running the original pixel and depth test.
      // Use a wider tolerance here and round outward. For ill-conditioned
      // projections or small boxes keep the entire row.
      const width = Math.max(u.x, v.x, s.x) - Math.min(u.x, v.x, s.x)
      const height = Math.max(u.y, v.y, s.y) - Math.min(u.y, v.y, s.y)
      const clip = (endX - startX) * (endY - startY) > 1024 && Math.abs(area) > width * height * 1e-8
      const sides = clip
        ? [
            [v, s],
            [s, u],
            [u, v],
          ].flatMap(([p, q]) => {
            const dy = p.y - q.y
            if (Math.abs(dy) < 1e-8) return []
            return [
              {
                x: q.x,
                y: q.y,
                slope: (p.x - q.x) / dy,
                offset: (2e-6 * area) / dy,
                left: dy > 0 === area > 0,
              },
            ]
          })
        : []
      for (let y = startY; y <= endY; y++) {
        let lo = startX,
          hi = endX
        for (const side of sides) {
          const intercept = side.x + (y - side.y) * side.slope - side.offset
          if (side.left) lo = Math.max(lo, Math.floor(intercept))
          else hi = Math.min(hi, Math.ceil(intercept))
        }
        for (let x = lo; x <= hi; x++) {
          const aa = ((v.y - s.y) * (x - s.x) + (s.x - v.x) * (y - s.y)) / area
          const bb = ((s.y - u.y) * (x - s.x) + (u.x - s.x) * (y - s.y)) / area
          const cc = 1 - aa - bb
          if (Math.min(aa, bb, cc) < -1e-6) continue
          const z = aa * u.z + bb * v.z + cc * s.z,
            j = y * w + x
          if (z >= depth[j]) continue
          depth[j] = z
          ids[j] = id + 1
          pixels[j] = color
        }
      }
    }
  })
  if (edges) {
    for (let p = w + 1; p < ids.length - 1; p++) {
      if (ids[p] && (ids[p] !== ids[p - w] || ids[p] !== ids[p - 1])) pixels[p] = edgeColor
    }
  }
  ctx.putImageData(image, 0, 0)
}
