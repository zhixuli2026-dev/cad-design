import type { Edition, Ref } from './recordStudy'

export const phases = {
  queued: '等待出件',
  original: '复核原件与定位',
  fence: '重建原挡块',
  parts: '生成止挡与螺钉',
  checking: '核验接触与工具净距',
  storing: '写入并回读固定件包',
  ready: '固定件包已核验',
  failed: '未能完成出件',
  cancelled: '已取消出件',
}
export const problems = {
  source: '原件或设计依据不可用，请先复核本版。',
  compute: '几何重建或实体验证未通过，请先复核工位。',
  storage: '存储未确认写入，请核对存储服务后重试。',
  timeout: '本次计算超时，可重新发起。',
  space: '计算目录空间不足，请检查可用空间后重试。',
  interrupted: '服务多次中断。请在服务稳定后重试。',
  artifact: '固定件包缺失或损坏，可按本版重新生成。',
}
export type Job = {
  id: string
  previous: string | null
  attempt: number
  runs: number
  phase: keyof typeof phases
  failure: keyof typeof problems | null
  created: string
  updated: string
  file: { size: number; sha256: string } | null
}
export type ExportStatus = {
  base: Ref
  revision: number
  series: string
  latest: Ref & { revision: number }
  design: string
  source: string
  land: string
  datum: string
  reach: number
  unit: 'mm'
  job: Job | null
}
export type Recent = {
  items: Array<
    | { id: string; unavailable: true }
    | {
        id: string
        ref: Ref
        series: string
        revision: number
        title: string
        land: string
        reach: number
        phase: Job['phase']
        updated: string
      }
  >
  more: boolean
}
const uuid = (v: string) => /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(v)
const sha = (v: string) => /^[a-f0-9]{64}$/.test(v)
export const running = (j?: Job | null) => !!j && !['ready', 'failed', 'cancelled'].includes(j.phase)

export function assertExport(item: Edition, x: ExportStatus) {
  const j = x.job,
    l = x.latest,
    f = j?.file
  if (
    x.base.id !== item.ref.id ||
    x.base.seal !== item.ref.seal ||
    x.revision !== item.revision ||
    x.series !== item.series ||
    x.design !== item.fingerprint ||
    x.source !== item.dependencies.files[item.dependencies.sample] ||
    x.land !== item.land ||
    x.datum !== item.datum ||
    x.reach !== item.report.reach ||
    x.unit !== 'mm' ||
    !uuid(l.id) ||
    !sha(l.seal) ||
    !Number.isSafeInteger(l.revision) ||
    l.revision < x.revision ||
    (l.revision === x.revision ? l.id !== x.base.id || l.seal !== x.base.seal : l.id === x.base.id) ||
    j === undefined ||
    (j !== null &&
      (item.issues.length > 0 ||
        !uuid(j.id) ||
        !Object.hasOwn(phases, j.phase) ||
        !Number.isSafeInteger(j.attempt) ||
        j.attempt < 1 ||
        !Number.isSafeInteger(j.runs) ||
        j.runs < 0 ||
        (j.attempt === 1
          ? j.previous !== null
          : !j.previous || !uuid(j.previous) || j.previous === j.id) ||
        !Number.isFinite(Date.parse(j.updated)) ||
        !Number.isFinite(Date.parse(j.created)) ||
        (j.phase === 'failed'
          ? !j.failure || !Object.hasOwn(problems, j.failure)
          : j.failure !== null) ||
        (j.phase === 'ready'
          ? !f ||
            !Number.isSafeInteger(f.size) ||
            f.size < 1 ||
            f.size > 16 * 1024 ** 2 ||
            !sha(f.sha256) ||
            !j.runs
          : f !== null)))
  )
    throw Error('出件信息与版本或固定研究不符，请刷新核对。')
}

export function ticket(x: ExportStatus) {
  if (x.job?.phase !== 'ready' || !x.job.file) throw Error('请等本版核验完成。')
  return { base: x.base, id: x.job.id, sha256: x.job.file.sha256 }
}

export async function checkedFile(item: Edition, x: ExportStatus, res: Response) {
  assertExport(item, x)
  const request = ticket(x)
  const file = x.job!.file!
  const wrong = () => {
    throw Error('出件内容与本版不符，已停止下载。')
  }
  if (
    !res.ok ||
    res.headers.get('content-type') !== 'application/zip' ||
    Number(res.headers.get('content-length')) !== file.size ||
    res.headers.get('x-cad-export') !== request.id ||
    res.headers.get('x-cad-record') !== request.base.id ||
    res.headers.get('x-cad-seal') !== request.base.seal ||
    res.headers.get('x-cad-sha256') !== request.sha256
  )
    wrong()
  const bytes = await res.arrayBuffer()
  if (bytes.byteLength !== file.size) wrong()
  const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), (v) =>
    v.toString(16).padStart(2, '0')
  ).join('')
  if (hash !== file.sha256) wrong()
  return {
    bytes,
    name: `m12-${item.series.slice(0, 8)}-v${String(item.revision).padStart(2, '0')}-${item.land}-${item.report.reach}mm-${request.id.slice(0, 8)}.zip`,
  }
}
