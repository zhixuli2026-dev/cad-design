export type Project = 'bracket' | 'pair'
export type Slot = 'single' | 'left' | 'right'
export type Face =
  | 'part'
  | 'mount'
  | 'sole'
  | 'hole1'
  | 'hole2'
  | 'fillet'
  | 'back'
  | 'head'
  | 'stopGuide'
  | 'stopPin'
  | 'slope'
  | 'surface'
export type Selection = { slot: Slot; face: Face; index?: number; instance?: string }
export type Report = {
  ok: boolean
  samples: number[]
  mountZ: number[]
  mountArea: number
  holes: {
    center: [number, number]
    diameter: number
    depth: number
    through: boolean
    clearRays: number
  }[]
  volume: number
  bounds: number[]
  nativeSha256: string
  engine: string
  featureCount: number
  checks: Record<string, boolean>
}
export type Surface = { id: number; role: Face; positions: number[]; indices: number[] }
export type MeshData = { faces: Surface[]; edges: number[][][] }
export type XYZ = [number, number, number]
export type Part = { id: string; mesh: MeshData; report: Report; translation: XYZ }
export type Relation = {
  status: 'interference' | 'contact' | 'separate'
  gap: number
  volume: number
  boxOverlap: boolean
}
export type Fixture = { low: XYZ; high: XYZ; travel: number; interference: boolean; pin: boolean }
export type Withdrawal = {
  revision: number
  definitions: Record<'left' | 'right', string>
  low: XYZ
  high: XYZ
  pin: { low: XYZ; high: XYZ }
  samples: { travel: number; left: Relation; obstacle: Relation; pin: Relation }[]
}
export type Instances = Partial<Record<Slot, Part>>
export type Revision = {
  revision: number
  label: string
  created_at: string
  thicknesses: Record<string, number>
}
export type State = {
  project: Project
  revision: number
  instances: Instances
  history: Revision[]
  deepseek: boolean
}
export type Preview = {
  action: 'preview'
  candidate: string
  base: number
  instance: Slot
  label: string
  epoch: number
  instances: Instances
  source: 'local' | 'manual' | 'deepseek'
}
export type Inspect = { action: 'inspect'; report: Report }
export type PathQuery = { action: 'withdrawal'; base: number; study: Withdrawal }
export const projectNames: Record<Project, string> = { bracket: 'L 形安装支架', pair: '双支架装配' }
export const partNames: Record<Slot, string> = { single: '安装支架', left: '左支架', right: '右支架' }
export const faceNames: Record<Face, string> = {
  part: '支架整体',
  mount: '安装面',
  sole: '底板内侧面',
  hole1: '通孔 1',
  hole2: '通孔 2',
  fillet: '外缘圆角',
  back: '立板端面',
  surface: '侧面',
  head: '检测头',
  stopGuide: '导向座',
  stopPin: '止挡销',
  slope: '支承斜面',
}
export const version = (n: number) => 'V' + String(n).padStart(2, '0')
export const size = (n: number) => n.toFixed(2)
export const slotsOf = (parts: Instances) => Object.keys(parts) as Slot[]

export class ServiceError extends Error {
  constructor(
    message: string,
    public status: number
  ) {
    super(message)
  }
}
export async function request<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch('/api/projects/' + path, {
    method: body ? 'POST' : 'GET',
    signal,
    cache: 'no-store',
    headers: body ? { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok || !data)
    throw new ServiceError(data?.detail || '无法读取工程，请重新连接服务。', response.status)
  return data
}
