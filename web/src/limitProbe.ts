import type { XYZ } from './model'

// Derive the endpoints from the displayed extreme, including a base wider than the bracket.
export function limitProbe(
  kind: 'bearing' | 'outside',
  mount: number[],
  base: number[],
  limit: number
): { label: string; points: XYZ[] } {
  if (kind === 'bearing') {
    const left = Math.max(base[0], mount[0])
    const right = Math.min(base[3], mount[3])
    return {
      label: right >= left ? '底脚贴合宽度' : '底脚离开基座',
      points: [
        [left, mount[1], base[5]],
        [right, mount[1], base[5]],
      ],
    }
  }
  const face = base[3] > mount[3] ? base : mount
  return {
    label: '外侧空间余量',
    points: [
      [face[3], face[1], face[5]],
      [limit, face[1], face[5]],
    ],
  }
}

export function margins(row: { seat: number; bearing: number; outside: number }) {
  return (['seat', 'bearing', 'outside'] as const).map((k) => [k, row[k]] as const)
}
