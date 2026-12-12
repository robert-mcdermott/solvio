import { selectedRows, type TimelineData, type YearFilter } from './timeline.ts'

export type ColumnWidth = 85 | 175

// Work in typographic points so changing the column width preserves physical type sizes.
export function publicationFigure(data: TimelineData, filter: YearFilter, mm: ColumnWidth) {
  const selected = selectedRows(data, filter)
  const groups = data.years.filter(([year]) => filter === 'all' || year === filter)
  if (!groups.length) throw new Error('No records in the selected year')
  const max = Math.max(...groups.map(([, count]) => count))
  const step = Math.ceil(max / 5)
  const intervals = Math.ceil(max / step)
  const domain = step * intervals
  const width = (mm * 72) / 25.4
  const left = 49
  const plotWidth = width - left - 23
  const baseline = 42 + groups.length * 17
  const dates = data.searches
    .map((s) => (typeof s.time === 'string' ? s.time.slice(0, 10) : ''))
    .filter((d) => /^\d{4}-\d\d-\d\d$/.test(d))
    .sort()
  const datesLabel =
    dates.length === 0
      ? 'Date unavailable'
      : dates[0] === dates.at(-1)
        ? dates[0]
        : dates[0] + ' to ' + dates.at(-1)
  const failed = data.searches.filter((s) => s.count === null).length
  const subtitle =
    selected.length +
    ' of ' +
    data.rows.length +
    (data.rows.length === 1 ? ' record' : ' records') +
    ' · Capped sample'
  const retrieval =
    (dates.length ? 'Retrieved ' : '') + datesLabel + (failed ? ' · Partial results' : '')
  const bars = groups.map(([year, count], i) => ({
    year,
    count,
    label: String(year ?? 'Unknown'),
    y: 50 + i * 17,
    width: (count * plotWidth) / domain,
    records: selected.filter((row) => row.year === year).map((row) => row.number),
  }))
  const ticks = Array.from({ length: intervals + 1 }, (_, i) => ({
    x: left + (i * plotWidth) / intervals,
    value: i * step,
  }))
  const title = 'Publications by year'
  const limitation = 'These counts cannot establish publication trends.'
  const description = [
    title,
    subtitle,
    bars.map((bar) => bar.label + ' (' + bar.count + ')').join(', '),
    retrieval,
    limitation,
  ].join('. ')
  const metadata = {
    version: 1,
    filter: filter ?? 'unknown',
    total: data.rows.length,
    nonPublications: data.excluded,
    missingYears: data.missing,
    searchRepeats: data.repeats,
    additionalMatches: data.merged,
    limits: data.searches.map((s) => (Number.isInteger(s.limit) ? s.limit : null)),
    failed,
    groups: bars.map(({ year, records }) => ({ year, records })),
  }
  return {
    width,
    height: baseline + 58,
    baseline,
    left,
    plotWidth,
    ticks,
    bars,
    title,
    subtitle,
    retrieval,
    limitation,
    description,
    metadata,
  }
}
