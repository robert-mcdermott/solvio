import { savePlot } from './plotExport'
import { useMemo, useRef, useState } from 'react'
import { proteinDetail, type ProteinFigure } from './proteomics'
import './proteomics.css'

export function ProteinPlots({
  data,
  index,
  synthetic,
  select,
  labels,
}: {
  data: Pick<ProteinFigure, 'qc' | 'proteins' | 'total' | 'tested'>
  synthetic: boolean
  index: number
  select?: (i: number) => void
  labels?: string[]
}) {
  const plot = useRef<SVGSVGElement>(null)
  const [sample, setSample] = useState(0)
  const [search, find] = useState('')
  const { qc, proteins, total, tested } = data
  const q = qc[sample]
  const values = qc.flatMap((s) => s.quartiles ?? [])
  const min = values.length ? Math.floor(Math.min(...values)) - 1 : 0,
    max = values.length ? Math.ceil(Math.max(...values)) + 1 : 1
  const pos = (x: number) => ((x - min) * 100) / (max - min) + '%'
  const selected = proteins[index]
  const extent = proteins.reduce((v, p) => Math.max(v, Math.abs(p.effect)), 0.1) * 1.1
  const low = proteins.reduce((v, p) => Math.min(v, p.mean), Infinity) - 0.5
  const high = proteins.reduce((v, p) => Math.max(v, p.mean), -Infinity) + 0.5
  // Use two paths for dense matrices so inspecting a protein doesn't mount
  // thousands of SVG nodes. Point selection still considers every row.
  const dense = useMemo(() => {
    if (proteins.length <= 2000) return
    const paths = ['', '']
    for (const p of proteins) {
      const x = 64 + (556 * (p.mean - low)) / (high - low)
      const y = 115 - (94 * p.effect) / extent
      paths[Number(p.adjusted <= 0.05)] += 'M' + x.toFixed(2) + ' ' + y.toFixed(2) + 'h0.01'
    }
    return paths
  }, [proteins, low, high, extent])
  const matches = proteins
    .map((r, i) => ({ r, i }))
    .filter(({ r }) => r.name.toLowerCase().includes(search.trim().toLowerCase()))
  const chart = selected && (
    <svg ref={plot} viewBox="-10 0 660 274" role="group" aria-label="Protein abundance MA plot">
      <g fill="currentColor" fontSize="12" textAnchor="middle">
        <text x="342" y="258">
          Average of group means (log₂ intensity)
        </text>
        <text transform="translate(3 115) rotate(-90)">Log₂ difference (B − A)</text>
      </g>
      {[-1, -0.5, 0, 0.5, 1].map((k) => (
        <g key={k} fill="currentColor" fontSize="12">
          <line
            x1="64"
            x2="620"
            y1={115 - 94 * k}
            y2={115 - 94 * k}
            stroke="currentColor"
            opacity={k === 0 ? 0.55 : 0.13}
          />
          <text x="54" y={119 - 94 * k} textAnchor="end">
            {+(k * extent).toPrecision(3)}
          </text>
          <text x={342 + 278 * k} y="233" textAnchor="middle">
            {+(low + ((high - low) * (1 + k)) / 2).toFixed(1)}
          </text>
        </g>
      ))}
      {dense ? (
        <g stroke="var(--strong-accent)" strokeWidth="3" strokeLinecap="round">
          <path opacity="0.28" d={dense[0]} />
          <path d={dense[1]} />
          <rect
            data-inspector=""
            x="64"
            y="20"
            width="556"
            height="190"
            stroke="none"
            fill="transparent"
            style={{ cursor: 'crosshair' }}
            onClick={
              select &&
              ((event) => {
                const ctm = event.currentTarget.getScreenCTM()
                if (!ctm) return
                const target = new DOMPoint(event.clientX, event.clientY).matrixTransform(
                  ctm.inverse(),
                )
                let best = 100
                let hit = -1
                proteins.forEach((p, i) => {
                  const distance =
                    (64 + (556 * (p.mean - low)) / (high - low) - target.x) ** 2 +
                    (115 - (94 * p.effect) / extent - target.y) ** 2
                  if (distance < best) {
                    hit = i
                    best = distance
                  }
                })
                if (hit >= 0) {
                  select(hit)
                  find('')
                }
              })
            }
          />
        </g>
      ) : (
        proteins.map((r, i) => (
          <circle
            key={i}
            cx={64 + (556 * (r.mean - low)) / (high - low)}
            cy={115 - (94 * r.effect) / extent}
            r={3.5}
            stroke="var(--strong-accent)"
            strokeWidth={1}
            fill={r.adjusted <= 0.05 ? 'var(--strong-accent)' : 'transparent'}
            onClick={
              select &&
              (() => {
                select(i)
                find('')
              })
            }
          >
            <title>
              {r.name} · {proteinDetail(r)}
            </title>
          </circle>
        ))
      )}
      <circle
        cx={64 + (556 * (selected.mean - low)) / (high - low)}
        cy={115 - (94 * selected.effect) / extent}
        r="8"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        data-inspector=""
        pointerEvents="none"
      />
    </svg>
  )
  if (!select)
    return (
      <figure>
        <h3>Protein abundance · MA plot</h3>
        {chart}
        <figcaption>
          Filled points have BH adjusted p ≤ 0.05. The ring marks {selected.name}. Saved view ·{' '}
          {proteins.length} of {tested} tests.{' '}
          {(['A', 'B'] as const).map((group) => {
            const samples = qc.filter((s) => s.group === group)
            const possible = samples.length * total
            const missing = possible - samples.reduce((sum, s) => sum + s.observed, 0)
            return (
              <span key={group}>
                {group} · {samples.length} samples, {missing} of {possible} measurements
                missing.{' '}
              </span>
            )
          })}
        </figcaption>
      </figure>
    )
  return (
    <div className="protein-plots">
      <h3>Sample quality</h3>
      <div className="protein-row">
        <span>Sample</span>
        <span>Detected</span>
        <span>Log₂ intensity · middle 50%</span>
      </div>
      <div className="protein-scroll">
        {qc.map(({ group, observed, quartiles: s }, i) => (
          <button
            type="button"
            className="protein-row"
            key={i}
            aria-pressed={i === sample}
            onClick={() => setSample(i)}
          >
            <span title={labels?.[i]}>
              {group} · {labels?.[i] ?? '#' + (i + 1)}
            </span>
            <span>
              <span className="protein-track">
                <i style={{ width: (100 * observed) / total + '%' }} />
              </span>
              {((100 * observed) / total).toFixed(1)}%
            </span>
            <span className="protein-track">
              {s && (
                <>
                  <i
                    style={{ left: pos(s[0]), width: ((s[2] - s[0]) * 100) / (max - min) + '%' }}
                  />
                  <b style={{ left: pos(s[1]) }} />
                </>
              )}
            </span>
          </button>
        ))}
      </div>
      <p aria-live="polite">
        {labels?.[sample] ?? 'Sample ' + (sample + 1)} · {q.group} · {q.observed} of {total}{' '}
        detected · {total - q.observed} missing ·{' '}
        {q.quartiles
          ? 'Q1 / median / Q3  ' + q.quartiles.map((v) => +v.toPrecision(4)).join(' / ')
          : 'No observed intensities'}
      </p>
      {!!selected && (
        <>
          <h3>Protein abundance · B − A</h3>
          <p>
            {dense ? 'Darker points' : 'Filled points'} have BH adjusted p ≤ 0.05.{' '}
            {proteins.length < tested &&
              'Showing ' +
                proteins.length +
                ' of ' +
                tested +
                ' tests, ranked by raw p with the saved selection included.'}
          </p>
          {chart}
          <button
            type="button"
            className="link"
            onClick={() =>
              savePlot(
                plot.current,
                'protein-ma',
                'Protein abundance · MA plot',
                [
                  proteins.length +
                    ' of ' +
                    tested +
                    ' tests shown · ' +
                    (total - tested) +
                    ' excluded · ' +
                    qc.filter((s) => s.group === 'A').length +
                    ' samples in A and ' +
                    qc.filter((s) => s.group === 'B').length +
                    ' in B',
                  (dense ? 'Darker' : 'Filled') +
                    ' points · Benjamini–Hochberg adjusted p ≤ 0.05 (Welch test)',
                ],
                synthetic,
              )
            }
          >
            Export MA SVG
          </button>
          <div className="chart-controls">
            <input
              type="search"
              aria-label="Find protein"
              placeholder="Find protein"
              value={search}
              onChange={(e) => {
                find(e.target.value)
                const i = proteins.findIndex(
                  (p) => p.name.toLowerCase() === e.target.value.trim().toLowerCase(),
                )
                if (i >= 0) select(i)
              }}
            />
            {matches.length ? (
              <select
                aria-label="Select protein"
                value={matches.slice(0, 500).some((m) => m.i === index) ? index : ''}
                onChange={(e) => select(Number(e.target.value))}
              >
                <option disabled value="">
                  Choose protein
                </option>
                {matches.slice(0, 500).map(({ r, i }) => (
                  <option key={i} value={i}>
                    {r.name}
                  </option>
                ))}
              </select>
            ) : (
              <span>No matching proteins</span>
            )}
            {matches.length > 500 && <small>First 500 shown. Search to narrow.</small>}
          </div>
          {labels && (
            <p aria-live="polite">
              <strong>{selected.name}</strong> · {proteinDetail(selected)}
            </p>
          )}
        </>
      )}
    </div>
  )
}
