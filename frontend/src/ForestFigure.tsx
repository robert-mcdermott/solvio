import { included, measures, studyScale, type ForestReport } from './forest'
import type { ChatFigure } from './chatFigures'
export function interval([point, lo, hi]: number[]) {
  return point + ' [' + lo + ', ' + hi + ']'
}

export function ForestFigure({
  report,
  active,
  select,
}: {
  report: ForestReport | { data: Extract<ChatFigure, { kind: 'forest' }>; synthetic: boolean }
  active?: number
  select?: (row: number) => void
}) {
  const rows =
    'data' in report
      ? report.data.studies.map((s, row) => ({ ...s, row, source: '' }))
      : included(report)
  const plan = 'data' in report ? report.data : report.plan
  const total = 'data' in report ? report.data.total : report.studies.length
  const { log, ref, ticks, position } = studyScale(plan.measure, rows)
  const x = (n: number) => 250 + position(n) * 390
  const bottom = 123 + rows.length * 38
  const height = bottom + 83
  const measure =
    measures[plan.measure as keyof typeof measures] + (plan.units ? ' (' + plan.units + ')' : '')
  const summary = rows.length + ' of ' + total + ' studies shown · No pooling or weighting'
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="175mm"
      height={(175 * height) / 900 + 'mm'}
      viewBox={'0 0 900 ' + height}
      fontFamily="Arial, sans-serif"
      fontSize="15"
      fill="#193646"
      role={select ? 'group' : 'img'}
      aria-label={plan.outcome + ' · ' + plan.comparison}
    >
      <title>{plan.outcome + ' · ' + plan.comparison}</title>
      <desc>{summary + ' · ' + measure + ' and ' + plan.level + '% confidence intervals'}</desc>
      {!select && 'sha256' in report && (
        <metadata>
          {JSON.stringify({ plan, sha256: report.sha256, synthetic: report.synthetic, rows })}
        </metadata>
      )}
      <rect width="900" height={height} fill="#fff" />
      <text x="22" y="26" fontSize="13" fontWeight="bold" letterSpacing="1.5" fill="#076961">
        {report.synthetic ? 'SYNTHETIC EXAMPLE  /  ' : ''}REPORTED ESTIMATES
      </text>
      <text x="22" y="55" fontWeight="bold" fontSize={Math.min(22, 900 / plan.outcome.length)}>
        {plan.outcome}
      </text>
      <text x="22" y="79" fill="#465e6d" fontSize={Math.min(16, 900 / plan.comparison.length)}>
        {plan.comparison}
      </text>
      <rect x="12" y="94" width="876" height="29" fill="#eaf1f4" rx="3" />
      <g fontWeight="bold" fontSize="14">
        <text x="22" y="114">
          Study
        </text>
        <text x="230" y="114" textAnchor="end">
          N
        </text>
        <text x="445" y="114" textAnchor="middle">
          {measure}
        </text>
        <text x="877" y="114" textAnchor="end">
          {plan.measure + ' [' + plan.level + '% CI]'}
        </text>
      </g>
      {rows.map((s, i) => (
        <rect
          key={s.row}
          x="12"
          width="876"
          y={123 + i * 38}
          height="38"
          fill={s.row === active ? '#def3ec' : i % 2 ? '#f6f9fa' : 'white'}
        />
      ))}
      {ticks.map((t) => (
        <g key={t}>
          <line
            x1={x(t)}
            x2={x(t)}
            y1="123"
            y2={bottom + 5}
            stroke={t === ref ? '#475765' : '#d9e2e6'}
            strokeDasharray={t === ref ? '5 4' : undefined}
          />
          <text
            x={x(t)}
            y={bottom + 22}
            textAnchor="middle"
            fontSize={Math.min(14, 77 / String(t).length)}
          >
            {t}
          </text>
        </g>
      ))}
      {rows.map(({ row, study, size, source, values }, i) => {
        const [point, lo, hi] = values
        const label = study + ' · ' + interval(values) + (source ? ' · ' + source : '')
        const long = Array.from(study)
        const short = long.length > 18 ? long.slice(0, 12).join('') + '… #' + row : study
        return (
          <g
            key={row}
            transform={'translate(0 ' + (142 + i * 38) + ')'}
            role={select ? 'button' : undefined}
            aria-label={select ? label : undefined}
            aria-pressed={select ? active === row : undefined}
            tabIndex={select ? 0 : undefined}
            onClick={select ? () => select(row) : undefined}
            onKeyDown={
              select
                ? (e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      select(row)
                    }
                  }
                : undefined
            }
          >
            <title>{label}</title>
            <rect x="12" width="876" y="-19" height="38" fill="transparent" />
            <text x="22" y="5" fontSize={Math.min(15, 155 / Array.from(short).length)}>
              {short}
            </text>
            <text x="230" y="5" fontSize={Math.min(14, 62 / String(size).length)} textAnchor="end">
              {size ?? '—'}
            </text>
            <path
              d={'M' + x(lo) + ' -5v10m0 -5H' + x(hi) + 'm0 -5v10'}
              fill="none"
              stroke="#265474"
              strokeWidth="2"
            />
            <circle cx={x(point)} r="6" fill="#047569" stroke="#fff" strokeWidth="1.4" />
            <text
              x="877"
              y="5"
              textAnchor="end"
              fontSize={Math.min(15, 330 / interval(values).length)}
            >
              {interval(values)}
            </text>
          </g>
        )
      })}
      <path d={'M250 ' + bottom + 'h390'} stroke="#647785" />
      <text x="445" y={bottom + 43} textAnchor="middle" fontSize="14">
        {(log ? 'Log scale' : 'Linear scale') + ' · No effect at ' + ref}
      </text>
      <text x="22" y={bottom + 68} fontSize="13" fill="#465e6d">
        {summary}
      </text>
    </svg>
  )
}
