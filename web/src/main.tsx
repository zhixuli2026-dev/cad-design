import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowRight,
  ArrowUp,
  Box,
  Boxes,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleDot,
  CircleHelp,
  CornerDownLeft,
  Download,
  FileBox,
  FolderOpen,
  History,
  Layers3,
  LoaderCircle,
  LockKeyhole,
  MousePointer2,
  PanelLeft,
  PanelRight,
  RefreshCw,
  ScanFace,
  Search,
  SlidersHorizontal,
  Sparkles,
  Square,
  SquareDashed,
  Undo2,
  X,
} from 'lucide-react'
import {
  faceNames,
  partNames,
  projectNames,
  request,
  ServiceError,
  size,
  slotsOf,
  version,
} from './model'
import type { Face, Inspect, PathQuery, Preview, Project, Selection, Slot, State } from './model'
import { Tool, Viewport } from './Viewport'
import './style.css'
import { Support } from './Support'
import { Station } from './Station'
import { Withdrawal } from './Withdrawal'

function Logo() {
  return (
    <div className="brand" title="CAD Design">
      <svg width="31" height="31" viewBox="0 0 32 32" aria-hidden="true">
        <path d="M3 8.8 16 1.4 29 8.8 22.4 12.6 16 9 9.5 12.7Z" fill="#3579f2" />
        <path d="M3 11.2 9.5 15v7.4l6.5 3.7v5L3 23.6Z" fill="#144cb6" />
        <path d="M11.6 14 18 10.4l6.5 3.8-6.4 3.7-6.5-3.8Z" fill="#85b9ff" />
        <path d="M29 11.2v12.4L18.1 30v-7.4l4.4-2.5v-5Z" fill="#2160db" />
        <path d="M11.6 16.6 16 19v4.6l-4.4-2.5Z" fill="#286cf0" />
      </svg>
      <span>
        CAD <b>Design</b>
      </span>
    </div>
  )
}

const id = () => crypto.randomUUID()
const primary = (p: Project): Slot => (p === 'bracket' ? 'single' : 'right')
const short = (v: number) => Number(v.toFixed(2)).toString()
const toMessage = (error: unknown) =>
  error instanceof ServiceError
    ? error.message
    : '无法连接工程服务。请检查服务后重新载入，核对当前版本。'
type Busy = 'preview' | 'commit' | 'reload' | null
type Panel = 'history' | 'export' | 'projects' | 'help' | null
type Confirm = { revision: number; label: string }
type CommitBody = {
  client: string
  operation: string
  epoch: number
  base: number
  candidate?: string
  restore?: number
}

