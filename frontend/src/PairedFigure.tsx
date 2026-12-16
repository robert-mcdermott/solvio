import { useState, type RefObject } from 'react'
import type { Verified } from './bootstrap'
import { fit } from './PlotTools'
import { pairedRows } from './bootstrap'

// Increase precision when the endpoints of a narrow interval would print identically.
export function pairedFormat(bounds: number[] | null) {
  let digits = 3
  while (bounds && digits < 15 && bounds[0].toPrecision(digits) === bounds[1].toPrecision(digits))
    digits++
  return (v: number) => (digits === 15 ? String(v) : String(Number(v.toPrecision(digits))))
}
const ink = '#203a43',
  down = '#087e78',
  up = '#ac5424',
  same = '#536578'
const color = (change: number) => (change < 0 ? down : change > 0 ? up : same)

export function PairedFigure({
  verified,
  before,
  after,
  svg,
}: {
  verified: Verified
  before: string
  after: string
  svg: RefObject<SVGSVGElement | null>
}) {
  const {
    run: {
      output,
      selection: { unit },
    },
  } = verified
  return (
    <TrajectoryFigure
      pairs={pairedRows(verified)}
      output={output}
      unit={unit}
      before={before}
      after={after}
      svg={svg}
    />
  )
}

export function TrajectoryFigure({
  pairs,
  output,
  unit,
  before,
  after,
  svg,
  participantNumbers = false,
}: {
  participantNumbers?: boolean
  pairs: ReturnType<typeof pairedRows>
  output: Pick<Verified['run']['output'], 'estimate' | 'excluded' | 'interval95'>
  unit: string
  before: string
  after: string
  svg: RefObject<SVGSVGElement | null>
}) {
  const [selected, setSelected] = useState<number>()
  const density = Math.min(1, Math.sqrt(60 / pairs.length))
  const ranked = pairs.slice().sort((a, b) => a.change - b.change)
  const focus = pairs.find((p) => p.row === selected)
  const scores = pairs.flatMap((p) => [p.before, p.after])
  const min = Math.min(...scores),
    max = Math.max(...scores)
  const y = (v: number) => (min === max ? 147 : 248 - 202 * ((v - min) / (max - min)))
  const ticks = min === max ? [min] : [min, min + (max - min) / 2, max]
  const format = pairedFormat(output.interval95)
  const tick = (v: number) => String(Number(v.toPrecision(3)))
  const offset = ticks.length > 1 && new Set(ticks.map(tick)).size !== ticks.length ? min : 0
  const limit = Math.max(...pairs.map((p) => Math.abs(p.change)))
  const step = 244 / pairs.length
  const delta = (v: number) => (limit === 0 ? 147 : 147 - 101 * (v / limit))
  const interval = output.interval95
  const decreases = pairs.filter((p) => p.change < 0).length
  const increases = pairs.filter((p) => p.change > 0).length
  function inspect(e: React.KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    const i = pairs.findIndex((p) => p.row === selected)
    const next = e.key === 'ArrowLeft' ? (i < 0 ? pairs.length - 1 : i - 1) : i + 1
    setSelected(pairs[(next + pairs.length) % pairs.length].row)
  }
  const describe = (p: (typeof pairs)[number]) =>
    (participantNumbers ? 'Participant ' : 'Row ') +
    p.row +
    ' · ' +
    before +
    ' ' +
    p.before +
    ' → ' +
    after +
    ' ' +
    p.after +
    ' · Change ' +
    format(p.change) +
    ' ' +
    unit
  return (
    <>
      <div
        className="paired-figure"
        tabIndex={0}
        role="group"
        aria-label="Matched measurements and changes. Use the left and right arrows to inspect pairs."
        onKeyDown={inspect}
        onPointerLeave={() => setSelected(undefined)}
        onBlur={() => setSelected(undefined)}
      >
        <svg
          ref={svg}
          xmlns="http://www.w3.org/2000/svg"
          width="175mm"
          height="94mm"
          viewBox="0 0 680 365"
          role="img"
          aria-label="Paired measurements and ranked changes"
          fill={ink}
          fontFamily="Arial, sans-serif"
          fontSize="12"
        >
          <title>
            {after} − {before} · {unit} · {pairs.length} complete pairs · {output.excluded} excluded
          </title>
          <rect width="680" height="365" fill="white" />
          <text x="18" y="20" fontSize="14" fontWeight="bold">
            Matched measurements
          </text>
          <text x="368" y="20" fontSize="14" fontWeight="bold">
            Individual change
          </text>
          <text x="657" y="20" textAnchor="end">
            {fit(unit, 112, 12)}
          </text>
          <path d="M333 4 V275" stroke="#dbe6e6" />
          {offset !== 0 && (
            <text x="320" y="34" textAnchor="end">
              Offset {offset}
            </text>
          )}
          {Array.from(new Set(ticks)).map((v, i) => (
            <g key={i}>
              <line x1="69" x2="292" y1={y(v)} y2={y(v)} stroke="#dae5e7" />
              <text x="60" y={y(v) + 4} textAnchor="end">
                {tick(v - offset)}
              </text>
            </g>
          ))}
          {(limit === 0 ? [0] : [-limit, 0, limit]).map((v) => (
            <g key={v}>
              <line
                x1="410"
                x2="658"
                y1={delta(v)}
                y2={delta(v)}
                stroke={v === 0 ? '#637880' : '#dae5e7'}
              />
              <text x="403" y={delta(v) + 4} textAnchor="end">
                {v > 0 ? '+' : ''}
                {tick(v)}
              </text>
            </g>
          ))}
          {ranked.map(({ before: a, after: b, change, row }, i) => {
            const x = 412 + step * (i + 0.5)
            const c = color(change)
            return (
              <g
                key={row}
                fill={c}
                stroke={c}
                data-pair={row}
                className={focus ? (selected === row ? 'selected' : 'muted') : undefined}
                onPointerEnter={() => setSelected(row)}
                onClick={() => setSelected(row)}
              >
                <title>{describe(ranked[i])}</title>
                <line
                  x1="100"
                  x2="252"
                  y1={y(a)}
                  y2={y(b)}
                  strokeWidth={Math.max(0.65, 1.6 * density)}
                  strokeOpacity={0.72 * density}
                />
                <line x1="100" x2="252" y1={y(a)} y2={y(b)} stroke="transparent" strokeWidth="7" />
                <circle cx="100" cy={y(a)} r={4.2 * density} stroke="white" strokeWidth={density} />
                <circle cx="252" cy={y(b)} r={4.2 * density} stroke="white" strokeWidth={density} />
                <rect
                  x={x - Math.min(step * 0.38, 13)}
                  y={Math.min(delta(change), 147) - (change === 0 ? 1 : 0)}
                  width={Math.min(step * 0.76, 26)}
                  height={change === 0 ? 2 : Math.abs(delta(change) - 147)}
                  rx={Math.min(1.5, step * 0.1)}
                  stroke="none"
                />
                <rect
                  x={x - step / 2}
                  y="42"
                  width={step}
                  height="210"
                  fill="transparent"
                  stroke="none"
                />
              </g>
            )
          })}
          <g textAnchor="middle">
            <text x="100" y="271">
              {fit(before, 136, 12)}
            </text>
            <text x="252" y="271">
              {fit(after, 136, 12)}
            </text>
            <text x="535" y="271">
              Pairs ordered by change
            </text>
          </g>
          <rect x="12" y="292" width="656" height="63" rx="9" fill="#f3f7f7" />
          <g fontWeight="bold">
            <text x="28" y="318" fill={down}>
              {decreases} lower
            </text>
            <text x="129" y="318" fill={same}>
              {pairs.length - decreases - increases} unchanged
            </text>
            <text x="265" y="318" fill={up}>
              {increases} higher
            </text>
          </g>
          <text x="28" y="340">
            {pairs.length} complete pairs · {output.excluded} excluded
          </text>
          <text x="358" y="318" fontWeight="bold">
            Mean change {tick(output.estimate)} {fit(unit, 70, 12)}
          </text>
          <text x="358" y="340">
            {interval
              ? (interval.map(format).join('').length > 20
                  ? '95% CI '
                  : '95% bootstrap interval ') + interval.map(format).join(' to ')
              : 'Collapsed bootstrap interval'}
          </text>
        </svg>
      </div>
      <p role="status">
        {focus
          ? describe(focus)
          : 'Each line connects a pair. Hover over a line or bar, or use the arrow keys to inspect the same pair in both panels.'}
      </p>
    </>
  )
}
