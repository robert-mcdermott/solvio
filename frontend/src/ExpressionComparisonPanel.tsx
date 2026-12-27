import { useRef, useState } from 'react'
import { ExpressionInvestigation } from './ExpressionInvestigation'
import type { DiscussionAction } from './expressionDiscussion'
import { direction } from './expression'
import { originalTables, tableTypes } from './tableFiles'
import { download } from './api'
import {
  cohortSources,
  comparisonIssue,
  verifyCohort,
  compareExpression,
  comparisonCSV,
  type Comparison,
  type SavedExpressionInput,
  type Verified,
} from './expressionComparison'

const fmt = (n: number) => +n.toPrecision(4)

function EffectPlot({ data, exportable }: { data: Comparison; exportable?: boolean }) {
  const ref = useRef<SVGSVGElement>(null)
  const rows = data.shared.slice(0, 10)
  if (!rows.length) return null
  const limit = Math.max(...rows.flatMap((r) => r.values.map((v) => Math.abs(v!.effect))))
  const step = 540 / data.cohorts.length
  let height = 80
  const marks = rows.map((row) => {
    const lines = row.name.match(/.{1,16}/gu) ?? []
    const top = height
    height += 22 + 15 * lines.length
    return { row, lines, top, y: (top + height) / 2 }
  })
  height += 32
  return (
    <figure>
      <svg
        ref={ref}
        role="img"
        aria-label="Gene effects across cohorts"
        viewBox={'0 0 760 ' + height}
        width="175mm"
        height={(175 * height) / 760 + 'mm'}
        xmlns="http://www.w3.org/2000/svg"
        fill="#17384a"
        fontSize="13"
        fontFamily="Arial, sans-serif"
      >
        <title>
          {data.design.contrast} vs {data.design.baseline} · log₂ fold changes
        </title>
        <rect width="760" height={height} fill="white" />
        <text x="14" y="24" fontSize="16" fontWeight="bold">
          {data.design.synthetic && 'Synthetic · '}Shared gene hits · log₂ fold change
        </text>
        <text x="14" y="45">
          {data.design.contrast} vs {data.design.baseline}
        </text>
        <text x="746" y="24" textAnchor="end">
          Scale ±{fmt(limit)} · Zero at center
        </text>
        <text x="14" y="69" fontWeight="bold">
          Gene
        </text>
        {data.cohorts.map((c, i) => (
          <text
            key={c.label}
            x={210 + step * (i + 0.5)}
            y="69"
            textAnchor="middle"
            fontWeight="bold"
          >
            {c.label} · {c.input?.slice(0, 8)}
          </text>
        ))}
        {marks.map(({ row, lines, top, y }, index) => (
          <g key={row.name}>
            <rect
              x="4"
              y={top}
              width="752"
              height={2 * (y - top)}
              fill={index % 2 ? 'white' : '#f0f5f7'}
            />
            {lines.map((line, j) => (
              <text key={j} x="14" y={top + 23 + j * 15}>
                {line}
              </text>
            ))}
            {row.values.map((value, i) => {
              const effect = value!.effect
              const x = 210 + step * (i + 0.5)
              const w = (effect / limit) * (step / 2 - 10)
              return (
                <g key={i}>
                  <rect
                    x={x + Math.min(w, 0)}
                    width={Math.abs(w)}
                    y={y - 11}
                    height="8"
                    fill={effect < 0 ? '#884e86' : '#08716e'}
                  />
                  <path d={'M' + x + ' ' + (y - 14) + 'v14'} stroke="#536775" />
                  <text x={x} y={y + 12} textAnchor="middle">
                    {fmt(effect)}
                  </text>
                </g>
              )
            })}
          </g>
        ))}
        <text x="14" y={height - 11}>
          {marks.length} of {data.shared.length} shared hits, ranked by the smallest absolute effect
          across cohorts.
        </text>
      </svg>
      {exportable && (
        <button
          className="subtle"
          onClick={() =>
            download(
              'solvio-cohort-effects.svg',
              new XMLSerializer().serializeToString(ref.current!),
              'image/svg+xml',
            )
          }
        >
          Gene effects SVG
        </button>
      )}
    </figure>
  )
}

