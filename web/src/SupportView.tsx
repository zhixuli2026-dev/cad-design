import { useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Box, Eye, EyeOff, Hand, Minus, Plus, RotateCcw, ScanLine } from 'lucide-react'
import { CADScene } from './scene'
import type { ContextBody, Pose } from './scene'
import type { Selection, MeshData, XYZ, Relation } from './model'
import type { Motion } from './RoutePanel'
import type { Boundary, Region } from './BoundaryPanel'
import { Compass, Tool } from './Viewport'

type Envelope = [XYZ, XYZ]
export type Insert = {
  id: string
  translation: XYZ
  mesh: MeshData
  report: {
    diameter: 20 | 32
    angle: number
    height: number
    mountArea: number
    checks: Record<string, boolean>
    study: {
      shaftLength: number
      shaftZ: number
      envelopes: { base: Envelope; obstacle: Envelope }
      samples: { lift: number; seat: Relation; obstacle: Relation }[]
      changeover: { dy: number; dz: number; base: Relation }[]
    }
  }
}

export function SupportView({
  part,
  boundary,
  delta,
  selection,
  onSelect,
  onCpu,
  installed,
  onToggle,
  sample,
  obstacle,
  motion,
  children,
}: {
  part: Insert
  boundary: Boundary
  delta?: Region | null
  selection: Selection
  onSelect: (s: Selection) => void
  onCpu: (cpu: boolean) => void
  installed: boolean
  onToggle: () => void
  sample: number | null
  obstacle: boolean
  motion?: Motion
  children: ReactNode
}) {
  const trajectory = motion?.points
  const host = useRef<HTMLDivElement>(null)
  const scene = useRef<CADScene | null>(null)
  const [pose, setPose] = useState<Pose>()
  const [pan, setPan] = useState(false)
  useLayoutEffect(() => {
    const view = new CADScene(
      host.current!,
      (p) => {
        setPose(p)
        onCpu(p.cpu)
      },
      onSelect,
      () => {}
    )
    scene.current = view
    view.aim('iso')
    view.rotate(20, 3)
    return () => view.dispose()
  }, [onSelect, onCpu])
  useLayoutEffect(() => {
    const { study, diameter } = part.report
    const context: ContextBody[] = []
    const add = ([low, high]: Envelope, color: number, outline = false) =>
      context.push({ low, high, color, outline })
    const collision = trajectory
      ? false
      : boundary.configs[diameter].shaft[sample ?? 0].status !== 'separate'
    if (installed || sample !== null) {
      const { base, obstacle: neighbor } = study.envelopes
      add(base, 0x91a3b8)
      const row = study.samples[sample ?? 0]
      const z = study.shaftZ + (trajectory ? 0 : row.lift)
      const r = diameter / 2,
        l = study.shaftLength / 2
      const blocked =
        collision || (sample !== null && obstacle && row.obstacle.status === 'interference')
      context.push({
        low: [-r, -l, z - r],
        high: [r, l, z + r],
        shaft: true,
        color: blocked ? 0xeb7451 : 0x6694c9,
      })
      if (sample !== null && obstacle) add(neighbor, blocked ? 0xb93820 : 0xe5a96c, true)
    }
    if (delta)
      context.push({ low: delta.low, high: delta.high, color: 0, outline: true, regionOnly: true })
    scene.current?.loadSupport(
      part.mesh,
      part.translation,
      context,
      sample !== null ? 'travel' : installed ? 'installed' : 'part',
      sample !== null || installed ? { mesh: boundary.mesh, blocked: collision } : undefined,
      trajectory &&
        [...trajectory, trajectory[0]].map(
          ([dy, dz]): XYZ => [0, dy - study.shaftLength / 2, study.shaftZ + dz]
        )
    )
  }, [part, boundary, installed, sample, obstacle, delta, trajectory])
  useLayoutEffect(() => {
    if (motion) scene.current?.moveShaft(motion.position[0], motion.position[1], motion.blocked)
  }, [motion, part, boundary, installed, sample, obstacle, delta])
  useLayoutEffect(() => scene.current?.setSelection(selection), [selection])
  useLayoutEffect(() => {
    if (scene.current) scene.current.panMode = pan
  }, [pan])
  return (
    <div className="workspace seat-stage">
      <div
        className="model-view"
        ref={host}
        tabIndex={0}
        role="region"
        aria-label="三维支承座，拖动旋转，滚轮缩放"
        onKeyDown={(e) => {
          if (e.key === '0') scene.current?.aim('iso')
          if (e.key === 'ArrowLeft' || e.key === 'ArrowRight')
            scene.current?.rotate(e.key === 'ArrowLeft' ? -12 : 12, 0)
        }}
      />
      <div className="view-tools" role="toolbar" aria-label="支承座视图">
        <Tool title="复位到轴测视图" onClick={() => scene.current?.aim('iso')}>
          <RotateCcw />
        </Tool>
        <Tool title="沿轴线查看" onClick={() => scene.current?.aim('side')}>
          <ScanLine />
        </Tool>
        <Tool title="平移" active={pan} onClick={() => setPan(!pan)}>
          <Hand />
        </Tool>
        <i />
        <Tool title="缩小" onClick={() => scene.current?.zoom(0.86)}>
          <Minus />
        </Tool>
        <Tool title="放大" onClick={() => scene.current?.zoom(1.16)}>
          <Plus />
        </Tool>
        <i />
        {sample !== null ? (
          <button
            className="seat-visibility"
            onClick={() => {
              scene.current?.aim('iso')
              scene.current?.rotate(-104, -3)
            }}
            title="从折边一侧查看"
          >
            <Box size={16} />
            看背侧
          </button>
        ) : (
          <button className="seat-visibility" onClick={onToggle}>
            {installed ? <EyeOff size={16} /> : <Eye size={16} />}
            {installed ? '单看支承座' : '显示工位'}
          </button>
        )}
      </div>
      {pose && <Compass pose={pose} aim={(v) => scene.current?.aim(v)} />}
      {sample !== null && (obstacle || delta) && pose?.neighbor && (
        <svg className="seat-obstruction" aria-label={delta ? '折边变化区域' : '模拟邻件的总装投影轮廓'}>
          {pose.neighbor.map(([x, y], i) =>
            [1, 2, 4]
              .filter((bit) => !(i & bit))
              .map((bit) => {
                const [x2, y2] = pose.neighbor![i | bit]
                return <line key={i + '-' + bit} x1={x} x2={x2} y1={y} y2={y2} />
              })
          )}
        </svg>
      )}
      {motion && pose?.trajectory && (
        <svg className="route-trace" aria-label="取轴端面中心轨迹">
          {[
            ['#ffffff', 5],
            ['#1361ce', 2.2],
          ].map(([stroke, width]) => (
            <polyline
              key={stroke}
              points={pose
                .trajectory!.slice(0, -1)
                .map((p) => p.join(','))
                .join(' ')}
              fill="none"
              stroke={String(stroke)}
              strokeWidth={width}
              strokeLinejoin="round"
            />
          ))}
          {pose.trajectory.map(([x, y], i) => {
            const live = i === pose.trajectory!.length - 1
            return (
              <circle
                key={i}
                cx={x}
                cy={y}
                r={live ? 5 : 3}
                strokeWidth={2}
                stroke={live ? 'white' : '#1361ce'}
                fill={live ? (motion.blocked ? '#dd410f' : '#1361ce') : 'white'}
              />
            )
          })}
        </svg>
      )}
      {children}
    </div>
  )
}
