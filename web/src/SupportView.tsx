import { useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Box, Eye, EyeOff, Hand, Minus, Plus, RotateCcw, ScanLine } from 'lucide-react'
import { SightPath } from './Sight'
import type { Shot } from './Sight'
import { CADScene } from './scene'
import type { ContextBody, Pose, ComparisonLayers } from './scene'
import type { Selection, MeshData, XYZ, Relation } from './model'
import { adjustFold } from './AxialPanel'
import type { AxialPose } from './AxialPanel'
import type { StopPose } from './StopPanel'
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
  axial,
  axialTarget,
  incoming,
  stop,
  seated,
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
  axial?: AxialPose
  axialTarget?: number
  incoming?: {
    mesh: MeshData
    bounds: number[]
    hardware?: StopPose['r'] | null
    released: boolean
    conflict: string
    shot?: Shot
    replacementBase?: boolean
    probeLabel?: string
    layers?: ComparisonLayers
    reveal: boolean
  }
  stop?: StopPose
  seated?: boolean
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
  function contactView() {
    scene.current?.aim('front')
    scene.current?.rotate(180, 0)
    scene.current?.zoom(1.15)
  }
  useLayoutEffect(() => {
    if (seated) contactView()
  }, [seated])
  useLayoutEffect(() => {
    const { study, diameter } = part.report
    const context: ContextBody[] = []
    const add = ([low, high]: Envelope, color: number, outline = false) =>
      context.push({ low, high, color, outline })
    const collision = incoming
      ? incoming.conflict === 'site-shaft'
      : seated
        ? false
        : axial
          ? axial.gap <= 0
          : trajectory
            ? false
            : boundary.configs[diameter].shaft[sample ?? 0].status !== 'separate'
    if (installed || sample !== null) {
      const { base, obstacle: neighbor } = study.envelopes
      if (!incoming?.replacementBase) add(base, incoming?.conflict === 'site-base' ? 0xeb7451 : 0x91a3b8)
      const row = study.samples[sample ?? 0]
      const z = stop ? study.shaftZ + stop.dz : axial ? 92 : study.shaftZ + (trajectory ? 0 : row.lift)
      const r = diameter / 2,
        l = study.shaftLength / 2
      const blocked = stop
        ? stop.risk
        : collision || (sample !== null && obstacle && row.obstacle.status === 'interference')
      context.push({
        low: [-r, axial ? axial.endY - axial.length : (stop?.dy ?? 0) - l, z - r],
        high: [r, axial ? axial.endY : (stop?.dy ?? 0) + l, z + r],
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
      sample !== null || installed
        ? incoming
          ? {
              mesh: incoming.mesh,
              bounds: incoming.bounds,
              blocked: !!incoming.conflict,
              seatBlocked: incoming.conflict === 'site-seat',
              reveal: incoming.reveal && !incoming.layers,
              layers: incoming.layers,
            }
          : { mesh: axial ? adjustFold(boundary.mesh, axial.foldY) : boundary.mesh, blocked: collision }
        : undefined,
      stop && stop.dz <= 10
        ? [
            [0, stop.r.contactY + stop.dy, stop.r.axis],
            [0, stop.r.contactY + stop.slide, stop.r.axis],
          ]
        : axial
          ? [
              [14, axial.endY, 92],
              [14, axial.foldY, 92],
            ]
          : trajectory &&
            [...trajectory, trajectory[0]].map(
              ([dy, dz]): XYZ => [0, dy - study.shaftLength / 2, study.shaftZ + dz]
            ),
      incoming?.hardware
        ? [
            {
              component: 'stopGuide',
              mesh: incoming.hardware.meshes.guide,
              origin: incoming.hardware.parts.guide.translation,
              color: incoming.conflict === 'site-guide' ? 0xeb7451 : 0x4b938c,
            },
            {
              component: 'stopPin',
              mesh: incoming.hardware.meshes.pin,
              origin: [
                0,
                incoming.hardware.contactY + (incoming.released ? incoming.hardware.spec.stroke : 0),
                incoming.hardware.axis,
              ],
              color: ['site-pin', 'site-retracted'].includes(incoming.conflict) ? 0xeb7451 : 0x2a6b79,
            },
          ]
        : stop
          ? [
              {
                component: 'stopGuide',
                mesh: stop.r.meshes.guide,
                origin: stop.r.parts.guide.translation,
                color: stop.r.mount.ok ? 0x4b938c : 0xd65b41,
              },
              {
                component: 'stopPin',
                mesh: stop.r.meshes.pin,
                origin: [0, stop.r.contactY + stop.slide, stop.r.axis],
                color: stop.risk ? 0xce4e29 : 0x2a6b79,
              },
            ]
          : undefined
    )
  }, [
    part,
    boundary,
    installed,
    sample,
    obstacle,
    delta,
    trajectory,
    axial,
    seated,
    incoming,
    stop?.r,
    stop?.dy,
    stop?.dz,
    stop?.slide,
    stop?.risk,
  ])
  useLayoutEffect(() => {
    if (motion) scene.current?.moveShaft(motion.position[0], motion.position[1], motion.blocked)
  }, [motion, part, boundary, installed, sample, obstacle, delta, incoming])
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
        {seated && (
          <button className="seat-visibility" onClick={contactView}>
            看销端
          </button>
        )}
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
      {seated && stop && stop.dz <= 10 && pose?.trajectory?.length === 2 && (
        <AxialDimension
          a={pose.trajectory[0]}
          b={pose.trajectory[1]}
          value={stop.slide - stop.dy}
          nose
          danger={stop.risk}
          rubbing={stop.label === '首抬' || stop.label === '落座' || stop.label === '回中'}
        />
      )}
      {axial && pose?.trajectory?.length === 2 && (
        <AxialDimension
          a={pose.trajectory[0]}
          b={pose.trajectory[1]}
          value={axial.gap}
          danger={axialTarget != null && axial.gap < axialTarget}
        />
      )}
      {(incoming?.reveal || !!incoming?.layers?.outlines.length) && pose?.reveal && (
        <svg className="route-trace" aria-label="外来件全部棱边投影" fill="none" strokeLinejoin="round">
          <path d={pose.reveal} stroke="white" strokeWidth={3} opacity={0.87} />
          <path d={pose.reveal} stroke="#5b257d" strokeWidth={1.6} strokeDasharray="5 2" />
        </svg>
      )}
      {pose?.probe && incoming?.shot && <SightPath points={pose.probe} shot={incoming.shot} />}
      {pose?.probe && (pose.probe.length === 8 || pose.probe.length === 2) && !incoming?.shot && (
        <svg
          className="route-trace"
          aria-label={pose.probe.length === 2 ? (incoming?.probeLabel ?? '邻件最近点') : '两件交叠范围'}
          fill="none"
        >
          {pose.probe.map(([x, y], i, pts) => (
            <g key={i} stroke="#9e3151" strokeWidth={2}>
              {(pts.length === 2 ? [1] : [1, 2, 4])
                .filter((b) => !(i & b))
                .map((b) => (
                  <line key={b} x1={x} y1={y} x2={pts[i | b][0]} y2={pts[i | b][1]} />
                ))}
              {pts.length === 2 && <circle cx={x} cy={y} r={4} fill="white" />}
            </g>
          ))}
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
function AxialDimension({
  a,
  b,
  value,
  nose,
  danger,
  rubbing,
}: {
  a: [number, number]
  b: [number, number]
  value: number
  nose?: boolean
  danger?: boolean
  rubbing?: boolean
}) {
  const x = (a[0] + b[0]) / 2,
    y = Math.max(124, Math.min(a[1], b[1]) - 75)
  return (
    <svg className="ax-marker" aria-label={nose ? '轴端到销端的轴向间隙' : '轴端到折边的轴向间隙'}>
      {([a, b] as const).map(([u, v], i) => (
        <g key={i}>
          <line
            x1={u}
            y1={v}
            x2={x + (i ? 34 : -34)}
            y2={y}
            stroke={i ? '#9a5a0e' : '#155ac9'}
            strokeWidth={1.5}
          />
          <circle cx={u} cy={v} r={3.5} fill={i ? '#b4690e' : '#155ac9'} stroke="white" />
        </g>
      ))}
      <rect x={x - 69} y={y - 15} width={138} height={30} rx={6} fill="white" stroke="#b9cbe4" />
      <text
        x={x}
        y={y + 4}
        fill={danger || (!nose && value <= 0) ? '#a63812' : '#163f80'}
        textAnchor="middle"
      >
        {nose && value === 0
          ? danger && rubbing
            ? '端面滑擦'
            : '端面靠紧'
          : (!nose && danger ? '不足 · ' : '') + 'ΔY ' + Number(value.toFixed(4)) + ' mm'}
      </text>
    </svg>
  )
}
