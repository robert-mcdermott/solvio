import {
  contrasts,
  exploreLabels,
  exploreDetail,
  exploreTitles,
  type ExploreFigure,
} from './exploration'

const ink = '#20374b',
  teal = '#007566',
  blue = '#365ab2',
  grid = '#d8e3eb'
const fmt = (v: number) => String(+v.toPrecision(4))
const shorten = (v: string, n = 20) => (v.length > n ? v.slice(0, n - 1) + '…' : v)
function axis(values: number[], start: number, end: number) {
  const min = Math.min(...values),
    max = Math.max(...values)
  const padding = (max - min || Math.max(1, Math.abs(min))) * 0.06
  const low = min - padding,
    high = max + padding
  const at = (v: number) => start + (end - start) * ((v - low) / (high - low))
  return { at, ticks: Array.from({ length: 5 }, (_, i) => low + ((high - low) * i) / 4) }
}

export function ExplorePlot({
  figure: f,
  index,
  select,
}: {
  figure: ExploreFigure
  index?: number
  select?: (i: number) => void
}) {
  const { method, series, labels } = f
  const names = exploreLabels(f)
  const title = exploreTitles[method]
  const height = method === 'curve' ? 504 : 112 + series.length * 36
  const meanAxis = axis(
    series.flatMap((s) => [s[2] ?? 0, s[3] ?? 0]),
    192,
    620,
  )
  const profile = method === 'profile'
  const code = method === 'groups' ? contrasts(f) : []
  const sensitivity =
    method === 'groups' && f.investigation?.refit ? contrasts(f.investigation.refit) : undefined
  function curve() {
    const [center, mean, variance, l, b, c, rl, rq, min, max] = f.metrics[0]
    const x = (v: number) => 80 + (602 * (v - min)) / (max - min)
    const fitted = Array.from({ length: 81 }, (_, i) => {
      const v = min + ((max - min) * i) / 80,
        z = v - center
      return [x(v), mean + l * z, mean + b * z + c * (z * z - variance)]
    })
    const y = axis([...series.map((s) => s[2]), ...fitted.flatMap((p) => p.slice(1))], 268, 74)
    const r = axis([0, ...series.flatMap((s) => s.slice(3))], 440, 334)
    return (
      <>
        <text x="24" y="49" fill={blue}>
          Line · RMSE {fmt(rl)}
        </text>
        <text x="252" y="49" fill={teal}>
          Quadratic · RMSE {fmt(rq)}
        </text>
        <text x="524" y="49">
          ● Observed means
        </text>
        <text x="412" y="312">
          ■ Line · ● Quadratic · {series.length} bins
        </text>
        <text x="80" y="312" fontWeight="bold">
          Mean residual by predictor bin
        </text>
        {[y, r].map((scale, i) =>
          scale.ticks.map((v, j) => (
            <g key={i + '-' + j}>
              <path d={'M80 ' + scale.at(v) + 'H682'} stroke={grid} />
              <text x="72" y={scale.at(v) + 4} textAnchor="end">
                {fmt(v)}
              </text>
            </g>
          )),
        )}
        <path d={'M80 ' + r.at(0) + 'H682'} stroke={ink} strokeDasharray="4 4" />
        {Array.from({ length: 5 }, (_, i) => min + ((max - min) * i) / 4).map((v, i) => (
          <text key={i} x={x(v)} y="464" textAnchor="middle">
            {fmt(v)}
          </text>
        ))}
        <text x="381" y="489" textAnchor="middle">
          {shorten(labels[1], 60)}
        </text>
        {[blue, teal].map((color, i) => (
          <polyline
            key={color}
            stroke={color}
            strokeWidth="2.6"
            strokeDasharray={i ? undefined : '7 4'}
            fill="none"
            points={fitted.map((p) => p[0] + ',' + y.at(p[i + 1])).join(' ')}
          />
        ))}
        {series.map(([, v, a, u, w], i) => (
          <g key={i} onClick={() => select?.(i)} style={{ cursor: select ? 'pointer' : 'default' }}>
            <title>{names[i] + ' · ' + exploreDetail(f, i)}</title>
            <circle
              cx={x(v)}
              cy={y.at(a)}
              r={index === i ? 7 : 5}
              stroke="white"
              strokeWidth="1.5"
              fill={ink}
            />
            <rect x={x(v) - 8} y={r.at(u) - 4} width="8" height="8" fill={blue} />
            <circle cx={x(v) + 4} cy={r.at(w)} r="4.5" fill={teal} />
            {index === i && (
              <path
                d={'M' + x(v) + ' 64V270M' + x(v) + ' 330V444'}
                stroke={ink}
                opacity=".4"
                strokeDasharray="2 4"
              />
            )}
          </g>
        ))}
      </>
    )
  }
  return (
    <div>
      <svg
        role="img"
        aria-label={title}
        xmlns="http://www.w3.org/2000/svg"
        viewBox={'0 0 740 ' + height}
        width="100%"
        style={{ background: '#fff', fontFamily: 'system-ui,sans-serif', fontSize: 13 }}
        fill={ink}
      >
        <rect width="740" height={height} fill="#fff" />
        <text x="24" y="25" fontSize="16" fontWeight="bold">
          {method === 'profile' ? title : shorten(labels[0], 34) + ' by ' + shorten(labels[1], 34)}{' '}
          · n = {f.n}
        </text>
        {method === 'curve' ? (
          curve()
        ) : (
          <>
            <text x="24" y="52">
              {profile ? 'Field' : 'Group'}
            </text>
            <text x="192" y="52">
              {profile ? 'Missing rows' : 'Mean and individual 95% confidence interval'}
            </text>
            <text x="712" y="52" textAnchor="end">
              {profile ? 'Distinct · Flags' : 'Mean · n'}
            </text>
            {series.map((s, i) => {
              const y = 79 + 36 * i,
                [n, a, b, c] = s
              return (
                <g
                  key={i}
                  onClick={() => select?.(i)}
                  style={{ cursor: select ? 'pointer' : 'default' }}
                >
                  <title>{names[i] + ' · ' + exploreDetail(f, i)}</title>
                  <rect
                    x="12"
                    y={y - 17}
                    width="716"
                    height="34"
                    fill={index === i ? '#e0f4ef' : i % 2 ? '#f5f8fb' : '#fff'}
                  />
                  <text x="24" y={y + 5}>
                    {shorten(names[i])}
                  </text>
                  {profile ? (
                    <>
                      <rect x="192" y={y - 5} width="306" height="10" fill={grid} />
                      <rect
                        x="192"
                        y={y - 5}
                        width={(306 * (f.n - n)) / f.n}
                        height="10"
                        fill={blue}
                      />
                      <text x="512" y={y + 5}>
                        {f.n - n} ({fmt((100 * (f.n - n)) / f.n)}%)
                      </text>
                    </>
                  ) : (
                    <>
                      <path
                        d={'M' + meanAxis.at(b) + ' ' + y + 'H' + meanAxis.at(c)}
                        stroke={teal}
                        strokeWidth="3"
                      />
                      <circle cx={meanAxis.at(a)} cy={y} r="6" fill={teal} />
                    </>
                  )}
                  <text x="712" y={y + 5} textAnchor="end">
                    {profile ? a + ' · ' + (s[7] ?? '—') : fmt(a) + ' · ' + n}
                  </text>
                </g>
              )
            })}
            {!profile &&
              meanAxis.ticks.map((v, i) => (
                <text key={i} x={meanAxis.at(v)} y={height - 16} textAnchor="middle">
                  {fmt(v)}
                </text>
              ))}
            {profile && (
              <text x="24" y={height - 16}>
                Flags count values outside 1.5 IQR fences. A dash indicates no numeric distribution.
              </text>
            )}
          </>
        )}
      </svg>
      {f.investigation && (
        <>
          <details open={!select}>
            <summary>Data quality · {f.investigation.profile.n} rows</summary>
            <ExplorePlot figure={f.investigation.profile} />
          </details>
          {f.investigation.refit && (
            <details open={!select}>
              <summary>Sensitivity refit · {f.investigation.omitted} omitted</summary>
              <ExplorePlot figure={f.investigation.refit} />
            </details>
          )}
        </>
      )}
      {select && (
        <label>
          Inspect {profile ? 'field' : method === 'curve' ? 'bin' : 'group or contrast'}{' '}
          <select value={index} onChange={(e) => select(Number(e.target.value))}>
            {names.map((s, i) => (
              <option key={i} value={i}>
                {s}
              </option>
            ))}
          </select>
        </label>
      )}
      {method === 'curve' && (
        <p>
          Bins follow predictor order. Blue squares show residuals from the line and green circles
          show residuals from the quadratic. Positive residuals indicate underprediction.
        </p>
      )}
      {(!select || profile) && (
        <details open={!select}>
          <summary>All measurements</summary>
          <table>
            <tbody>
              {names.slice(0, series.length).map((name, i) => (
                <tr key={i}>
                  <th scope="row">{name}</th>
                  <td>{exploreDetail(f, i)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {code.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table>
            <caption>Pairwise Welch comparisons</caption>
            <thead>
              <tr>
                <th>Contrast</th>
                <th>Difference</th>
                <th>95% CI</th>
                <th>Holm p</th>
                {sensitivity && <th>Refit difference · Holm p</th>}
              </tr>
            </thead>
            <tbody>
              {code.map((c, i) => (
                <tr key={i}>
                  <th scope="row">
                    {select ? (
                      <button
                        type="button"
                        className="link"
                        aria-pressed={index === series.length + i}
                        onClick={() => select(series.length + i)}
                      >
                        {c.name}
                      </button>
                    ) : (
                      c.name
                    )}
                  </th>
                  <td>{fmt(c.delta)}</td>
                  <td>
                    {fmt(c.lo)} to {fmt(c.hi)}
                  </td>
                  <td>{fmt(c.p)}</td>
                  {sensitivity && (
                    <td>
                      {fmt(sensitivity[i].delta)} · {fmt(sensitivity[i].p)}
                      {Math.sign(c.delta) !== Math.sign(sensitivity[i].delta) && (
                        <strong> · Direction changed</strong>
                      )}
                      {c.p < 0.05 !== sensitivity[i].p < 0.05 && <strong> · Crossed 0.05</strong>}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
