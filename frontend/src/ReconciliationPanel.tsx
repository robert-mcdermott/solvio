import { useEffect, useState } from 'react'
import type { Snapshot } from './resultSummary'
import { download, type Turn } from './api'
import { libraryFile } from './libraryInput'
import { matchInput } from './chatReplay'
import { intervalText } from './regression'
import { eligibleRegression, reconcile, type Reconciliation } from './reconciliation'

export type AnalysisInput = { saved: Snapshot; file?: File; latest: boolean }

function describe(fit: Reconciliation['original']) {
  return intervalText(fit) + ' · n = ' + fit.n
}

const caution =
  'Exploratory checks change one specification at a time. They cannot establish why studies disagree. Intervals are nominal and do not account for testing multiple alternatives.'

function summary(report: Reconciliation) {
  const checks = report.results.flatMap((r) => r.checks)
  const completed = checks.filter((c) => c.fit).length
  return (
    completed +
    ' of ' +
    checks.length +
    ' sensitivity checks completed. ' +
    (completed
      ? 'The original model and file fingerprints matched.'
      : 'No verified alternative estimate is available.')
  )
}

function save(report: Reconciliation, turn: Turn, saved: Snapshot) {
  // A plain-text supplement stays local. Never include data rows or the file handle.
  const lines = [
    'Sensitivity analysis of conflicting estimates',
    turn.id,
    summary(report),
    report.conclusion,
    report.measure + ' · ' + report.exposure + ' and ' + report.outcome,
    'Original adjustment · ' + (report.adjustment.join(', ') || 'none'),
    'Saved result · ' + describe(report.original),
    caution,
    'Models use complete observations, the original event and predictor coding and the same regression family. Adjustment checks also refit the original specification on the common rows.',
    'Input SHA-256 · ' + report.input,
    'Analysis SHA-256 · ' + report.output,
    'Saved settings · ' + JSON.stringify(saved.run!.settings),
  ]
  for (const { proposal: p, checks } of report.results) {
    lines.push(
      '',
      'https://pubmed.ncbi.nlm.nih.gov/' + p.pmid + '/',
      p.passage,
      ...p.context,
      'Specification · ' + JSON.stringify(p.changes),
    )
    for (const c of checks) {
      lines.push(c.label)
      if (c.control) lines.push('Original specification on common rows · ' + describe(c.control))
      if (c.fit) lines.push('Refit · ' + describe(c.fit))
      lines.push(c.interpretation)
    }
  }
  download('sensitivity-checks.txt', lines.join('\n'))
}

export function ReconciliationPanel({
  turn,
  input,
  inspect,
}: {
  turn: Turn
  input: AnalysisInput
  inspect: (i: number) => void
}) {
  const { saved, file, latest } = input
  const run = saved.run!
  const pin = run.files?.length === 1 ? run.files[0] : undefined
  const [chosen, setChosen] = useState<File>()
  const [requested, setRequested] = useState(false)
  const [report, setReport] = useState<Reconciliation>()
  const [error, setError] = useState('')
  const proposals = turn.plan.reconciliation!
  const active =
    !!chosen ||
    requested ||
    (latest &&
      !/\b(?:without|no|skip|avoid|do not|don['’]t)\s+(?:any\s+)?(?:re-?(?:fit|run|analy)\w*|sensitivity checks?)\b/i.test(
        turn.question,
      ))
  const ready =
    eligibleRegression(saved) &&
    proposals.every((p) => {
      const paper = turn.sources[p.source - 1]
      return (
        paper?.kind === 'PubMed' &&
        !paper.publicationAlerts?.length &&
        (paper.pmid || paper.key.replace(/^PMID /, '')) === p.pmid &&
        [p.passage, ...p.context].every((s) => paper.excerpt.includes(s))
      )
    })
  const loading = ready && active && !!(chosen || file || pin)
  // Key this operation to the investigation and verified run, not every chat render.
  const [job] = useState(() => ({ saved, proposals, pin }))
  useEffect(() => {
    if (!loading || report) return
    const controller = new AbortController()
    setError('')
    async function execute() {
      const source = chosen ?? file ?? (await libraryFile(job.pin!, undefined, controller.signal))
      const table = await matchInput(source, job.saved.run!)
      if (controller.signal.aborted) return
      const result = await reconcile(table, job.saved, job.proposals)
      if (!controller.signal.aborted) setReport(result)
    }
    void execute().catch((e) => {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : 'Could not verify the original model.')
    })
    return () => controller.abort()
  }, [job, loading, chosen, file, report])
  if (!ready) return null
  return (
    <section className="study-findings" aria-label="Sensitivity checks against published findings">
      <h3>What could explain the disagreement?</h3>
      {report ? (
        <>
          <p>{summary(report)}</p>
          <p>{report.conclusion}</p>
          <strong>
            Saved {report.measure.toLowerCase()} · {describe(report.original)}
          </strong>
          <p>
            {report.adjustment.length
              ? 'Adjusted for ' + report.adjustment.join(', ') + '.'
              : 'Unadjusted model.'}
          </p>
          {report.results.map(({ proposal: p, checks }) => (
            <div key={p.source}>
              <button className="link" type="button" onClick={() => inspect(p.source - 1)}>
                [{p.source}] PMID {p.pmid}
              </button>{' '}
              · Published {intervalText(p.published)}
              {checks.map((c) => (
                <div key={c.label}>
                  <p>
                    <strong>{c.label}</strong>
                  </p>
                  {c.control && <p>Original model on common rows · {describe(c.control)}</p>}
                  {c.fit && <p>Refit · {describe(c.fit)}</p>}
                  <p>{c.interpretation}</p>
                </div>
              ))}
            </div>
          ))}
          <p className="fine">
            {caution} These results stay in this browser. Save the supplement with the research
            report.
          </p>
          <button className="subtle" type="button" onClick={() => save(report, turn, saved)}>
            Download sensitivity checks
          </button>
        </>
      ) : (
        <>
          {error ? (
            <p className="notice" role="alert">
              {error}
            </p>
          ) : loading ? (
            <p role="status">Verifying the original fit and testing study differences…</p>
          ) : (
            <p>
              Solvio found testable differences in {proposals.length} published{' '}
              {proposals.length === 1 ? 'estimate' : 'estimates'}. Refit locally with the unchanged
              original table. Rows stay in this browser.
            </p>
          )}
          {(!loading || error) &&
            ((!file && !pin) || error ? (
              <label>
                Original table for sensitivity checks{' '}
                <input
                  type="file"
                  accept=".csv,.tsv"
                  onChange={(e) => {
                    const f = e.target.files?.[0]
                    if (f) setChosen(f)
                    e.target.value = ''
                  }}
                />
              </label>
            ) : (
              <button className="subtle" type="button" onClick={() => setRequested(true)}>
                Rerun sensitivity checks
              </button>
            ))}
        </>
      )}
    </section>
  )
}
