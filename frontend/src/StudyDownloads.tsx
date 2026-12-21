import { useState } from 'react'
import { api, download } from './api'
import { hash } from './visits'
import type { GeneratedOutput } from './generatedAnalysis'
import { makeRecord, type RunSource } from './chatReplay'
import type { Snapshot } from './resultSummary'
import { ReportFigure } from './ReportFigure'
import { regressionScript, studyScript } from './studyScript'

export function StudyText({
  snapshot,
  article = false,
}: {
  snapshot: Snapshot
  article?: boolean
}) {
  const { text, chart, figure } = snapshot
  if (figure?.kind !== 'regression') return <p style={{ whiteSpace: 'pre-line' }}>{text}</p>
  const lines = text.split('\n')
  const tail = lines.length - chart.rows.length - 1
  if (lines[tail] !== chart.axis || lines[1] !== 'Results') return <p>{text}</p>
  const Heading = article ? 'h2' : 'h4'
  return (
    <>
      {article && chart.synthetic && <strong>Synthetic example</strong>}
      {lines
        .slice(1, tail)
        .map((line, i) =>
          ['Results', 'Sensitivity', 'Diagnostics', 'Methods'].includes(line) ? (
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
  const script =
    settings?.kind === 'regression'
      ? regressionScript(settings.plan)
      : settings?.kind === 'table' && settings.method
        ? studyScript(settings.plan, settings.method)
        : undefined
  if (!script && figure?.kind !== 'regression') return null
  async function exportRun() {
    if (
      figure?.kind !== 'regression' ||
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
        selection: { script: string }
        output: GeneratedOutput
      }>('analysis/generated/' + figure.pythonJob)
      if (
        job.state !== 'completed' ||
        job.key !== figure.pythonJob ||
        (await hash(job.code)) !== job.selection.script ||
        !snapshot.text.includes('Script SHA-256 ' + job.selection.script) ||
        job.output.n !== figure.n ||
        job.output.intervals.length !== figure.intervals.length ||
        figure.intervals.some(({ estimate, lower, upper }, i) => {
          const bounds = job.output.intervals[i]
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
    } catch {
      fail(
        'Could not verify the original run. Use the original account or guest session with the same runner within 24 hours. The saved figure and report remain available.',
      )
    }
  }
  async function save(svg = false) {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      if (svg && figure) {
        const markup = renderToStaticMarkup(
          <ReportFigure figure={figure} synthetic={chart.synthetic} />,
        )
        const plot = new DOMParser().parseFromString(markup, 'text/html').querySelector('svg')
        if (!plot) throw Error()
        return download(
          'study-figure.svg',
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
            <title>{chart.title} · Solvio</title>
            <style>
              {
                'body{max-width:48rem;margin:3rem auto;padding:0 1rem;font:16px/1.55 system-ui;color:#173543;overflow-wrap:anywhere}h1,h2{line-height:1.15}h2,small{color:#076960}pre{white-space:pre-wrap;background:#f2f7f7;padding:1em;font-size:13px}svg{display:block;width:100%;height:auto;break-inside:avoid}'
              }
            </style>
          </head>
          <body>
            <small>SOLVIO · {script ? 'BROWSER ANALYSIS' : 'REGRESSION REPORT'}</small>
            <h1>{chart.title}</h1>
            <StudyText snapshot={snapshot} article />
            {figure && <ReportFigure figure={figure} synthetic={chart.synthetic} />}
            {script && (
              <>
                <h2>Reproduce the analysis</h2>
                <p>
                  Keep the unchanged original file. Use Reproduce analysis in the saved chat to
                  verify fingerprints, or run the independent R calculation below. Column positions
                  start at one.
                </p>
                <pre>{JSON.stringify(record || { settings }, null, 2)}</pre>
                <pre>{script}</pre>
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
      {!preview && figure?.kind === 'regression' && figure.pythonJob && (
        <button type="button" className="subtle" onClick={exportRun}>
          Python and run JSON
        </button>
      )}
      <button type="button" className="subtle" onClick={() => save()}>
        Study report HTML
      </button>
      {(figure?.kind === 'scatter' || figure?.kind === 'regression') && (
        <button type="button" className="subtle" onClick={() => save(true)}>
          {figure.kind === 'regression'
            ? figure.odds
              ? 'Odds ratio SVG'
              : 'Coefficient SVG'
            : 'Scatter SVG'}
        </button>
      )}
      {script && (
        <button type="button" className="subtle" onClick={() => download('study.R', script)}>
          Reproduce in R
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