function Findings({ c }: { c: Comparison }) {
  return (
    <>
      <p>
        <strong>
          {c.design.synthetic && 'Synthetic · '}
          {c.design.contrast} vs {c.design.baseline}
        </strong>{' '}
        {'· '}
        {c.covered ? (
          <>
            {c.enriched.length} of {c.covered} pathways with mapped members in every cohort met BH ≤
            0.05 across all {c.cohorts.length} cohorts.
          </>
        ) : (
          'No pathway had mapped members in every cohort. Shared enrichment cannot be assessed.'
        )}
      </p>
      {c.enriched.length === 1 && (
        <p>
          <strong>{c.enriched[0].name}</strong> met the threshold in every cohort. Of{' '}
          {c.enriched[0].hitCount} distinct gene hits in that pathway, {c.enriched[0].sharedHits}{' '}
          passed both cutoffs in every cohort.
        </p>
      )}
      {c.enriched.length > 1 && (
        <p>
          {c.enriched.filter((p) => p.sharedHits > 0).length} of these {c.enriched.length} pathways
          had at least one gene that passed both cutoffs in every cohort.
        </p>
      )}
      <p>
        Of {c.genes.length} distinct gene IDs, {c.tested} were tested in every cohort.{' '}
        {c.tested === 0 ? (
          'There are no common gene estimates to compare.'
        ) : c.shared.length === 0 ? (
          'No gene passed both cutoffs across all cohorts.'
        ) : (
          <>
            {c.shared.length} passed both cutoffs in every cohort, with {c.consistent} in the same
            direction and {c.shared.length - c.consistent} in mixed directions.
          </>
        )}
      </p>
      {c.cohorts.some((s) => s.summary.background !== c.background) && (
        <p>
          <strong>Gene backgrounds differ.</strong> Only {c.background} mapped IDs are common to all
          cohorts. Each analysis retains its original denominator.
        </p>
      )}
    </>
  )
}

