import { useEffect, useRef, useState } from 'react'
import { GitFork, Save, X } from 'lucide-react'
import { api } from './practiceData'
import { fields, titles, type Design, type Setup } from './retainerStudy'
import { assertSave, recordURL, type Cursor, type Delta, type Edition } from './recordStudy'
import './records.css'

function display(k: keyof Setup, value: Setup[keyof Setup]) {
  if (k === 'drive') return value === 'separate' ? '依次' : '同时'
  if (k === 'thread') return value ? '拟攻丝' : '保留通孔'
  return value + (k === 'spread' ? ' μm' : ' mm')
}
const changes = (k: keyof Setup) => (k === 'drive' ? '次序' : k === 'thread' ? '孔型' : fields[k][0])

export function Impact({ delta }: { delta: Delta }) {
  const edits = Object.entries(delta.edits)
  if (!edits.length) return <p>条件未变，保留上次试算。</p>
  const items = delta.affected
  return (
    <div className="rs-impact">
      <p>
        {edits
          .map(
            ([k, v]) =>
              changes(k as keyof Setup) +
              ' ' +
              display(k as keyof Setup, v[0]) +
              ' → ' +
              display(k as keyof Setup, v[1])
          )
          .join('，')}
        。
      </p>
      <p>
        {items.includes('screw.step') ? '重建螺钉，A、B 随杆长移位。' : ''}
        {items.includes('jaw.step') ? '止挡副本孔型变化。' : ''}
        {!items.includes('screw.step') && !items.includes('jaw.step')
          ? '止挡和螺钉的名义几何保持不变。'
          : ''}
        {items.includes('tool') ? '复核套筒路径和邻位。' : ''}
        {items.includes('stationSpace') ? '安装空间有变，需协调工位。' : ''}两束测点和定位端保持不变。
      </p>
      {Object.entries(delta.slack).map(([key, v]) => (
        <div key={key}>
          <span>{titles[key as keyof typeof titles]}余量</span>
          <span>
            {+v[0].toFixed(4)} → {+v[1].toFixed(4)} mm
          </span>
        </div>
      ))}
    </div>
  )
}

export function SaveEdition({
  design,
  base,
  view,
  close,
  saved,
  rejected,
}: {
  design: Design
  base?: Edition
  view: Cursor
  close: () => void
  saved: (e: Edition) => void
  rejected?: string
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [title, name] = useState(
    base?.title ??
      'Ø' + design.report.request.parent.request.trial.diameter + ' · ' + design.report.datum + ' 端止挡'
  )
  const [reason, explain] = useState(rejected ? '暂不采用「' + rejected + '」。' : '')
  const [todo, task] = useState(base?.todo ?? '')
  const [fork, branch] = useState(false),
    [busy, wait] = useState(false),
    [error, warn] = useState('')
  const attempt = useRef({ key: '', id: '' })
  const note = design.report.issues.length
    ? '保留受阻原因，不能出件。'
    : '保存几何候选，压紧力与抗滑待核。'
  useEffect(() => {
    const d = dialog.current!
    d.showModal()
    return () => d.close()
  }, [])
  async function commit() {
    if (!title.trim() || !reason.trim() || busy) return
    const values = {
      base: base?.ref ?? null,
      mode: !base ? 'new' : fork ? 'fork' : 'append',
      view,
      title: title.trim(),
      reason: reason.trim(),
      todo: todo.trim(),
      job: { request: design.report.request, expected: design.fingerprint },
    }
    const key = JSON.stringify(values)
    if (attempt.current.key !== key) attempt.current = { key, id: crypto.randomUUID() }
    const cmd = { ...values, operation: attempt.current.id }
    wait(true)
    warn('')
    try {
      const response = await api<{ record: Edition }>('/records', new AbortController().signal, cmd)
      assertSave(response.record, cmd, design, base)
      saved(response.record)
    } catch (e) {
      warn(e instanceof Error ? e.message : '未取得回执，请重试。')
    } finally {
      wait(false)
    }
  }
  return (
    <dialog
      className="rs-save"
      ref={dialog}
      aria-labelledby="rs-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void commit()
        }}
      >
        <div className="rs-heading">
          <h2 id="rs-title">{base ? (fork ? '另存方案' : '保存新版本') : '保存工位方案'}</h2>
          <button type="button" aria-label="关闭保存窗口" disabled={busy} onClick={close}>
            <X size={18} />
          </button>
        </div>
        <p>
          {design.report.land} · {design.report.datum} · {design.report.reach} mm。{note}
        </p>
        <label>
          方案名称
          <input
            autoFocus
            maxLength={48}
            required
            value={title}
            disabled={busy}
            onChange={(e) => name(e.target.value)}
          />
        </label>
        <label>
          选择理由
          <input
            maxLength={180}
            required
            value={reason}
            placeholder="例如，保留孔距，改用一把套筒依次操作"
            disabled={busy}
            onChange={(e) => explain(e.target.value)}
          />
        </label>
        <label>
          待确认事项
          <input
            maxLength={180}
            value={todo}
            placeholder="例如，向工位负责人核实接杆长度"
            disabled={busy}
            onChange={(e) => task(e.target.value)}
          />
        </label>
        {base && (
          <label className="rs-fork">
            <input
              type="checkbox"
              checked={fork}
              disabled={busy}
              onChange={(e) => branch(e.target.checked)}
            />
            从第 {base.revision} 版另存为独立方案
          </label>
        )}
        {error && (
          <p className="rs-error" role="alert">
            {error}{' '}
            <a href={recordURL()} target="_blank" rel="noreferrer">
              查阅方案
            </a>
          </p>
        )}
        <footer>
          <button type="button" disabled={busy} onClick={close}>
            取消
          </button>
          <button type="submit" className="primary" disabled={busy || !reason.trim() || !title.trim()}>
            {fork ? <GitFork size={15} /> : <Save size={15} />}
            {busy ? '正在保存…' : fork ? '确认另存' : '确认保存'}
          </button>
        </footer>
      </form>
    </dialog>
  )
}
