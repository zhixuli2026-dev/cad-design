import { useState, useRef } from 'react'
import { mm } from './batchStudy'
import type { Ref } from './recordStudy'
import type { Item } from './insertStudy'
import './receive.css'

export type Brief = {
  title: string
  sha256: string
  operation: string
  series: string
  revision: number
  notice: Ref
  note: string
  angle: number
  bores: number[][]
  originalAngle: number
  height: number
  axisMargin: number
  heights: number[]
  fixedMargin: number
  previousMargin: number
  previousUm: number
  currentUm: number
  oldMargin: number
  selection: { name: string; process: string; reverse: string }
  instruction: string
  duties: [string, string][]
  parts: string[]
  target: { height: number; tolerance: number }
  brief: string
  needsReview: string[]
  production: false
}
export type Receipt = { workspace: string; summary: Brief; source: Item }
export function SourceBrief({ plan }: { plan: Brief }) {
  return (
    <div className="rc-source">
      <p>{plan.brief}</p>
      <p>
        <b>原方案 · {plan.selection.name}</b>
        <br />
        {plan.selection.process}
      </p>
      <p>
        {plan.parts.join('。')}。安装孔距 {mm(Math.abs(plan.bores[1][0] - plan.bores[0][0]), 3)}{' '}
        mm，测头和基座固定，小轴保留 {plan.originalAngle}°。
      </p>
      <details>
        <summary>工艺变化与旧经验</summary>
        <p>{plan.instruction}</p>
        <p>
          原来两批都用 {plan.originalAngle}°。大轴在 ±{plan.previousUm} μm 时轴高余量{' '}
          {mm(plan.previousMargin * 1000, 4)} μm。改为 ±{plan.currentUm} μm 后，沿用原座会超出{' '}
          {mm(-plan.oldMargin * 1000, 4)} μm。旧共角结论已失效。
        </p>
        <p>{plan.selection.reverse}</p>
      </details>
      <details>
        <summary>功能分工和待验证条件</summary>
        {plan.duties.map(([title, body]) => (
          <p key={title}>
            <b>{title}</b>　{body}
          </p>
        ))}
        <p>尚待验证 · {plan.needsReview.join('、')}。没有生产批准。</p>
      </details>
    </div>
  )
}
export function ExportHash({ sha }: { sha: string }) {
  const [ok, show] = useState(false)
  const input = useRef<HTMLTextAreaElement>(null)
  return (
    <details className="rc-hash" key={sha}>
      <summary>交接校验码 · SHA-256</summary>
      <p>随交接单单独提供给接收人，用来核对下载的工程包。</p>
      <textarea
        ref={input}
        aria-label="本版校验码"
        readOnly
        rows={3}
        value={sha}
        onFocus={(e) => e.target.select()}
      />
      <button
        className="ba-link"
        onClick={async () => {
          input.current?.select()
          try {
            await navigator.clipboard.writeText(sha)
            show(true)
          } catch {
            show(false)
          }
        }}
      >
        {ok ? '已复制' : '复制校验码'}
      </button>
    </details>
  )
}
