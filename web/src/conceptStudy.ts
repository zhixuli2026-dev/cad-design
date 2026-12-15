import {
  checkRecord,
  checkView,
  equal,
  defaults,
  uid,
  type Preview,
  type RecordItem,
  type Query,
  type Row,
} from './batchStudy'
import { fileHeader, type LocalPart } from './localStep'
import type { Ref } from './recordStudy'

export type Facts = {
  target: 'read' | 'axis' | 'top' | 'missing'
  cycle: 'read' | 'batch' | 'continuous' | 'missing'
  height: number | null
  tolerance: number | null
  diameterTolerance: number | null
  microns: number | null
  pitch: number | null
  oneStop: boolean
  protected: boolean
}
export type Request = { brief: string; parts: Query['parts']; facts: Facts }
export type Save = {
  request: Request
  expected: string
  operation: string
  choice: 'exchange'
  title: string
  confirm: string[]
}
type Option = {
  diameter: number
  angle: number
  interval: number[]
  contact: number[]
  flank: boolean
  grid: number
  height: number | null
  possible: boolean
  margin: number | null
  extremes: number[] | null
}
type Scheme = { id: string; name: string; finding: string; process: string; reverse: string }
type Commission = {
  format: string
  model: string
  request: Request
  intent: {
    target: Facts['target']
    cycle: Facts['cycle']
    corrected: boolean
    words: string[]
    issues: string[]
  }
  inputs: { diameter: number; axis: string; length: number; lands: string[]; sha256: string }[]
  issues: string[]
  functions: [string, string][]
  study: {
    angle: number | null
    recommendation: 'exchange' | 'investigate' | 'clarify'
    plans: Scheme[]
    options: Option[]
  }
  ready: boolean
  review: string | null
}
export type Result = { record: Commission; seal: string; preview: Preview | null; edition?: RecordItem }
export type Page = { items: (Row | { unavailable: string })[]; more: boolean }
export const empty: Facts = {
  target: 'read',
  cycle: 'read',
  height: null,
  tolerance: null,
  diameterTolerance: null,
  microns: null,
  pitch: null,
  oneStop: false,
  protected: false,
}
export const standard: Facts = {
  ...empty,
  height: 60,
  tolerance: 0.1,
  diameterTolerance: 0.1,
  microns: 30,
  pitch: 22,
  protected: true,
}
export const example =
  '给这两个规格的轴件设计一台检测工位。来料按批切换，允许换型停机。要接到现有检测头下面，头和基座不能挪。你来做总体方案，把决定定位精度和换型的那段做到同事能继续改。工件上方装入和检测时都要让开。别动别的组负责的接口。轴心 Z 为 60±0.10 mm。'
export function check(result: Result, q: Request, id?: string) {
  const { record: r, preview: p, edition } = result
  const fail = () => {
    throw Error('委托、工件或三维结果不一致，请重新比较。')
  }
  if (
    !equal(r.request, q) ||
    !/^([a-f0-9]{64})$/.test(result.seal) ||
    r.format !== 'cad-design/M12-concept-1' ||
    r.model !== 'local-rules' ||
    r.inputs.length !== 2 ||
    r.inputs.some((s, j) => s.sha256 !== q.parts[j].sha256) ||
    r.inputs
      .map((s) => s.diameter)
      .sort()
      .join() !== '20,32' ||
    (p?.fingerprint ?? null) !== r.review ||
    r.ready !== (!r.issues.length && !!p && r.study.recommendation === 'exchange') ||
    !!edition !== !!id
  )
    fail()
  if (id && edition) {
    checkRecord(edition, id)
    if (!r.ready || edition.revision !== 1 || !uid(edition.latest.id) || edition.series !== id) fail()
  }
  if (p) {
    const facts = q.facts
    if (
      !facts.pitch ||
      !facts.microns ||
      !facts.protected ||
      r.intent.target !== 'axis' ||
      r.intent.cycle !== 'batch' ||
      facts.height !== 60 ||
      facts.tolerance !== 0.1 ||
      facts.diameterTolerance !== 0.1 ||
      facts.microns !== 30 ||
      r.study.angle !== 110
    )
      fail()
    checkView(
      p,
      {
        ...defaults,
        pitch: facts.pitch!,
        microns: facts.microns!,
        oneStop: facts.oneStop,
        parts: q.parts,
      },
      edition
    )
    if (
      r.ready &&
      (p.report.decision.outcome === 'blocked' ||
        p.report.states.some(
          (s) =>
            !s.land ||
            !s.terms.side ||
            !r.study.options.some(
              (a) =>
                a.diameter === s.diameter &&
                a.angle === s.cut.angle &&
                a.possible &&
                a.height === s.cut.height
            )
        ))
    )
      fail()
  }
}
const intent = { 'X-Cad-Intent': 'local-workbench' }
export async function send<T>(parts: LocalPart[], form: Request | Save, signal: AbortSignal) {
  const q = 'request' in form ? form.request : form
  if (
    parts.length !== 2 ||
    parts.some((f, i) => !f || q.parts[i].sha256 !== f.sha256 || q.parts[i].size !== f.raw.size)
  )
    throw Error('请核对两份工件。')
  const response = await fetch('/api/practice/concepts/' + ('operation' in form ? 'save' : 'plan'), {
    signal,
    method: 'POST',
    headers: {
      ...intent,
      'Content-Type': 'application/octet-stream',
      'X-Cad-Placement': fileHeader(form),
    },
    body: new Blob(parts.map((f) => f.raw)),
  })
  const data = await response.json()
  if (!response.ok) throw Error(data.detail || '核对失败，请检查工件和委托。')
  return data as T
}
export async function delivery(ref: Ref, signal: AbortSignal) {
  const r = await fetch('/api/practice/concepts/handover', {
    signal,
    method: 'POST',
    headers: { ...intent, 'Content-Type': 'application/json' },
    body: JSON.stringify(ref),
  })
  if (!r.ok) throw Error((await r.json()).detail || '无法复算原件。')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await r.blob())
  a.download = 'concept.zip'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 30000)
}
