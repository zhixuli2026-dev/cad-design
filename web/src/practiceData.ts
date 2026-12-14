import type { MeshData, XYZ } from './model'

export type Mode = 'read' | 'tool' | 'light'
export type Choice = {
  axis: number
  pitch: number
  driver: number
  span: number
  fit: number
  play: number
  room: number
  misses: string[]
  saved: number
}
type Bodies = Record<'carrier' | 'base' | 'driver' | 'fastener' | 'floor', MeshData>
export type Exercise = {
  mount: number
  source: string
  original: { layout: Omit<Choice, 'driver' | 'saved'>; volume: number }
  intents: Record<Mode, string>
  rays: {
    code: string
    origin: XYZ
    distance: number
    source: { near: string; far: string; yLow: string; yHigh: string; source: string }
  }[]
  values: { gap: number; width: number; outside: number }
  meshes: Bodies & Record<'head' | 'neighbor' | 'shaft' | 'seat', MeshData>
  shapes: Record<number, Pick<Bodies, 'carrier' | 'base'>>
  short: MeshData
}
export type Plan = { mode: Mode; rows: Choice[]; suggested: Choice | null; preview: string }
export type Report = {
  choice: Choice
  state: 'pass' | 'review' | 'fail'
  meshes: Bodies
  saved: number
  archive?: string
  sha256?: string
  receipt: string
  proof: {
    positions: { floor: { exactGap: number; volume: number } }[]
    protected: number
    contact: number
    plateVolume: number
    rays: { status: string }[]
    certificates: Record<string, { safe: boolean }>
  }
  chain: {
    cases: { rays: { code: string; distance: number; margin: number }[] }[]
    certificates: Record<string, { safe: boolean }>
  }
}
type Bookmark = { source: string; mode: Mode; pitch: number; driver: number; expected: string }
type RecordFile = Bookmark & { sha: string }
const key = 'cad-design.practice.m12.v1'

export function marginBound(rays: { margin: number }[]) {
  return (Math.floor(Math.min(...rays.map((r) => r.margin)) * 10000) / 10000).toFixed(4)
}
export function angularBound(angle: number) {
  return (Math.ceil(angle * 100000) / 100000).toFixed(5)
}

export function choiceOf(rows: Choice[], pitch: number, driver: number) {
  const choice = rows.find((r) => r.pitch === pitch && r.driver === driver)
  if (!choice) throw new Error('原方案与本次授权不符，请重新分析')
  return choice
}

export function matchRecord(raw: string | null, sha: string, source: string): Bookmark {
  const records = JSON.parse(raw || '[]') as RecordFile[]
  const found = records.find((r) => r.sha === sha && r.source === source)
  if (
    !found ||
    !['tool', 'light'].includes(found.mode) ||
    found.driver !== 13 ||
    ![20, 21, 22].includes(found.pitch) ||
    (found.mode === 'tool' && found.pitch !== 22) ||
    !/^[a-f0-9]{64}$/.test(found.expected)
  )
    throw new Error('找不到这份原包。请用下载时的浏览器和网址打开未经修改的练习包。')
  const { mode, pitch, driver, expected } = found
  return { source, mode, pitch, driver, expected }
}

export async function fingerprint(file: Blob) {
  if (!file.size || file.size > 2 * 1024 * 1024) throw new Error('请选择小于 2 MB 的练习 ZIP')
  if (!crypto.subtle) throw new Error('请从本机地址或 HTTPS 重开练习')
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()))
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

export async function recover(file: File, source: string) {
  const sha = await fingerprint(file)
  return matchRecord(localStorage.getItem(key), sha, source)
}

export function download(report: Report, entry: Bookmark) {
  if (report.state !== 'pass' || !report.archive || !report.sha256) throw new Error('请先完成复验')
  const bytes = Uint8Array.from(atob(report.archive), (c) => c.charCodeAt(0))
  const url = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'M12-P' + entry.pitch + '-L' + entry.driver + '.zip'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30000)
  try {
    const old = JSON.parse(localStorage.getItem(key) || '[]') as RecordFile[]
    const records = [
      { ...entry, sha: report.sha256 },
      ...old.filter((x) => x.sha !== report.sha256),
    ].slice(0, 20)
    localStorage.setItem(key, JSON.stringify(records))
    return '已请求下载。用此浏览器和网址可重开最近 20 份原包。'
  } catch {
    return '已请求下载。本机无法保留摘要，此包不能直接重开。'
  }
}

export async function api<T>(path: string, signal: AbortSignal, body?: object): Promise<T> {
  const r = await fetch('/api/practice' + path, {
    signal,
    ...(body
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify(body),
        }
      : {}),
  })
  const data = await r.json()
  if (!r.ok) throw new Error(data.detail || '练习暂不可用，请重试')
  return data
}
