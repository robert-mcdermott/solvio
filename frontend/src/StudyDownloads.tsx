import { ReviewedColumns } from './WorkflowColumnReview'
import { PairedCoverage } from './PairedCoverage'
import { workflowCode } from './workflowVerification'
import { WorkflowCheck } from './WorkflowCheck'
import { workflowScript } from './workflowScript'
import { FactorPlot } from './FactorPlot'
import { factorScript } from './factorScript'
import { ValidationScores } from './ValidationScores'
import { survivalValidationScript } from './survivalValidationScript'
import { mixedScript } from './mixedScript'
import { PatternPlot } from './PatternResults'
import { explorationAgreement, type ExploreOutput } from './exploration'
import { useState } from 'react'
import { api, download } from './api'
import { hash } from './visits'
import { rAgreement, type GeneratedOutput } from './generatedAnalysis'
import { makeRecord, type RunSource } from './chatReplay'
import type { Snapshot } from './resultSummary'
import { ReportFigure } from './ReportFigure'
import { inquiryScript, regressionScript, studyScript } from './studyScript'

export function StudyText({
  snapshot,
  article = false,
  lead = false,
}: {
  snapshot: Snapshot
  article?: boolean
  lead?: boolean
}) {
  const { text, chart, figure } = snapshot
  if (figure?.kind !== 'trajectory' && figure?.kind !== 'mixed' && figure?.kind !== 'regression' && figure?.kind !== 'exploration')
    return <p style={{ whiteSpace: 'pre-line' }}>{text}</p>
  const lines = text.split('\n')
  const tail = lines.length - chart.rows.length - 1
  if (lines[tail] !== chart.axis || lines[1] !== 'Results') return <p>{text}</p>
  const split =
    figure.kind === 'regression' && (figure.comparison || figure.external)
      ? lines.indexOf('Competing explanations')
      : -1
  // The diagnostic table is already in SiteResults. Keep its compact text equivalent
  // in the snapshot for follow-up questions and text-only exports.
  const hideSiteRows = figure.kind === 'regression' && figure.sites && lines.indexOf('Diagnostics') > split
  const intro = split > 2 ? lines.slice(2, split).map((line, i) => <p key={i}>{line}</p>) : null
  if (lead) return intro
  const Heading = article ? 'h2' : 'h4'
  const comparison =
    article && figure.kind === 'regression' && (figure.comparison || figure.external)
  return (
    <>
      {article && chart.synthetic && <strong>Synthetic example</strong>}
      {comparison && split > 2 && (
        <>
          <Heading>Results</Heading>
          {intro}
          <ReportFigure figure={figure} synthetic={chart.synthetic} />
        </>
      )}
      {lines
        .slice(split > 2 ? split : 1, tail)
        .filter((_,i) => !hideSiteRows || i+split < lines.indexOf('Diagnostics') || i+split >= lines.indexOf('Methods'))
        .map((line, i) =>
          [
            'Results',
            'Competing explanations',
            'Exploratory checks',
            'Sensitivity',
            'Diagnostics','Across institutions','Pooled uncertainty','Independent cohort','Participant validation','Missing visits',
            'Methods',
          ].includes(line) ? (
            <Heading key={i}>{line}</Heading>
          ) : (
            <p key={i}>{line}</p>
          ),
        )}
    </>
  )
}

