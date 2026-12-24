import { useEffect, useState } from 'react'
import type { Snapshot } from './resultSummary'
import { download, type Turn } from './api'
import { libraryFile } from './libraryInput'
import { matchInput } from './chatReplay'
import { intervalText } from './regression'
import { eligibleAnalysis, reconcile, type Reconciliation } from './reconciliation'

export type AnalysisInput = {
  saved: Snapshot
  file?: File
  validation?: File
  latest: boolean
}

function describe(fit: Reconciliation['original']) {
  return intervalText(fit) + ' · n = ' + fit.n + (fit.diagnostic ? ' · ' + fit.diagnostic : '')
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

function independence(report: Reconciliation) {
  return (
    (report.cohorts?.idsChecked
      ? 'No shared identifiers detected.'
      : 'No shared identifier field to check overlap.') +
    ' Confirm independent participants and comparable measurements.'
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
    ...(report.cohorts
      ? [
          'Validation baseline · ' + describe(report.cohorts.baseline),
          'Validation SHA-256 · ' + report.cohorts.input,
          independence(report),
        ]
      : []),
    caution,
    'Sensitivity checks preserve the original model family. Adjustment checks use common observations. Longitudinal fits report change per time unit and count participants.',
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
  const external = run.settings.kind === 'regression' ? run.settings.plan.external : undefined
  const pin = run.files?.length === (external ? 2 : 1) ? run.files[0] : undefined
  const secondPin = external && pin ? run.files?.[1] : undefined
  const [second, setSecond] = useState<File>()
  const validation = second ?? input.validation
  const [chosen, setChosen] = useState<File>()
  const [requested, setRequested] = useState(false)
  const [report, setReport] = useState<Reconciliation>()
  const [error, setError] = useState('')
  const proposals = turn.plan.reconciliation!
  const exploratory = proposals.some((p) => 'probe' in p)
  const active =
    !!chosen ||
    !!second ||
    requested ||
    (latest &&
      !/\b(?:without|no|skip|avoid|do not|don['’]t)\s+(?:any\s+)?(?:re-?(?:fit|run|analy)\w*|sensitivity checks?)\b/i.test(
        turn.question,
      ))
  const ready =
    eligibleAnalysis(saved) &&
    proposals.every((p) => {
      const paper = turn.sources[p.source - 1]
      return (
        paper?.kind === 'PubMed' &&
        !paper.publicationAlerts?.length &&
        (paper.pmid || paper.key.replace(/^PMID /, '')) === p.pmid &&
        [p.passage, ...p.context].every((s) => paper.excerpt.includes(s))
      )
    })
  const loading =
    ready && active && !!(chosen || file || pin) && (!external || !!(validation || secondPin))
  // Key this operation to the investigation and verified run, not every chat render.
  const [job] = useState(() => ({
    saved,
    proposals,
    pin,
    secondPin,
    external,
  }))
  useEffect(() => {
    if (!loading || report) return
    const controller = new AbortController()
    setError('')
    async function execute() {
      const source = chosen ?? file ?? (await libraryFile(job.pin!, undefined, controller.signal))
      const table = await matchInput(source, job.saved.run!)
      if (controller.signal.aborted) return
      const other = job.external
        ? await matchInput(
            validation ?? (await libraryFile(job.secondPin!, undefined, controller.signal)),
            { ...job.saved.run!, input: job.external },
          )
        : undefined
      if (controller.signal.aborted) return
      const result = await reconcile(table, job.saved, job.proposals, other)
      if (!controller.signal.aborted) setReport(result)
    }
    void execute().catch((e) => {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : 'Could not verify the original model.')
    })
    return () => controller.abort()
  }, [job, loading, chosen, file, validation, report])
  if (!ready) return null
  return (
    <section className="study-findings" aria-label="Sensitivity checks against published findings">
      <h3>
        {exploratory
          ? 'How sensitive is this result to adjustment?'
          : 'What could explain the disagreement?'}
      </h3>
      {report ? (
        <>
          <p>{summary(report)}</p>
          <p>{report.conclusion}</p>
          <strong>
            {report.cohorts ? 'Training cohort' : 'Saved'} {report.measure.toLowerCase()} ·{' '}
            {describe(report.original)}
          </strong>
          <p>
            {report.adjustment.length
              ? 'Adjusted for ' + report.adjustment.join(', ') + '.'
              : 'Unadjusted model.'}
          </p>
          {report.cohorts && (
            <p>
              Validation cohort baseline · {describe(report.cohorts.baseline)}.{' '}
              {independence(report)}
            </p>
          )}
          {report.results.map(({ proposal: p, checks }) => (
            <div key={p.source}>
              <button className="link" type="button" onClick={() => inspect(p.source - 1)}>
                [{p.source}] PMID {p.pmid}
              </button>{' '}
              {'published' in p
                ? '· Published ' + intervalText(p.published)
                : '· Methods clue only'}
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
              Justification for a local check appears in the retrieved literature. Refit locally
              with the unchanged original {external ? 'tables' : 'table'}. Rows stay in this
              browser.
            </p>
          )}
          {(!loading || error) && (
            <>
              {(!(chosen || file || pin) || error) && (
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
              )}
              {external && (!(validation || secondPin) || error) && (
                <label>
                  Original validation cohort{' '}
                  <input
                    type="file"
                    accept=".csv,.tsv"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) setSecond(f)
                      e.target.value = ''
                    }}
                  />
                </label>
              )}
              {!active && (file || pin) && (!external || validation || secondPin) && (
                <button className="subtle" type="button" onClick={() => setRequested(true)}>
                  Rerun sensitivity checks
                </button>
              )}
            </>
          )}
        </>
      )}
    </section>
  )
}
