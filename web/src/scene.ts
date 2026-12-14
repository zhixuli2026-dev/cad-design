import {
  AmbientLight,
  BoxGeometry,
  CylinderGeometry,
  BufferGeometry,
  CanvasTexture,
  Color,
  DirectionalLight,
  DoubleSide,
  EdgesGeometry,
  Float32BufferAttribute,
  Line,
  LineBasicMaterial,
  LineDashedMaterial,
  LineSegments,
  Mesh,
  MeshStandardMaterial,
  MeshBasicMaterial,
  OrthographicCamera,
  PlaneGeometry,
  Raycaster,
  Scene,
  Vector2,
  Vector3,
  WebGLRenderer,
} from 'three'
import { paintSoftware } from './software'
import { slotsOf } from './model'
import type { Face, Fixture, Instances, Selection, Slot, MeshData, XYZ } from './model'

export type Point = [number, number]
export type View = 'iso' | 'top' | 'front' | 'side' | 'mount'
export type Pose = {
  viewport: Point
  center: Point
  neighbor?: Point[]
  trajectory?: Point[]
  probe?: Point[]
  reveal?: string
  thickness: Point
  bore: Point
  axes: Point[]
  zoom: number
  cpu: boolean
  angle: number
  pitch: number
  pan: Point
}
export const iso = { angle: 39, pitch: 30, zoom: 1, pan: [0, 0] as Point }
export const views: Record<View, [number, number]> = {
  iso: [39, 30],
  top: [0, 89.999],
  front: [0, 0],
  side: [90, 0],
  mount: [0, -89.999],
}
export type ComparisonLayers = {
  local: boolean
  probe?: XYZ[]
  chunks: { mesh: MeshData; color: number; shift?: XYZ; selectable?: boolean; instance?: string }[]
  outlines: MeshData[]
  outlineShift?: XYZ
}
export type ContextBody = {
  low: XYZ
  high: XYZ
  color: number
  shaft?: boolean
  outline?: boolean
  regionOnly?: boolean
}
type HitMesh = Mesh<BufferGeometry, MeshStandardMaterial>
const rad = Math.PI / 180
const grey = 0xb8c7da
const blue = 0x599afb
const hover = 0x8dbdfb

// A soft contact cue from the mounting footprint, shown only from above.
// It is outside the selection set and never enters checks, exports or section data.
function footprint(width: number, depth: number) {
  const image = document.createElement('canvas')
  const scale = 5
  image.width = (width + 24) * scale
  image.height = (depth + 24) * scale
  const ctx = image.getContext('2d')!
  ctx.fillStyle = '#193044'
  ctx.filter = 'blur(17px)'
  ctx.globalAlpha = 0.24
  ctx.fillRect(51, 55, width * scale, depth * scale)
  ctx.filter = 'blur(4px)'
  ctx.globalAlpha = 0.24
  ctx.fillRect(58, 60, width * scale, depth * scale)
  const body = new Mesh(
    new PlaneGeometry(width + 24, depth + 24),
    new MeshBasicMaterial({
      map: new CanvasTexture(image),
      depthWrite: false,
      transparent: true,
    })
  )
  body.rotation.x = Math.PI
  body.renderOrder = -1
  return body
}

// Controlled L-section only. Shade the internal corner and bore walls in local
// millimetres. Thickness comes from the independently measured model.
function studio(material: MeshStandardMaterial, thickness: number, bore: boolean) {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.foot = { value: thickness }
    shader.uniforms.bore = { value: bore ? 1 : 0 }
    shader.vertexShader =
      'varying vec3 localPoint;\n' +
      shader.vertexShader.replace(
        '#include <begin_vertex>',
        '#include <begin_vertex>\nlocalPoint=position;'
      )
    shader.fragmentShader =
      'varying vec3 localPoint; uniform float foot; uniform float bore;\n' +
      shader.fragmentShader.replace(
        '#include <opaque_fragment>',
        [
          'float span=length(localPoint.xz-vec2(6.,-foot));',
          'float occlusion=1.-.55*exp(-span*.27);',
          'float falloff=.82+.28*smoothstep(-60.,0.,localPoint.y);',
          'float wall=clamp(1.+localPoint.z/foot,0.,1.);',
          'float shade=mix(occlusion,.20+.34*pow(1.-wall,3.)+.12*pow(wall,2.),bore);',
          'outgoingLight*=falloff*shade;',
          '#include <opaque_fragment>',
        ].join('\n')
      )
  }
}