export function StudyDownloads({
  snapshot,
  source,
  preview,
}: {
  snapshot: Snapshot
  source?: RunSource
  preview?: boolean
}) {
  const [error, fail] = useState('')
  const { run, figure, chart } = snapshot
  const settings = run?.settings ?? source?.settings
  const script = settings?.kind === 'workflow' || settings?.kind === 'workflowComparison' ? workflowScript(run) : settings?.kind === 'factors' ? factorScript(settings.plan) : settings?.kind === 'survivalValidation' ? survivalValidationScript(settings.plan) : settings?.kind === 'mixed' ? mixedScript(settings.plan) :
    settings?.kind === 'exploratory' && figure?.kind === 'exploration' && figure.investigation
      ? inquiryScript(settings.plan, figure)
      : settings?.kind === 'regression'
        ? regressionScript(settings.plan,figure?.kind==='regression'?figure.transport?.strategies:undefined)
        : settings?.kind === 'table' && settings.method
          ? studyScript(settings.plan, settings.method)
          : undefined
  const explorationCheck = figure?.kind === 'exploration' && (
    (figure.method === 'groups' && /^Python and R [\d.]+ agreed on group estimates, Welch intervals and Holm p-values · /m.test(snapshot.text)) ||
    (figure.method === 'curve' && /^Python and R [\d.]+ agreed on curve coefficients, leave-one-out errors and residual bins · /m.test(snapshot.text))
  )
  if (!script && figure?.kind !== 'regression' && figure?.kind !== 'exploration') return null
  async function exportRun() {
    if (
      (figure?.kind !== 'regression' && figure?.kind !== 'exploration') ||
      !figure.pythonJob ||
      !/^[a-f0-9]{32}$/.test(figure.pythonJob)
    )
      return
    fail('')
    try {
      const job = await api<{
        code: string
        key: string
        state: string
        selection: { script: string; verify_r?: boolean; method?: string }
        output: GeneratedOutput | ExploreOutput
      }>('analysis/generated/' + figure.pythonJob)
      if (
        job.state !== 'completed' ||
        job.key !== figure.pythonJob ||
        (await hash(job.code)) !== job.selection.script ||
        !snapshot.text.includes('Script SHA-256 ' + job.selection.script) ||
        job.output.n !== figure.n
      )
        throw Error()
      const output = job.output
      if (figure.kind === 'exploration') {
        if (
          !('series' in output) ||
          job.selection.method !== figure.method ||
          !!job.selection.verify_r !== explorationCheck ||
          (job.selection.verify_r ? !explorationAgreement(figure.method, output, figure) : output.r_values != null) ||
          JSON.stringify(output.series) !== JSON.stringify(figure.series) ||
          JSON.stringify(output.metrics) !== JSON.stringify(figure.metrics)
        )
          throw Error()
        download(
          'analysis.json',
          JSON.stringify({ job, labels: figure.labels, levels: figure.levels }, null, 2),
          'application/json',
        )
      } else {
        if (
          !('intervals' in output) ||
          !!job.selection.verify_r !== snapshot.text.includes('Python SVD and R ') ||
          (job.selection.verify_r && !rAgreement(output,output)) ||
          output.intervals.length !== figure.intervals.length ||
          figure.intervals.some(({ estimate, lower, upper }, i) => {
            const bounds = output.intervals[i]
            return estimate !== bounds[0] || lower !== bounds[1] || upper !== bounds[2]
          })
        )
          throw Error()
        const labels = [
          figure.outcome,
          figure.exposure,
          ...figure.intervals.slice(3).map((i) => i.label.slice(5)),
        ]
        download('analysis.json', JSON.stringify({ job, labels }, null, 2), 'application/json')
      }
    } catch {
      fail(
        'Could not verify the original run. Use the original account or guest session with the same runner within 24 hours. The saved figure and report remain available.',
      )
    }
  }
  async function save(svg = false, patterns = false, validation = false, dropout = false) {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      if (svg && settings?.kind==='workflowComparison')
        return download('workflow-coverage.svg',renderToStaticMarkup(<PairedCoverage chart={chart}/>),'image/svg+xml')
      if (svg && settings?.kind==='factors')
        return download('predictors.svg',renderToStaticMarkup(<FactorPlot chart={chart}/>),'image/svg+xml')
      if (svg && settings?.kind==='survivalValidation')
        return download('concordance.svg',renderToStaticMarkup(<ValidationScores chart={chart}/>),'image/svg+xml')
      if (svg && figure) {
        const markup = renderToStaticMarkup(
          patterns && figure.kind === 'regression' ? (
            <PatternPlot figure={figure} />
          ) : (
            <ReportFigure figure={figure} synthetic={chart.synthetic} />
          ),
        )
        const plots = new DOMParser().parseFromString(markup, 'text/html').querySelectorAll('svg')
        const plot =
          plots[(validation && figure.kind==='trajectory') || dropout || (!patterns && !validation && figure.kind === 'regression' && figure.external) ? 1 : 0]
        if (!plot) throw Error()
        return download(
          validation&&figure.kind==='trajectory'?'site-errors.svg':dropout ? 'dropout.svg' : (figure.kind==='mixed'||figure.kind==='trajectory') ? 'trajectory.svg' : validation ? 'validation.svg' : patterns ? 'conditional-effects.svg' : 'study-figure.svg',
          new XMLSerializer().serializeToString(plot),
          'image/svg+xml',
        )
      }
      const record = run ?? (source?.input && (await makeRecord(source)))
      const html = renderToStaticMarkup(
        <html lang="en">
          <head>
            <meta charSet="utf-8" />
            <meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>{chart.title + ' · Solvio'}</title>
            <style>
              {
                'body{max-width:48rem;margin:3rem auto;padding:0 1rem;font:16px/1.55 system-ui;color:#173543;overflow-wrap:anywhere}h1,h2{line-height:1.15}h2,small,summary{color:#076960}summary{cursor:pointer;font-weight:600}pre{white-space:pre-wrap;background:#f2f7f7;padding:1em;font-size:13px}table{width:100%;border-collapse:collapse}td,th{padding:.4em;text-align:left;border-bottom:1px solid #ddd}svg{display:block;width:100%;height:auto;break-inside:avoid}'
              }
            </style>
          </head>
          <body>
            <small>
              SOLVIO ·{' '}
              {script
                ? 'BROWSER ANALYSIS'
                : figure?.kind === 'exploration'
                  ? 'EXPLORATORY REPORT'
                  : 'REGRESSION REPORT'}
            </small>
            <h1>{chart.title}</h1>
            <ReviewedColumns settings={settings} />
            {settings?.kind==='workflowComparison' && <PairedCoverage chart={chart}/>}
            {settings?.kind==='factors' && <FactorPlot chart={chart}/>}
            {settings?.kind==='survivalValidation' && <ValidationScores chart={chart}/>}
            <StudyText snapshot={snapshot} article />
            {figure &&
              !(figure.kind === 'regression' && (figure.comparison || figure.external)) && (
                <ReportFigure figure={figure} synthetic={chart.synthetic} />
              )}
            {script && (
              <>
                <h2>Reproduce the analysis</h2>
                <p>
                  Keep all original files unchanged. Use Reproduce analysis in the saved chat to
                  verify fingerprints, or run the independent R calculation below. Column positions
                  start at {(settings?.kind==='mixed'||settings?.kind==='survivalValidation'||settings?.kind==='factors')?'zero':'one'}.
                </p>
                {settings?.kind === 'workflow' && <p>Run the R script on the original library download. It checks the file fingerprint before computing each step. Use R with tools::sha256sum or the openssl package.</p>}
                {settings?.kind === 'workflowComparison' && <p>Supply file A then file B. R prints each set of estimates in order. Python also calculates differences for matched labels. {settings.plan.standardize === 'pooled' && 'Both scripts compare shared groups using their observed proportions and a common mix weighted by the combined numbers of measurements. '}Both scripts check the original fingerprints.</p>}
                <pre>{JSON.stringify(record || { settings }, null, 2)}</pre>
                <pre>{script}</pre>
                {(settings?.kind === 'workflow' || settings?.kind === 'workflowComparison') && (
                  <>
                    <h2>Independent Python calculation</h2>
                    {run?.pythonCheck && <p>At save time, the browser reported matching estimates and contributing rows{settings.kind === 'workflowComparison' ? ' in both files and matching differences' : ''} in Python {run.pythonCheck.python}. This checks the arithmetic and row selection. It does not assess the study design.</p>}
                    <pre>{workflowCode(snapshot)}</pre>
                  </>
                )}
              </>
            )}
          </body>
        </html>,
      )
      download('study-report.html', '<!doctype html>' + html, 'text/html')
    } catch {
      fail('Could not create the report. Try exporting the figure separately.')
    }
  }
  return (
    <div className="analysis-actions">
      {!preview &&
        (figure?.kind === 'regression' || figure?.kind === 'exploration') &&
        figure.pythonJob && (
          <button type="button" className="subtle" onClick={exportRun}>
            {snapshot.text.includes('Python SVD and R ') || explorationCheck ? 'Python, R and run JSON' : 'Python and run JSON'}
          </button>
        )}
      <button type="button" className="subtle" onClick={() => save()}>
        Study report HTML
      </button>
      {(figure?.kind === 'trajectory' || figure?.kind === 'mixed' || figure?.kind === 'scatter' ||
        figure?.kind === 'regression' ||
        figure?.kind === 'exploration') && (
        <button type="button" className="subtle" onClick={() => save(true)}>
          {figure.kind === 'mixed' || figure.kind==='trajectory' ? 'Trajectory SVG' : figure.kind === 'regression'
            ? figure.odds
              ? 'Odds ratio SVG'
              : 'Coefficient SVG'
            : figure.kind === 'exploration'
              ? 'Diagnostic SVG'
              : 'Scatter SVG'}
        </button>
      )}
      {figure?.kind==='trajectory' && figure.transfer && <button type="button" className="subtle" onClick={()=>save(true,false,true)}>Site comparison SVG</button>}
      {figure?.kind==='mixed' && figure.arms.some(g=>g.visits.at(-1)!.terminal>0) &&
        <button type="button" className="subtle" onClick={()=>save(true,false,false,true)}>Dropout sensitivity SVG</button>}
      {figure?.kind === 'regression' && figure.external && (
        <button type="button" className="subtle" onClick={() => save(true, false, true)}>
          Validation SVG
        </button>
      )}
      {figure?.kind === 'regression' && figure.comparison?.checks?.some((row) => 'test' in row) && (
        <button type="button" className="subtle" onClick={() => save(true, true)}>
          Conditional effects SVG
        </button>
      )}
      {settings?.kind==='workflowComparison' && script && <>
        <button type="button" className="subtle" onClick={()=>save(true)}>Coverage SVG</button>
      </>}
      {settings?.kind==='factors' && <button type="button" className="subtle" onClick={()=>save(true)}>Predictor SVG</button>}
      {settings?.kind==='survivalValidation' && <button type="button" className="subtle" onClick={()=>save(true)}>Concordance SVG</button>}
      {script && ((settings?.kind === 'workflow' || settings?.kind === 'workflowComparison') && run && !preview ? (
        <WorkflowCheck snapshot={snapshot} rScript={script} key={run.files?.map(p=>p.id).join(':') + ':' + run.output} />
      ) : (
        <button type="button" className="subtle" onClick={() => download('study.R', script)}>
          Reproduce in R
        </button>
      ))}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
