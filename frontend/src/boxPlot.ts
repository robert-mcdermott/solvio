import { groupLabel, type BoxReport } from './comparison.ts'
import type { ColumnWidth } from './figure.ts'

export function displayNumber(value: number | null) {
  return value === null ? 'N/A' : String(Number(value.toPrecision(6)))
}

// Work in points, with one linear axis for every group and both print widths.
export function boxPlot(report: BoxReport, mm: ColumnWidth) {
  const { column, groups } = report
  const stats = groups.flatMap((g) => (g.statistics ? [g.statistics] : []))
  const min = Math.min(...stats.map((s) => s.min))
  const max = Math.max(...stats.map((s) => s.max))
  const width = (mm * 72) / 25.4
  const left = mm === 85 ? 75 : 125
  const right = width - (mm === 85 ? 19 : 34)
  const x = (v: number) =>
    min === max ? (left + right) / 2 : left + ((v - min) / (max - min)) * (right - left)
  const positions = mm === 85 ? 2 : 4
  const candidates =
    min === max
      ? [min]
      : Array.from({ length: positions + 1 }, (_, i) =>
          i === positions ? max : min + ((max - min) * i) / positions,
        )
  const labels = candidates.map(displayNumber)
  // Close measurements can collapse to the same rounded tick. Label exact endpoints instead.
  const exact = new Set(labels).size !== candidates.length || labels.some((v) => v.length > 9)
  const ticks: { x: number; label: string; anchor: 'start' | 'end' | 'middle' }[] =
    exact && min !== max
      ? [
          { x: left, label: String(min), anchor: 'start' },
          { x: right, label: String(max), anchor: 'end' },
        ]
      : candidates.map((value, i) => ({ x: x(value), label: labels[i], anchor: 'middle' }))
  const rows = groups.map(({ value, statistics: s, observed, count }, i) => ({
    name: value === null ? 'Missing label' : '“' + value + '”',
    observed,
    count,
    y: 51 + i * 30,
    marks: s && { min: x(s.min), q1: x(s.q1), median: x(s.median), q3: x(s.q3), max: x(s.max) },
    summary: s ? [s.min, s.q1, s.median, s.q3, s.max].join(', ') : 'No observed values',
  }))
  const baseline = 36 + rows.length * 30
  const title =
    column.name + (column.unit ? ' (' + column.unit + ')' : '') + ' by ' + groupLabel(report)
  const description =
    'Minimum, first quartile, median, third quartile and maximum. ' +
    rows
      .map((r) => r.name + ' (' + r.observed + ' of ' + r.count + ' observed) ' + r.summary)
      .join('. ')
  return { title, description, width, left, right, rows, ticks, baseline, height: baseline + 43 }
}
