import type { Detail, DetailRecord, DetailSpec, RecordItem } from './batchStudy'
import type { Ref } from './recordStudy'

export type RequestShape =
  | { review: Ref; identity: string | null }
  | { spec: DetailSpec; base: Ref | null }
type Ticket = { attempt: string; request: RequestShape; fresh: boolean }
export type Movement = { diameter: number; reach: number; reused: boolean }
export type Read = { record: DetailRecord | null; preview: Detail; positions: Movement[] }

function same(a: Ref | null, b: Ref | null) {
  return a === null || b === null ? a === b : a.id === b.id && a.seal === b.seal
}

function verify(ok: unknown): asserts ok {
  if (!ok) throw Error('核对结果不完整或与本次试改不一致，请重试。')
}

export function receipt(rows: Movement[]) {
  const used = rows.filter((v) => v.reused)
  if (!used.length) return '两批均已重算'
  if (used.length === 2) return '两批沿用已核对结果'
  return 'Ø' + rows.find((v) => !v.reused)!.diameter + ' 重算，Ø' + used[0].diameter + ' 沿用'
}

async function hash(raw: string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw))
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('')
}

// Accept only this attempt, the reviewed work order, two checked positions, a sealed
// result and clean EOF. Partial messages may update progress only.
export async function readAssembly(
  response: Response,
  ticket: Ticket,
  base: RecordItem,
  signal: AbortSignal,
  progress: (text: string) => void
): Promise<Read> {
  const { attempt, request, fresh } = ticket
  const opening = 'identity' in request
  verify(same(opening ? request.review : request.spec.review, base.ref))
  verify(
    response.ok &&
      response.body &&
      response.headers.get('content-type')?.split(';')[0] === 'application/x-ndjson'
  )
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  const order = base.proof.report.states.map((v) => v.diameter)
  const positions: Movement[] = []
  let current: Ref | null = null
  let candidate: Read | undefined
  let fingerprint = ''
  let index = 0,
    bytes = 0,
    buf = ''
  try {
    while (true) {
      signal.throwIfAborted()
      const part = await reader.read()
      signal.throwIfAborted()
      if (part.done) {
        buf += decoder.decode()
        break
      }
      bytes += part.value.byteLength
      verify(bytes <= 24 * 1024 * 1024)
      buf += decoder.decode(part.value, { stream: true })
      let end
      while ((end = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, end + 1)
        buf = buf.slice(end + 1)
        const event = JSON.parse(line)
        verify(event.attempt === attempt && index < 6)
        if (event.type === 'error') {
          if (event.reason === 'changed') throw Error('装配版本或设计依据已变化，请重开最新机械版。')
          if (event.reason === 'input') throw Error('外伸或安装条件不符合评审，调整后重试。')
          throw Error('未能核实原件、几何或交接包，请检查资料后重试。')
        }
        if (index === 0) {
          verify(event.type === 'source' && event.origin === base.proof.fingerprint)
          current = event.record
          verify(current === null || (current?.id && current?.seal))
          if (opening) verify(!request.identity || request.identity === current?.id)
          else verify(same(request.base, current))
          progress('已读两份原件，核对定位与量程…')
        } else if (index === 1) {
          verify(event.type === 'plan' && typeof event.reused === 'boolean' && (!fresh || !event.reused))
          verify(order.length === 2 && JSON.stringify(event.order) === JSON.stringify(order))
          progress('核对 Ø' + order[0] + ' 的止挡和工具…')
        } else if (index <= 3) {
          verify(
            event.type === 'position' &&
              event.diameter === order[index - 2] &&
              Number.isFinite(event.reach) &&
              typeof event.reused === 'boolean' &&
              (!fresh || !event.reused)
          )
          positions.push({ diameter: event.diameter, reach: event.reach, reused: event.reused })
          progress(
            index === 2
              ? 'Ø' + order[0] + (event.reused ? ' 沿用，核对 Ø' : ' 已重算，核对 Ø') + order[1] + '…'
              : '复查原件和机械版本…'
          )
        } else if (index === 4) {
          verify(
            event.type === 'result' &&
              (event.record === null || event.record?.ref) &&
              same(event.record?.ref ?? null, current)
          )
          const states = event.preview.report.states
          verify(
            event.preview.report.origin === base.proof.fingerprint &&
              states.length === 2 &&
              positions.every(
                (p, i) => p.diameter === states[i].diameter && p.reach === states[i].axial.reach
              )
          )
          candidate = { record: event.record, preview: event.preview, positions }
          fingerprint = await hash(line)
          signal.throwIfAborted()
        } else {
          verify(event.type === 'done' && fingerprint && event.sha256 === fingerprint)
        }
        index++
      }
    }
    signal.throwIfAborted()
    verify(index === 6 && !buf.length && candidate)
    return candidate
  } catch (e) {
    void reader.cancel().catch(() => {})
    if (e instanceof TypeError || e instanceof SyntaxError)
      throw Error('核对中断，请重试。上次结果仍保留。')
    throw e
  } finally {
    reader.releaseLock()
  }
}

export async function follow(
  request: RequestShape,
  fresh: boolean,
  base: RecordItem,
  signal: AbortSignal,
  progress: (text: string) => void
) {
  const ticket = { attempt: crypto.randomUUID(), request, fresh }
  const response = await fetch('/api/practice/mechanisms/progress', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
    body: JSON.stringify(ticket),
    signal,
  })
  return readAssembly(response, ticket, base, signal, progress)
}
