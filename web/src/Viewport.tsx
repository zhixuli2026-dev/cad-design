import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  Box,
  ChevronDown,
  Cuboid,
  Expand,
  Hand,
  Minus,
  MousePointer2,
  Plus,
  RotateCcw,
  Ruler,
  ScanLine,
} from 'lucide-react'
import type { ReactNode } from 'react'
import type { Instances, Selection, Face, Fixture } from './model'
import { faceNames, size } from './model'
import { CADScene, views as cameraAngles } from './scene'
import type { Pose, View, Point } from './scene'

export function Tool({
  title,
  active,
  onClick,
  disabled,
  children,
}: {
  title: string
  active?: boolean
  onClick: () => void
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <button
      className={'icon-btn' + (active ? ' active' : '')}
      type="button"
      title={title}
      aria-label={title}
      aria-pressed={active}
      onClick={onClick}
      disabled={disabled}
    >
      {children}
    </button>
  )
}

const presets: Record<View, string> = {
  iso: '轴测视图',
  front: '主视图',
  top: '俯视图',
  side: '侧视图',
  mount: '安装面视图',
}

export function Compass({ pose, aim }: { pose: Pose; aim: (view: View) => void }) {
  const colors = ['#bd5454', '#20806a', '#245ebd']
  return (
    <svg className="compass" viewBox="-42 -42 84 84" aria-label="零件坐标系">
      {pose.axes.map(([x, y], i) => (
        <g key={i} onClick={() => aim((['front', 'side', 'mount'] as View[])[i])}>
          <line x1="0" y1="0" x2={x * 25} y2={y * 25} stroke={colors[i]} strokeWidth="1.7" />
          <circle cx={x * 25} cy={y * 25} r="2" fill={colors[i]} />
          {Math.hypot(x, y) > 0.3 && (
            <text x={x * 36} y={y * 36 + 4} fill={colors[i]} textAnchor="middle">
              {'XYZ'[i]}
            </text>
          )}
        </g>
      ))}
      <circle cx="0" cy="0" r="3" fill="#5b697e" />
    </svg>
  )
}

function Leader({
  point,
  text,
  side,
  onClick,
}: {
  point: Point
  text: string
  side: -1 | 1
  onClick: () => void
}) {
  return (
    <button
      className={'leader ' + (side === 1 ? 'end' : 'start')}
      onClick={onClick}
      style={{ left: point[0], top: point[1] }}
      aria-label={'定位 ' + text}
    >
      <svg width="68" height="48" aria-hidden="true">
        <path d="M 2 44 L 36 10 H 68" fill="none" stroke="currentColor" />
        <circle cx="2" cy="44" r="3" stroke="white" fill="currentColor" />
      </svg>
      <span>{text}</span>
    </button>
  )
}

