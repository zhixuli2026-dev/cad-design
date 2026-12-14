import type { Inquiry, Approval } from './startStudy'
import type { Query } from './replacementStudy'

export type LocalPart = { name: string; raw: Blob; sha256: string }

export async function readLocalPart(file: File, signal: AbortSignal): Promise<LocalPart> {
  if (!/\.(?:step|stp)$/i.test(file.name)) throw Error('请选择 .step 或 .stp 文件。')
  if (!file.size || file.size > 2 * 1024 * 1024) throw Error('请选择非空 STEP 单件，最大 2 MiB。')
  if (!crypto.subtle) throw Error('请使用本机或 HTTPS 打开工作台，以核对文件摘要。')
  const content = await file.arrayBuffer()
  signal.throwIfAborted()
  if (content.byteLength !== file.size) throw Error('文件长度已变，请重新选择。')
  const hash = await crypto.subtle.digest('SHA-256', content)
  signal.throwIfAborted()
  return {
    name: file.name,
    raw: new Blob([content], { type: 'application/octet-stream' }),
    sha256: Array.from(new Uint8Array(hash), (n) => n.toString(16).padStart(2, '0')).join(''),
  }
}

// Only a copy of the exact bytes and the engineering decision cross the boundary.
// The display name never becomes a server path or a persistent reference.
export function fileHeader(body: object) {
  return JSON.stringify(body).replace(
    /[^\x20-\x7e]/g,
    (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0')
  )
}

export async function postPart<T>(
  action: 'compare' | 'adopt' | 'amend' | 'plan' | 'create',
  file: LocalPart | undefined,
  signal: AbortSignal,
  body: Query | { query: Query } | Inquiry | Approval
) {
  const q = 'query' in body ? body.query : body
  const drafting = action === 'plan' || action === 'create'
  if (
    !file ||
    ('sample' in q ? drafting || q.sample !== 'local' : !drafting) ||
    !('sha256' in q) ||
    file.sha256 !== q.sha256 ||
    file.raw.size !== q.size
  ) {
    throw Error('所选文件已变，请重新对照。')
  }
  const response = await fetch('/api/practice/records/files/' + action, {
    method: 'POST',
    signal,
    headers: {
      'X-Cad-Intent': 'local-workbench',
      'Content-Type': 'application/octet-stream',
      'X-Cad-Placement': fileHeader(body),
    },
    body: file.raw,
  })
  const data = await response.json()
  if (!response.ok) throw Error(data.detail || '请核对本机工件后重试。')
  return data as T
}