export class CADScene {
  private renderer: WebGLRenderer | null = null
  private scene = new Scene()
  private camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 2000)
  private ray = new Raycaster()
  private meshes: HitMesh[] = []
  private lines: Line[] = []
  private ground: ReturnType<typeof footprint>[] = []
  private outlines: LineSegments<EdgesGeometry, LineBasicMaterial>[] = []
  private chosen?: Selection
  private hovered?: HitMesh
  private dual = false
  private support = false
  private neighbor?: Vector3[]
  private trajectory?: Vector3[]
  private probe?: Vector3[]
  private reveal?: Vector3[][]
  private keyLight = new DirectionalLight(0xfffcf4, 3.4)
  private fillLight = new DirectionalLight(0xd7ebff, 2.45)
  private extent = 92
  private fixture?: Fixture
  private parts: Instances = {}
  private edges = true
  private canvas: HTMLCanvasElement
  private frame = 0
  private abort = new AbortController()
  private resize: ResizeObserver
  private drag?: { x: number; y: number; sx: number; sy: number; pan: boolean }
  private width = 1
  private height = 1
  private scale = 1
  panMode = false
  pose = { ...iso, pan: [0, 0] as Point }
  // Keep room below the model for the prompt while letting the camera occupy
  // the full viewport. Pointer zoom and drawing must use the same origin.
  private get lift() {
    return Math.max(16, Math.min(40, (this.height - 300) * 0.1))
  }
  constructor(
    private host: HTMLDivElement,
    private update: (v: Pose) => void,
    private select: (s: Selection) => void,
    private hint: (s: Face | null) => void
  ) {
    this.canvas = document.createElement('canvas')
    this.canvas.setAttribute('aria-hidden', 'true')
    this.host.append(this.canvas)
    this.createRenderer()
    const ambient = new AmbientLight(0xe4edff, 1.03)
    const sun = this.keyLight
    sun.position.set(2, 1, -6)
    const rim = this.fillLight
    rim.position.set(-2, -5, -1)
    const side = new DirectionalLight(0xffffff, 1.55)
    side.position.set(4, -2, 4)
    this.scene.add(ambient, sun, rim, side)
    const opts = { signal: this.abort.signal }
    this.host.addEventListener('pointerdown', this.down, opts)
    this.host.addEventListener('pointermove', this.move, opts)
    this.host.addEventListener('pointerup', this.up, opts)
    this.host.addEventListener('pointerleave', this.leave, opts)
    this.host.addEventListener('pointercancel', this.cancel, opts)
    this.host.addEventListener('contextmenu', (e) => e.preventDefault(), opts)
    this.host.addEventListener('wheel', this.wheel, { ...opts, passive: false })
    this.resize = new ResizeObserver(this.fit)
    this.resize.observe(this.host)
    this.fit()
  }
  private createRenderer() {
    const gpu = !new URLSearchParams(location.search).has('cpu')
    try {
      const gl = gpu ? this.canvas.getContext('webgl2', { antialias: true, alpha: true }) : null
      if (gl) {
        this.renderer = new WebGLRenderer({
          canvas: this.canvas,
          context: gl,
          antialias: true,
          alpha: true,
        })
        this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
        this.canvas.addEventListener('webglcontextlost', () => this.fallback(), {
          signal: this.abort.signal,
        })
      }
    } catch {
      this.fallback()
    }
  }
  private fallback() {
    this.renderer?.dispose()
    this.renderer = null
    const next = document.createElement('canvas')
    this.canvas.replaceWith(next)
    this.canvas = next
    this.fit()
  }
  private fit = () => {
    const w = (this.width = Math.max(1, this.host.clientWidth)),
      h = (this.height = Math.max(1, this.host.clientHeight))
    if (this.renderer) this.renderer.setSize(w, h)
    else {
      const ratio = Math.min(1.45, devicePixelRatio, Math.sqrt(2200000 / (w * h)))
      this.canvas.width = Math.ceil(w * ratio)
      this.canvas.height = Math.ceil(h * ratio)
    }
    this.schedule()
  }
  private clear() {
    this.reveal = undefined
    this.probe = undefined
    this.clearOutline()
    for (const item of this.ground) {
      this.scene.remove(item)
      item.geometry.dispose()
      item.material.map?.dispose()
      item.material.dispose()
    }
    this.ground = []
    for (const o of [...this.meshes, ...this.lines]) {
      this.scene.remove(o)
      o.geometry.dispose()
      if (!Array.isArray(o.material)) o.material.dispose()
    }
    this.meshes = []
    this.lines = []
    this.hovered = undefined
  }
  private clearOutline() {
    for (const line of this.outlines) {
      this.scene.remove(line)
      line.geometry.dispose()
      line.material.dispose()
    }
    this.outlines = []
  }
  dispose() {
    this.abort.abort()
    this.resize.disconnect()
    cancelAnimationFrame(this.frame)
    this.clear()
    this.renderer?.dispose()
    this.canvas.remove()
  }
  private offset(slot: Slot) {
    const origin = new Vector3(-20, 30, this.fixture ? 46 : 13)
    if (slot === 'right' && this.fixture) origin.z -= this.fixture.travel
    return origin.add(new Vector3(...(this.parts[slot]?.translation ?? [0, 0, 0])))
  }
  load(instances: Instances, fixture?: Fixture) {
    this.clear()
    this.support = false
    this.neighbor = undefined
    this.trajectory = undefined
    this.keyLight.position.set(2, 1, -6)
    this.fillLight.position.set(-2, -5, -1)
    this.fixture = fixture
    this.parts = instances
    this.dual = slotsOf(instances).length > 1
    for (const slot of slotsOf(instances)) {
      const data = instances[slot]!.mesh
      const offset = this.offset(slot)
      const { bounds, samples } = instances[slot]!.report
      const contact = footprint(bounds[3] - bounds[0], bounds[4] - bounds[1])
      contact.position.set(0, offset.y - 30, offset.z + 0.1)
      this.ground.push(contact)
      if (!fixture || slot === 'left' || !fixture.travel) this.scene.add(contact)
      this.addPart(data, offset, slot, samples[0])
    }
    this.addFixture(fixture)
    this.scene.updateMatrixWorld(true)
    this.style()
  }
  private addPart(
    data: MeshData,
    offset: Vector3,
    slot: Slot,
    foot?: number,
    headColor?: number,
    component?: 'stopGuide' | 'stopPin' | 'revision',
    highlight = false,
    instance?: string
  ) {
    for (const face of data.faces) {
      const g = new BufferGeometry()
      g.setAttribute('position', new Float32BufferAttribute(face.positions, 3))
      g.setIndex(face.indices)
      g.computeVertexNormals()
      const mat = new MeshStandardMaterial({
        color: grey,
        roughness: 0.42,
        metalness: 0.16,
        side: DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      })
      if (foot !== undefined) studio(mat, foot, face.role === 'hole1' || face.role === 'hole2')
      const mesh = new Mesh(g, mat)
      mesh.position.copy(offset)
      mesh.userData = {
        slot,
        face: component ?? (headColor ? 'head' : face.role),
        index: face.id,
        ...(instance ? { instance } : {}),
        headColor: highlight ? 0xeb7451 : headColor,
      }
      this.scene.add(mesh)
      this.meshes.push(mesh)
    }
    for (const edge of data.edges) {
      const g = new BufferGeometry().setFromPoints(edge.map((p) => new Vector3(...p)))
      const l = new Line(g, new LineBasicMaterial({ color: 0x405469, transparent: true, opacity: 0.72 }))
      l.position.copy(offset)
      l.visible = this.edges
      this.scene.add(l)
      this.lines.push(l)
    }
  }
  loadSupport(
    mesh: MeshData,
    translation: XYZ,
    bodies: ContextBody[],
    range: 'part' | 'installed' | 'travel',
    head?: {
      mesh: MeshData
      blocked: boolean
      bounds?: number[]
      seatBlocked?: boolean
      reveal?: boolean
      layers?: ComparisonLayers
    },
    trajectory?: XYZ[],
    stop?: { mesh: MeshData; origin: XYZ; color: number; component: 'stopPin' | 'stopGuide' }[]
  ) {
    this.clear()
    this.support = true
    this.neighbor = undefined
    this.keyLight.position.set(-3, -1, 6)
    this.fillLight.position.set(-4, -5, -2)
    this.fixture = undefined
    this.parts = {}
    this.dual = false
    const z = { part: 43, installed: 57, travel: 80 }[range]
    this.extent = { part: 80, installed: 128, travel: 163 }[range]
    if (head?.bounds) {
      const box = head.bounds
      const radii = [0, 1, 2].map((i) => {
        const center = i === 2 ? z : 0
        return Math.max(Math.abs(box[i] - center), Math.abs(box[i + 3] - center))
      })
      this.extent = Math.max(this.extent, 2.15 * Math.hypot(...radii))
    }
    const center = new Vector3(0, 0, -z)
    const layers = head?.layers
    if (layers?.local && head?.bounds) {
      const b = head.bounds
      center.set(-(b[0] + b[3]) / 2, -(b[1] + b[4]) / 2, -(b[2] + b[5]) / 2)
      this.extent = Math.max(4, Math.hypot(b[3] - b[0], b[4] - b[1], b[5] - b[2]) * 1.22)
      bodies = []
      stop = undefined
      trajectory = undefined
    }
    if (layers) {
      this.probe = layers.probe?.map((p) => new Vector3(...p).add(center))
      for (const chunk of layers.chunks)
        this.addPart(
          chunk.mesh,
          chunk.shift ? center.clone().add(new Vector3(...chunk.shift)) : center,
          'single',
          undefined,
          chunk.color,
          chunk.selectable ? undefined : 'revision',
          false,
          chunk.instance
        )
      if (layers.outlines.length) {
        const origin = layers.outlineShift
          ? center.clone().add(new Vector3(...layers.outlineShift))
          : center
        this.reveal = layers.outlines.flatMap((data) =>
          data.edges.map((edge) => edge.map((p) => new Vector3(...p).add(origin)))
        )
      }
    }
    this.trajectory = trajectory?.map((p) => new Vector3(...p).add(center))
    if (head?.reveal)
      this.reveal = head.mesh.edges.map((edge) => edge.map((p) => new Vector3(...p).add(center)))
    if (!layers?.local)
      this.addPart(
        mesh,
        new Vector3(...translation).add(center),
        'single',
        undefined,
        undefined,
        undefined,
        head?.seatBlocked
      )
    if (head && !layers)
      this.addPart(head.mesh, center, 'single', undefined, head.blocked ? 0xe74b25 : 0xd59a54)
    for (const piece of stop ?? []) {
      this.addPart(
        piece.mesh,
        new Vector3(...piece.origin).add(center),
        'single',
        undefined,
        piece.color,
        piece.component
      )
    }
    for (const body of bodies) {
      if (body.outline) {
        const { low, high } = body
        this.neighbor = Array.from({ length: 8 }, (_, i) =>
          new Vector3(i & 1 ? high[0] : low[0], i & 2 ? high[1] : low[1], i & 4 ? high[2] : low[2]).add(
            center
          )
        )
      }
      if (body.regionOnly) continue
      const p = new Vector3(...body.low),
        q = new Vector3(...body.high)
      const size = q.clone().sub(p)
      const geometry = body.shaft
        ? new CylinderGeometry(size.x / 2, size.x / 2, size.y, 96)
        : new BoxGeometry(size.x, size.y, size.z)
      const m = new Mesh(
        geometry,
        new MeshStandardMaterial({ color: body.color, roughness: 0.52, metalness: 0.14 })
      )
      m.position.copy(p.add(q).multiplyScalar(0.5).add(center))
      m.userData = { obstacle: true, shaftOrigin: body.shaft ? m.position.clone() : undefined }
      this.meshes.push(m)
      this.scene.add(m)
    }
    this.scene.updateMatrixWorld(true)
    this.style()
  }
  moveShaft(dy: number, dz: number, blocked: boolean) {
    if (!this.trajectory) return
    const shaft = this.meshes.find((m) => m.userData.shaftOrigin)
    if (!shaft) return
    const delta = new Vector3(0, dy, dz)
    shaft.position.copy(shaft.userData.shaftOrigin).add(delta)
    shaft.material.color.setHex(blocked ? 0xeb7451 : 0x6694c9)
    this.trajectory[this.trajectory.length - 1].copy(this.trajectory[0]).add(delta)
    let refresh = false
    const color = blocked ? 0xe74b25 : 0xd59a54
    for (const m of this.meshes) {
      if (m.userData.face === 'head' && m.userData.headColor !== color) {
        m.userData.headColor = color
        refresh = true
      }
    }
    shaft.updateMatrixWorld(true)
    if (refresh) this.style()
    else this.schedule()
  }
  private addFixture(fixture?: Fixture) {
    if (fixture) {
      const lower = new Vector3(...fixture.low),
        upper = new Vector3(...fixture.high)
      const extent = upper.clone().sub(lower)
      const block = new Mesh(
        fixture.pin
          ? new CylinderGeometry(extent.x / 2, extent.x / 2, extent.z, 72).rotateX(Math.PI / 2)
          : new BoxGeometry(extent.x, extent.y, extent.z),
        new MeshStandardMaterial({
          color: fixture.interference ? 0xe6462a : 0xe8a343,
          roughness: 0.6,
          metalness: 0.06,
        })
      )
      block.position.copy(lower.add(upper).multiplyScalar(0.5)).add(new Vector3(-20, 30, 46))
      block.userData = { obstacle: true }
      this.meshes.push(block)
      this.scene.add(block)
    }
  }
  setSelection(selection: Selection) {
    this.chosen = selection
    this.style()
  }
  setEdges(visible: boolean) {
    this.edges = visible
    this.lines.forEach((l) => (l.visible = visible))
    this.schedule()
  }
  private style() {
    this.clearOutline()
    for (const mesh of this.meshes) {
      if (mesh.userData.obstacle) continue
      const { slot, face, index } = mesh.userData
      const active = slot === this.chosen?.slot
      const selected =
        active &&
        face === this.chosen?.face &&
        (this.chosen?.index === undefined || this.chosen?.index === index)
      const shade = selected
        ? blue
        : mesh === this.hovered
          ? hover
          : this.dual && !active
            ? 0xd0d7de
            : mesh.userData.headColor
              ? mesh.userData.headColor
              : face === 'slope'
                ? 0x91b4de
                : grey
      mesh.material.color.copy(new Color(shade))
      mesh.material.emissive.setHex(selected ? 0x0b2143 : 0)
      if (selected) {
        const materials = [
          new LineDashedMaterial({
            color: 0x155aca,
            transparent: true,
            opacity: 0.46,
            depthTest: false,
            depthWrite: false,
            dashSize: 0.8,
            gapSize: 0.58,
          }),
          new LineBasicMaterial({ color: 0x1256c8, transparent: true, opacity: 1, depthTest: true }),
        ]
        for (const [i, material] of materials.entries()) {
          const line = new LineSegments(new EdgesGeometry(mesh.geometry, 32), material)
          line.position.copy(mesh.position)
          line.renderOrder = 2 + i
          if (i === 0) line.computeLineDistances()
          this.outlines.push(line)
          this.scene.add(line)
        }
      }
    }
    this.schedule()
  }
  aim(view: View) {
    const [angle, pitch] = views[view]
    this.pose = { angle, pitch, zoom: 1, pan: [0, 0] }
    this.schedule()
  }
  fitView() {
    this.pose.zoom = 1
    this.pose.pan = [0, 0]
    this.schedule()
  }
  rotate(x: number, y: number) {
    this.pose.angle = (this.pose.angle + x) % 360
    this.pose.pitch = Math.max(-89.999, Math.min(89.999, this.pose.pitch + y))
    this.schedule()
  }
  zoom(factor: number, at: Point = [0, 0]) {
    const p = this.pose,
      next = Math.max(0.35, Math.min(5, p.zoom * factor))
    const ratio = next / p.zoom
    p.pan = [at[0] + (p.pan[0] - at[0]) * ratio, at[1] + (p.pan[1] - at[1]) * ratio]
    p.zoom = next
    this.schedule()
  }
  private wheel = (e: WheelEvent) => {
    e.preventDefault()
    const r = this.host.getBoundingClientRect()
    this.zoom(Math.exp(-Math.min(220, Math.max(-220, e.deltaY)) * 0.0014), [
      e.clientX - r.left - r.width / 2,
      e.clientY - r.top - r.height / 2 + this.lift,
    ])
  }
  private down = (e: PointerEvent) => {
    if (!e.isPrimary) return
    this.host.setPointerCapture(e.pointerId)
    this.drag = {
      x: e.clientX,
      y: e.clientY,
      sx: e.clientX,
      sy: e.clientY,
      pan: e.button !== 0 || this.panMode || e.shiftKey,
    }
  }
  private hit(e: PointerEvent) {
    const r = this.host.getBoundingClientRect()
    this.ray.setFromCamera(
      new Vector2(((e.clientX - r.left) * 2) / r.width - 1, 1 - ((e.clientY - r.top) * 2) / r.height),
      this.camera
    )
    const object = this.ray.intersectObjects(this.meshes, false)[0]?.object
    return object?.userData.obstacle || object?.userData.face === 'revision'
      ? undefined
      : (object as HitMesh | undefined)
  }
  private move = (e: PointerEvent) => {
    const d = this.drag
    if (d) {
      const dx = e.clientX - d.x,
        dy = e.clientY - d.y
      d.x = e.clientX
      d.y = e.clientY
      if (d.pan) {
        this.pose.pan[0] += dx
        this.pose.pan[1] += dy
        this.schedule()
      } else this.rotate(-dx * 0.4, dy * 0.36)
      return
    }
    const next = this.hit(e)
    if (next !== this.hovered) {
      this.hovered = next
      this.hint(next?.userData.face ?? null)
      this.style()
    }
  }
  private up = (e: PointerEvent) => {
    if (!e.isPrimary) return
    const d = this.drag
    this.drag = undefined
    if (d && !d.pan && Math.hypot(d.sx - e.clientX, d.sy - e.clientY) < 5) {
      const obj = this.hit(e)
      if (obj) this.select({ ...obj.userData } as Selection)
    }
  }
  private cancel = () => {
    this.drag = undefined
  }
  private leave = () => {
    this.hovered = undefined
    this.hint(null)
    this.style()
  }
  private schedule() {
    if (!this.frame) this.frame = requestAnimationFrame(this.paint)
  }
  private paint = () => {
    this.frame = 0
    const p = this.pose,
      a = p.angle * rad,
      b = p.pitch * rad
    const w = this.width,
      h = this.height
    this.scale =
      Math.min(
        w / (this.dual ? 184 : 107),
        Math.max(1, h - 64 - 2 * this.lift) / (this.fixture ? 174 : this.dual ? 148 : 88)
      ) * p.zoom
    if (this.support)
      this.scale =
        Math.min(w / (this.extent + 12), Math.max(1, h - 90 - 2 * this.lift) / this.extent) * p.zoom
    const cam = this.camera,
      scale = this.scale
    cam.left = (-w / 2 - p.pan[0]) / scale
    cam.right = (w / 2 - p.pan[0]) / scale
    cam.top = (h / 2 + p.pan[1] - this.lift) / scale
    cam.bottom = (-h / 2 + p.pan[1] - this.lift) / scale
    const radius = Math.max(300, this.extent)
    cam.far = Math.max(2000, radius * 3)
    cam.position.set(
      Math.cos(a) * Math.cos(b) * radius,
      Math.sin(a) * Math.cos(b) * (this.support ? -radius : radius),
      -Math.sin(b) * (this.support ? -radius : radius)
    )
    cam.up.set(0, 0, this.support ? 1 : -1)
    cam.lookAt(0, 0, 0)
    cam.updateProjectionMatrix()
    cam.updateMatrixWorld(true)
    if (this.renderer) this.renderer.render(this.scene, cam)
    else paintSoftware(this.canvas, cam, this.meshes, this.edges)
    const screen = (pt: Vector3): Point => {
      const pos = pt.project(cam)
      return [((pos.x + 1) * w) / 2, ((1 - pos.y) * h) / 2]
    }
    const center = screen(new Vector3())
    const axes = [
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, 1],
    ].map((v) => {
      const pt = screen(new Vector3(...v))
      return [(pt[0] - center[0]) / scale, (pt[1] - center[1]) / scale] as Point
    })
    const slot = this.chosen?.slot ?? 'single'
    const base = this.offset(slot)
    const t = this.parts[slot]?.report.samples[0] ?? 6
    this.update({
      ...p,
      viewport: [w, h],
      center,
      axes,
      neighbor: this.neighbor?.map((point) => screen(point.clone())),
      probe: this.probe?.map((p) => screen(p.clone())),
      trajectory: this.trajectory?.map((point) => screen(point.clone())),
      reveal: this.reveal
        ?.map(
          (edge) =>
            'M' +
            edge
              .map((p) =>
                screen(p.clone())
                  .map((n) => n.toFixed(1))
                  .join(',')
              )
              .join('L')
        )
        .join(''),
      cpu: !this.renderer,
      thickness: screen(new Vector3(40, -42, -t / 2).add(base)),
      bore: screen(new Vector3(25, -11, -t).add(base)),
    })
  }
}
