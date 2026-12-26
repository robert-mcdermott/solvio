import { useRef, useState } from 'react'
import { download } from './api'
import { explainPipeline, label, fmt, type StoredPipeline } from './storedPipeline'
import { formatOf } from './storedQuestions'

const methods =
  'Python standardized the predictor using its population standard deviation. R fitted ordinary least squares. Python checked coefficients, residuals and leverage, then measured the absolute correlation of residuals with the squared predictor after removing its linear trend. At 0.05 or above, the pipeline tested a quadratic and retained it for at least 5% lower leave-one-out RMSE. The quartile contrast uses an HC3 standard error and a normal approximation. Observed means use 32 equal-width intervals, merging sparse neighbors to include at least five observations per point. The model uses individual observations.'

async function replay(p: StoredPipeline, file: string, svg: string, html: string) {
  const [{ zipSync, strToU8 }, reader, stored, script, check] = await Promise.all([
    import('fflate'),
    import('../../deploy/analysis/library.py?raw'),
    import('../../deploy/analysis/stored.py?raw'),
    import('../../deploy/analysis/storage_pipeline.py?raw'),
    import('../../deploy/analysis/trajectory_check.R?raw'),
  ])
  const source = [reader, stored, script, check].map((m) => m.default)
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(source.join('\0')))
  if (
    Array.from(new Uint8Array(digest), (x) => x.toString(16).padStart(2, '0')).join('') !==
    p.program
  )
    throw Error('Different pipeline version')
  const format = formatOf(file)
  const plan = { field: p.outcome, predictors: [p.predictor], format, sha256: p.source }
  const deps = format === 'hdf5' ? ' --with h5py' : format === 'parquet' ? ' --with pyarrow' : ''
  const readme = [
    'Solvio · R and Python analysis',
    'Extract this archive. Run the following command in the extracted folder with uv, Python 3.11+ and Rscript (base R ' +
      p.fits[0].r +
      ' used originally) on PATH.',
    'uv run --no-project --with numpy' + deps + ' storage_pipeline.py /path/to/original-file',
    'Supply the exact original file. The program checks its SHA-256, reruns all steps and compares the path, estimates, errors and plotted data with expected.json (relative tolerance 1e-7, absolute 1e-9). Successful replay prints JSON. The report records the original software versions.',
    'Keep these outputs private. The archive contains summaries, including means for potentially small groups. It excludes the source and intermediate files.',
  ].join('\n\n')
  const files = {
    'library.py': source[0],
    'stored.py': source[1],
    'storage_pipeline.py': source[2],
    'trajectory_check.R': source[3],
    'plan.json': JSON.stringify(plan, null, 2),
    'expected.json': JSON.stringify(p, null, 2),
    'figure.svg': svg,
    'report.html': html,
    'README.txt': readme,
  }
  const zip = zipSync(Object.fromEntries(Object.entries(files).map(([k, v]) => [k, strToU8(v)])))
  download('storage-analysis.zip', new Blob([new Uint8Array(zip)], { type: 'application/zip' }))
}

