import { useEffect, useMemo, useState } from 'react'
import { PathwayPlot } from './PathwayPlot'
import { download } from './api'
import type { ExpressionReport, Filters } from './expression'
import { expressionPathways, installedPathways, type PathwaySummary } from './expressionPathways'
import { pathwayCSV } from './locus'

export function usePathways(report: ExpressionReport, filters: Filters, requested: boolean) {
  const [enabled, enable] = useState(requested)
  const [reference, load] = useState<Awaited<ReturnType<typeof installedPathways>>>()
  const [error, fail] = useState('')
  useEffect(() => {
    if (!enabled || reference) return
    let cancelled = false
    fail('')
    installedPathways().then(
      (data) => {
        if (!cancelled) load(data)
      },
      (e) => {
        if (!cancelled) fail((e as Error).message)
      },
    )
    return () => {
      cancelled = true
    }
  }, [enabled, reference])
  const result = useMemo(() => {
    if (!enabled || !reference) return
    try {
      return expressionPathways(report, filters, reference.library, reference.sets)
    } catch (e) {
      return (e as Error).message
    }
  }, [enabled, reference, report, filters])
  const data = typeof result === 'object' ? result : undefined
  const issue = typeof result === 'string' ? result : error
  const panel = (
    <section className="run-settings" aria-label="Expression pathway analysis">
      <div className="study-actions">
        <strong>Human pathway enrichment</strong>
        <button type="button" className="subtle" onClick={() => enable(!enabled)}>
          {enabled ? 'Remove pathways' : 'Run Reactome enrichment'}
        </button>
        {data && (
          <button
            type="button"
            className="subtle"
            onClick={() =>
              download(
                'solvio-expression-pathways.csv',
                pathwayCSV(data.universe, data.all),
                'text/csv',
              )
            }
          >
            All pathways CSV
          </button>
        )}
      </div>
      {!enabled ? (
        <p>
          Use a complete comparison with one row per human gene symbol. Both directions are pooled.
        </p>
      ) : data ? (
        <PathwayTable
          data={data.summary}
          title={report.plan.contrast + ' vs ' + report.plan.baseline}
          synthetic={report.synthetic}
        />
      ) : (
        <p role="status">{issue || 'Verifying the installed library…'}</p>
      )}
    </section>
  )
  return {
    panel,
    summary: data?.summary,
    pending: enabled && !error && !reference,
  }
}

export function PathwayTable({
  data,
  title,
  synthetic,
}: {
  data: PathwaySummary
  title: string
  synthetic: boolean
}) {
  const { library, tested, totalHits, background, hits, rows } = data
  return (
    <div className="expression-pathways">
      <p>
        <strong>{library.source}</strong> · {background} of {tested} tested symbols matched · {hits}{' '}
        of {totalHits} cutoff hits matched.
      </p>
      <p>
        Upper-tail hypergeometric test against matched genes. Higher and lower expression pooled. BH
        adjustment covers all {library.count} pathways. Overlap alone cannot establish pathway
        activity.
      </p>
      {rows.every((r) => r.q > 0.05) && <p>No pathway meets BH ≤ 0.05.</p>}
      <PathwayPlot data={data} title={title} synthetic={synthetic} save />
      <table>
        <caption>Leading overlaps ranked by raw p-value</caption>
        <thead>
          <tr>
            <th>Human pathway</th>
            <th>Hits / matched</th>
            <th>Raw p</th>
            <th>BH adjusted p</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name}>
              <th scope="row">{r.name}</th>
              <td>
                {r.overlap} / {r.size}
              </td>
              <td>{+r.p.toPrecision(4)}</td>
              <td>{+r.q.toPrecision(4)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
