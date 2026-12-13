import type { XYZ } from './model'

export function insertion(origin: XYZ, feed: number): XYZ {
  return [origin[0], origin[1], origin[2] + feed - 14]
}
export function summarize(gap: number) {
  const n = Number(Math.abs(gap).toFixed(5))
  return gap < 0
    ? '当前位置侵入 ' + n + ' mm'
    : gap === 0
      ? '当前工具接触下界'
      : '当前位置净距 ' + n + ' mm'
}
