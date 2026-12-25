import { useMemo, useState } from 'react'
import { ChevronLeft, MonitorCheck } from 'lucide-react'
import { download } from './api'
import { BringToChat } from './ChatResult'
import { parseTable, type Dataset } from './dataset'
import { ProteinPlots } from './ProteinPlots'
import {
  compareProteins,
  intensityColumns,
  intensityCoverage,
  samplePrefixes,
  proteinPlan,
  proteinExample,
  proteinCSV,
  proteinDetail,
  proteinFigure,
  sampleCSV,
  type Arm,
  type ProteinReport,
} from './proteomics'
import { snapshot } from './resultSummary'

const demo = parseTable(proteinExample, ',')
export function ProteinPanel({
  table,
  question = '',
  exit,
  back,
}: {
  question?: string
  table: Dataset
  exit: () => void
  back?: () => void
}) {
  const synthetic = useMemo(
    () =>
      table.rows.length === demo.rows.length &&
      JSON.stringify(table.columns) === JSON.stringify(demo.columns) &&
      JSON.stringify(table.rows) === JSON.stringify(demo.rows),
    [table],
  )
  const [id, identify] = useState(0)
  const columns = useMemo(() => intensityColumns(table), [table])
  const [plan, clearPlan] = useState(() => proteinPlan(question, columns, 0))
  const [groups, assign] = useState<Arm[]>(
    () =>
      plan?.groups ??
      table.columns.map((_, i) => (plan || !synthetic || !i ? '-' : i < 5 ? 'A' : 'B')),
  )
  const [confirmed, confirm] = useState(synthetic && !plan)
  const [r, report] = useState<ProteinReport>()
  const [index, select] = useState(0)
  const [error, fail] = useState('')
  const prefixes = useMemo(() => samplePrefixes(columns, id), [columns, id])
  const preview = useMemo(() => intensityCoverage(columns, groups), [columns, groups])
  function mapSamples(next: Arm[]) {
    clearPlan(undefined)
    assign(next)
    confirm(false)
    fail('')
  }
  function run() {
    try {
      if (!confirmed) throw Error('Confirm the input scale and sample design first.')
      report(compareProteins(table, id, groups))
      select(0)
      fail('')
    } catch (e) {
      fail((e as Error).message)
    }
  }
  const tested = r?.proteins.length ?? 0
  const a = groups.filter((g) => g === 'A').length
  const b = groups.filter((g) => g === 'B').length
  const counts = 'A · ' + a + ' reference samples, B · ' + b + ' comparison samples'
  const missing = r
    ? (['A', 'B'] as const)
        .map((group) => {
          const samples = r.qc.filter((q) => q.group === group)
          const n = samples.length * r.total
          const absent = n - samples.reduce((s, q) => s + q.observed, 0)
          return (
            group +
            ' · ' +
            absent +
            ' of ' +
            n +
            ' missing (' +
            ((100 * absent) / n).toFixed(1) +
            '%)'
          )
        })
        .join(' · ')
    : ''
  const method =
    'Mean normalized log₂ intensity in B minus A. Two-sided Welch tests on observed values, BH adjustment across all tested proteins. No imputation.'
  const coverage = r
    ? tested +
      ' of ' +
      r.total +
      ' proteins tested · ' +
      r.skipped.length +
      ' excluded · ' +
      r.proteins.filter((p) => p.adjusted <= 0.05).length +
      ' at BH adjusted p ≤ 0.05.'
    : ''
  const limits =
    'Missingness may bias differences. Each group needs at least two observations per protein and the difference needs a positive standard error. No batch adjustment.'
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          Close analysis
        </button>
        <span>
          <MonitorCheck size={16} />
          Browser analysis · Save results explicitly
        </span>
        {back && (
          <button className="subtle" onClick={back}>
            Other analyses
          </button>
        )}
      </div>
      <div className="transcript" key={r ? 'result' : 'setup'}>
        <div className="study-tool expression">
          <div className="study-actions">
            <h2>Protein abundance</h2>
            {synthetic && (
              <button
                className="subtle"
                onClick={() => download('synthetic-proteomics.csv', proteinExample, 'text/csv')}
              >
                Download example
              </button>
            )}
            {r && (
              <button className="subtle" onClick={() => report(undefined)}>
                Edit groups
              </button>
            )}
          </div>
          <p>
            {synthetic ? 'Synthetic example · ' : ''}
            {table.rows.length} rows · {counts}
          </p>
          {!r ? (
            <>
              <p>
                Choose one unique ID per protein or protein group. Assign independent biological
                samples to A or B. Leave metadata and unused columns out.
              </p>
              {plan && (
                <p role="status" className="protein-coverage">
                  {plan.message}
                </p>
              )}
              <label>
                Protein ID{' '}
                <select
                  value={id}
                  onChange={(e) => {
                    const next = Number(e.target.value)
                    identify(next)
                    mapSamples(groups.map((g, i) => (i === next ? '-' : g)))
                  }}
                >
                  {table.columns.map((name, i) => (
                    <option key={i} value={i}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              {prefixes.length >= 2 && (
                <section className="protein-bulk">
                  <strong>Assign numbered columns together</strong>
                  <p>
                    Matching names suggest a set of columns only. Check every assignment against the
                    study design. Choosing a prefix replaces that group.
                  </p>
                  {(['A', 'B'] as const).map((group) => (
                    <label key={group}>
                      {group === 'A' ? 'Reference prefix' : 'Comparison prefix'}
                      <select
                        value={
                          prefixes.find(
                            ([, indices]) =>
                              indices.every((i) => groups[i] === group) &&
                              indices.length === groups.filter((g) => g === group).length,
                          )?.[0] ?? ''
                        }
                        onChange={(e) => {
                          const choice = prefixes.find(([prefix]) => prefix === e.target.value)
                          if (choice)
                            mapSamples(
                              groups.map((old, i) =>
                                choice[1].includes(i) ? group : old === group ? '-' : old,
                              ),
                            )
                        }}
                      >
                        <option value="" disabled>
                          Choose a set
                        </option>
                        {prefixes.map(([prefix, indices]) => (
                          <option
                            key={prefix}
                            value={prefix}
                            disabled={indices.some((i) => groups[i] !== '-' && groups[i] !== group)}
                          >
                            {prefix}… · {indices.length} columns
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                  <button className="link" onClick={() => mapSamples(groups.map(() => '-'))}>
                    Clear assignments
                  </button>
                </section>
              )}
              <div className="protein-map">
                {table.columns.map(
                  (name, i) =>
                    i !== id && (
                      <label key={i}>
                        <span>
                          {name}
                          <small aria-hidden="true">
                            {columns[i].invalid
                              ? 'Check row ' + columns[i].invalid
                              : columns[i].observed + ' / ' + table.rows.length + ' observed'}
                          </small>
                        </span>
                        <select
                          aria-label={name}
                          value={groups[i]}
                          onChange={(e) =>
                            mapSamples(
                              groups.map((g, j) => (j === i ? (e.target.value as Arm) : g)),
                            )
                          }
                        >
                          <option value="-">Ignore</option>
                          <option value="A">A · Reference</option>
                          <option value="B">B · Comparison</option>
                        </select>
                      </label>
                    ),
                )}
              </div>
              <div className="protein-coverage" role="status">
                {preview.error !== undefined ? (
                  preview.error
                ) : a < 2 || b < 2 ? (
                  'Assign at least two independent samples to each group.'
                ) : (
                  <>
                    <strong>
                      {preview.enough} of {table.rows.length} rows have at least two observations
                      per group.
                    </strong>
                    <p>
                      Observed only in A · {preview.onlyA} — only in B · {preview.onlyB} — neither ·{' '}
                      {preview.neither}. Remaining rows with too few observations in one group ·{' '}
                      {table.rows.length -
                        preview.enough -
                        preview.onlyA -
                        preview.onlyB -
                        preview.neither}
                      .
                    </p>
                    <small>
                      {preview.zeros} zeros count as observed. The variance check can exclude more
                      rows. No tests have run.
                    </small>
                  </>
                )}
              </div>
              <p>{method} Blank, NA, N/A and null are missing. Zero counts as observed.</p>
              <label>
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(e) => confirm(e.target.checked)}
                />{' '}
                Normalized log₂ intensities from independent samples. No paired data, raw counts or
                technical replicates.
              </label>
              {error && <p role="alert">{error}</p>}
              <div className="study-actions">
                <button
                  className="primary"
                  disabled={!confirmed || !!preview.error || a < 2 || b < 2}
                  onClick={run}
                >
                  Check samples and compare
                </button>
              </div>
            </>
          ) : (
            <>
              <p>{coverage}</p>
              <p>{missing}</p>
              <ProteinPlots
                synthetic={synthetic}
                data={{ ...r, tested }}
                index={index}
                select={select}
                labels={r.labels}
              />
              <div className="study-actions">
                <button
                  className="subtle"
                  onClick={() => download('protein-sample-qc.csv', sampleCSV(r), 'text/csv')}
                >
                  Export sample QC
                </button>
                <button
                  className="subtle"
                  onClick={() => download('protein-abundance.csv', proteinCSV(r), 'text/csv')}
                >
                  Export all results and exclusions
                </button>
              </div>
              <p>
                {method} {limits}
              </p>
              {tested > 0 ? (
                <BringToChat
                  plot={() => proteinFigure(r, index)}
                  proteinInput={table.sha256 && !synthetic ? {input:table.sha256,id,groups,selected:index} : undefined}
                  allowSynthetic={!synthetic}
                  build={() =>
                    snapshot(
                      'Protein abundance',
                      'Mean log₂ intensity difference · B − A',
                      [r.proteins[index], ...r.proteins.slice(0, 8).filter((_, i) => i !== index)]
                        .slice(0, 8)
                        .map((p) => ({ label: p.name, value: p.effect })),
                      [
                        counts,
                        method,
                        coverage,
                        missing,
                        limits,
                        'Missing values per sample range from ' +
                          (r.total - Math.max(...r.qc.map((q) => q.observed))) +
                          ' to ' +
                          (r.total - Math.min(...r.qc.map((q) => q.observed))) +
                          '.',
                        'Selected ' +
                          r.proteins[index].name +
                          ' · ' +
                          proteinDetail(r.proteins[index]),
                        'Selected protein followed by leading raw p-values.',
                      ],
                      synthetic,
                    )
                  }
                />
              ) : (
                <p role="alert">
                  No testable proteins. Review sample coverage and download exclusions.
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
