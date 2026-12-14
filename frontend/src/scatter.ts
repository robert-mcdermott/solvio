import type { Correlation } from './correlation'
import type { ColumnWidth } from './figure'

function axis(values: number[], divisions: number) {
  const min = Math.min(...values)
  const max = Math.max(...values)
  const range = max - min
  const fraction = (v: number) => (range ? (v - min) / range : 0.5)
  // Prefer evenly spaced decimal ticks within the observed range.
  const power = 10 ** Math.floor(Math.log10(range / divisions))
  const step = [1, 2, 2.5, 5, 10].map((k) => k * power).find((s) => s >= range / divisions)
  let ticks: number[] = []
  if (step && range) {
    const first = Math.ceil(min / step)
    for (let i = 0; i <= divisions; i++) {
      const v = Number(((first + i) * step).toPrecision(12))
      if (v >= min && v <= max && v > (ticks.at(-1) ?? -Infinity)) ticks.push(v)
    }
  }
  if (ticks.length < 2) ticks = range ? [min, max] : [min]
  const labels = ticks.map((v) => String(v))
  if (labels.some((label) => label.length > 10) && ticks.length > 2)
    ticks = [ticks[0], ticks.at(-1)!]
  return {
    fraction,
    ticks: ticks.map((value) => ({ label: String(value), ratio: fraction(value) })),
  }
}

export function scatterPlot(
  { points }: Pick<Correlation, 'points'>,
  mm: ColumnWidth,
  domain = points,
) {
  if (!points.length) throw Error('A scatter plot requires at least one complete pair.')
  const width = (mm * 72) / 25.4
  const height = mm === 85 ? 192 : 222
  const x = axis(
    domain.map((p) => p.x),
    mm === 85 ? 4 : 7,
  )
  const y = axis(
    domain.map((p) => p.y),
    5,
  )
  const left = 25 + Math.max(14, ...y.ticks.map((t) => t.label.length * 4.6))
  const right = width - 12,
    top = 31,
    bottom = height - 35
  const cx = (t: number) => left + 6 + t * (right - left - 12)
  const cy = (t: number) => bottom - 6 - t * (bottom - top - 12)
  const marks = points.map((p) => ({ cx: cx(x.fraction(p.x)), cy: cy(y.fraction(p.y)) }))
  // Stagger unusually long endpoint labels instead of rounding away small differences.
  const xTicks = x.ticks.map((t) => {
    const x = cx(t.ratio)
    const half = t.label.length * 2.35
    return { ...t, x, labelX: Math.max(half + 4, Math.min(width - half - 4, x)), line: 0 }
  })
  let edge = -Infinity
  for (const tick of xTicks) {
    const half = tick.label.length * 2.35
    if (tick.labelX - half < edge + 3) tick.line = 1
    else edge = tick.labelX + half
  }
  const extra = xTicks.some((t) => t.line) ? 10 : 0
  const yTicks = y.ticks.map((t) => ({ ...t, y: cy(t.ratio) }))
  return { width, height: height + extra, left, right, top, bottom, marks, xTicks, yTicks }
}

// A tap on stacked points selects every row at those exact coordinates.
export function nearestPoint(
  marks: { cx: number; cy: number }[],
  x: number,
  y: number,
  radius: number,
) {
  let distance = radius ** 2,
    index = -1
  marks.forEach(({ cx, cy }, i) => {
    const d = (cx - x) ** 2 + (cy - y) ** 2
    if (d <= distance && (index < 0 || d < distance)) {
      distance = d
      index = i
    }
  })
  return index
}