export function StoragePipeline({
  data: p,
  file,
  text,
}: {
  data: StoredPipeline
  file: string
  text: string
}) {
  const [error, setError] = useState(false)
  const [point, setPoint] = useState(0)
  const ref = useRef<SVGSVGElement>(null)
  const describe = (row: number[]) =>
    'n = ' +
    row[1] +
    ' · Mean ' +
    p.predictor +
    ' ' +
    fmt(row[2]) +
    ' · Mean ' +
    p.outcome +
    ' ' +
    fmt(row[3])
  const [a, b, c = 0] = p.fits[p.selected - 1].coefficients
  const range = p.maximum - p.minimum
  const curve = Array.from({ length: 161 }, (_, i) => {
    const x = p.minimum + (i / 160) * range
    const z = (x - p.center) / p.scale
    return [x, a + b * z + c * z * z]
  })
  const values = [...curve.map((t) => t[1]), ...p.points.map((t) => t[3])]
  const low = Math.min(...values)
  const span = Math.max(...values) - low || 1
  const X = (v: number) => 106 + (540 * (v - p.minimum)) / range
  const Y = (v: number) => 270 - (204 * (v - low)) / span
  const lines = explainPipeline(p)
  function save(kind: 'svg' | 'html' | 'zip') {
    const svg = new XMLSerializer().serializeToString(ref.current!)
    if (kind === 'svg') return download('response.svg', svg, 'image/svg+xml')
    const summary = document.createElement('pre')
    summary.textContent = [
      file,
      text,
      methods,
      'Source SHA-256 ' + p.source,
      'Program SHA-256 ' + p.program,
    ].join('\n\n')
    const html =
      '<!doctype html><meta charset="utf-8"><title>R and Python analysis</title><style>body{max-width:740px;margin:3em auto;font:16px/1.55 system-ui;color:#153045}pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere}svg{width:100%}</style><h1>R and Python analysis</h1>' +
      svg +
      summary.outerHTML
    if (kind === 'html') return download('analysis.html', html, 'text/html')
    setError(false)
    void replay(p, file, svg, html).catch(() => setError(true))
  }
  return (
    <>
      <p>{lines[1]}</p>
      <figure>
        <svg
          ref={ref}
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 708 338"
          width="100%"
          role="img"
          aria-label="Selected prediction curve and observed means"
          fontFamily="system-ui, sans-serif"
          fontSize="14"
          fill="#19364b"
        >
          <rect width="708" height="338" rx="8" fill="white" />
          <text x="16" y="24" fontWeight="bold">
            {p.outcome.slice(0, 68)}
          </text>
          <path d="M107 44h26" stroke="#00786e" strokeWidth="3" />
          <text x="142" y="49">
            {label(p.selected)} prediction
          </text>
          <circle cx="385" cy="44" r="4" fill="#ac490d" />
          <text x="397" y="49">
            Observed means
          </text>
          {[0, 1, 2, 3, 4].map((i) => (
            <g key={i}>
              <path d={'M106 ' + (270 - 51 * i) + 'h540'} stroke="#dce3ea" />
              <text x="99" y={275 - 51 * i} textAnchor="end">
                {fmt(low + (span * i) / 4)}
              </text>
              <text x={106 + 135 * i} y="295" textAnchor="middle">
                {fmt(p.minimum + (range * i) / 4)}
              </text>
            </g>
          ))}
          <text x="376" y="322" textAnchor="middle" fontWeight="bold">
            {p.predictor.slice(0, 68)}
          </text>
          <polyline
            fill="none"
            stroke="#00786e"
            strokeWidth="3"
            points={curve.map(([x, y]) => X(x) + ',' + Y(y)).join(' ')}
          />
          {p.points.map((row, i) => (
            <circle
              key={i}
              cx={X(row[2])}
              cy={Y(row[3])}
              r="5"
              fill="#ac490d"
              stroke="white"
              tabIndex={0}
              aria-label={describe(row)}
              onPointerEnter={() => setPoint(i)}
              onClick={() => setPoint(i)}
              onFocus={() => setPoint(i)}
            >
              <title>{describe(row)}</title>
            </circle>
          ))}
        </svg>
        <figcaption>
          Interval {(p.points[point] ?? p.points[0])[0] + 1} of {p.points.length} ·{' '}
          {describe(p.points[point] ?? p.points[0])}
        </figcaption>
      </figure>
      <p>{lines[3]}</p>
      <p>{lines[4]}</p>
      <p>{lines[5]}</p>
      <details>
        <summary>How the analysis adapted</summary>
        <p>{lines[2]}</p>
        <p>{methods}</p>
      </details>
      <div className="chart-save-actions">
        <button className="link" onClick={() => save('svg')}>
          Download curve SVG
        </button>
        <button className="link" onClick={() => save('html')}>
          Download analysis HTML
        </button>
        <button className="link" onClick={() => save('zip')}>
          Download R and Python replay
        </button>
      </div>
      {error && (
        <p role="alert">
          Could not verify the original scripts. Rerun this question with the current analysis image
          to export code.
        </p>
      )}
    </>
  )
}
