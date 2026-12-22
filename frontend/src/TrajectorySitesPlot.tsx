import { siteResult, percent, missingRate, type Transfer, type Profile } from './trajectorySites'

const fmt = (x: number) => String(+x.toPrecision(4))
const colors = ['#126d78', '#9b4614']
export function TrajectorySitesPlot({ study, group }: { study: Transfer; group?: string }) {
  const rows = study.sites.map((_, i) => siteResult(study, i))
  const extent =
    Math.max(
      ...rows.flatMap((t) => [t.full, t.partial].map((d) => Math.abs(d.delta) + d.margin)),
    ) || 1
  const x = (v: number) => 360 + (v * 216) / extent
  const height = 154 + 64 * rows.length
  return (
    <>
      <h4>Will a correction transfer to a new site?</h4>
      <svg
        role="img"
        aria-label="Change in prediction error by held-out site"
        viewBox={'0 0 780 ' + height}
        xmlns="http://www.w3.org/2000/svg"
        style={{ width: '100%', background: 'white', height: 'auto' }}
        fontFamily="system-ui, sans-serif"
        fontSize="15"
        fill="#183347"
      >
        <title>Change in participant-weighted mean squared error with paired 95% intervals</title>
        <rect width={780} height={height} fill="white" />
        <text x={20} y={28} fontSize={18} fontWeight={700}>
          Change in mean squared error · paired 95% intervals
        </text>
        <text x={144} y={60}>
          Lower error
        </text>
        <text x={576} y={60} textAnchor="end">
          Higher error
        </text>
        <text x={746} y={60} textAnchor="end">
          Corrected RMSE
        </text>
        <line x1={360} x2={360} y1={70} y2={height - 70} stroke="#627682" strokeDasharray="5 3" />
        {rows.map((r, i) => (
          <g key={i} transform={'translate(0 ' + (76 + 64 * i) + ')'}>
            <text x="20" y="29" fontWeight="600">
              Site {i + 1}
            </text>
            {[r.full, r.partial].map((d, j) => (
              <g key={j} transform={'translate(0 ' + (12 + 24 * j) + ')'} fill={colors[j]}>
                <title>
                  {(j ? 'Half' : 'Full') +
                    ' offset · ' +
                    fmt(d.delta) +
                    ' (' +
                    fmt(d.delta - d.margin) +
                    ' to ' +
                    fmt(d.delta + d.margin) +
                    ')'}
                </title>
                <line
                  x1={x(d.delta - d.margin)}
                  x2={x(d.delta + d.margin)}
                  stroke={colors[j]}
                  strokeWidth={2.5}
                />
                {j === 0 ? (
                  <circle cx={x(d.delta)} r={5} />
                ) : (
                  <rect x={x(d.delta) - 5} y={-5} width={10} height={10} />
                )}
                <text x="746" y="5" textAnchor="end">
                  {fmt(d.rmse)}
                </text>
              </g>
            ))}
            <line x1={20} x2={746} y1={54} y2={54} stroke="#e1e9ed" />
          </g>
        ))}
        {[-extent, 0, extent].map((t) => (
          <text key={t} x={x(t)} y={height - 48} textAnchor="middle">
            {fmt(t)}
          </text>
        ))}
        <circle cx={205} cy={height - 20} r={5} fill={colors[0]} />
        <text x={220} y={height - 15}>
          Full offset
        </text>
        <rect x={397} y={height - 25} width={10} height={10} fill={colors[1]} />
        <text x={416} y={height - 15}>
          Half offset
        </text>
      </svg>
      <p>
        For each site, subtract all or half the mean prediction error from the other validation
        sites. Each participant carries equal weight. Intervals crossing zero leave the direction
        uncertain.
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table>
          <caption>Prediction error in outcome units</caption>
          <thead>
            <tr>
              <th>Site</th>
              <th>Original RMSE</th>
              <th>Bias</th>
              <th>Spread</th>
              {group && <th>Training mix RMSE</th>}
              <th>Full offset</th>
              <th>Half offset</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <th scope="row">{i + 1}</th>
                <td>{fmt(r.rmse)}</td>
                <td>{fmt(r.bias)}</td>
                <td>{fmt(r.spread)}</td>
                {group && (
                  <td>{r.standardized === null ? 'Insufficient support' : fmt(r.standardized)}</td>
                )}
                {[r.full, r.partial].map((d) => (
                  <td key={d === r.full ? 'full' : 'half'}>
                    {fmt(d.rmse)} · {d.status}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {group && (
        <p>
          Training mix uses the original group proportions and needs eight scored participants per
          group at the site.
        </p>
      )}
      <div style={{ overflowX: 'auto' }}>
        <table>
          <caption>Population, measurements and recorded gaps</caption>
          <thead>
            <tr>
              <th>Site</th>
              <th>Scored n</th>
              {group && <th>{group}</th>}
              <th>First value</th>
              <th>Mean time</th>
              <th>Whole numbers</th>
              <th>Missing</th>
              <th>Terminal gaps</th>
              <th>Gap RMSE difference</th>
              <th>Outside range</th>
              <th>Unscored n</th>
            </tr>
          </thead>
          <tbody>
            {[study.reference, ...study.sites].map((s: Profile, i) => (
              <tr key={i}>
                <th scope="row">{i || 'Training'}</th>
                <td>{s.n}</td>
                {group && <td>{percent(s.secondGroup / s.n)}</td>}
                <td>{fmt(s.first / s.n)}</td>
                <td>{fmt(s.time / s.n)}</td>
                <td>{percent(s.whole / s.observations)}</td>
                <td>{percent(missingRate(s))}</td>
                <td>{s.terminal}</td>
                <td>
                  {i === 0 || rows[i - 1].gapError === null ? '—' : fmt(rows[i - 1].gapError!)}
                </td>
                <td>{s.outside}</td>
                <td>{s.unscored}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        First value averages each participant’s first eligible measurement. Whole numbers can
        suggest rounding. Missingness includes only explicit rows. Gap RMSE difference compares
        participants with missing outcomes against those without, using observed outcomes only. Each
        subset needs eight participants. Terminal gaps follow the last observed visit of scored
        participants. These patterns cannot establish why errors differ.
      </p>
    </>
  )
}
