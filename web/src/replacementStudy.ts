import type { MeshData, XYZ } from './model'
import type { End, Land, Sample, Shaft, Study } from './shaftStudy'
import type { Setup } from './retainerStudy'
import type { Exercise } from './practiceData'
import type { Result } from './windowStudy'
import type { Ref, Control } from './recordStudy'

export type Incoming = Sample | 'translated' | 'local'
export type Query = {
  strategy?: 'nearest'
  base: Ref
  selection: { basis: string; target: string; end: string } | null
} & (
  | { sample: Exclude<Incoming, 'local'> }
  | { sample: 'local'; sha256: string; size: number; axis: string | null }
)
type FaceDetail = { sha256: string; basis: string; center: XYZ; volume: number; rotation: XYZ[] }
type State = {
  target: Land | null
  end: End
  center: XYZ
  support: Study['support']
  rays: Study['rays']
}
type Measured = {
  contacts: Record<
    'head' | 'seat' | 'neighbor' | 'stop' | 'carrier' | 'base',
    { gap: number; volume: number; status: 'contact' | 'separate' | 'interference' }
  >
  area: number
  ok: boolean
}
type Witness = { y: number; entry: boolean; support: string; edges: number[]; hits: string[] }
type Projection = {
  reach: number
  y: number
  slack: number
  axes: number[][]
  fixed: string
  parent: string
  geometry: Measured
  at: State
  extremes: Witness[]
  rebuild: string[]
  fixedIssues: string[]
}
export type Review = {
  control?: Control
  impact?: {
    available: number[] | null
    nearest: number | null
    delta: number | null
    requiresChange: boolean
  }
  format: string
  provisional: true
  query: Query
  old: FaceDetail
  new: FaceDetail
  source: string
  choices: { land: Land; overlap: number; hits: string[] }[]
  changes: { y: [number, number]; old: number; new: number }[]
  original: State
  current: State
  outcome: 'same' | 'choose' | 'blocked' | 'fixing' | 'keep' | 'rebuild'
  reach: number
  axes: number[][]
  setup: Setup
  before: Measured
  after: Measured
  limits: {
    window: [number, number] | null
    reason: string
    slack: number | null
    extremes: Witness[]
    issues: string[]
  } | null
  proposal: Projection | null
}
export type Receipt = { report: Review; fingerprint: string }
export type Assessment = Receipt & {
  oldPart: Shaft
  newPart: Shaft
  oldStudy: Study
  newStudy: Study
  nextStudy: Study | null
  stop: MeshData
  proposedStop: MeshData | null
  data: Exercise
  result: Result
}
