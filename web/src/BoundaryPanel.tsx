import { useRef, useState } from 'react'
import { FileBox, LocateFixed, Paperclip } from 'lucide-react'
import type { MeshData, Relation, XYZ } from './model'
import type { Diameter } from './section'
import { diameters } from './section'
import './boundary.css'

export type Release = {
  revision: 'A' | 'B'
  source: 'SYN-H01'
  sha256: string
  unit: 'mm'
  matrix: number[]
}
export type Boundary = {
  pin: Release | { revision: 'BOX'; source: 'V0.2' }
  basis: string
  blocked: boolean
  volume: number
  mesh: MeshData
  configs: Record<
    Diameter,
    {
      shaft: (Relation & { lift: number })[]
      seat: (Relation & { dy: number; dz: number })[]
      blocked: boolean
    }
  >
}
export type Region = { low: XYZ; high: XYZ; volume: number }
export type Comparison = {
  delta: { added: Region | null; removed: Region | null } | null
  proof: string
  before: string
  boundary: Boundary
  base: number
}
export const headName = (b: Boundary) =>
  b.pin.revision === 'BOX' ? '原方盒' : '检测头 ' + b.pin.revision

export function BoundaryPanel({
  current,
  comparison,
  catalog,
  prior,
  showPrior,
  d,
  select,
  sample,
  setSample,
  selectHead,
  compare,
  disabled,
}: {
  current: Boundary
  comparison?: Comparison
  catalog: Release[]
  prior: boolean
  showPrior: (v: boolean) => void
  d: Diameter
  select: (v: Diameter) => void
  sample: number
  setSample: (i: number) => void
  selectHead: () => void
  compare: (revision: string) => void
  disabled: boolean
}) {
  const [message, setMessage] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const future = comparison?.boundary
  const active = future && !prior ? future : current
  const config = active.configs[d]
  const row = config.shaft[sample]
  async function identify(input: File) {
    setMessage('')
    if (!/\.(step|stp)$/i.test(input.name) || input.size === 0 || input.size > 256 * 1024) {
      setMessage('只核对本轮登记的 STEP 文件，原工程未变。')
      return
    }
    try {
      const bytes = await crypto.subtle.digest('SHA-256', await input.arrayBuffer())
      if (!file.current) return
      const sha = Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, '0')).join('')
      const match = catalog.find((h) => h.sha256 === sha)
      if (!match) {
        setMessage('文件未登记或已损坏，无法确认单位与坐标。未载入。')
        return
      }
      if (match.revision === current.pin.revision) {
        setMessage('与当前采用的检测头相同。')
        return
      }
      compare(match.revision)
    } catch {
      setMessage('文件读回失败，原工程未变。')
    }
  }
  return (
    <>
      <section className="head-release">
        <h3>
          <FileBox size={16} />
          检测头修订
          <small>已用 · {current.pin.revision === 'BOX' ? '原方盒' : current.pin.revision}</small>
        </h3>
        {!future ? (
          <>
            <p>量测组发布件 · 本机合成 STEP</p>
            {catalog.map((entry) => (
              <div key={entry.revision} className="head-entry">
                <span>
                  <b>H01 · {entry.revision}</b>
                  <small>{entry.revision === 'A' ? '短折边' : '折边沿 −Y 延长 12 mm'}</small>
                </span>
                {entry.revision === current.pin.revision ? (
                  <span>已采用</span>
                ) : (
                  <button
                    className="secondary"
                    disabled={disabled}
                    onClick={() => {
                      setMessage('')
                      compare(entry.revision)
                    }}
                  >
                    只查 {entry.revision} 版
                  </button>
                )}
              </div>
            ))}
            <input
              type="file"
              hidden
              accept=".step,.stp"
              aria-label="选择登记的 STEP"
              ref={file}
              onChange={(e) => {
                const item = e.target.files?.[0]
                e.target.value = ''
                if (item) void identify(item)
              }}
            />
            <button className="head-file" disabled={disabled} onClick={() => file.current?.click()}>
              <Paperclip size={14} />
              核对本地 STEP
            </button>
            <p>仅在浏览器比对两份演练件的摘要。发布不会改动工位。</p>
            {message && (
              <p className="out" role="alert">
                {message}
              </p>
            )}
          </>
        ) : (
          <>
            <div className="seat-switch" aria-label="检测头新旧对照">
              <button aria-pressed={prior} onClick={() => showPrior(true)}>
                当前 · {headName(current)}
              </button>
              <button aria-pressed={!prior} onClick={() => showPrior(false)}>
                发布 · {future.pin.revision} 版
              </button>
            </div>
            <p>
              {current.pin.revision === 'BOX'
                ? '由合成方盒换成带安装孔的 STEP 检测头。'
                : future.pin.revision === 'B'
                  ? '外包尺寸不变，折边向 −Y 延长 12 mm。'
                  : '外包尺寸不变，折边沿 +Y 缩短 12 mm。'}
              两只支承座和安装位姿保持。
            </p>
            {comparison?.delta && (
              <p>
                虚线框标出{comparison.delta.added ? '新增' : '移除'}的{' '}
                {(comparison.delta.added ?? comparison.delta.removed)?.volume} mm³ 材料范围。
              </p>
            )}
            <div className="head-summary">
              {diameters.map((k) => (
                <button
                  className={future.configs[k].blocked ? 'out' : ''}
                  key={k}
                  aria-pressed={d === k}
                  onClick={() => {
                    select(k)
                    showPrior(false)
                    const i = future.configs[k].shaft.findIndex((x) => x.status !== 'separate')
                    setSample(i < 0 ? sample : i)
                  }}
                >
                  <b>Ø{k}</b>
                  {future.configs[k].blocked ? '装卸受阻' : '已查位姿分离'}
                </button>
              ))}
            </div>
          </>
        )}
      </section>
      <section>
        <h3>
          Ø{d} 取出路径<small>{headName(active)} · +Z / mm</small>
        </h3>
        <div className="seat-samples">
          {config.shaft.map((r, i) => (
            <button
              key={i}
              aria-label={'轴件抬高 ' + r.lift + ' mm'}
              aria-pressed={i === sample}
              className={r.status === 'separate' ? '' : 'out'}
              onClick={() => setSample(i)}
            >
              {r.lift}
            </button>
          ))}
        </div>
        <p className={row.status === 'separate' ? '' : 'out'}>
          {row.status === 'interference'
            ? '中途干涉，交叠 ' + row.volume.toFixed(3) + ' mm³'
            : row.status === 'contact'
              ? '检测头与轴件接触'
              : '检测头间隙 ' +
                row.gap.toFixed(3) +
                ' mm。' +
                (row.boxOverlap ? '包围盒重叠，实体分离。' : '')}
        </p>
        <p>已查 6 个轴件位置、4 个换座位置。连续运动待检。</p>
        <button className="head-file" onClick={selectHead}>
          <LocateFixed size={15} />
          选中检测头
        </button>
      </section>
      <section>
        <details>
          <summary>装配定位与检查依据</summary>
          {active.pin.revision === 'BOX' ? (
            <p>沿用 V0.2 工位总装方盒。新文件需单独接收。</p>
          ) : (
            <>
              <p>
                同一硬点。局部坐标系绕总装 Z 轴旋转 90°，原点在 (25, 0, 60) mm。安装面 X = 31 mm，Ø5
                孔轴沿 X 方向。
              </p>
              <p className="head-hash">STEP SHA-256　{active.pin.sha256}</p>
            </>
          )}
          <p>实体体积 {active.volume.toFixed(3)} mm³。检测头、轴件和安装位置均为合成输入。</p>
          <p className="head-hash">检查依据　{active.basis}</p>
        </details>
      </section>
    </>
  )
}
