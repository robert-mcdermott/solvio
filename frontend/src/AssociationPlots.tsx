import { savePlot } from './plotExport'
import { useMemo, useRef, useState } from 'react'
import {
  chrLabel,
  expected,
  lengths,
  score,
  threshold,
  variantDetail,
  type AssociationFigure,
} from './association'
import { region, type Annotation } from './locus'
import './association.css'

export function AssociationPlots({
  data: f,
  index,
  synthetic,
  select,
  local = false,
  requestId,
  annotation,
}: {
  data: AssociationFigure
  synthetic: boolean
  index: number
  select?: (i: number) => void
  local?: boolean
  requestId?: (id: string) => void
  annotation?: Annotation
}) {
  const manhattan = useRef<SVGSVGElement>(null)
  const quantiles = useRef<SVGSVGElement>(null)
  const [search, find] = useState({ text: '', index })
  const query = search.index === index ? search.text : ''
  const { variants } = f
  const selected = variants[index]
  const [flank, zoom] = useState(f.regional ? 250000 : 0)
  const locus = useMemo(() => (flank ? region(f, index, flank) : null), [f, index, flank])
  const cutoff = f.regional ? 0 : score(threshold(f.total))
  const graph = useMemo(() => {
    const chromosomes = Array.from(new Set(variants.map((v) => v.chr))).sort((a, b) => a - b)
    const spans = lengths[f.build]
    let width = 0
    const offsets = new Map<number, number>()
    chromosomes.forEach((chr) => {
      offsets.set(chr, width)
      width += spans[chr - 1]
    })
    const x = (chr: number, bp: number) =>
      locus
        ? chr === locus.chr && bp >= locus.start && bp <= locus.end
          ? 50 + (645 * (bp - locus.start)) / (locus.end - locus.start)
          : -100
        : 50 + 645 * ((offsets.get(chr)! + bp) / width)
    const high = Math.ceil(Math.max(cutoff, score(variants[0].p), expected(1, f.tested)) * 1.1)
    const y = (value: number) => 198 - (178 * value) / high
    const qMax = Math.ceil(expected(1, f.tested))
    const qq = (value: number) => 44 + (209 * value) / qMax
    const points = variants.map((v) => ({
      x: x(v.chr, v.bp),
      y: y(score(v.p)),
      q: qq(expected(v.rank, f.tested)),
    }))
    const paths = ['', '', '', '']
    const occupied = variants.length > 50000 ? paths.map(() => new Uint8Array(710 * 200)) : null
    function mark(series: number, x: number, y: number) {
      if (occupied) {
        const cell = Math.round(y) * 710 + Math.round(x)
        if (occupied[series][cell]) return
        occupied[series][cell] = 1
      }
      paths[series] += 'M' + x.toFixed(2) + ' ' + y.toFixed(2) + 'h0.01'
    }
    points.forEach((p, i) => {
      const v = variants[i]
      const marked = !f.regional && v.p <= threshold(f.total)
      if (p.x >= 0) mark(marked ? 2 : v.chr % 2, p.x, p.y)
      mark(3, p.q, p.y)
    })
    return {
      high,
      qMax,
      points,
      paths,
      y,
      qq,
      labels: locus
        ? Array.from({ length: 5 }, (_, i) => ({
            x: 50 + (645 * i) / 4,
            label: Math.round(locus.start + ((locus.end - locus.start) * i) / 4).toLocaleString(
              'en-US',
            ),
          }))
        : chromosomes.map((c) => ({ x: x(c, spans[c - 1] / 2), label: chrLabel(c) })),
    }
  }, [variants, f.tested, cutoff, f.build, f.total, locus, f.regional])
  const { points, y, high, paths, labels, qq, qMax } = graph
  const matches = useMemo(() => {
    const key = query.toLowerCase().trim()
    const rows = []
    for (let i = 0; i < variants.length && rows.length < 201; i++) {
      const v = variants[i]
      if (!key || v.name.toLowerCase().includes(key)) rows.push({ v, i })
    }
    return rows
  }, [variants, query])
  function plot(isQQ: boolean) {
    const right = isQQ ? 253 : 695,
      left = isQQ ? 44 : 50,
      axis = isQQ ? 'q' : 'x'
    const current = points[index]
    return (
      <svg
        ref={isQQ ? quantiles : manhattan}
        viewBox={isQQ ? '0 0 274 248' : '0 0 710 248'}
        role="img"
        aria-label={isQQ ? 'Q–Q plot' : 'Manhattan plot'}
        onClick={
          select &&
          ((e) => {
            const matrix = e.currentTarget.getScreenCTM()
            if (!matrix) return
            const target = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse())
            let best = 144,
              hit = -1
            points.forEach((p, i) => {
              const d = (p[axis] - target.x) ** 2 + (p.y - target.y) ** 2
              if (d < best) {
                best = d
                hit = i
              }
            })
            if (hit !== -1) {
              select(hit)
              find({ text: '', index: hit })
            }
          })
        }
      >
        <g fill="currentColor" fontSize="12" textAnchor="middle">
          {[0, 1, 2, 3, 4].map((t) => {
            const value = (high * t) / 4
            return (
              <g key={t}>
                <line
                  x1={left}
                  x2={right}
                  y1={y(value)}
                  y2={y(value)}
                  stroke="currentColor"
                  opacity=".15"
                />
                <text x={left - 6} textAnchor="end" y={y(value) + 4}>
                  {value}
                </text>
                {isQQ && (
                  <text x={qq((qMax * t) / 4)} y="216">
                    {(qMax * t) / 4}
                  </text>
                )}
              </g>
            )
          })}
          {!isQQ &&
            labels.map(({ label, x }) => (
              <text
                key={label}
                textAnchor={locus && x === 695 ? 'end' : locus && x === 50 ? 'start' : 'middle'}
                y="216"
                x={x}
              >
                {label}
              </text>
            ))}
          <text transform="translate(11 108) rotate(-90)">Observed −log₁₀ p</text>
          <text x={(left + right) / 2} y="239">
            {isQQ
              ? 'Expected −log₁₀ p'
              : locus
                ? 'Chromosome ' + chrLabel(locus.chr) + ' · position (bp) · ' + f.build
                : 'Chromosome · ' + f.build}
          </text>
        </g>
        <g stroke="currentColor" strokeDasharray="5 4" opacity=".6">
          {isQQ ? (
            <line x1={left} x2={right} y1={y(0)} y2={y(qMax)} />
          ) : (
            !f.regional && <line x1={left} x2={right} y1={y(cutoff)} y2={y(cutoff)} />
          )}
        </g>
        <g
          fill="none"
          strokeLinecap="round"
          strokeWidth={variants.length > 3000 ? 2 : 4}
          stroke="var(--strong-accent)"
        >
          {isQQ ? (
            <path d={paths[3]} />
          ) : (
            <>
              <path d={paths[0]} stroke="var(--muted)" />
              <path d={paths[1]} />
              <path d={paths[2]} stroke="var(--warning)" strokeWidth="6" />
            </>
          )}
          <circle
            data-inspector=""
            cx={current[axis]}
            cy={current.y}
            r="7"
            stroke="currentColor"
            strokeWidth="2"
          />
        </g>
      </svg>
    )
  }
  if (!select)
    return (
      <figure className="report-association">
        <div>
          <h3>{locus ? 'Regional association' : 'Manhattan plot'}</h3>
          {plot(false)}
        </div>
        <div>
          <h3>Q–Q plot</h3>
          {plot(true)}
        </div>
        <figcaption>
          {locus
            ? 'Selected region within 250 kb of the marked variant. Q–Q ranks refer to the extract only. No genome-wide threshold.'
            : 'Orange points meet the Bonferroni cutoff. The diagonal shows expected values under the null.'}{' '}
          Saved view · {variants.length} of {f.tested} tests. The ring marks {selected.name}.
        </figcaption>
      </figure>
    )
  return (
    <div className="association-plots">
      {f.tested > variants.length && (
        <p className="warning">
          {local ? 'Large table' : 'Saved view'} · {variants.length} of {f.tested} tests.{' '}
          {local
            ? 'Includes the strongest 20,000 tests, peaks per 100 kb and a spread of ranks. Search by exact ID to add any observed variant. Counts and exports cover the full input.'
            : 'Includes the first 50 ranks, evenly spaced ranks and the saved selection.'}{' '}
          Both plots use original ranks.
        </p>
      )}
      {f.regional && (
        <p className="warning">
          Regional extract · Ranks and Q–Q expectations describe the extract only. No genome-wide
          threshold or calibration inference.
        </p>
      )}
      <div className="study-actions">
        <h3>Manhattan plot</h3>
        <label>
          Window around selection{' '}
          <select
            aria-label="Regional window"
            value={flank}
            onChange={(e) => zoom(+e.target.value)}
          >
            <option value="0">All chromosomes</option>
            {[10, 50, 250, 1000, 5000, 10000].map((k) => (
              <option key={k} value={k * 1000}>
                ±{k >= 1000 ? k / 1000 + ' Mb' : k + ' kb'}
              </option>
            ))}
          </select>
        </label>
      </div>
      {locus && (
        <small>
          {selected.name} · {locus.indices.length} displayed in this window. Select another point to
          recenter. Q–Q keeps all displayed ranks.
        </small>
      )}
      {plot(false)}
      <button
        type="button"
        className="link"
        onClick={() =>
          savePlot(
            manhattan.current,
            'associations',
            'Manhattan plot',
            [
              (locus ? 'Window · ' : '') +
                (locus?.indices.length ?? variants.length) +
                ' of ' +
                f.tested +
                ' observed tests shown · ' +
                (f.total - f.tested) +
                ' missing p-values',
              f.regional
                ? 'Regional extract only · No genome-wide threshold'
                : 'Orange and dashed line · Bonferroni threshold p ≤ 0.05 / ' + f.total,
            ],
            synthetic,
          )
        }
      >
        Export Manhattan SVG
      </button>
      {annotation && (
        <div className="gene-overlap">
          <b>Overlapping genes · {selected.name}</b>{' '}
          {annotation.names[index].join(', ') || 'None in this annotation'}
          {locus && (
            <details>
              <summary>Genes with displayed variants in this window</summary>
              <p>
                {[...new Set(locus.indices.flatMap((i) => annotation.names[i]))]
                  .sort()
                  .join(', ') || 'None'}
              </p>
            </details>
          )}
        </div>
      )}
      <div className="association-pair">
        <div>
          <h3>Q–Q plot</h3>
          {plot(true)}
          <button
            type="button"
            className="link"
            onClick={() =>
              savePlot(
                quantiles.current,
                'association-qq',
                'Q–Q plot',
                [
                  f.build + (f.regional ? ' · Regional extract only' : ' · Original ranks'),
                  variants.length + ' of ' + f.tested + ' observed tests shown',
                  'Dashed line · Observed = expected',
                ],
                synthetic,
              )
            }
          >
            Export Q–Q SVG
          </button>
        </div>
        <div>
          <h3>Inspect a variant</h3>
          <p>
            Select a point in either plot or find an ID.{' '}
            {variants.length > 50000 &&
              'Overlapping marks share a pixel. All observed tests remain searchable.'}
          </p>
          <input
            type="search"
            aria-label="Find variant"
            placeholder="Find variant"
            value={query}
            onChange={(e) => {
              const value = e.target.value
              const key = value.trim().toLowerCase()
              const i = variants.findIndex((v) => v.name.toLowerCase() === key)
              find({ text: value, index: i >= 0 ? i : index })
              if (i >= 0) select(i)
            }}
          />
          {requestId && query.trim() && (
            <button type="button" className="subtle" onClick={() => requestId(query)}>
              Find exact ID in all tests
            </button>
          )}
          <select
            aria-label="Select variant"
            value={matches.slice(0, 200).some((m) => m.i === index) ? index : ''}
            onChange={(e) => select(+e.target.value)}
          >
            <option disabled value="">
              {matches.length ? 'Choose a variant' : 'No matches'}
            </option>
            {matches.slice(0, 200).map(({ v, i }) => (
              <option key={i} value={i}>
                {v.name} · {chrLabel(v.chr)}:{v.bp}
              </option>
            ))}
          </select>
          {matches.length > 200 && <small>First 200 matches. Search to narrow.</small>}
          <div className="association-values" aria-live="polite">
            <strong>{selected.name}</strong>
            <span>
              Rank {selected.rank} of {f.tested}
            </span>
            <span>Observed −log₁₀ p</span>
            <b>{+score(selected.p).toPrecision(5)}</b>
            <span>Expected −log₁₀ p</span>
            <b>{+expected(selected.rank, f.tested).toPrecision(5)}</b>
          </div>
          {local && <p aria-live="polite">{variantDetail(f, selected)}</p>}
        </div>
      </div>
      <p>
        {!f.regional && (
          <>
            The Manhattan line marks the full-table Bonferroni cutoff (p ≤{' '}
            {threshold(f.total).toPrecision(3)}).{' '}
          </>
        )}
        The Q–Q line shows equality with uniform expectations.
      </p>
    </div>
  )
}