type Props = {
  parts: Instances
  selection: Selection
  onSelect: (s: Selection) => void
  onCpu: (cpu: boolean) => void
  focusTick: number
  isPreview: boolean
  fixture?: Fixture
}
export function Viewport({ parts, selection, onSelect, onCpu, focusTick, isPreview, fixture }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const scene = useRef<CADScene | null>(null)
  const pick = useRef(onSelect)
  const [pose, setPose] = useState<Pose>()
  const [hint, setHint] = useState<Face | null>(null)
  const [dimensions, setDimensions] = useState(true)
  const [edges, setEdges] = useState(true)
  const [pan, setPan] = useState(false)
  const [views, setViews] = useState(false)
  const preset = (Object.keys(cameraAngles) as View[]).find(
    (v) => cameraAngles[v][0] === pose?.angle && cameraAngles[v][1] === pose?.pitch
  )
  useLayoutEffect(() => {
    pick.current = onSelect
  })
  useLayoutEffect(() => {
    const obj = new CADScene(root.current!, setPose, (s) => pick.current(s), setHint)
    scene.current = obj
    return () => {
      obj.dispose()
      scene.current = null
    }
  }, [])
  useLayoutEffect(() => {
    scene.current?.load(parts, fixture)
  }, [parts, fixture])
  useLayoutEffect(() => {
    scene.current?.setSelection(selection)
  }, [selection, parts])
  useLayoutEffect(() => {
    scene.current?.setEdges(edges)
  }, [edges])
  useLayoutEffect(() => {
    if (scene.current) scene.current.panMode = pan
  }, [pan])
  useEffect(() => {
    if (pose) onCpu(pose.cpu)
  }, [pose?.cpu, onCpu])
  const aim = (v: View) => {
    scene.current?.aim(v)
    setViews(false)
  }
  useEffect(() => {
    if (focusTick > 0) scene.current?.aim('mount')
  }, [focusTick])
  const part = parts[selection.slot]!
  const selected = (face: Face) => onSelect({ slot: selection.slot, face })
  const showLabels =
    dimensions &&
    pose &&
    pose.zoom < 1.31 &&
    Math.abs(pose.angle - 39) < 20 &&
    Math.abs(pose.pitch - 30) < 19 &&
    Object.keys(parts).length === 1 &&
    Math.abs(pose.pan[0]) + Math.abs(pose.pan[1]) < 22

  return (
    <div
      className="view-wrap"
      onPointerDown={(e) => {
        if (!(e.target as Element).closest('.view-control')) setViews(false)
      }}
    >
      <div
        className={'model-view' + (pan ? ' panning' : '')}
        ref={root}
        tabIndex={0}
        role="group"
        aria-label="三维视图，可用方向键旋转，按 F 居中，按 0 恢复轴测"
        onKeyDown={(e) => {
          const active = scene.current
          if (!active) return
          const actions: Record<string, () => void> = {
            ArrowUp: () => active.rotate(0, 10),
            ArrowDown: () => active.rotate(0, -10),
            ArrowLeft: () => active.rotate(-10, 0),
            ArrowRight: () => active.rotate(10, 0),
            '0': () => aim('iso'),
            '+': () => active.zoom(1.14),
            '=': () => active.zoom(1.14),
            '-': () => active.zoom(0.88),
            f: () => active.fitView(),
            F: () => active.fitView(),
            Escape: () => setPan(false),
          }
          if (actions[e.key]) {
            e.preventDefault()
            actions[e.key]()
          }
        }}
      />
      {showLabels && (
        <>
          <Leader point={pose.bore} side={-1} text="2 × ⌀8" onClick={() => selected('hole1')} />
          <Leader
            point={pose.thickness}
            side={1}
            text={size(part.report.samples[0]) + ' mm'}
            onClick={() => selected('sole')}
          />
        </>
      )}
      <div className="view-tools" role="toolbar" aria-label="视图工具">
        <Tool title="选择与旋转" active={!pan} onClick={() => setPan(false)}>
          <MousePointer2 />
        </Tool>
        <Tool title="平移" active={pan} onClick={() => setPan(true)}>
          <Hand />
        </Tool>
        <i />
        <Tool title="适合窗口 (F)" onClick={() => scene.current?.fitView()}>
          <Expand />
        </Tool>
        <Tool title="复位到轴测视图 (0)" onClick={() => aim('iso')}>
          <RotateCcw />
        </Tool>
        <i />
        <Tool title="显示实体边线" active={edges} onClick={() => setEdges(!edges)}>
          <Cuboid />
        </Tool>
        {Object.keys(parts).length === 1 && (
          <Tool title="轴测尺寸标注" active={dimensions} onClick={() => setDimensions(!dimensions)}>
            <Ruler />
          </Tool>
        )}
      </div>
      <div className="view-control">
        <button className="view-button" onClick={() => setViews(!views)} aria-expanded={views}>
          <Box size={16} />
          {preset ? presets[preset] : '自定义视图'}
          <ChevronDown size={14} />
        </button>
        {views && (
          <div className="menu pop">
            {(Object.keys(presets) as View[]).map((v) => (
              <button key={v} onClick={() => aim(v)}>
                {presets[v]}
              </button>
            ))}
          </div>
        )}
      </div>
      {pose && <Compass pose={pose} aim={aim} />}
      <div className="zoom-control">
        <Tool title="放大" onClick={() => scene.current?.zoom(1.18)}>
          <Plus />
        </Tool>
        <button className="level" title="重置缩放" onClick={() => scene.current?.fitView()}>
          {Math.round((pose?.zoom ?? 1) * 100)}%
        </button>
        <Tool title="缩小" onClick={() => scene.current?.zoom(1 / 1.18)}>
          <Minus />
        </Tool>
      </div>
      {isPreview && (
        <span className="preview-badge">
          <ScanLine size={15} /> 候选预览
        </span>
      )}
      {hint && <span className="hover-hint">{faceNames[hint]}</span>}
    </div>
  )
}
