import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw, ChevronLeft, ChevronRight } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Compass, Tool } from './Viewport'
import { type Mode, type Position, type Result, offset, pathRange } from './holdingStudy'
import { mm } from './batchStudy'
const labels: Record<string, string> = {
  base: '基座',
  seat: '支承座',
  yoke: '支承压架',
  shaft: '工件',
  head: '检测头',
  carrier: '安装架',
  jaw: '止挡',
  A: '止挡螺钉 A',
  B: '止挡螺钉 B',
  neighbor: '相邻件',
  frame: '端架',
  end: '端杆',
  pad: '上压杆',
  bridge: '桥板',
  endTool: '端杆工具',
  padTool: '上压工具',
}
for (let i = 0; i < 4; i++)
  for (const [k, name] of Object.entries({
    cap: '桥板螺钉',
    bolt: '原螺钉',
    shoe: '下爪',
    anchor: '加长螺钉',
    capTool: '拆桥工具',
    footTool: '加长螺钉工具',
  }))
    labels[k + i] = name + ' ' + (i + 1)
const tabs = { work: '保持', clear: '松开', path: '取件', beam: '测线', tools: '工具' }
function reset(view: CADScene, m: Mode, side: number, padOnly: boolean) {
  view.aim('front')
  if (padOnly) return
  const [x, y, z] = {
    work: [-side * 37, 24, 1.54],
    beam: [-34, 52, 1.52],
    clear: [-side * 30, 18, 1.55],
    path: [-side * 166, 12, 1.43],
    tools: [-36, 27, 1.45],
  }[m]
  view.rotate(x, y)
  view.zoom(z)
}
export default function HoldingScene({
  p,
  state,
  mode,
  travel,
  change,
  step,
  picked,
  pick,
}: {
  p: Result
  state: Position
  mode: Mode
  travel: number
  change: (mode: Mode) => void
  step: (x: number) => void
  picked: string
  pick: (x: string) => void
}) {
  const host = useRef<HTMLDivElement>(null),
    view = useRef<CADScene | null>(null),
    [pose, setPose] = useState<Pose>()

  const t = state.path,
    side = state.interface.side,
    advancing = mode === 'path',
    measuring = mode === 'beam',
    tool = mode === 'tools',
    opened = mode === 'clear' || advancing,
    loose = t.part === 'pad',
    barGone = advancing && !loose
  const { min, max } = pathRange(state)
  const { y: dy, z: dz } = offset(state, travel)
  const hit = advancing && t.first !== null && travel >= t.first && travel <= (loose ? t.raise : t.draw)
  const warning = tool && state.issues.includes('driver')
  const [isolated, isolate] = useState(false)
  const local = advancing && isolated
  const showStep = mode === 'work' && !!state.interface.step
  const padOnly = showStep && isolated
  const missing = state.issues.includes('land')
  useLayoutEffect(() => isolate(false), [mode, state.diameter])
  const geometry = useMemo(() => {
    const v = p.views[String(state.diameter)]
    const layers: ComparisonLayers = { local: true, chunks: [], outlines: [], probe: [] }
    const colors: Record<string, number> = {
      base: 0xa8bdd3,
      seat: 0x6382ad,
      carrier: 0x637d9a,
      head: 0x21897e,
      yoke: 0x9aaec3,
      shaft: 0xc4cfdc,
      frame: 0x4977b1,
      bridge: 0x3264a1,
      end: 0xe28b35,
      pad: 0xe28b35,
      jaw: 0x778ea5,
      neighbor: 0xb49a87,
    }
    for (const [key, mesh] of Object.entries(v)) {
      if (padOnly && key !== 'shaft' && key !== 'pad') continue
      if (local && !['shaft', 'end', 'jaw', 'pad', 'bridge'].includes(key)) continue
      const implement = key.includes('Tool')
      if (implement && (!tool || key !== (v.capTool1 ? 'capTool1' : 'endTool'))) continue
      if (barGone && (key === 'bridge' || key === 'pad' || key.startsWith('cap'))) continue
      if (measuring && !['head', 'shaft', 'jaw', 'frame', 'end', 'pad', 'seat'].includes(key)) continue
      const danger =
        (mode === 'work' && missing && key === 'pad') ||
        (hit && (key === t.part || key === 'shaft')) ||
        (warning && (key === 'head' || key === 'capTool1'))
      const color = danger
        ? key === 'shaft'
          ? 0xe79f56
          : 0xcf4428
        : key === picked
          ? 0x2188f8
          : implement
            ? 0x149d87
            : (colors[key] ?? (key.startsWith('shoe') ? 0x748598 : 0x3a5672))
      const shift: [number, number, number] | undefined =
        opened && key === 'end'
          ? [0, side * t.release, 0]
          : opened && key === 'pad'
            ? [0, 0, 1]
            : advancing && key === 'shaft'
              ? [0, dy, dz]
              : undefined
      layers.chunks.push({ mesh, color, shift, selectable: true, instance: key })
    }
    const zone = warning ? state.work.tool?.zone : hit && travel === t.at ? t.witness?.zone : null
    if (measuring) layers.probe = state.work.beams.flatMap((r) => [r.origin, r.point])
    else if (zone)
      layers.probe = [[(zone[0] + zone[3]) / 2, (zone[1] + zone[4]) / 2, (zone[2] + zone[5]) / 2]]
    const bounds = padOnly
      ? [-9, side * 12 - 10, state.interface.top - 11, 9, side * 12 + 10, state.interface.top + 9]
      : advancing && !loose
        ? [-38, -63, 7, 46, 63, 130]
        : measuring
          ? [-32, -45, 36, 40, 45, 100]
          : tool
            ? [-38, -42, 10, 44, 42, 127]
            : [-40, side > 0 ? -48 : -88, 6, 46, side > 0 ? 88 : 48, 111]
    return { mesh: v.base, layers, bounds, blocked: false }
  }, [
    state,
    p,
    local,
    mode,
    missing,
    padOnly,
    picked,
    tool,
    measuring,
    opened,
    barGone,
    hit,
    t,
    travel,
    side,
    advancing,
    loose,
    dy,
    dz,
    warning,
  ])
  useLayoutEffect(() => {
    const v = new CADScene(
      host.current!,
      setPose,
      (hit) => {
        if (hit.instance && Object.hasOwn(labels, hit.instance)) pick(hit.instance)
      },
      () => {}
    )
    view.current = v
    return () => {
      v.dispose()
      view.current = null
    }
  }, [pick])
  useLayoutEffect(() => {
    view.current!.loadSupport(geometry.mesh, [0, 0, 0], [], 'installed', geometry)
  }, [geometry])
  useLayoutEffect(() => reset(view.current!, mode, side, padOnly), [mode, side, padOnly])

  const viewLabel = padOnly
    ? '局部 · 仅看压头和轴'
    : measuring
      ? '局部 · 隐去桥板与部分固定件'
      : local
        ? '局部 · 隐去端架与支承'
        : advancing
          ? loose
            ? '保留桥板'
            : '已移走桥板和上压杆'
          : tool
            ? '逐枚操作'
            : 'Ø' + state.diameter + ' · ' + state.interface.land + ' · ' + state.interface.datum
  const stage = loose
    ? '上抬试验'
    : travel > t.draw
      ? t.first !== null
        ? '受阻后位置示意'
        : '向上取出'
      : '沿轴离挡'
  const press = mode === 'work' || mode === 'clear'
  return (
    <section className="pr-dock" aria-label="工件保持研究">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          role="region"
          tabIndex={0}
          aria-label="工件保持装配，拖动旋转，滚轮缩放，按 0 复位"
          onKeyDown={(e) => {
            const delta: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (delta[e.key]) {
              e.preventDefault()
              view.current?.rotate(...delta[e.key])
            }
            if (e.key === '0' && view.current) reset(view.current, mode, side, padOnly)
          }}
        />

        {measuring && pose?.probe?.length === 4 && (
          <svg className="pr-probe" aria-hidden>
            {state.work.beams.map((b, i) => {
              const [x, y] = pose.probe![2 * i],
                [u, v] = pose.probe![2 * i + 1]
              const lift = i ? -31 : 29
              return (
                <g key={b.code}>
                  <path d={'M' + x + ' ' + y + ' L' + u + ' ' + v} stroke="white" strokeWidth={5} />
                  <path
                    d={'M' + x + ' ' + y + ' L' + u + ' ' + v + ' l-24 ' + lift}
                    stroke={i ? '#ad4907' : '#1659b9'}
                    strokeWidth={2}
                    fill="none"
                  />
                  <circle cx={u} cy={v} r={3} fill={i ? '#ad4907' : '#1659b9'} stroke="white" />
                  <rect
                    x={u - 64}
                    y={v + lift - 10}
                    width="42"
                    height="21"
                    rx={4}
                    fill="white"
                    stroke="#a1b9db"
                  />
                  <text x={u - 43} y={v + lift + 4} textAnchor="middle" fontSize={12} fill="#143862">
                    {b.code}
                  </text>
                </g>
              )
            })}
          </svg>
        )}
        {(warning || hit) && pose?.probe?.length === 1 && (
          <svg className="pr-probe" aria-hidden>
            {pose.probe.map(([x, y]) => (
              <g key="mark" transform={'translate(' + x + ' ' + y + ')'}>
                <circle r={9} stroke="white" strokeWidth={3} fill="none" />
                <circle r={4} fill="#a22913" stroke="white" />
              </g>
            ))}
          </svg>
        )}
        <div className="pr-tabs">
          {(Object.keys(tabs) as Mode[]).map((k) => (
            <button key={k} aria-pressed={mode === k} onClick={() => change(k)}>
              {tabs[k]}
            </button>
          ))}
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(view.current!, mode, side, padOnly)}>
            <RotateCcw />
          </Tool>
          <Tool title="放大" onClick={() => view.current?.zoom(1.2)}>
            <Plus />
          </Tool>
          <Tool title="缩小" onClick={() => view.current?.zoom(0.84)}>
            <Minus />
          </Tool>
        </div>
        {pose && <Compass pose={pose} aim={(v) => view.current?.aim(v)} />}
        <div className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</div>
        <div className="pr-legend">
          <b>{picked ? '已选' + labels[picked] : viewLabel}</b>
        </div>
      </div>

      <div className="pr-strip rt-path mt-strip">
        {advancing ? (
          <>
            <div className="pr-row">
              <b>
                {travel === t.first
                  ? '首次接触'
                  : hit
                    ? '工件与' + (loose ? '上压杆' : '端杆') + '重叠'
                    : stage}
              </b>
              <span>
                离挡 {mm(Math.abs(dy))} · 抬高 {mm(dz)} mm
              </span>
            </div>
            <div className="rt-slider">
              <button
                aria-label="后退 1 mm"
                disabled={travel <= min}
                onClick={() => step(Math.max(min, Math.round(10 * (travel - 1)) / 10))}
              >
                <ChevronLeft size={18} />
              </button>
              <input
                aria-label="取件行程"
                type="range"
                min={min}
                max={max}
                step={0.1}
                value={travel}
                onChange={(e) => step(+e.target.value)}
              />
              <button
                aria-label="前进 1 mm"
                disabled={travel >= max}
                onClick={() => step(Math.min(max, Math.round(10 * (travel + 1)) / 10))}
              >
                <ChevronRight size={18} />
              </button>
            </div>
            <div className="pr-row">
              <button className="ba-link" onClick={() => step(min)}>
                起点
              </button>
              <button
                className="ba-link"
                aria-pressed={isolated}
                onClick={() => {
                  pick('')
                  isolate(!isolated)
                }}
              >
                {isolated ? '完整装配' : '接触局部'}
              </button>
              {!loose && (
                <button className="ba-link" onClick={() => step(t.draw)}>
                  转向上提
                </button>
              )}
              <button className="ba-link" onClick={() => step(max)}>
                {loose ? '抬高 2 mm' : '取件终点'}
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="pr-row">
              <b>
                {opened
                  ? '松开 · 未取件'
                  : measuring
                    ? '原工作位 · 两条测线'
                    : tool
                      ? warning
                        ? '工具与测头干涉'
                        : '单把工具位置'
                      : missing
                        ? '工作位 · 上压未贴合'
                        : state.issues.includes('fit')
                          ? '工作位 · 接触待核'
                          : '工作位 · 名义贴合'}
              </b>
              {showStep && (
                <button
                  className="ba-link"
                  aria-pressed={padOnly}
                  onClick={() => {
                    pick('')
                    isolate(!isolated)
                  }}
                >
                  {padOnly ? '返回整套' : '压头局部'}
                </button>
              )}
              <button className="ba-link" onClick={() => change('path')}>
                查看取件过程
              </button>
            </div>
            <div className="mt-caption">
              {measuring
                ? '只检查新增件与原两条测线的空间，量程决定仍由上游确认。'
                : tool
                  ? state.work.tool
                    ? '工具外径 ' +
                      p.report.spec.driver +
                      ' mm，距检测头 ' +
                      mm(state.work.tool.gap) +
                      ' mm。'
                    : '端杆沿轴操作。'
                  : opened
                    ? [
                        p.report.spec.style !== 'top' ? '端杆后退 ' + t.release + ' mm' : '',
                        p.report.spec.style !== 'end' ? '上压杆退 1 mm，桥板还在' : '',
                      ]
                        .filter(Boolean)
                        .join('。')
                    : showStep
                      ? missing
                        ? '压头比台阶高 1 mm，尚未接触。'
                        : '压头贴住 Ø30 台阶，距大径段 ' + mm(state.work.shoulderGap!, 3) + ' mm。'
                      : p.report.spec.style === 'top'
                        ? '当前仅压外圆，没有端面保持。'
                        : '自由端 Y ' +
                          mm(state.interface.free, 3) +
                          ' mm，沿 Y' +
                          (side === 1 ? '−' : '＋') +
                          ' 向止挡施力。'}
            </div>
            <div className="pr-row mt-pick">
              {(press
                ? ['shaft', 'end', 'pad', 'bridge', 'frame']
                : tool
                  ? ['capTool1', 'head', 'endTool']
                  : ['shaft', 'head', 'frame']
              )
                .filter(
                  (k) =>
                    p.views[String(state.diameter)][k] && (!tool || k !== 'endTool' || !state.work.tool)
                )
                .map((k) => (
                  <button
                    key={k}
                    onClick={() => pick(picked === k ? '' : k)}
                    aria-pressed={picked === k}
                  >
                    {labels[k]}
                  </button>
                ))}
            </div>
          </>
        )}
      </div>
    </section>
  )
}
