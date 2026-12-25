import { strToU8, zipSync } from 'fflate'
import { renderToStaticMarkup } from 'react-dom/server'
import verifier from '../browser-python/check_result.py?raw'
import type { Snapshot } from './resultSummary'
import { hash } from './visits'
import type { checkWorkflow } from './workflowVerification'
import { ReviewedColumns } from './WorkflowColumnReview'
import { PairedCoverage } from './PairedCoverage'

type Check = Awaited<ReturnType<typeof checkWorkflow>>

function guide(program: string, paths: string) {
  return [
    'Solvio descriptive workflow',
    '',
    'Open report.html for the findings and coverage.svg for observed rows.',
    'This export includes labels, group summaries and potentially small cells.',
    'Review before sharing. Keep the original tables separately under access control.',
    '',
    'Reproduce the calculations',
    '1. Check SHA256SUMS against the extracted files and inspect the scripts.',
    '   The checksums detect changes. They do not establish authorship.',
    '2. Obtain authorized copies of the exact input versions listed in manifest.json.',
    '   Substitute their paths below, keeping file A first. Both scripts check the original bytes.',
    '3. Use Python 3.12 or newer with the standard library. From the extracted directory run',
    '',
    '   uv run --no-project ' + program + ' ' + paths + ' > rerun.json',
    '   uv run --no-project check_result.py rerun.json',
    '',
    '   The check compares the entire result with workflow-check.json. It requires exact',
    '   counts, category labels and row membership hashes and allows numeric roundoff.',
    '   It does not rerun the analysis or check scientific assumptions.',
    '4. For an independent calculation use R with tools::sha256sum or the openssl package.',
    '',
    '   Rscript --vanilla study.R ' + paths,
    '',
    '   Review each step and its denominator against the saved estimates.',
    '   For two files, subtract A from B for matched labels. R was not run during export.',
    '',
  ].join('\n')
}

// Use only aggregate results from the fresh check. Never serialize the entire
// snapshot, which may contain a scatter plot with individual observations.
export async function workflowPackage(snapshot: Snapshot, check: Check, python: string, r: string) {
  const run = snapshot.run
  const { receipt, result, checked, checkedAt } = check
  const tables = 'changes' in result ? [result.a, result.b] : [result]
  if (
    !run?.files ||
    run.files.length !== tables.length ||
    receipt.input !== run.input ||
    receipt.output !== run.output ||
    (await hash(python)) !== receipt.scriptSha256 ||
    (run.settings.kind !== 'workflow' && run.settings.kind !== 'workflowComparison')
  )
    throw Error('The checked workflow changed. Reopen the result and try again.')
  const paired = tables.length === 2
  const program = paired ? 'comparison.py' : 'workflow.py'
  const inputs = run.files.map((pin, i) => ({
    role: i ? 'B' : 'A',
    format: pin.format,
    version: pin.number,
    sha256: i ? receipt.secondInput : receipt.input,
    rows: tables[i].rows,
    shared: tables[i].shared,
  }))
  const paths = inputs.map((f) => 'input-' + f.role + '.' + f.format).join(' ')
  const manifest = {
    version: 'solvio.workflow-package.v1',
    inputs,
    checkedAt,
    python: receipt.python,
    pythonProgram: program,
    rExecuted: false,
    output: receipt.output,
    ...(run.template
      ? { template: { version: run.template.number, sha256: run.template.sha256 } }
      : {}),
    reviewedColumns: run.settings.aliases ?? [],
  }
  const coverage = {
    title: 'Data coverage',
    axis: 'Observed rows per step (%)',
    synthetic: snapshot.chart.synthetic,
    rows: tables[0].steps.flatMap((_, step) =>
      tables.map((t, i) => ({
        label: 'Step ' + (step + 1) + (paired ? ' · ' + inputs[i].role : ''),
        value: (100 * t.steps[step].observed) / t.rows,
      })),
    ),
  }
  const chart = <PairedCoverage chart={coverage} paired={paired} />
  const html = renderToStaticMarkup(
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <meta
          httpEquiv="Content-Security-Policy"
          content="default-src 'none'; style-src 'unsafe-inline'"
        />
        <title>{snapshot.chart.title} · Solvio</title>
        <style>
          {
            'body{max-width:46rem;margin:3rem auto;padding:0 1rem;font:16px/1.55 system-ui;color:#173543;overflow-wrap:anywhere}h1,h2{line-height:1.16}h2,small{color:#076960}table{width:100%;border-collapse:collapse}td,th{padding:.45em;text-align:left;border-bottom:1px solid #b9cdce}svg,tr{break-inside:avoid}code{font-size:.85em}'
          }
        </style>
      </head>
      <body>
        <small>SOLVIO · DESCRIPTIVE WORKFLOW {coverage.synthetic && ' · SYNTHETIC EXAMPLE'}</small>
        <h1>{snapshot.chart.title}</h1>
        <p>
          {checked} Browser Python {receipt.python} · {checkedAt}
        </p>
        <ReviewedColumns settings={run.settings} />
        <h2>Which observations contributed?</h2>
        <table>
          <thead>
            <tr>
              <th>Step</th>
              <th>Measurements</th>
              <th>Observed / total</th>
            </tr>
          </thead>
          <tbody>
            {tables[0].steps.map((_, step) => (
              <tr key={step}>
                <td>{step + 1}</td>
                <td>
                  {tables.map((t, i) => (
                    <div key={i}>
                      {paired && inputs[i].role + ' · '}
                      {t.steps[step].fields.join(' / ')}
                    </div>
                  ))}
                </td>
                <td>
                  {tables.map((t, i) => (
                    <div key={i}>
                      {paired && inputs[i].role + ' · '}
                      {t.steps[step].observed} / {t.rows}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {chart}
        <p>
          {inputs
            .map(
              (f) => f.role + ' · ' + f.shared + ' of ' + f.rows + ' rows contributed to all steps',
            )
            .join('. ')}
          .
        </p>
        <h2>Results</h2>
        <div style={{ whiteSpace: 'pre-line' }}>{snapshot.text}</div>
        <h2>Reproduction</h2>
        <p>
          Blank, NA, N/A and NULL values count as missing. A missing group label can form its own
          category. These checks assess calculation and row selection. Review the sampling design,
          measurement units and missingness before drawing conclusions.
        </p>
        {inputs.map((f) => (
          <p key={f.role}>
            File {f.role} · {f.format.toUpperCase()} v{f.version} · SHA-256 <code>{f.sha256}</code>
          </p>
        ))}
        <p>
          See README.txt for replay instructions. The R script is included for independent use.
          Solvio did not run R during this check.
        </p>
      </body>
    </html>,
  )
  const files: Record<string, string> = {
    'README.txt': guide(program, paths),
    'manifest.json': JSON.stringify(manifest, null, 2),
    'report.html': '<!doctype html>' + html,
    'coverage.svg': renderToStaticMarkup(chart),
    'workflow-check.json': check.record,
    [program]: python,
    'check_result.py': verifier,
    'study.R': r,
  }
  const sums = await Promise.all(
    Object.entries(files).map(async ([name, body]) => (await hash(body)) + '  ' + name + '\n'),
  )
  files.SHA256SUMS = sums.join('')
  const zip = zipSync(
    Object.fromEntries(Object.entries(files).map(([name, body]) => [name, strToU8(body)])),
  )
  return new Blob([new Uint8Array(zip)], { type: 'application/zip' })
}