function Workbench({ initial, openProject }: { initial: State; openProject: (id: Project) => void }) {
  const [state, setState] = useState(initial)
  const project = state.project
  const [selection, setSelection] = useState<Selection>({ slot: primary(project), face: 'part' })
  const [tree, setTree] = useState(innerWidth >= 1490)
  const [side, setSide] = useState(innerWidth >= 950)
  const [expanded, setExpanded] = useState<Partial<Record<Slot, boolean>>>({ single: true, right: true })
  const [menu, setMenu] = useState<Panel>(null)
  const [confirm, setConfirm] = useState<Confirm | null>(null)
  const [trial, setTrial] = useState<Preview | null>(null)
  const [before, setBefore] = useState(false)
  const [busy, setBusy] = useState<Busy>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [pathNotice, showPath] = useState('')
  const [cpu, setCpu] = useState(false)
  const [focusTick, setFocus] = useState(0)
  const [instruction, setInstruction] = useState('')
  const [deepseek, setDeepseek] = useState(false)
  const [manual, setManual] = useState(short(initial.instances[primary(project)]!.report.samples[0]))
  const [query, setQuery] = useState('')
  const [retry, setRetry] = useState<CommitBody | null>(null)
  const [inspecting, setInspecting] = useState(false)
  const editor = useRef(id())
  const sequence = useRef(0)
  const active = useRef<AbortController | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const instructionRef = useRef<HTMLInputElement>(null)
  const { slot, face } = selection
  const compare = trial && !before
  const shown = compare ? trial.instances : state.instances
  const old = state.instances[slot]!
  const current = shown[slot]!
  const report = current.report
  const thickness = old.report.samples[0]
  const next = trial?.instances[slot]?.report.samples[0]
  const frozen = busy === 'commit' || busy === 'reload' || !!retry
  const changed = manual.trim() !== '' && Number(manual) !== thickness
  const shared = Object.values(state.instances).filter((p) => p.id === old.id).length > 1
  const querySuffix = new URLSearchParams(location.search).has('cpu') ? '&cpu' : ''
  const pathPage = '?withdraw=1' + querySuffix + '#pair'
  const mark = (text: string) => {
    setNotice(text)
    setError('')
    showPath('')
  }
  const sayError = (text: string) => {
    setError(text)
    setNotice('')
    showPath('')
  }

  useEffect(() => {
    if (!notice) return
    const t = setTimeout(() => setNotice(''), 4800)
    return () => clearTimeout(t)
  }, [notice])
  useEffect(() => {
    const dismiss = (e: PointerEvent) => {
      if (!(e.target as HTMLElement).closest('[data-popover]')) setMenu(null)
    }
    addEventListener('pointerdown', dismiss)
    return () => removeEventListener('pointerdown', dismiss)
  }, [])
  useEffect(
    () => () => {
      active.current?.abort()
    },
    []
  )

  function invalidate() {
    if (!trial && !active.current) return
    const epoch = ++sequence.current
    active.current?.abort()
    active.current = null
    setTrial(null)
    setBefore(false)
    setBusy(null)
    void request(project + '/interrupt', { client: editor.current, epoch }).catch(() => {
      if (sequence.current === epoch) sayError('原候选已在本机移除。未收到服务确认，请重新载入。')
    })
  }

  function cancel() {
    invalidate()
    setManual(short(thickness))
    mark('已取消试算，现行版本未变。')
  }

  function choose(s: Selection) {
    if (frozen) return
    if (s.slot !== slot) {
      invalidate()
      showPath('')
      setManual(short(state.instances[s.slot]!.report.samples[0]))
      setInstruction('')
      setInspecting(false)
      setError('')
    }
    setSelection(s)
    setExpanded((prev) => ({ ...prev, [s.slot]: true }))
  }
  async function preview(mode: 'text' | 'manual', message = instruction) {
    if (frozen) return
    if (trial) {
      sayError('请先取消或采用当前候选，然后再发送新指令。')
      return
    }
    if (mode === 'manual' && (!manual.trim() || !Number.isFinite(Number(manual)))) {
      sayError('请填写 4 至 12 mm 的板厚。')
      return
    }
    if (mode === 'text' && !message.trim()) return
    invalidate()
    const epoch = ++sequence.current
    const controller = new AbortController()
    active.current = controller
    setBusy('preview')
    mark('')
    const command =
      mode === 'manual'
        ? { thickness: Number(manual), face: 'mount' }
        : { instruction: message.trim(), use_model: deepseek, face, face_index: selection.index }
    try {
      const result = await request<Preview | Inspect | PathQuery>(
        project + '/preview',
        {
          client: editor.current,
          epoch,
          base: state.revision,
          instance: slot,
          definition: old.id,
          ...command,
        },
        controller.signal
      )
      if (epoch !== sequence.current) return
      if (result.action === 'withdrawal') {
        const clash = result.study.samples.find((p) => p.obstacle.status === 'interference')
        showPath(
          clash
            ? '右支架拆出 ' +
                clash.travel +
                ' mm 时与合成邻件交叠 ' +
                clash.obstacle.volume +
                ' mm³。模型未改动。'
            : '五个抽查位置未发现实体交叠，连续路径仍需复核。'
        )
      } else if (result.action === 'inspect') {
        setInspecting(true)
        setSide(true)
        mark(
          '已保存的' +
            partNames[slot] +
            '板厚 ' +
            size(result.report.samples[0]) +
            ' mm，安装面 Z = 0，两处 ⌀8 孔均贯通。'
        )
      } else {
        setTrial(result)
        setManual(short(result.instances[slot]!.report.samples[0]))
        setInspecting(false)
        setBefore(false)
        setSide(true)
        if (innerWidth < 950) setTree(false)
      }
      if (mode === 'text') setInstruction('')
    } catch (e) {
      if (epoch === sequence.current) sayError(toMessage(e))
    } finally {
      if (epoch === sequence.current) {
        active.current = null
        setBusy(null)
      }
    }
  }
  async function reload() {
    if (busy === 'commit') return
    invalidate()
    setBusy('reload')
    setMenu(null)
    mark('')
    try {
      const nextState = await request<State>(project)
      setState(nextState)
      setManual(short(nextState.instances[slot]!.report.samples[0]))
      setRetry(null)
      setSelection({ slot, face: 'part' })
      mark('已重新读取 ' + version(nextState.revision))
    } catch (e) {
      sayError(toMessage(e))
    } finally {
      setBusy(null)
    }
  }

  async function commit(restore?: number, again?: CommitBody) {
    if (busy || (!restore && !trial && !again)) return
    const payload = again ?? {
      client: editor.current,
      epoch: restore ? ++sequence.current : trial!.epoch,
      base: state.revision,
      operation: id(),
      ...(restore ? { restore } : { candidate: trial!.candidate }),
    }
    setMenu(null)
    setConfirm(null)
    mark('')
    setBusy('commit')
    try {
      const saved = await request<{ revision: number; replayed: boolean }>(project + '/commit', payload)
      const nextState = await request<State>(project)
      setState(nextState)
      setTrial(null)
      setBefore(false)
      setRetry(null)
      setManual(short(nextState.instances[slot]!.report.samples[0]))
      setSelection({ slot, face: 'mount' })
      mark(
        '已保存 ' +
          version(saved.revision) +
          (nextState.revision === saved.revision ? '' : '，当前已更新至 ' + version(nextState.revision))
      )
    } catch (e) {
      if (e instanceof ServiceError && [409, 422].includes(e.status)) {
        setRetry(null)
        sayError(e.message)
      } else {
        setRetry(payload)
        sayError('尚未确认保存结果。请用原操作重试或重新载入。')
      }
    } finally {
      setBusy(null)
    }
  }

  function restore(revision: number) {
    const item = state.history.find((r) => r.revision === revision)
    if (!item || busy || retry) return
    setConfirm({ revision, label: item.label })
    setMenu(null)
  }
  function changeManual(value: string) {
    if (frozen) return
    showPath('')
    if (trial || busy === 'preview') {
      invalidate()
      mark('已接管修改，旧结果不会覆盖当前输入。')
    }
    setManual(value)
    setError('')
  }
  function pane(which: 'left' | 'right') {
    if (which === 'left') {
      setTree(!tree)
      if (!tree && innerWidth < 1150) setSide(false)
    } else {
      setSide(!side)
      if (!side && innerWidth < 1150) setTree(false)
    }
  }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.isComposing) return
      if (e.key === 'Escape') {
        if (confirm) setConfirm(null)
        else if (menu) setMenu(null)
        else if ((trial || busy === 'preview') && !frozen) cancel()
        else if (document.activeElement instanceof HTMLInputElement) document.activeElement.blur()
        else {
          setError('')
          setNotice('')
        }
      }
      if (e.key === '/' && !(e.target instanceof HTMLInputElement) && !confirm) {
        e.preventDefault()
        instructionRef.current?.focus()
      }
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  })

  const toggle = (m: Panel) => setMenu(m === menu ? null : m)
  const commandExample =
    thickness < 8 ? '加厚到 8 mm，安装面和两通孔不动' : '改到 7 mm，保留安装面和两通孔'
  const faces: Face[] = ['mount', 'sole', 'hole1', 'hole2', 'fillet', 'back']
  const controls = (
    <div className="toolbar-pop" data-popover>
      <button
        className="export-btn"
        disabled={!!retry || busy === 'commit'}
        onClick={() => toggle('export')}
        aria-expanded={menu === 'export'}
      >
        <Download size={16} />
        <span>导出</span>
        <ChevronDown size={14} />
      </button>
      {menu === 'export' && (
        <div className="menu pop end-menu">
          <label>
            {partNames[slot]} · 已保存 {version(state.revision)}
          </label>
          {(['sc', 'step'] as const).map((ext) => (
            <a
              key={ext}
              href={
                '/api/projects/' + project + '/files/' + state.revision + '/' + slot + '/design.' + ext
              }
              download
              onClick={() => setMenu(null)}
            >
              <FileBox size={16} />
              {ext === 'sc' ? '可编辑原件 .sc' : '交换模型 .step'}
            </a>
          ))}
          <label>全工程 · 原版与采用版</label>
          <a
            href={'/api/projects/' + project + '/handoff/' + state.revision}
            download
            onClick={() => setMenu(null)}
          >
            <Boxes size={16} />
            工程交接包 .zip
          </a>
        </div>
      )}
    </div>
  )

  return (
    <div className="shell">
      <header>
        <Logo />
        <span className="divide brand-divider" />
        <div className="project-menu" data-popover>
          <button
            className="project-btn"
            disabled={frozen || !!trial || busy === 'preview'}
            onClick={() => toggle('projects')}
            aria-expanded={menu === 'projects'}
          >
            <FolderOpen size={17} />
            <span>{projectNames[project]}</span>
            <ChevronDown size={14} />
          </button>
          {menu === 'projects' && (
            <div className="menu pop">
              <label>切换工程</label>
              {(Object.keys(projectNames) as Project[]).map((p) => (
                <button
                  key={p}
                  onClick={() => {
                    setMenu(null)
                    if (p !== project) openProject(p)
                  }}
                >
                  {p === 'bracket' ? <Box size={17} /> : <Boxes size={17} />}
                  {projectNames[p]}
                  {p === project && <Check size={15} />}
                </button>
              ))}
              <a href={pathPage}>
                <ScanFace size={17} />
                右支架拆出检查
              </a>
              <a href={'?support=1' + querySuffix + '#' + project}>
                <Box size={17} />
                换型支承座
              </a>
              <a href={'?station=1' + querySuffix + '#' + project}>
                <SlidersHorizontal size={17} />
                两规格检测工位
              </a>
            </div>
          )}
        </div>
        <span className="version">{version(state.revision)}</span>
        <span className="save-indicator">
          {busy === 'commit' ? (
            <>
              <LoaderCircle className="spin" size={15} />
              保存中
            </>
          ) : retry ? (
            <>
              <CircleHelp size={15} />
              待确认
            </>
          ) : trial ? (
            <>
              <CircleDot size={15} />
              待采用
            </>
          ) : (
            <>
              <CheckCheck size={16} />
              已保存
            </>
          )}
        </span>
        <div className="header-actions">
          <a
            className="practice-link"
            target="_blank"
            rel="noopener"
            href={'?practice=1&entry=1' + querySuffix + '#' + project}
            title="新标签页打开独立的双测点设计练习"
          >
            <Layers3 size={16} />
            设计练习
          </a>
          <Tool
            title="撤销上次采用"
            disabled={state.revision <= 1 || !!trial || !!busy || !!retry}
            onClick={() => restore(state.revision - 1)}
          >
            <Undo2 />
          </Tool>
          <div data-popover className="toolbar-pop">
            <Tool title="版本历史" onClick={() => toggle('history')} active={menu === 'history'}>
              <History />
            </Tool>
            {menu === 'history' && (
              <div className="menu history pop end-menu">
                <label>版本历史 · 恢复会生成新版本</label>
                <a
                  className="rs-entry"
                  href={'?practice=1&records=&concept=' + querySuffix}
                  target="_blank"
                  rel="noreferrer"
                >
                  从设计委托出发 · 总体方案
                </a>
                <a
                  className="rs-entry"
                  target="_blank"
                  rel="noreferrer"
                  href={'?practice=1&records=' + querySuffix}
                >
                  工位方案 · 打开另存的设计
                </a>
                {state.history.map((entry, i) => (
                  <button
                    disabled={i === 0 || !!trial || !!busy || !!retry}
                    key={entry.revision}
                    onClick={() => restore(entry.revision)}
                  >
                    <strong>{version(entry.revision)}</strong>
                    <span>
                      {entry.label}
                      <small>
                        {new Date(entry.created_at).toLocaleString('zh-CN', { hour12: false })}
                      </small>
                    </span>
                    {i === 0 ? <Check size={15} /> : <Undo2 size={15} />}
                  </button>
                ))}
              </div>
            )}
          </div>
          <Tool title="重新载入工程" onClick={reload} disabled={!!busy || (!!trial && !retry)}>
            <RefreshCw />
          </Tool>
          <span className="divide" />
          <Tool title="显示或收起结构树" active={tree} onClick={() => pane('left')}>
            <PanelLeft />
          </Tool>
          <Tool title="显示或收起设计面板" active={side} onClick={() => pane('right')}>
            <PanelRight />
          </Tool>
          {controls}
        </div>
      </header>

      <main>
        {tree ? (
          <aside className="structure">
            <div className="heading">
              <Layers3 size={17} />
              <h2>模型结构</h2>
              <Tool title="收起结构树" onClick={() => setTree(false)}>
                <PanelLeft />
              </Tool>
            </div>
            <div className="search">
              <Search size={15} />
              <input
                placeholder="查找零件或特征"
                aria-label="查找零件或特征"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="tree-nodes">
              {slotsOf(shown).map((s) => {
                const found = partNames[s].includes(query)
                  ? faces
                  : faces.filter((f) => faceNames[f].includes(query))
                if (!found.length) return null
                const open = expanded[s] || !!query
                return (
                  <div key={s} className="node">
                    <div className={'row' + (s === slot && face === 'part' ? ' selected' : '')}>
                      <button
                        className="caret"
                        aria-label={'展开或折叠' + partNames[s]}
                        aria-expanded={open}
                        onClick={() => setExpanded({ ...expanded, [s]: !open })}
                      >
                        {open ? <ChevronDown /> : <ChevronRight />}
                      </button>
                      <button className="tree-name" onClick={() => choose({ slot: s, face: 'part' })}>
                        <Box size={16} />
                        {partNames[s]}
                      </button>
                    </div>
                    {open && (
                      <div className="leaves">
                        {found.map((f) => (
                          <button
                            key={f}
                            className={'row' + (s === slot && face === f ? ' selected' : '')}
                            onClick={() => choose({ slot: s, face: f })}
                          >
                            {f.startsWith('hole') ? (
                              <CircleDot />
                            ) : f === 'mount' ? (
                              <ScanFace />
                            ) : (
                              <SquareDashed />
                            )}
                            {faceNames[f]}
                            {f === 'mount' && <LockKeyhole size={13} />}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })}
              {!!query &&
                !slotsOf(shown).some(
                  (s) => partNames[s].includes(query) || faces.some((f) => faceNames[f].includes(query))
                ) && <div className="no-match">未找到匹配的特征</div>}
            </div>
            <div className="structure-end">
              <span>原生模型</span>
              <b>{report.featureCount} 个特征</b>
            </div>
          </aside>
        ) : (
          <div className="rail">
            <Tool title="展开模型结构" onClick={() => pane('left')}>
              <Layers3 />
            </Tool>
            {slotsOf(shown).map((s) => (
              <Tool
                key={s}
                title={partNames[s]}
                active={s === slot}
                onClick={() => choose({ slot: s, face: 'part' })}
              >
                {s === 'single' ? (
                  <Box />
                ) : (
                  <span className="slot-name">{s === 'right' ? '右' : '左'}</span>
                )}
              </Tool>
            ))}
            <Tool
              title="选择安装面"
              active={face === 'mount'}
              onClick={() => choose({ slot, face: 'mount' })}
            >
              <ScanFace />
            </Tool>
            <Tool
              title="查看孔位"
              onClick={() => {
                choose({ slot, face: 'hole1' })
                setInspecting(true)
                setSide(true)
              }}
            >
              <CircleDot />
            </Tool>
          </div>
        )}
        <section className="workspace" aria-label="设计空间">
          <Viewport
            parts={shown}
            selection={selection}
            onSelect={choose}
            onCpu={setCpu}
            focusTick={focusTick}
            isPreview={!!compare}
          />
          <div className="prompt-area">
            {(busy || error || notice || pathNotice) && (
              <div className={'notice' + (error || pathNotice ? ' error' : '')} role="status">
                {busy ? (
                  <LoaderCircle className="spin" size={17} />
                ) : error || pathNotice ? (
                  <CircleHelp size={17} />
                ) : (
                  <CircleCheck size={17} />
                )}
                <span>
                  {busy === 'preview'
                    ? '正在核对工程与几何…'
                    : busy === 'reload'
                      ? '正在核对工程版本…'
                      : busy === 'commit'
                        ? '正在核验文件并保存…'
                        : error || notice || pathNotice}
                </span>
                {pathNotice && (
                  <a href={pathPage.replace('#pair', '&revision=' + state.revision + '#pair')}>
                    查看位置
                  </a>
                )}
                {busy === 'preview' ? (
                  <button onClick={cancel}>
                    <Square size={12} /> 停止
                  </button>
                ) : retry ? (
                  <button onClick={() => commit(undefined, retry)}>原操作重试</button>
                ) : (
                  !busy && (
                    <Tool title="关闭消息" onClick={() => mark('')}>
                      <X />
                    </Tool>
                  )
                )}
              </div>
            )}
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault()
                void preview('text')
              }}
            >
              <div className="composer-main">
                <Sparkles className="spark" size={20} />
                <input
                  ref={instructionRef}
                  type="text"
                  maxLength={200}
                  value={instruction}
                  disabled={frozen}
                  aria-label="设计指令"
                  placeholder={'试试「' + commandExample + '」'}
                  onChange={(e) => {
                    if (busy === 'preview') invalidate()
                    setInstruction(e.target.value)
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && e.nativeEvent.isComposing) e.preventDefault()
                  }}
                />
                <button
                  className="send"
                  aria-label="发送设计指令"
                  title="生成候选 (Enter)"
                  type="submit"
                  disabled={frozen || !!trial || !instruction.trim()}
                >
                  <ArrowUp size={20} />
                </button>
              </div>
              <div className="composer-meta">
                <span className="engine-mode">
                  {state.deepseek ? (
                    <label>
                      <input
                        type="checkbox"
                        checked={deepseek}
                        onChange={(e) => setDeepseek(e.target.checked)}
                      />
                      {deepseek ? 'DeepSeek · 将发送指令' : '使用 DeepSeek'}
                    </label>
                  ) : (
                    <>
                      <span className="dot" />
                      本地指令
                    </>
                  )}
                </span>
                <span className="meta-divider" />
                <button
                  type="button"
                  disabled={frozen || busy === 'preview'}
                  onClick={() => {
                    setInstruction(commandExample)
                    instructionRef.current?.focus()
                  }}
                >
                  填入示例
                </button>
                <span className="scope-text">
                  {partNames[slot]} · {faceNames[face]}
                </span>
              </div>
            </form>
          </div>
        </section>
        {side && (
          <aside className="inspector">
            <div className="heading">
              <SlidersHorizontal size={17} />
              <h2>设计参数</h2>
              <Tool title="收起设计面板" onClick={() => setSide(false)}>
                <PanelRight />
              </Tool>
            </div>
            <div className="inspector-scroll">
              <section className="ins-group">
                <div className="part-heading">
                  <div className="part-glyph">
                    <Box size={21} />
                  </div>
                  <div>
                    <h3>{partNames[slot]}</h3>
                    <small>{face === 'part' ? '实体零件' : '已选 · ' + faceNames[face]}</small>
                  </div>
                  <span className="unit-flag">mm</span>
                </div>
                {project === 'pair' && (
                  <>
                    <div className="segmented">
                      {slotsOf(shown).map((s) => (
                        <button
                          key={s}
                          onClick={() => choose({ slot: s, face: 'part' })}
                          className={slot === s ? 'active' : ''}
                        >
                          {partNames[s]}
                        </button>
                      ))}
                    </div>
                    <div className="inline-note">
                      {shared ? '两侧共用定义，试算仅派生当前侧。' : '当前侧独立编辑，另一侧保持原样。'}
                    </div>
                  </>
                )}
                <form
                  className="manual"
                  onSubmit={(e) => {
                    e.preventDefault()
                    void preview('manual')
                  }}
                >
                  <label htmlFor="base-size">底板厚度</label>
                  {trial && (
                    <div className="diff">
                      {size(thickness)} <ArrowRight size={14} /> {size(next!)} mm
                    </div>
                  )}
                  <div className="manual-row">
                    <div className="number-box">
                      <input
                        id="base-size"
                        ref={input}
                        type="number"
                        inputMode="decimal"
                        step="0.01"
                        min="4"
                        max="12"
                        required
                        disabled={frozen}
                        value={manual}
                        onChange={(e) => changeManual(e.target.value)}
                      />
                      <span>mm</span>
                    </div>
                    <button
                      className="secondary"
                      type="submit"
                      disabled={frozen || !changed || !!trial || busy === 'preview'}
                    >
                      试算
                      <CornerDownLeft size={13} />
                    </button>
                  </div>
                  <div className="range">可调范围 4 – 12 mm</div>
                </form>
              </section>
              <section className="ins-group">
                <div className="subheading">
                  保留条件 <LockKeyhole size={14} />
                </div>
                <button
                  className={'property' + (face === 'mount' ? ' focused' : '')}
                  onClick={() => choose({ slot, face: 'mount' })}
                >
                  <ScanFace />
                  <span>安装面</span>
                  <b>Z = 0.00</b>
                </button>
                <button
                  className={'property' + (face.startsWith('hole') ? ' focused' : '')}
                  onClick={() => choose({ slot, face: face === 'hole1' ? 'hole2' : 'hole1' })}
                >
                  <CircleDot />
                  <span>孔位与贯通</span>
                  <b>2 × ⌀8</b>
                </button>
                <button
                  className="link-btn"
                  onClick={() => {
                    choose({ slot, face: 'mount' })
                    setFocus((n) => n + 1)
                  }}
                >
                  正对安装面查看
                  <ArrowRight size={13} />
                </button>
              </section>
              <section className="ins-group">
                <button
                  className="subheading evidence"
                  onClick={() => setInspecting((v) => !v)}
                  aria-expanded={inspecting}
                >
                  几何复核
                  <span className="passed">
                    <CircleCheck size={14} />
                    已通过
                  </span>
                  {inspecting ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                </button>
                <dl>
                  <div>
                    <dt>实测板厚</dt>
                    <dd>{size(report.samples[0])} mm</dd>
                  </div>
                  <div>
                    <dt>贯通孔</dt>
                    <dd>{report.holes.filter((h) => h.through).length} / 2</dd>
                  </div>
                  <div>
                    <dt>实体体积</dt>
                    <dd>{report.volume.toLocaleString('zh-CN', { maximumFractionDigits: 2 })} mm³</dd>
                  </div>
                </dl>
                {inspecting && (
                  <>
                    <dl className="more-data">
                      <div>
                        <dt>三处板厚</dt>
                        <dd>{report.samples.map(short).join(' · ')} mm</dd>
                      </div>
                      <div>
                        <dt>基准面 Z</dt>
                        <dd>{report.mountZ.map(short).join(' · ')}</dd>
                      </div>
                      {report.holes.map((h, i) => (
                        <div key={i}>
                          <dt>孔 {i + 1} 中心</dt>
                          <dd>({h.center.join(', ')})</dd>
                        </div>
                      ))}
                      <div>
                        <dt>孔内净空检测</dt>
                        <dd>{report.holes.reduce((s, h) => s + h.clearRays, 0)} / 10</dd>
                      </div>
                    </dl>
                    <p className="inline-note">
                      OCCT 独立读取 STEP。仅核对本样件名义几何，未验证制造能力和受力性能。
                    </p>
                  </>
                )}
                {project === 'pair' && (
                  <>
                    <dl>
                      <div>
                        <dt>零件原点 · 装配系</dt>
                        <dd>({current.translation.join(', ')})</dd>
                      </div>
                      {inspecting &&
                        report.holes.map((hole, i) => (
                          <div key={i}>
                            <dt>孔 {i + 1} · 装配 XY</dt>
                            <dd>
                              ({hole.center[0] + current.translation[0]},{' '}
                              {hole.center[1] + current.translation[1]})
                            </dd>
                          </div>
                        ))}
                    </dl>
                    {!busy && !trial && !retry && (
                      <a className="link-btn" href={pathPage}>
                        检查右支架拆出路径
                        <ArrowRight size={13} />
                      </a>
                    )}
                  </>
                )}
              </section>
            </div>
            {trial && (
              <div className="review">
                <div className="review-title">
                  <CircleCheck size={17} />
                  {trial.label}
                </div>
                <div className="segmented">
                  <button className={before ? 'active' : ''} onClick={() => setBefore(true)}>
                    原版 {version(trial.base)}
                  </button>
                  <button className={!before ? 'active' : ''} onClick={() => setBefore(false)}>
                    候选
                  </button>
                </div>
                <div className="review-actions">
                  <button className="secondary" disabled={frozen} onClick={cancel}>
                    取消
                  </button>
                  <button className="primary" disabled={frozen || before} onClick={() => commit()}>
                    <Check size={16} />
                    采用修改
                  </button>
                </div>
              </div>
            )}
          </aside>
        )}
        {!side && trial && (
          <button className="primary reopen" onClick={() => pane('right')}>
            比较与采用
          </button>
        )}
      </main>
      <footer>
        <span className="foot-left">
          <span className="dot" />
          {cpu ? 'CPU 显示' : 'WebGL 2'}
          <i />
          正交投影
        </span>
        <span className="foot-hint">
          <MousePointer2 size={13} /> 拖动旋转 <i /> Shift + 拖动平移 <i /> 滚轮缩放
        </span>
        <span className="foot-right">
          SolidCraft {report.engine}
          <i />
          mm
        </span>
      </footer>
      {confirm && (
        <div className="backdrop" onMouseDown={() => setConfirm(null)}>
          <section
            className="dialog pop"
            role="dialog"
            aria-modal="true"
            aria-labelledby="restore-title"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <h2 id="restore-title">恢复到 {version(confirm.revision)}？</h2>
            <p>
              将以「{confirm.label}」为基础创建新版本。{project === 'pair' ? '左右支架会一起恢复。' : ''}
              当前已保存版本仍可在历史中查看。
            </p>
            <div className="dialog-actions">
              <button className="secondary" autoFocus onClick={() => setConfirm(null)}>
                取消
              </button>
              <button className="primary" onClick={() => commit(confirm.revision)}>
                确认恢复
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

function App() {
  const [project, setProject] = useState<Project>(() => (location.hash === '#pair' ? 'pair' : 'bracket'))
  const [state, setState] = useState<State>()
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const openProject = (next: Project) => {
    location.replace('#' + next)
    setState(undefined)
    setProject(next)
  }
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    request<State>(project, undefined, controller.signal)
      .then((json) => {
        if (!controller.signal.aborted) setState(json)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(toMessage(err))
      })
    return () => controller.abort()
  }, [project, reload])
  if (!state)
    return (
      <div className="launch">
        <Logo />
        {error ? (
          <>
            <p>{error}</p>
            <button className="secondary" onClick={() => setReload((v) => v + 1)}>
              重试
            </button>
          </>
        ) : (
          <p>
            <LoaderCircle className="spin" size={18} />
            正在读取 {projectNames[project]}…
          </p>
        )}
      </div>
    )
  return <Workbench key={project} initial={state} openProject={openProject} />
}

const Practice = lazy(() => import('./Practice'))
const route = new URLSearchParams(location.search)
createRoot(document.getElementById('root')!).render(
  route.has('practice') ? (
    <Suspense
      fallback={
        <div className="launch">
          <Logo />
          准备双测点练习…
        </div>
      }
    >
      <Practice brand={<Logo />} />
    </Suspense>
  ) : route.has('support') ? (
    <Support brand={<Logo />} />
  ) : route.has('station') ? (
    <Station brand={<Logo />} />
  ) : route.has('withdraw') ? (
    <Withdrawal brand={<Logo />} />
  ) : (
    <App />
  )
)
