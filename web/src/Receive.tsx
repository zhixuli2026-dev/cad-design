import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, FileArchive, FolderOpen, Check, ChevronRight } from 'lucide-react'
import { mm } from './batchStudy'
import { recordURL } from './recordStudy'
import { api } from './practiceData'
import { locationFor, type Item } from './insertStudy'
import { SourceBrief, type Brief, type Receipt } from './ReceiptBrief'
type Recent = Receipt & { latest: Item }
const root = '/api/practice/receipts'
const pinned = /^[a-f0-9]{64}$/
function editor(r: Receipt) {
  return locationFor({ ref: r.summary.notice }) + '&received=' + encodeURIComponent(r.workspace)
}
export default function Receive({ brand }: { brand: ReactNode }) {
  const [file, pick] = useState<File>(),
    [code, change] = useState(''),
    [plan, read] = useState<Brief>()
  const [recent, list] = useState<Recent[]>([]),
    [pending, load] = useState(true),
    [miss, error] = useState('')
  const [busy, wait] = useState(''),
    [alert, warn] = useState(''),
    [confirmed, confirm] = useState(false)
  const preview = useRef<HTMLElement>(null),
    picker = useRef<HTMLInputElement>(null)
  const locked = !!busy,
    sha = code.trim().toLowerCase()
  function reset() {
    read(undefined)
    confirm(false)
    warn('')
  }
  function select(f?: File) {
    reset()
    pick(f)
    if (picker.current) picker.current.value = ''
    if (f && (!f.size || f.size > 8 * 1024 * 1024)) warn('请选择非空且不超过 8 MiB 的工程包。')
  }
  useEffect(() => {
    const c = new AbortController()
    void api<{ items: Recent[] }>('/receipts', c.signal)
      .then((x) => list(x.items))
      .catch((err) => {
        if (!c.signal.aborted) error(err.message)
      })
      .finally(() => {
        if (!c.signal.aborted) load(false)
      })
    return () => c.abort()
  }, [])
  async function submit(accept = false) {
    if (!file || !pinned.test(sha) || locked || (accept && (!confirmed || !plan))) return
    warn('')
    wait(accept ? '保存独立副本并核对来源…' : '读取装配、复算轴高并核对原件…')
    try {
      const res = await fetch(
        root +
          (accept ? '/accept' : '/check') +
          '?sha256=' +
          sha +
          (accept ? '&confirm=' + encodeURIComponent(plan!.operation) : ''),
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/zip', 'X-Cad-Intent': 'local-workbench' },
          body: file,
        }
      )
      const info = await res.json()
      if (!res.ok) throw Error(info.detail || '暂时无法核对工程包。')
      const b: Brief = info.summary
      if (
        b.sha256 !== sha ||
        b.production !== false ||
        b.oldMargin >= 0 ||
        b.axisMargin <= 0 ||
        b.fixedMargin >= 0 ||
        !b.notice.id ||
        !b.selection.name
      )
        throw Error('返回的来源或性能条件不符。')
      if (accept) {
        if (!info.workspace || info.source.sha256 !== sha || b.operation !== plan?.operation)
          throw Error('所接收版本已改变。')
        location.assign(editor(info))
      } else {
        read(b)
        requestAnimationFrame(() => {
          preview.current?.focus({ preventScroll: true })
          preview.current?.scrollIntoView({ block: 'start' })
        })
      }
    } catch (e) {
      warn(e instanceof Error ? e.message : '接收失败，请检查工程包。')
    } finally {
      wait('')
    }
  }
  return (
    <div className="pr-shell rc-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>接收工程包</b>
        <div className="pr-actions">
          <a href={recordURL()}>
            <ArrowLeft size={16} />
            工位方案
          </a>
        </div>
      </header>
      <main>
        <div className="rc-form">
          <h1>接手设计</h1>
          <p>选择双规格检测工位的支承改型包。确认接收前只做核对，不写入项目。</p>
          <input
            ref={picker}
            aria-label="选择工程包"
            hidden
            type="file"
            accept=".zip,application/zip"
            disabled={locked}
            onChange={(e) => select(e.currentTarget.files?.[0])}
          />
          <button
            className="rc-file"
            disabled={locked}
            onClick={() => picker.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              if (!locked) select(e.dataTransfer.files[0])
            }}
          >
            <FileArchive size={24} />
            <span>
              {file?.name || '选择或拖入工程包'}
              <small>{file ? mm(file.size / 1048576, 2) + ' MiB · 重新选择' : 'ZIP · 最大 8 MiB'}</small>
            </span>
            <FolderOpen size={19} />
          </button>
          <label htmlFor="rc-code">交接单上的 SHA-256</label>
          <textarea
            id="rc-code"
            rows={3}
            autoCapitalize="off"
            autoComplete="off"
            spellCheck={false}
            disabled={locked}
            value={code}
            onChange={(e) => {
              reset()
              change(e.target.value)
            }}
            placeholder="粘贴发送人提供的 64 位校验码"
          />
          {code && !pinned.test(sha) && <small>请完整粘贴 64 位十六进制字符。</small>}
          <button
            className="rc-submit"
            onClick={() => void submit()}
            disabled={locked || !!plan || !file?.size || file.size > 8388608 || !pinned.test(sha)}
          >
            {plan ? (
              <>
                <Check size={17} />
                已核对
              </>
            ) : (
              <>
                核对工程包
                <ArrowRight size={16} />
              </>
            )}
          </button>
          {!plan && busy && <p role="status">{busy}</p>}
          {!plan && alert && <p role="alert">{alert}</p>}
        </div>
        <section className="rc-review" ref={preview} tabIndex={-1} aria-label="接收核对">
          {plan ? (
            <>
              <div className="rc-label">来件第 {plan.revision} 版 · 尚未接收</div>
              <h2>{plan.title}</h2>
              <div className="rc-dims">
                <span>
                  大轴支承<b>{plan.angle}°</b>
                </span>
                <span>
                  交线高度<b>{plan.height} mm</b>
                </span>
                <span>
                  轴高余量<b>{mm(plan.axisMargin * 1000, 4)} μm</b>
                </span>
              </div>
              <p className="rc-note">采用依据　{plan.note}</p>
              <p role="note">
                固定测头量程仍差 {mm(-plan.fixedMargin, 3)} mm。请与量测组协调，不能判定实物合格。
              </p>
              <SourceBrief plan={plan} />
              <label className="rc-consent">
                <input
                  type="checkbox"
                  disabled={locked}
                  checked={confirmed}
                  onChange={(e) => confirm(e.target.checked)}
                />
                已核对版本、人工决定和未决项
              </label>
              <button
                className="rc-submit"
                disabled={!confirmed || locked}
                onClick={() => void submit(true)}
              >
                接收并打开三维
                <ArrowRight size={16} />
              </button>
              {busy && <p role="status">{busy}</p>}
              {alert && <p role="alert">{alert}</p>}
            </>
          ) : (
            <>
              <h2>最近接收</h2>
              {pending ? (
                <p>读取接收记录…</p>
              ) : miss ? (
                <p role="alert">{miss}</p>
              ) : recent.length === 0 ? (
                <>
                  <p>暂无接收记录。</p>
                  <p>
                    准备好工程包和校验码后，先核对来件中的采用依据、尺寸和工艺变化，再建立可独立修改的副本。
                  </p>
                </>
              ) : (
                recent.map((item) => (
                  <a key={item.workspace} className="rc-recent" href={editor(item)}>
                    <span>
                      <b>{item.summary.title}</b>
                      <small>
                        来件第 {item.summary.revision} 版 · {item.summary.sha256.slice(0, 12)}
                      </small>
                    </span>
                    <span>
                      当前第 {item.latest.revision} 版<small>{item.latest.form.trial.height} mm</small>
                    </span>
                    <ChevronRight size={18} />
                  </a>
                ))
              )}
            </>
          )}
        </section>
      </main>
    </div>
  )
}
