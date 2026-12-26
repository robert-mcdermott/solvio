import { useRef } from 'react'
import { download } from './api'
import { gapSummary } from './releaseHistory'

export type Sensitivity = {
  rows: {
    label: string
    n: number
    term: { label: string; value: number; low: number; high: number }
    digests: string[]
  }[]
  scaleCheck?: {
    n: number
    patterns: { field: string; multiplier: number; offset: number }[]
    onOriginalScale?: { value: number; low: number; high: number }
    note?: string
  }
  timing?: {
    clock: string
    targets: string[]
    window: string
    shifted?: number[]
    rows?: Sensitivity['rows']
    delta?: number
    contrast?: number
  }
  common?: number
  rosterSize?: number
  gaps?: { field: string; recovered: number; lost: number }[]
  availability?: { note: string; rows?: Sensitivity['rows']; delta?: number; contrast?: number }
  left?: number
  entered?: number
  missingNow?: number
  missingBefore?: number
  changed?: Record<string, number>
  delta?: number
  sharedDelta?: number
  explanation: string
}

export function membershipNote(s: Sensitivity) {
  if (s.common === undefined) return ''
  const changes = Object.entries(s.changed ?? {}).filter(([, count]) => count)
  return (
    s.common +
    ' participants contributed to both fits. ' +
    s.entered +
    ' entered the analysis (' +
    s.missingBefore +
    ' previously missing model data). ' +
    s.left +
    ' left the analysis (' +
    s.missingNow +
    ' now missing model data). ' +
    (s.common === 0
      ? ''
      : changes.length
        ? 'Fields that changed among shared complete cases · ' +
          changes.map(([name, n]) => name + ' (' + n + ')').join(', ') +
          '.'
        : 'The shared complete cases have unchanged model fields.')
  )
}

export function ReleaseComparison({
  data,
  ratio,
  scale,
}: {
  data: Sensitivity
  ratio: boolean
  scale: string
}) {
  const { rows } = data
  return (
    <section aria-label="Study release comparison">
      <h4>
        {data.timing
          ? 'Did visit timing affect the shift?'
          : 'Did the estimate change for the same participants?'}
      </h4>
      {data.timing && (
        <p>
          Targets for {data.timing.clock} · {data.timing.targets.join(', ')} ± {data.timing.window}.
          Sample sizes count visits. Target fits keep all other fields and the same observations
          within each release.
        </p>
      )}
      {data.scaleCheck?.note && (
        <p className="notice">
          <strong>Check the measurement scale. </strong>
          {data.scaleCheck.note}
        </p>
      )}
      <p>{membershipNote(data)}</p>
      {!!data.gaps?.length && <p>{gapSummary(data)}</p>}
      <EstimateIntervals
        warnScale={!!data.scaleCheck?.patterns.length}
        rows={
          data.timing?.rows
            ? [rows[0], data.timing.rows[0], rows[1], data.timing.rows[1]]
            : data.availability?.rows && rows.length === 4
              ? [
                  rows[0],
                  data.availability.rows[0],
                  rows[1],
                  rows[2],
                  data.availability.rows[1],
                  rows[3],
                ]
              : rows
        }
        ratio={ratio}
        scale={scale}
      />

      <p>{data.explanation}</p>
      <button
        type="button"
        className="link"
        onClick={() =>
          download('release-comparison.json', JSON.stringify(data, null, 2), 'application/json')
        }
      >
        Download comparison JSON
      </button>
    </section>
  )
}

export function EstimateIntervals({
  rows,
  ratio,
  scale,
  history = false,
  warnScale = false,
}: {
  rows: Sensitivity['rows']
  ratio: boolean
  scale: string
  history?: boolean
  warnScale?: boolean
}) {
  const ref = useRef<SVGSVGElement>(null)
  const filename = history ? 'study-history.svg' : 'release-comparison.svg'
  const fmt = (n: number) => String(+n.toPrecision(4))
  const log = ratio && rows.every((r) => r.term.low > 0)
  const transform = log ? Math.log : (n: number) => n
  const base = ratio ? 1 : 0
  const min = transform(Math.min(base, ...rows.map((r) => r.term.low)))
  const max = transform(Math.max(base, ...rows.map((r) => r.term.high)))
  const x = (n: number) => 166 + (225 * (transform(n) - min)) / (max - min || 1)
  const bottom = 44 + rows.length * 46
  function save() {
    if (!ref.current) return
    const plot = ref.current.cloneNode(true) as SVGSVGElement
    plot.setAttribute('color', '#1b3247')
    download(filename, new XMLSerializer().serializeToString(plot), 'image/svg+xml')
  }
  return (
    <>
      <svg
        data-release={history ? undefined : ''}
        ref={ref}
        viewBox={'0 0 640 ' + (bottom + (warnScale ? 29 : 4))}
        role="img"
        aria-label="Primary estimates by release with 95% confidence intervals"
        fontSize={13}
        fontFamily="sans-serif"
        fill="currentColor"
      >
        <text x="5" y="17" fontWeight="bold">
          {scale} for{' '}
          {rows[0].term.label.length > 23
            ? rows[0].term.label.slice(0, 22) + '…'
            : rows[0].term.label}{' '}
          · 95% CI{log ? ' · log scale' : ''}
        </text>
        <text x="625" y="17" textAnchor="end">
          Estimate [lower, upper]
        </text>
        <line
          x1={x(base)}
          x2={x(base)}
          y1="27"
          y2={bottom - 17}
          stroke="currentColor"
          strokeDasharray="4 3"
          opacity=".6"
        />
        <text x={x(base)} y={bottom} textAnchor="middle">
          {base}
        </text>
        {warnScale && (
          <text x="5" y={bottom + 22} fontWeight="bold" fontSize={12}>
            Raw estimates · Check measurement scales before comparing releases.
          </text>
        )}
        {rows.map(({ label, n, term }, i) => {
          const y = 47 + i * 46
          const color = (history ? i === 0 : label.startsWith('Original')) ? '#158c88' : '#cc7036'
          return (
            <g key={i}>
              <title>
                {label} · n = {n} · {term.value} [{term.low}, {term.high}]
              </title>
              <text x="5" y={y}>
                {label.length > 19 && history ? i + ' · ' + label.slice(0, 12) + '…' : label}
              </text>
              <text x="5" y={y + 15} fontSize={11}>
                n = {n}
              </text>
              <line
                x1={x(term.low)}
                x2={x(term.high)}
                y1={y}
                y2={y}
                stroke={color}
                strokeWidth={3}
              />
              <circle cx={x(term.value)} cy={y} r={5} fill={color} />
              <text x="625" y={y + 4} textAnchor="end">
                {fmt(term.value)} [{fmt(term.low)}, {fmt(term.high)}]
              </text>
            </g>
          )
        })}
      </svg>
      <button type="button" className="link" onClick={save}>
        {history ? 'Download history SVG' : 'Download comparison SVG'}
      </button>
    </>
  )
}
