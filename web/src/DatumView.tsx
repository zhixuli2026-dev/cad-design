import { useEffect, useLayoutEffect, useRef, useState, useMemo } from 'react'
import { Minus, Plus, RotateCcw, RefreshCw } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import type { MeshData } from './model'
import {
  display,
  lastMatrix,
  vertexShift,
  type Comparison,
  type Plane,
  fmt,
  name,
  selectable,
  toMatrix,
  type Catalog,
  type Position,
  type Proposal,
  type Scan,
} from './datumData'

function Normal({ pose, planes, id }: { pose: Pose; planes: Plane[]; id: number }) {
  const i = planes.findIndex((f) => f.id === id)
  const point = pose.probe?.[i]
  if (!point) return null
  const [x, y] = point
  const [dx, dy] = [0, 1].map((k) => planes[i].n.reduce((s, v, j) => s + v * pose.axes[j][k], 0))
  const len = Math.hypot(dx, dy)
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI
  return (
    <svg className="pr-probe dt-normal" aria-hidden="true" viewBox={'0 0 ' + pose.viewport.join(' ')}>
      <g
        transform={'translate(' + x + ' ' + y + ') rotate(' + angle + ')'}
        stroke="#884312"
        fill="#ffd082"
      >
        {len > 0.025 && (
          <>
            <path d="M0,0H29" stroke="#fff" strokeWidth="4.5" />
            <path d="M0,0H29" strokeWidth="2" />
            <path d="M25,-4L35,0L25,4Z" strokeWidth="1.5" />
          </>
        )}
        <circle r="3.7" strokeWidth="1.5" />
      </g>
    </svg>
  )
}
type Detail = {
  underside?: boolean
  planes?: Plane[]
  geometry: ComparisonLayers
  bounds: number[]
  title: string
  id?: number
  onPick?: (id: number) => void
  kind: 'part' | 'base' | 'assembly'
}
export function View({ geometry, bounds, title, id, onPick, kind, planes, underside }: Detail) {
  const host = useRef<HTMLDivElement>(null)
  const scene = useRef<CADScene | null>(null)
  const pick = useRef(onPick)
  const [pose, paint] = useState<Pose>()
  const [flipped, turn] = useState(false)
  useLayoutEffect(() => {
    pick.current = onPick
  }, [onPick])
  useLayoutEffect(() => {
    const c = new CADScene(
      host.current!,
      (p) => paint(p),
      (item) => {
        if (item.index != null) pick.current?.(item.index + 1)
      },
      () => {}
    )
    scene.current = c
    return () => {
      c.dispose()
      scene.current = null
    }
  }, [])
  const local = kind !== 'assembly'
  useLayoutEffect(() => {
    const s = scene.current!
    s.loadSupport(geometry.chunks[0].mesh, [0, 0, 0], [], 'installed', {
      mesh: geometry.chunks[0].mesh,
      blocked: false,
      bounds,
      layers: geometry,
    })
  }, [geometry, bounds])
  useEffect(() => {
    if (local)
      scene.current?.setSelection({ slot: 'single', face: 'head', index: id == null ? -1 : id - 1 })
  }, [local, id, geometry])
  function reset(other = false) {
    const s = scene.current!
    s.aim('front')
    const a = underside ? 67 : kind === 'part' ? -142 : kind === 'base' ? -35 : 50
    const b = underside ? -22 : kind === 'base' ? -27 : 26
    s.rotate(a + (other ? 180 : 0), other ? -b : b)
    s.zoom(underside ? 1.53 : local ? 1.47 : host.current!.clientWidth > 550 ? 1.83 : 1.46)
    turn(other)
  }
  useLayoutEffect(() => {
    reset()
  }, [kind])
  return (
    <div className={'dt-window dt-' + kind}>
      <div
        className="dt-canvas"
        ref={host}
        tabIndex={0}
        role="application"
        aria-label={title}
        onKeyDown={(e) => {
          const s = scene.current!
          const step = e.shiftKey ? 3 : 15
          if (e.key === 'ArrowLeft') s.rotate(-step, 0)
          else if (e.key === 'ArrowRight') s.rotate(step, 0)
          else if (e.key === 'ArrowUp') s.rotate(0, step)
          else if (e.key === 'ArrowDown') s.rotate(0, -step)
          else if (e.key === '0') reset()
          else return
          e.preventDefault()
        }}
      />
      {pose?.reveal && (
        <svg className="pr-probe" aria-hidden="true" viewBox={'0 0 ' + pose.viewport.join(' ')}>
          <path d={pose.reveal} stroke="#995066" strokeWidth="1.4" strokeDasharray="4 3" fill="none" />
        </svg>
      )}
      {pose && planes && id != null && <Normal planes={planes} pose={pose} id={id} />}
      <strong className="dt-name">{title}</strong>
      <div className="dt-tools">
        <button
          type="button"
          title={title + '背面'}
          aria-label={title + '背面'}
          onClick={() => reset(!flipped)}
        >
          <RefreshCw size={15} />
        </button>
        <button
          title={title + '放大'}
          aria-label={title + '放大'}
          onClick={() => scene.current?.zoom(1.24)}
        >
          <Plus size={15} />
        </button>
        <button
          title={title + '缩小'}
          aria-label={title + '缩小'}
          onClick={() => scene.current?.zoom(0.8)}
        >
          <Minus size={15} />
        </button>
        <button title={title + '复位'} aria-label={title + '复位'} onClick={() => reset()}>
          <RotateCcw size={15} />
        </button>
      </div>
      {!local && <span className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</span>}
    </div>
  )
}

