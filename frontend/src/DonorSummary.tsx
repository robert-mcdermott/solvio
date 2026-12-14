import type { Coverage, Inspection } from './anndata'

type Props = { data: Coverage; report: Inspection }

function summaries({ data, report }: Props) {
  const m = data.plan.mapping
  const field = m.measurement!
  const fields = report.inventory.fields
  const title = field + ' (' + (fields[field].units ?? 'units unspecified') + ')'
  const visitHeader = fields[m.visit]?.units ? 'Visit (' + fields[m.visit].units + ')' : 'Visit'
  const rows = data.groups.flatMap((group) =>
    group.visits.map((v) => ({
      condition: group.condition ?? (m.condition ? '[Missing]' : 'All'),
      visit: v.visit ?? (m.visit ? '[Missing]' : 'All'),
      total: v.counts.donor.distinct,
      observations: v.counts.observations,
      ...v.summary!,
    })),
  )
  return { title, visitHeader, rows }
}

const format = (n: number) => String(Number(n.toPrecision(5)))

export function DonorTable(props: Props) {
  const { title, visitHeader, rows } = summaries(props)
  return (
    <>
      <h4>Distribution of donor medians · {title}</h4>
      <p>
        Each donor contributes one median per group. Donors and observations show the number used
        out of the total. The Missing column counts absent measurements across all observations,
        including those without donor IDs.
      </p>
      <div className="ad-grid ad-summary-table">
        <table aria-label="Donor-level descriptive statistics">
          <thead>
            <tr>
              <th>Condition</th>
              <th>{visitHeader}</th>
              <th>Donors</th>
              <th>Observations</th>
              <th>Missing</th>
              <th>Median</th>
              <th>Q1 – Q3</th>
              <th>Mean</th>
              <th>SD</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(
              (
                { condition, visit, donors, total, used, observations, missing, statistics: s },
                i,
              ) => (
                <tr key={i}>
                  <th scope="row">{condition}</th>
                  <td>{visit}</td>
                  <td>
                    {donors} / {total}
                  </td>
                  <td>
                    {used} / {observations}
                  </td>
                  <td>{missing}</td>
                  {s ? (
                    <>
                      <td>
                        <b>{format(s.median)}</b>
                      </td>
                      <td>
                        {format(s.q1)} – {format(s.q3)}
                      </td>
                      <td>{format(s.mean)}</td>
                      <td>{format(s.sd)}</td>
                    </>
                  ) : (
                    <td colSpan={4}>
                      {!observations
                        ? 'No observations'
                        : !donors
                          ? 'No usable donors'
                          : 'One donor · withheld'}
                    </td>
                  )}
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
      <p>
        Q1 and Q3 are the 25th and 75th percentiles. SD is the sample standard deviation. Statistics
        require two contributing donors. Groups may include different donors at each visit.
      </p>
    </>
  )
}

function changes({ data, report }: Props) {
  const { mapping: m, pair } = data.plan
  const fields = report.inventory.fields
  const name = m.measurement!
  const title = 'Change in ' + name + ' (' + (fields[name].units ?? 'units unspecified') + ')'
  const unit = fields[m.visit].units
  const visitHeader = unit ? 'Visits (' + unit + ')' : 'Visits'
  const visit = pair!.baseline + ' → ' + pair!.followup
  const rows = data.groups.flatMap((g) => {
    if (!g.change) return []
    const a = g.visits.find((v) => v.visit === pair!.baseline)!.counts.donor.distinct
    const b = g.visits.find((v) => v.visit === pair!.followup)!.counts.donor.distinct
    return [
      {
        condition: g.condition ?? 'All',
        visit,
        observations: a + b,
        baselineOnly: a - g.change.both_visits,
        followupOnly: b - g.change.both_visits,
        ...g.change,
      },
    ]
  })
  return { title, visitHeader, rows }
}

export function ChangeTable(props: Props) {
  const { title, visitHeader, rows } = changes(props)
  const pair = props.data.plan.pair!
  return (
    <>
      <h4>
        {title} · {visitHeader} {pair.baseline} → {pair.followup}
      </h4>
      <p>
        Follow-up minus baseline for each donor with usable measurements at both visits. The first
        three counts track recorded donor IDs. Missing pairs lack a usable measurement at one or
        both visits.
      </p>
      <div className="ad-grid ad-summary-table">
        <table aria-label="Paired donor changes">
          <thead>
            <tr>
              <th>Condition</th>
              <th>Baseline only</th>
              <th>Follow-up only</th>
              <th>Both visits</th>
              <th>Missing pairs</th>
              <th>Used</th>
              <th>Median</th>
              <th>Q1 – Q3</th>
              <th>Mean</th>
              <th>SD</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.condition}>
                <th scope="row">{r.condition}</th>
                <td>{r.baselineOnly}</td>
                <td>{r.followupOnly}</td>
                <td>{r.both_visits}</td>
                <td>{r.both_visits - r.donors}</td>
                <td>
                  <b>{r.donors}</b>
                </td>
                {r.statistics ? (
                  <>
                    <td>
                      <b>{format(r.statistics.median)}</b>
                    </td>
                    <td>
                      {format(r.statistics.q1)} – {format(r.statistics.q3)}
                    </td>
                    <td>{format(r.statistics.mean)}</td>
                    <td>{format(r.statistics.sd)}</td>
                  </>
                ) : (
                  <td colSpan={4}>{r.donors ? 'One pair · withheld' : 'No usable pairs'}</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Estimates require at least two usable pairs. Missing visit labels
        {props.data.plan.mapping.condition ? ' and missing condition labels' : ''} are excluded from
        pairing. Donors may differ from those in the single-visit summaries below.
      </p>
    </>
  )
}

export function DonorFigure(props: Props & { paired?: boolean }) {
  const { paired } = props
  const { title, visitHeader, rows } = paired ? changes(props) : summaries(props)
  const stats = rows.flatMap((r) => (r.statistics ? [r.statistics] : []))
  const low = Math.min(paired ? 0 : Infinity, ...stats.map((s) => s.q1))
  const high = Math.max(paired ? 0 : -Infinity, ...stats.map((s) => s.q3))
  const column = (labels: string[]) => Math.max(100, ...labels.map((s) => s.length * 10 + 16))
  const visitX = 18 + column(rows.map((r) => r.condition))
  const left = visitX + column([visitHeader, ...rows.map((r) => r.visit)]) + 28
  const width = Math.max(left + 530, title.length * 12 + 50)
  const right = width - 146
  const height = rows.length * 34 + 140
  const positions = !stats.length
    ? []
    : low === high
      ? [low]
      : Array.from({ length: 5 }, (_, i) => low + (high - low) * (i / 4))
  const ticks = positions.filter((v, i) => !i || format(v) !== format(positions[i - 1]))
  const x = (value: number) =>
    low === high ? (left + right) / 2 : left + ((value - low) / (high - low)) * (right - left)
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={'0 0 ' + width + ' ' + height}
      width={width}
      height={height}
      role="img"
      aria-label={(paired ? 'Paired change · ' : 'Distribution of donor medians for ') + title}
      fontFamily="Arial, sans-serif"
      fontSize="13"
      fill="#213753"
    >
      <title>{title + (paired ? ' · Paired changes by group' : ' · Donor medians by group')}</title>
      <desc>
        Dots mark the median across donors. Lines span the first and third quartiles. Input SHA-256{' '}
        {props.data.plan.sha256}
      </desc>
      <rect width={width} height={height} fill="white" />
      <text x={18} y={26} fontSize={17} fontWeight="bold">
        {title}
      </text>
      <text x={18} y={48}>
        {paired
          ? 'Follow-up minus baseline · Median and middle 50% of within-donor changes'
          : 'Median across donors · Lines span the middle 50% of donor medians'}
      </text>
      <g fontWeight="bold">
        <text x={18} y={78}>
          Condition
        </text>
        <text x={visitX} y={78}>
          {visitHeader}
        </text>
        <text x={width - 93} y={78} textAnchor="middle">
          Median
        </text>
        <text x={width - 18} y={78} textAnchor="end">
          n
        </text>
      </g>
      {ticks.map((t, i) => (
        <g key={i}>
          <line x1={x(t)} x2={x(t)} y1={88} y2={height - 52} stroke="#d5dfe9" />
          <text x={x(t)} y={height - 32} textAnchor="middle">
            {format(t)}
          </text>
        </g>
      ))}
      {paired && !!stats.length && (
        <line
          x1={x(0)}
          x2={x(0)}
          y1={88}
          y2={height - 52}
          stroke="#506887"
          strokeWidth={1.5}
          strokeDasharray="4 3"
        />
      )}
      {rows.map(({ condition, visit, statistics: s, donors, observations }, i) => {
        const y = 105 + 34 * i
        return (
          <g key={i}>
            <line x1={18} x2={width - 18} y1={y - 17} y2={y - 17} stroke="#e9eef4" />
            <text x={18} y={y + 4}>
              {condition}
            </text>
            <text x={visitX} y={y + 4}>
              {visit}
            </text>
            {s ? (
              <>
                <line
                  x1={x(s.q1)}
                  x2={x(s.q3)}
                  y1={y}
                  y2={y}
                  stroke="#217c83"
                  strokeWidth={5}
                  strokeLinecap="round"
                />
                <circle
                  cx={x(s.median)}
                  cy={y}
                  r={6}
                  fill="#173f72"
                  stroke="white"
                  strokeWidth={1.5}
                >
                  <title>
                    {condition +
                      ' · ' +
                      visit +
                      ' · Median ' +
                      format(s.median) +
                      ' · Q1 ' +
                      format(s.q1) +
                      ' · Q3 ' +
                      format(s.q3)}
                  </title>
                </circle>
                <text x={width - 93} y={y + 4} textAnchor="middle">
                  {format(s.median)}
                </text>
              </>
            ) : (
              <text x={left} y={y + 4} fill="#596a80">
                {paired
                  ? donors
                    ? 'One pair · withheld'
                    : 'No usable pairs'
                  : donors
                    ? 'One donor · withheld'
                    : observations
                      ? 'No usable donors'
                      : 'No observations'}
              </text>
            )}
            <text x={width - 18} y={y + 4} textAnchor="end">
              {donors}
            </text>
          </g>
        )
      })}
      <text x={18} y={height - 10} fill="#526680" fontSize={12}>
        {paired
          ? 'n = usable donor pairs · Dashed line marks no change'
          : 'n = donors with recorded values · Descriptive summaries within each group'}
      </text>
    </svg>
  )
}
