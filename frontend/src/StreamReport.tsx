import { ClinicalResults, type ClinicalInfo } from './ClinicalStream'
import { useRef, useState } from 'react'
import type { Run } from './LabCompute'
import { api, download } from './api'
import { AdjustedPlot } from './AdjustedPlot'
import type { Inventory } from './libraryInput'

type Estimate = { n: number; estimate: number; low: number; high: number; se: number }
type Cohort = {
  total: number
  pairs: number
  complete: number
  correlation: number
  correlationLow: number
  correlationHigh: number
  means: number[]
  sd: number[]
  tests: Record<string, Estimate>
}
export type StreamInfo = {
  roles: string[]
  counts: number[]
} & (
  | ClinicalInfo
  | {
      kind?: undefined
      report?: { cohorts: Cohort[]; differences: Record<string, Estimate>; fisherZ?: number }
    }
)

const fmt = (x: number) => String(+x.toPrecision(5))
const ci = (v: Estimate) => fmt(v.estimate) + ' (' + fmt(v.low) + ' to ' + fmt(v.high) + ')'
const signal = (v: Estimate) => v.low > 0 || v.high < 0

export function StreamReport({
  run,
  path,
  writable,
}: {
  run: Run
  path: string
  writable: boolean
}) {
  const info = run.plan.stream!
  const { roles, counts, report } = info
  const [picked, select] = useState(0)
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const [saved, setSaved] = useState<Record<number, string>>({})
  const article = useRef<HTMLElement>(null)
  if (!report || run.state !== 'complete')
    return (
      <p>
        Rows processed ·{' '}
        {counts.map((n, i) => (['A','B','C'][i]) + ' ' + n.toLocaleString()).join(' · ')}
        {info.kind && ' · ' + info.verified.length + ' of ' + info.stageCount + ' stages verified'}
      </p>
    )
  const { cohorts } = report
  const differences = info.kind ? ({} as Record<string, Estimate>) : info.report!.differences
  const fisherZ = info.kind ? undefined : info.report!.fisherZ
  const names = [
    run.name + ' · v' + run.version,
    run.plan.comparison?.name + ' · v' + run.plan.comparison?.number,
    run.plan.confirmation?.name + ' · v' + run.plan.confirmation?.number,
  ]
  const label = (key: string) =>
    (
      ({
        primary: roles.length > 2 ? 'Adjusted' : 'Slope',
        crude: 'Crude · same rows',
        available: 'Crude · all pairs',
        quadratic: 'Quadratic term',
      }) as Record<string, string>
    )[key] ?? 'Omit ' + roles[Number(key.slice(4))]
  const rows = (info.kind ? [] : info.report!.cohorts).flatMap((c, i) =>
    Object.entries(c.tests)
      .filter(([k]) => k !== 'quadratic')
      .map(([k, v]) => ({ label: (i ? 'B' : 'A') + ' · ' + label(k), v })),
  )
  const contrast = differences.primary
  const selected = rows[picked]
  async function action(fn: () => Promise<void>) {
    wait(true)
    fail('')
    try {
      await fn()
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  function html() {
    const content = article.current!.cloneNode(true) as HTMLElement
    content.querySelectorAll('input').forEach((el) => el.remove())
    content.querySelectorAll('details').forEach((d) => (d.open = true))
    content.querySelectorAll('[tabindex], [role="button"]').forEach((el) => {
      el.removeAttribute('tabindex')
      el.removeAttribute('role')
    })
    return (
      '<!doctype html><meta charset="utf-8"><title>Streaming investigation</title><style>body{max-width:960px;margin:auto;padding:2em;font:16px/1.5 system-ui;color:#19354a}td,th{padding:.4em;text-align:left;border-bottom:1px solid #ccd}svg{max-width:100%}</style>' +
      content.outerHTML
    )
  }
  return (
    <div>
      <article ref={article}>
        {info.kind ? (
          <ClinicalResults info={info} names={names} roles={roles} />
        ) : (
          <>
            <h3>
              Streaming investigation · {roles[0]} by {roles[1]}
            </h3>
            <p>
              {roles.length > 2 ? 'Adjusted for ' + roles.slice(2).join(', ') + '. ' : ''}Slope per
              unit of {roles[1]} with approximate 95% intervals.
            </p>
            {info.report!.cohorts.map((c, i) => (
              <div key={i}>
                <strong>
                  {i ? 'B' : 'A'} · {names[i]}
                </strong>
                <p>
                  {roles.length === 2 && (
                    <strong>
                      Pearson r = {fmt(c.correlation)} ({fmt(c.correlationLow)} to{' '}
                      {fmt(c.correlationHigh)}).{' '}
                    </strong>
                  )}
                  Slope {ci(c.tests.primary)} on {c.complete.toLocaleString()} of{' '}
                  {c.total.toLocaleString()} records.{' '}
                  {roles.length > 2 &&
                    'Unadjusted Pearson r = ' + fmt(c.correlation) + ' on the same rows. '}
                  {c.total === c.complete
                    ? 'All rows were complete.'
                    : (c.total - c.pairs).toLocaleString() +
                      ' rows lacked the outcome or exposure. Another ' +
                      (c.pairs - c.complete).toLocaleString() +
                      ' lacked an adjustment.'}
                  {c.tests.crude &&
                    c.tests.primary.estimate * c.tests.crude.estimate < 0 &&
                    ' Adjustment reversed the estimated direction on the same rows.'}
                  {Object.entries(c.tests)
                    .filter(
                      ([key, v]) =>
                        key.startsWith('omit') && v.estimate * c.tests.primary.estimate < 0,
                    )
                    .map(([key]) => (
                      <span key={key}>
                        {' '}
                        Omitting {roles[Number(key.slice(4))]} reversed the slope on the same rows.
                        This identifies sensitivity to adjustment, without establishing a cause.
                      </span>
                    ))}
                  {c.tests.quadratic &&
                    signal(c.tests.quadratic) &&
                    ' The quadratic interval excludes zero. A single slope may obscure curvature.'}
                  {!c.tests.quadratic && ' Curvature could not be estimated reliably.'}
                </p>
              </div>
            ))}
            {fisherZ !== undefined && (
              <p>
                <strong>Correlation comparison · B versus A</strong> Fisher z test statistic ={' '}
                {fmt(fisherZ)}.{' '}
                {Math.abs(fisherZ) > 1.959963984540054
                  ? 'The correlations differ at the two-sided 5% level.'
                  : 'The test does not establish a difference or equivalence.'}
              </p>
            )}
            {contrast && (
              <p>
                <strong>Difference in slopes · B minus A</strong> {ci(contrast)}.{' '}
                {signal(contrast)
                  ? 'The interval excludes zero. Check measurement scales and population differences before attributing this to a cohort effect.'
                  : 'The interval includes zero. This does not establish equivalence.'}
                {differences.crude &&
                  signal(contrast) !== signal(differences.crude) &&
                  ' Adjustment changed whether the difference interval includes zero.'}
              </p>
            )}
            <AdjustedPlot
              chart={{
                title: 'Exposure slopes',
                axis: 'Linear slope',
                synthetic: false,
                rows: rows.map((r) => ({ label: r.label, value: r.v.estimate })),
                bounds: rows.map((r) => [r.v.low, r.v.high]),
              }}
              select={select}
              picked={picked}
            />
            <p>
              {selected.label} · {ci(selected.v)} · n = {selected.v.n.toLocaleString()}
            </p>
            <details>
              <summary>Estimates and cohort profiles</summary>
              <div style={{ overflowX: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Analysis</th>
                      <th>A</th>
                      {contrast && (
                        <>
                          <th>B</th>
                          <th>B minus A</th>
                        </>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {[...new Set(info.report!.cohorts.flatMap((c) => Object.keys(c.tests)))].map(
                      (k) => (
                        <tr key={k}>
                          <th>{label(k)}</th>
                          {info.report!.cohorts.map((c, i) => (
                            <td key={i}>{c.tests[k] ? ci(c.tests[k]) : '—'}</td>
                          ))}
                          {contrast && <td>{differences[k] ? ci(differences[k]) : '—'}</td>}
                        </tr>
                      ),
                    )}
                    {roles.map((name, j) => (
                      <tr key={'mean' + j}>
                        <th>{name} · mean (SD)</th>
                        {info.report!.cohorts.map((c, i) => (
                          <td key={i}>
                            {fmt(c.means[j])} ({fmt(c.sd[j])})
                          </td>
                        ))}
                        {contrast && <td>—</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
            <details>
              <summary>Methods and limitations</summary>
              <p>
                Python combined centered sums of products from batches of up to 50,000 records.
                Linear models use an intercept, complete records and conventional standard errors.
                Intervals use a normal approximation and assume independent records and constant
                residual variance. Cohort differences assume independent samples with comparable
                units. Quadratic coefficients express change per squared exposure unit.
                {roles.length === 2 &&
                  ' Pearson intervals and comparisons use Fisher’s transformation and assume approximately bivariate normal data.'}
              </p>
              <p>
                With at least two adjustments, both cohorts get one-at-a-time omission checks when
                their slopes have opposite signs or adjustment moves either slope by 20% or more of
                the larger absolute slope. All-pair estimates include missing adjustments. Selection
                bias may remain. Follow-ups are exploratory, with no multiplicity correction or
                causal inference.
              </p>
            </details>
          </>
        )}
      </article>
      <button className="link" onClick={() => download('investigation.html', html(), 'text/html')}>
        Download illustrated report
      </button>{' '}
      <button
        className="link"
        disabled={busy}
        onClick={() =>
          action(async () => {
            const { program, moments, support, trajectory, study } = await api<{
              program: string
              moments: unknown
              support?: string
              trajectory?: string
              study?: string
            }>(path + '/programs')
            const { zipSync, strToU8 } = await import('fflate')
            const files = {
              'report.html': html(),
              'replay.py': program,
              ...(study ? { 'trajectory_study.py': study } : {}),
              ...(trajectory ? { 'trajectory.py': trajectory } : {}),
              ...(support ? { 'clinical.py': support } : {}),
              'moments.json': JSON.stringify(moments),
              'README.txt':
                'Run uv run --no-project --python 3.13 replay.py in this folder. Replays model selection and estimates from saved batch statistics. Includes grouped statistics which may contain rare values or small cells. Source records are excluded. Protect these summaries as research data.',
            }
            const zip = zipSync(
              Object.fromEntries(Object.entries(files).map(([k, v]) => [k, strToU8(v)])),
            )
            download(
              'streaming-replay.zip',
              new Blob([new Uint8Array(zip)], { type: 'application/zip' }),
            )
          })
        }
      >
        Reproduce from batch statistics
      </button>
      {writable && info.kind === 'outcomes' && (
        <p>
          Saved CSV files include rows complete across all selected columns in that file. Individual
          models can use more records.
        </p>
      )}
      {writable &&
        cohorts.map((c, i) => (
          <p key={i}>
            {saved[i] ? (
              <>
                Saved complete rows · <code>{saved[i]}</code>
              </>
            ) : (
              <button
                disabled={busy}
                className="link"
                onClick={() =>
                  action(async () => {
                    const { files } = await api<Inventory>(path + '/dataset/' + i, 'POST', {})
                    const name = 'analysis-' + run.id.slice(0, 12) + '-' + (i + 1) + '.csv'
                    const file = files.find(
                      (f) => f.name === name && f.project === path.split('/')[1],
                    )
                    if (!file) throw Error('Check the project library for the new dataset.')
                    setSaved({ ...saved, [i]: file.mention + '#v1' })
                  })
                }
              >
                Save {i ? 'B' : 'A'} · {c.complete.toLocaleString()} complete rows as project CSV
              </button>
            )}
          </p>
        ))}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