export function ComparisonAppendix({ data: c, hash }: { data: Comparison; hash: string }) {
  const d = c.design
  const library = c.cohorts[0].summary.library
  return (
    <section className="investigation-plot">
      <h2>Full expression comparison</h2>
      <Findings c={c} />
      <h3>Methods and coverage</h3>
      <p>
        Each original file reproduced its saved calculation and figure. Gene selection used{' '}
        {d.method === 'import' ? 'imported statistics' : d.method + ' tests'} with {d.correction}{' '}
        adjusted p ≤ {d.alpha} and nonzero |log₂ FC| ≥ {d.minimum}. Genes were aligned by exact ID.
        Missing tests were left unclassified.
      </p>
      <p>
        Enrichment pooled both directions against each cohort’s mapped background. Upper-tail
        hypergeometric tests used BH adjustment over all {c.paths.length} {library.source} sets per
        cohort, including zero overlaps. {c.background} mapped genes were common to all cohorts.
      </p>
      <ul>
        {c.cohorts.map(({ label, summary: s }, i) => (
          <li key={label}>
            {label} · {s.totalHits} hits among {s.tested} tested genes, {s.hits} hits among{' '}
            {s.background} mapped genes. {c.paths.filter((p) => p.values[i].q <= 0.05).length}{' '}
            pathways met BH ≤ 0.05.
          </li>
        ))}
      </ul>
      <h3>Pathways and gene effects</h3>
      <div className="sr-table-scroll">
        <table>
          <caption>
            Up to ten pathways ranked by number of cohorts meeting BH ≤ 0.05, then smallest adjusted
            p. Cells show hits / mapped members and BH adjusted p.
          </caption>
          <thead>
            <tr>
              <th>Pathway</th>
              {c.cohorts.map((s) => (
                <th key={s.label}>{s.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {c.paths.slice(0, 10).map((r) => (
              <tr key={r.name}>
                <td>
                  {r.name}
                  <br />
                  {r.sharedHits} shared gene hits
                </td>
                {r.values.map((v, i) => (
                  <td key={i}>
                    {v.size ? v.matched.length + '/' + v.size + ' · ' + fmt(v.q) : 'Unmapped'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <EffectPlot data={c} />
      <h3>Interpretation and limitations</h3>
      <p>
        Threshold agreement is descriptive. Differences in significance do not establish different
        effects. Enrichment cannot establish pathway activity. Check contrast coding, sample
        overlap, modeling assumptions and coverage before interpreting agreement as replication.
      </p>
      <p>
        This local appendix extends the saved preview. To regenerate it, reopen the same analyses
        with their original files and library. The replay covers the base report only.
      </p>
      <p>
        Base Markdown SHA-256 · {hash}
        <br />
        Library SHA-256 · {library.sha256}
      </p>
    </section>
  )
}

function Explorer({ data: c }: { data: Comparison }) {
  const [view, select] = useState('pathways')
  const [query, search] = useState('')
  const [start, move] = useState(0)
  const [path, focus] = useState<Comparison['paths'][number]>()
  const pathwayPage = useRef(0)
  const genes = view !== 'pathways' || !!path
  const hits = path && new Set(path.values.flatMap((v) => v.matched))
  const q = query.trim().toLowerCase()
  const rows = hits
    ? c.genes.filter((g) => hits.has(g.name))
    : (genes ? (view === 'shared' ? c.shared : c.genes) : c.paths).filter((r) =>
        r.name.toLowerCase().includes(q),
      )
  return (
    <>
      {path ? (
        <div className="study-actions">
          <button
            className="subtle"
            onClick={() => {
              focus(undefined)
              move(pathwayPage.current)
            }}
          >
            Back to pathways
          </button>
          <strong>{path.name}</strong>
          <span>Genes passing both cutoffs in any cohort · {path.sharedHits} shared</span>
        </div>
      ) : (
        <div className="study-actions">
          <select
            aria-label="Comparison rows"
            value={view}
            onChange={(e) => {
              select(e.target.value)
              search('')
              move(0)
            }}
          >
            <option value="pathways">All pathways</option>
            <option value="genes">All genes</option>
            <option value="shared">Shared gene hits</option>
          </select>
          <input
            aria-label="Filter comparison"
            placeholder={genes ? 'Find a gene' : 'Find a pathway'}
            value={query}
            onChange={(e) => {
              search(e.target.value)
              move(0)
            }}
          />
        </div>
      )}
      <div className="expression-scroll" tabIndex={0}>
        <table>
          <caption>
            {genes ? 'log₂ fold change · adjusted p' : 'Hits / mapped members · BH adjusted p'} ·
            Bold values pass the cutoffs
          </caption>
          <thead>
            <tr>
              <th>{genes ? 'Gene' : 'Pathway'}</th>
              {c.cohorts.map((s) => (
                <th key={s.label}>{s.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(start, start + 8).map((row) => (
              <tr key={row.name}>
                <th scope="row">
                  {row.name}
                  {'status' in row ? (
                    <small>{row.status}</small>
                  ) : (
                    row.hitCount > 0 && (
                      <button
                        className="link"
                        onClick={() => {
                          pathwayPage.current = start
                          focus(row)
                          move(0)
                        }}
                      >
                        View {row.hitCount} gene hits · {row.sharedHits} shared
                      </button>
                    )
                  )}
                </th>
                {row.values.map((v, i) => {
                  if (!v) return <td key={i}>Missing</td>
                  if ('size' in v && !v.size) return <td key={i}>Unmapped</td>
                  const pass = 'size' in v ? v.q <= 0.05 : direction(v, c.design) !== 'Other'
                  const text =
                    'size' in v
                      ? v.matched.length + '/' + v.size + ' · ' + fmt(v.q)
                      : fmt(v.effect) + ' · ' + fmt(v.adjusted)
                  return <td key={i}>{pass ? <strong>{text}</strong> : text}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="study-actions">
        <button className="subtle" disabled={!start} onClick={() => move(start - 8)}>
          Previous
        </button>
        <span aria-live="polite">
          {rows.length
            ? start + 1 + '–' + Math.min(start + 8, rows.length) + ' of ' + rows.length
            : 'No matches'}
        </span>
        <button
          className="subtle"
          disabled={start + 8 >= rows.length}
          onClick={() => move(start + 8)}
        >
          Next
        </button>
      </div>
    </>
  )
}

export function ExpressionComparison({
  items,
  investigate,
  save,
  busy,
}: {
  items: SavedExpressionInput[]
  investigate?: DiscussionAction
  save: (c: Comparison) => void
  busy: boolean
}) {
  const sources = cohortSources(items)
  const seen = useRef<Map<string, Verified>>(new Map())
  const [data, setData] = useState<Comparison>()
  const [message, warn] = useState('')
  const [checking, check] = useState(false)
  if (sources.length < 2) return null
  const issue = comparisonIssue(sources)
  async function read(picked: File[]) {
    check(true)
    warn('')
    try {
      const files = await originalTables(picked, sources.map((s) => s.input))
      if (!files.length) throw Error('No sheet of this workbook matches a selected result. Choose an unchanged original table.')
      if (files.length > sources.length - seen.current.size)
        throw Error('Choose one unchanged file for each remaining analysis.')
      for (const file of files) await verifyCohort(file, sources, seen.current)
      if (seen.current.size === sources.length) setData(compareExpression(sources, seen.current))
    } catch (error) {
      warn(error instanceof Error ? error.message : 'Could not verify the files.')
    } finally {
      check(false)
    }
  }
  return (
    <section className="expression-comparison" aria-label="Compare full expression tables">
      <strong>Compare full expression tables</strong>
      {issue ? (
        <p>{issue}</p>
      ) : (
        <>
          <p>
            {sources
              .map(
                (s) =>
                  s.label +
                  ' · ' +
                  s.input?.slice(0, 8) +
                  (seen.current.has(s.label)
                    ? ' · ' + seen.current.get(s.label)!.file + ' verified'
                    : ''),
              )
              .join('  /  ')}
          </p>
          {!data ? (
            <>
              <p>
                The saved preview shows up to eight overlaps per analysis. Choose the original
                CSV, TSV or Excel files in any order to compare every pathway and gene. Files stay in this
                browser.
              </p>
              <input
                type="file"
                multiple
                accept={tableTypes}
                disabled={checking}
                aria-label="Original expression tables"
                onChange={(e) => {
                  const files = Array.from(e.currentTarget.files ?? [])
                  e.currentTarget.value = ''
                  if (files.length) void read(files)
                }}
              />
              {checking && <p role="status">Checking files and repeating the calculations…</p>}
              {message && <p role="alert">{message}</p>}
            </>
          ) : (
            <>
              <Findings c={data} />
              <p>
                Each cohort keeps its own adjustments. Check sample independence and contrast
                definitions. A change in significance alone does not establish a difference in
                effects.
              </p>
              <div className="study-actions">
                <button className="primary" disabled={busy} onClick={() => save(data)}>
                  HTML with full comparison
                </button>
                {['Pathways', 'Genes'].map((name, i) => (
                  <button
                    key={name}
                    className="subtle"
                    onClick={() =>
                      download(
                        'solvio-' + name.toLowerCase() + '-by-cohort.csv',
                        comparisonCSV(data, !!i),
                      )
                    }
                  >
                    {name} by cohort CSV
                  </button>
                ))}
              </div>
              <p>
                The combined HTML adds local results and leading gene IDs to the report. File names
                stay here. The regular report and replay cover the saved preview only.
              </p>
              <ExpressionInvestigation data={data} action={investigate} />
              <Explorer data={data} />
              <div className="investigation-plot">
                <EffectPlot data={data} exportable />
              </div>
            </>
          )}
          {seen.current.size > 0 && (
            <button
              disabled={checking}
              className="subtle"
              onClick={() => {
                seen.current.clear()
                setData(undefined)
                warn('')
              }}
            >
              Clear local comparison
            </button>
          )}
        </>
      )}
    </section>
  )
}
