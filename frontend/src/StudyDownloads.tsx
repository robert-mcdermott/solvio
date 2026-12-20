import { useState } from 'react'
import { download } from './api'
import { makeRecord, type RunSource } from './chatReplay'
import type { Snapshot } from './resultSummary'
import { ReportFigure } from './ReportFigure'
import { studyScript } from './studyScript'

export function StudyDownloads({ snapshot, source }: { snapshot: Snapshot; source?: RunSource }) {
  const [error, fail] = useState('')
  const { run, figure, chart } = snapshot
  const settings = run?.settings ?? source?.settings
  if (settings?.kind !== 'table' || !settings.method) return null
  const script = studyScript(settings.plan, settings.method)
  async function save(svg = false) {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      if (svg && figure) {
        const markup = renderToStaticMarkup(<ReportFigure figure={figure} synthetic={chart.synthetic} />)
        const plot = new DOMParser().parseFromString(markup, 'text/html').querySelector('svg')
        if (!plot) throw Error()
        return download('study-figure.svg', new XMLSerializer().serializeToString(plot), 'image/svg+xml')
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
            <small>SOLVIO · BROWSER ANALYSIS</small>
            <h1>{chart.title}</h1>
            <p style={{ whiteSpace: 'pre-line' }}>{snapshot.text}</p>
            {figure && <ReportFigure figure={figure} synthetic={chart.synthetic} />}
            <h2>Reproduce the analysis</h2>
            <p>
              Keep the unchanged original file. Use Reproduce analysis in the saved chat to verify
              fingerprints, or run the independent R calculation below. Column positions start at one.
            </p>
            <pre>{JSON.stringify(record || { settings }, null, 2)}</pre>
            <pre>{script}</pre>
          </body>
        </html>,
      )
      download('study-report.html', '<!doctype html>' + html, 'text/html')
    } catch {
      fail('Could not create the report. Try downloading the R script.')
    }
  }
  return (
    <div className="analysis-actions">
      <button type="button" className="subtle" onClick={() => save()}>
        Study report HTML
      </button>
      {figure?.kind === 'scatter' && (
        <button type="button" className="subtle" onClick={() => save(true)}>
          Scatter SVG
        </button>
      )}
      <button type="button" className="subtle" onClick={() => download('study.R', script)}>
        Reproduce in R
      </button>
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
