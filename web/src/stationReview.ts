import type { Choice, Report } from './practiceData'

export type Pitch = 21 | 22
export type Tolerance = 30 | 32
export type Diameter = 20 | 32
export type Topic = 'all' | 'support' | 'holes' | 'access' | 'measure' | 'open'
export type Selection = { pitch: Pitch; microns: Tolerance }

export const components = {
  shaft: 'Ø32 轴件',
  seat: '换型支承座',
  head: '检测头',
  neighbor: '邻件 H',
  carrier: '安装件',
  base: '基座',
  fastener0: '紧固件 −Y',
  fastener1: '紧固件 +Y',
  driver0: '装入工具 −Y',
  driver1: '装入工具 +Y',
  floor: '底部边界',
} as const
export type Component = keyof typeof components

export function identify(id?: string): Component | undefined {
  return id && Object.hasOwn(components, id) ? (id as Component) : undefined
}

export function responsibility(id: Component): Topic {
  switch (id) {
    case 'seat':
    case 'shaft':
      return 'support'
    case 'head':
    case 'neighbor':
      return 'measure'
    case 'driver0':
    case 'driver1':
    case 'floor':
      return 'access'
    default:
      return 'holes'
  }
}

export function impactOf(part: Component, pitch: Pitch) {
  const y = ((part.endsWith('0') ? -1 : 1) * pitch) / 2
  switch (part) {
    case 'shaft':
      return '工件是输入边界。直径变化会改变轴心高度、接触横距、上方取件空间和两条外圆测线。先确认新尺寸范围。'
    case 'seat':
      return '支承座决定接触线和轴心。若改夹角或交线高，重算两规格截面，再核检测头量程、取件路径与换型防错。'
    case 'carrier':
      return '安装件把检测头接到基座。动底脚要核 K1–K3 贴合与边距、两孔紧固、下装通道及 Q08、Q09 测线。检测头位置保持不动。'
    case 'base':
      return '基座位置受保护。修改固定孔组要与安装件同步，重查 P6 偏差、中央支承带、紧固工具及 B7 借孔条件。'
    case 'neighbor':
      return '邻件 H 是受保护边界。收到新版本后，应重查检测头、安装件、取轴路径和两处工具的最近间隙。'
    case 'head':
      return '检测头位置受保护。若量测组变更接口 H12，重查安装面、底脚、两个测点的量程与外圆视线。'
    case 'floor':
      return '底部净深由装配 A6 给定。变更后两侧工具都要从导入起点重查，不能只检查拧紧位置。'
    case 'fastener0':
    case 'fastener1':
      return (
        '对应总装 Y = ' +
        y +
        ' mm 的连接。换紧固件要重查通孔与盲孔配对、余隙、转角和下装通道，并核螺纹与预紧。'
      )
    case 'driver0':
    case 'driver1':
      return (
        '工具对应总装 Y = ' +
        y +
        ' mm。改变长度先核 A6 底界，改变外径还要重查与邻件、支承座和另一位置的避让。'
      )
  }
}

type Study = {
  angle: number
  height: number
  zMin: number
  zMax: number
  xMin: number
  xMax: number
  margin: number
  ok: boolean
  reason: string
}
export type Section = {
  current: Record<Diameter, Study>
  affected: string[]
  common: number[]
  proposal: Record<Diameter, Study> | null
}
export type History =
  | {
      state: 'reference'
      receipt: string
      sha256: string
      contact: number
      protected: number
      room: number
      volume: number
      origins: number[][]
      rays: Record<
        'P01' | 'P02',
        { condition: string; distance: number; margin: number; source: string }
      >
      pending: string[]
    }
  | { state: 'missing' | 'changed' | 'stale' }

export type Board = {
  source: string
  basis: string
  preview: string
  variants: Record<Pitch, { choice: Choice & { digest: string }; history: History }>
  sections: Record<Tolerance, Section>
  initial: Selection | null
  tickets: Record<string, string>
}

export function sameCheck(board: Board, pitch: Pitch, report?: Report) {
  const v = board.variants[pitch]
  return !!(
    report &&
    report.state === 'pass' &&
    report.choice.pitch === pitch &&
    report.choice.driver === v.choice.driver &&
    v.history.state === 'reference' &&
    report.receipt === v.history.receipt
  )
}

type Question = {
  topic: Topic
  diameter?: Diameter
  point?: 'P01' | 'P02'
  impact?: boolean
  instance?: Component
}

export function interpret(raw: string, selected?: Component): Question | undefined {
  // The entire utterance must match. In particular a query cannot grant a change.
  const text = raw
    .trim()
    .replace(/\s+/g, '')
    .replace(/[?？。]$/, '')
    .replace(/^请问/, '')
    .toUpperCase()
  if (
    /^(?:(?:改|调整|更换)(?:它|这个件|这个零件|这里|这个位置)|(?:它|这个零件|这里|这个位置)(?:改动|改了|变化))(?:(?:会)?影响什么|要重查什么|有什么影响|要复核什么)$/.test(
      text
    )
  ) {
    return selected ? { topic: responsibility(selected), impact: true, instance: selected } : undefined
  }
  if (/^改(?:固定)?孔距(?:会)?影响什么$/.test(text)) return { topic: 'holes' }
  if (
    /^(?:这台工位)?(?:两种规格|双规格)(?:分别)?(?:能满足哪些要求|能覆盖哪些要求|都能检测吗|都能用吗|覆盖情况)$/.test(
      text
    )
  )
    return { topic: 'all' }
  if (/^(?:这台工位)?两种规格分别能满足哪些要求[，,]固定孔距改了要重查什么$/.test(text))
    return { topic: 'all', impact: true }
  if (
    /^(?:固定)?孔距(?:从22(?:MM)?改到21(?:MM)?|改了|变化|改成21(?:MM)?|改到21(?:MM)?)(?:要重查什么|有什么影响|影响什么|会影响什么|哪些要复核|要复核什么)$/.test(
      text
    )
  )
    return { topic: 'holes' }
  if (/^(?:支承座|轴高|交线偏差|支承)(?:合格吗|有多少余量|是否满足要求|怎么选|要查什么)$/.test(text))
    return { topic: 'support' }
  const d =
    /^(?:Ø|Φ|直径)?(20|32)(?:MM)?(?:的)?(?:轴件|轴)?(?:满足要求吗|能检测吗|能用吗|还差什么|的轴高余量|轴高合格吗)$/.exec(
      text
    )
  if (d) return { topic: 'support', diameter: d[1] === '20' ? 20 : 32 }
  if (/^(?:工具|短工具|装入工具)(?:能装入吗|能装下吗|够用吗|要留多少空间|会干涉吗)$/.test(text))
    return { topic: 'access' }
  const point =
    /^(P01|P02|两个测点|测线)(?:量程够吗|有没有干涉|有多少余量|还剩多少余量|的量程余量)$/.exec(text)
  if (point) return { topic: 'measure', point: point[1] === 'P02' ? 'P02' : 'P01' }
  if (
    /^(?:还有哪些未决项|还有哪些风险|谁负责什么|材料和工艺定了吗|现在能生产吗|能发图吗|还缺什么)$/.test(
      text
    )
  )
    return { topic: 'open' }
  return undefined
}

export function saveTicket(ticket: string, selected: Selection) {
  const file = URL.createObjectURL(new Blob([ticket], { type: 'application/json' }))
  const a = document.createElement('a')
  a.download = 'M12-review-' + selected.pitch + '-' + selected.microns + '.json'
  a.href = file
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(file), 30000)
}
