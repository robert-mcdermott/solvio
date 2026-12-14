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

export function DonorFigure(props: Props) {
  const { title, visitHeader, rows } = summaries(props)
  const stats = rows.flatMap((r) => (r.statistics ? [r.statistics] : []))
  const low = Math.min(...stats.map((s) => s.q1))
  const high = Math.max(...stats.map((s) => s.q3))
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
      aria-label={'Distribution of donor medians for ' + title}
      fontFamily="Arial, sans-serif"
      fontSize="13"
      fill="#213753"
    >
      <title>{title + ' · Donor medians by group'}</title>
      <desc>
        Dots mark the median across donors. Lines span the first and third quartiles. Input SHA-256{' '}
        {props.data.plan.sha256}
      </desc>
      <rect width={width} height={height} fill="white" />
      <text x={18} y={26} fontSize={17} fontWeight="bold">
        {title}
      </text>
      <text x={18} y={48}>
        Median across donors · Lines span the middle 50% of donor medians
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
                {donors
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
        n = donors with recorded values · Descriptive summaries within each group
      </text>
    </svg>
  )
}
