import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene, type Pose, type ComparisonLayers } from './scene'
import { Compass, Tool } from './Viewport'
import { distance, type Result, type Trace } from './windowStudy'
import type { Exercise } from './practiceData'

const parts = {
  shaft: '轴件',
  seat: '支承座',
  head: '检测头',
  base: '基座',
  neighbor: '邻件 H',
  carrier: '安装件',
  screen: '试挡片',
}
export type Part = keyof typeof parts

function reset(view: CADScene, wide: boolean) {
  view.aim('front')
  view.rotate(wide ? 57 : 97, wide ? 27 : 22)
  view.zoom(wide ? 1.4 : 1.13)
}

function Range({ ray }: { ray: Trace }) {
  const pct = (n: number) => (100 * n) / 17 + '%'
  return (
    <div className="co-scale" aria-label="量程与首个命中的距离对照">
      <div className="pr-row">
        <b>{ray.code} · 距发射面</b>
        <span>量程 {ray.trial.map(distance).join(' – ')} mm</span>
        <strong>
          {ray.hit === 'shaft' ? '外圆' : ray.hit === 'screen' ? '挡片' : '未定'}{' '}
          {ray.length !== null && ray.length.toFixed(3) + ' mm'}
        </strong>
      </div>
      <div className="co-ruler" aria-hidden>
        <div style={{ left: pct(ray.trial[0]), width: pct(ray.trial[1] - ray.trial[0]) }} />
        {ray.length !== null && <i style={{ left: pct(ray.length) }} />}
      </div>
      <div className="pr-row">
        <span>0 · 发射面</span>
        <span>沿总装 −X →</span>
        <span>17 mm</span>
      </div>
    </div>
  )
}

export default function ChangeScene({
  data,
  result,
  index,
  choose,
  part,
  pick,
}: {
  data: Exercise
  result: Result
  index: number
  choose: (i: number) => void
  part?: Part
  pick: (part: Part) => void
}) {
  const host = useRef<HTMLDivElement>(null)
  const scene = useRef<CADScene | null>(null)
  const [pose, update] = useState<Pose>()
  const [wide, setWide] = useState(false)
  const { trial: t, meshes: m } = result
  const { diameter, pitch, axial } = t.conditions
  const rays = t.rays
  const view = useMemo(() => {
    const meshes = { ...data.meshes, ...data.shapes[pitch], ...m }
    const colors: Record<Part, number> = {
      seat: 0x7492bc,
      shaft: 0xb2bfcc,
      head: 0x21978c,
      neighbor: 0xbc9663,
      carrier: 0x356cca,
      base: 0x92a8bf,
      screen: 0xc6642f,
    }
    const layers: ComparisonLayers = {
      local: true,
      chunks: [],
      outlines: [],
      probe: rays.flatMap((r) => [r.origin, r.point ?? r.origin]),
    }
    for (const key of Object.keys(colors) as Part[]) {
      if (key === 'shaft' && axial === 'unknown') continue
      const mesh = meshes[key]
      if (mesh)
        layers.chunks.push({
          mesh,
          color: key === part ? 0xec782a : colors[key],
          selectable: true,
          instance: key,
        })
    }
    return {
      mesh: meshes.seat,
      layers,
      bounds: wide ? [-36, -36, 20, 46, 36, 94] : [0, -15, 49, 34, 15, 78],
      blocked: false,
    }
  }, [data, pitch, m, axial, part, wide, rays])
  useLayoutEffect(() => {
    const v = new CADScene(
      host.current!,
      update,
      (s) => {
        if (s.instance && Object.hasOwn(parts, s.instance)) pick(s.instance as Part)
      },
      () => {}
    )
    scene.current = v
    return () => {
      v.dispose()
      scene.current = null
    }
  }, [pick])
  useLayoutEffect(() => {
    scene.current!.loadSupport(view.mesh, [0, 0, 0], [], 'installed', view)
  }, [view])
  useLayoutEffect(() => {
    reset(scene.current!, wide)
  }, [wide])
  const probe = pose?.probe
  return (
    <section className="pr-dock" aria-label="换型视图">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          aria-label="换型工位，拖动或方向键旋转，0 复位"
          tabIndex={0}
          role="region"
          onKeyDown={(e) => {
            const delta: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowDown: [0, -10],
              ArrowUp: [0, 10],
            }
            if (e.key === '0') reset(scene.current!, wide)
            if (delta[e.key]) {
              e.preventDefault()
              scene.current?.rotate(...delta[e.key])
            }
          }}
        />
        {probe?.length === 4 &&
          rays.map((r, i) => {
            const [a, b] = [probe[2 * i], probe[2 * i + 1]]
            const x = (a[0] + b[0]) / 2,
              y = (a[1] + b[1]) / 2
            const left = x + (i ? 42 : -42),
              top = y + (i ? -65 : 65)
            const ink = i === index ? '#1453be' : '#3c536f'
            return (
              <div key={r.code} className="co-ray">
                <svg aria-hidden className="pr-probe">
                  <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke="white" strokeWidth={6} />
                  <line
                    x1={a[0]}
                    y1={a[1]}
                    x2={b[0]}
                    y2={b[1]}
                    stroke={ink}
                    strokeWidth={i === index ? 3 : 2}
                    style={{ pointerEvents: 'stroke', cursor: 'pointer' }}
                    onClick={() => choose(i)}
                  />
                  <circle cx={a[0]} cy={a[1]} r="3" stroke={ink} strokeWidth="2" fill="white" />
                  {r.point && (
                    <circle cx={b[0]} cy={b[1]} r="4" fill={ink} strokeWidth="1.5" stroke="white" />
                  )}
                  <line x1={x} y1={y} x2={left} y2={top} stroke={ink} strokeDasharray="4 3" />
                </svg>
                <button
                  aria-label={'定位 ' + r.code}
                  aria-pressed={i === index}
                  style={{ left, top }}
                  onClick={() => choose(i)}
                >
                  {r.code}
                </button>
              </div>
            )
          })}
        <div className="pr-tabs">
          {['测量区', '总装'].map((v, i) => (
            <button key={v} aria-pressed={+wide === i} onClick={() => setWide(!!i)}>
              {v}
            </button>
          ))}
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(scene.current!, wide)}>
            <RotateCcw />
          </Tool>
          <Tool title="放大" onClick={() => scene.current?.zoom(1.2)}>
            <Plus />
          </Tool>
          <Tool title="缩小" onClick={() => scene.current?.zoom(0.84)}>
            <Minus />
          </Tool>
        </div>
        {pose && <Compass pose={pose} aim={(v) => scene.current?.aim(v)} />}
        <div className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</div>
        <div className="pr-legend">
          <b>
            Ø{diameter} ·{' '}
            {part
              ? '已选 ' + parts[part]
              : axial === 'unknown'
                ? '轴长未定 · 未绘轴件'
                : '假设轴长 72 · 测线透视'}
          </b>
        </div>
      </div>
      <div className="pr-strip">
        <Range ray={rays[index]} />
      </div>
    </section>
  )
}