type PickProps = {
  mesh: MeshData
  info: Catalog
  part?: boolean
  value?: number
  set: (id: number) => void
  warn: (msg: string) => void
}
export function Pick({ mesh, info, part, value, set, warn }: PickProps) {
  const label = part ? '来件基准' : '基座基准'
  const valid = useMemo(() => selectable(mesh, info), [mesh, info])
  const layers = useMemo<ComparisonLayers>(
    () => ({
      local: true,
      chunks: [{ mesh, color: part ? 0x218b86 : 0x8ca6c9, selectable: valid }],
      outlines: [],
      probe: info.planes.map((f) => f.center),
    }),
    [part, mesh, valid, info]
  )
  function select(id: number) {
    if (!info.planes.some((f) => f.id === id)) {
      warn('只支持平面，请避开孔壁或改选下拉列表。')
      return
    }
    set(id)
    warn('')
  }
  return (
    <section className="dt-pick">
      <View
        kind={part ? 'part' : 'base'}
        geometry={layers}
        bounds={info.bounds}
        title={part ? '来件 · 局部系' : '基座 · 总装系'}
        onPick={select}
        planes={info.planes}
        id={valid ? value : undefined}
      />
      <div>
        {!valid && <span role="alert">面序不一致，请重新打开。</span>}
        <select
          aria-label={label}
          value={value ?? ''}
          onChange={(e) => select(+e.target.value)}
          disabled={!valid}
        >
          <option value="" disabled>
            {label} · 点选平面
          </option>
          {info.planes.map((p) => (
            <option value={p.id} key={p.id}>
              {name(part ? 'P' : 'B', p)}
            </option>
          ))}
        </select>
      </div>
    </section>
  )
}

export function Assembly({
  scan,
  base,
  seed,
  proposal,
  prior,
  previous,
  show,
}: {
  scan: Scan
  base: MeshData
  seed: Position
  proposal?: Proposal
  prior: Comparison
  previous?: Position
  show: (v: Comparison) => void
}) {
  const initial = useMemo(() => display(scan.mesh, toMatrix(seed)), [seed, scan])
  const placed = useMemo(
    () => (proposal ? display(scan.mesh, proposal.matrix) : initial),
    [scan, proposal, initial]
  )
  const good = proposal && proposal.state !== 'conflict'
  const old = useMemo(() => {
    const h = scan.history
    if (previous && h?.options.length === 1 && h.previous === previous.sha256)
      return display(scan.mesh, lastMatrix(previous, h.options[0].matrix))
  }, [previous, scan])
  const shift = useMemo(() => old && vertexShift(old, placed), [old, placed])
  const last = prior === 'old' && old && previous
  const viewing = !!prior || !good
  const model = last ? old : viewing ? initial : placed
  const layers = useMemo<ComparisonLayers>(
    () => ({
      local: true,
      chunks: [
        { mesh: base, color: 0x94acc9 },
        { mesh: model, color: last ? 0x735c9d : viewing ? 0xae4962 : 0x12877b },
      ],
      outlines: viewing ? [] : [initial],
    }),
    [initial, model, base, viewing, last]
  )
  const bounds = useMemo(() => {
    const h = scan.fixed.bounds.slice()
    for (const mesh of [initial, placed, old]) {
      if (!mesh) continue
      for (const f of mesh.faces) {
        f.positions.forEach((x, i) => {
          const k = i % 3
          h[k] = Math.min(h[k], x)
          h[k + 3] = Math.max(h[k + 3], x)
        })
      }
    }
    return h
  }, [scan, initial, placed, old])
  const p = last || (viewing ? seed : proposal.pose)
  return (
    <section className="dt-compare">
      <View title="装配位置" kind="assembly" geometry={layers} bounds={bounds} />
      <div className="dt-coord">
        <div className="pr-options">
          <button aria-pressed={viewing && !last} onClick={() => show('initial')}>
            原输入
          </button>
          {old && (
            <button aria-pressed={!!last} onClick={() => show('old')}>
              上次确认
            </button>
          )}
          <button aria-pressed={!viewing} disabled={!good} onClick={() => show(false)}>
            试摆
          </button>
        </div>
        <span>
          {last ? '旧局部系 → 总装系　' : ''}XYZ　{[p.x, p.y, p.z].map(fmt).join(' / ')} mm
        </span>
        <span>旋转　{[p.rx, p.ry, p.rz].map(fmt).join(' / ')}°</span>
        {!viewing && shift != null && (
          <span className="dt-shift">
            与上次确认相比，显示顶点最大偏差 {shift > 0 && shift < 0.00005 ? '＜0.00005' : fmt(shift)} mm
          </span>
        )}
      </div>
    </section>
  )
}
