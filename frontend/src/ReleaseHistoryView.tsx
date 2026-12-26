import { useMemo, useState, useRef, useImperativeHandle, type Ref } from 'react'
import { download, type Turn } from './api'
import { scheduleText } from './visitSchedule'
import { reportDocument } from './storedReport'
import { EstimateIntervals } from './ReleaseComparison'
import { replayPlan } from './releaseReplay'
import { ReleaseReplayPanel } from './ReleaseReplayPanel'
import {
  describeHistory,
  releaseHistory,
  gapSummary,
  versionSummary,
  scaleSummary,
  visitSummary,
} from './releaseHistory'

const caution =
  'Each release uses the original files as a fixed reference. Results appear in execution order. The same people can contribute repeatedly. Intervals describe individual estimates and cannot establish a difference or independent replication.'

function alertText(group: ReturnType<typeof releaseHistory>['groups'][number]) {
  return (
    'Model predictors · ' +
    group.predictors.join(', ') +
    '. Alerts use the first model term. ' +
    (group.method === 'Marginal coefficient'
      ? 'They use recorded visit times. '
      : 'Uniform measurement changes trigger an alert when detected. ') +
    'Solvio flags a direction reversal or a change in whether the 95% interval includes ' +
    (group.ratio ? 1 : 0) +
    (group.threshold != null
      ? '. It also flags an absolute shift of at least ' + group.threshold
      : '') +
    '.'
  )
}

function saveHistory(data: ReturnType<typeof releaseHistory>, panel: HTMLDetailsElement) {
  const title = 'Study release history'
  const { doc, add } = reportDocument(title)
  add('small', 'SOLVIO   /   BACKGROUND STUDY')
  add('h1', title)
  if (data.groups.length) add('p', caution)
  const plots = panel.querySelectorAll('section > svg')
  const timingPlots = new Map(
    Array.from(
      panel.querySelectorAll<HTMLElement>('[data-timing-turn]'),
      (element) => [element.dataset.timingTurn, element.querySelector('svg')] as const,
    ),
  )
  data.groups.forEach((g, i) => {
    add('h2', g.outcome + ' · ' + g.method + ' for ' + g.reference.term.label)
    add('p', alertText(g))
    add('p', describeHistory(g))
    if (plots[i]) doc.body.append(doc.importNode(plots[i], true))
    for (const r of g.entries) {
      if (r.timing?.rows) {
        add('h3', r.label + ' · Sensitivity to visit timing')
        const timing = timingPlots.get(r.turn)
        if (timing) doc.body.append(doc.importNode(timing, true))
        add(
          'p',
          r.label +
            ' · Scheduled ' +
            r.timing.clock +
            ' targets ' +
            r.timing.targets.join(', ') +
            ' ± ' +
            r.timing.window +
            '. ' +
            r.timing.rows
              .map(
                ({ label, term }) =>
                  label +
                  ' ' +
                  term.value.toPrecision(6) +
                  ' (95% CI ' +
                  term.low.toPrecision(6) +
                  ' to ' +
                  term.high.toPrecision(6) +
                  ')',
              )
              .join('. '),
        )
      }
      if (r.scaleCheck) add('p', r.label + ' · ' + scaleSummary(r))
      if (r.explanation) add('p', r.label + ' · ' + r.explanation + ' ' + gapSummary(r))
    }
  })
  add('h2', 'Recorded attempts')
  for (const a of data.attempts) {
    add('h3', a.label + ' · ' + a.status)
    add('p', a.created + ' · ' + a.detail)
    add('small', versionSummary(a))
    if (a.schedule) add('p', scheduleText(a.schedule))
    if (a.visits?.length) add('p', visitSummary(a))
  }
  const audit = add('details', '')
  add('summary', 'File versions, validation digests, model settings and runner details', audit)
  add('pre', JSON.stringify(data, null, 2), audit)
  download('study-history.html', '<!doctype html>\n' + doc.documentElement.outerHTML, 'text/html')
}

export type HistorySection =
  'alerts' | 'timing' | 'visits' | 'replay' | 'scales' | 'completeness' | 'history'
export function ReleaseHistory({
  turns,
  jump,
  openHistory,
}: {
  turns: Turn[]
  jump: (id: string) => void
  openHistory: Ref<(section: HistorySection) => void>
}) {
  const ref = useRef<HTMLDetailsElement>(null)
  const [open, setOpen] = useState(false)
  useImperativeHandle(
    openHistory,
    () => (section: HistorySection) => {
      setOpen(true)
      if (ref.current) ref.current.open = true
      requestAnimationFrame(() => {
        const panel = ref.current
        if (!panel) return
        const target =
          (section === 'alerts' &&
            panel.querySelector<HTMLDetailsElement>('details[data-alerts]')) ||
          (section === 'timing' &&
            panel.querySelector<HTMLDetailsElement>('details[data-timing]')) ||
          (section === 'visits' &&
            panel.querySelector<HTMLDetailsElement>('details[data-visits]')) ||
          (section === 'replay' &&
            panel.querySelector<HTMLDetailsElement>('details[data-study-replay]')) ||
          (section === 'scales' &&
            panel.querySelector<HTMLDetailsElement>('details[data-scales]')) ||
          (section === 'completeness' &&
            panel.querySelector<HTMLDetailsElement>('details[data-completeness]')) ||
          panel
        target.open = true
        target.focus({ preventScroll: true })
        target.scrollIntoView({ block: 'start' })
      })
    },
    [],
  )
  const data = useMemo(() => (open ? releaseHistory(turns) : null), [open, turns])
  const replays = useMemo(() => data?.groups.map((g) => replayPlan(data, g)), [data])
  return (
    <details
      ref={ref}
      data-study-history=""
      tabIndex={-1}
      className="library-reply release-history"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>Study release history · Compare estimates and review checks</summary>
      {data && (
        <>
          {data.groups.length > 0 && <p>{caution}</p>}
          {data.groups.length > 1 && (
            <p>
              Separate panels keep different monitoring sessions, reference fits and computing
              environments apart.
            </p>
          )}
          {data.groups.map((g, i) => (
            <section key={i} aria-label={'Release history for ' + g.outcome}>
              <h4>
                {g.outcome} · {g.method} for {g.reference.term.label}
              </h4>
              <p>{describeHistory(g)}</p>
              <small>{alertText(g)}</small>
              <EstimateIntervals
                history
                warnScale={g.entries.some((r) => !!r.scaleCheck?.patterns.length)}
                ratio={g.ratio}
                scale={g.method}
                rows={[
                  {
                    label: 'Original refit',
                    n: g.reference.used,
                    term: g.reference.term,
                    digests: g.reference.sources.map((s) => s.sha256),
                  },
                  ...g.entries,
                ]}
              />
              {g.method !== 'Marginal coefficient' && (
                <details
                  data-scales=""
                  tabIndex={-1}
                  open={g.entries.some((r) => !!r.scaleCheck?.patterns.length)}
                >
                  <summary>Did the measurement scale change?</summary>
                  {g.entries.map((r) => (
                    <p key={r.turn}>
                      <strong>{r.label}</strong> · {scaleSummary(r)}
                    </p>
                  ))}
                </details>
              )}
              <button type="button" className="link" onClick={() => jump(g.baseline)}>
                View baseline
              </button>
              {replays?.[i] ? (
                <ReleaseReplayPanel plan={replays[i]} />
              ) : (
                <p>
                  R replay needs two CSV or TSV tables with direct column names and a linear,
                  logistic or Cox model. Repeated measurements need one roster, one visit table and
                  saved participant counts for both fits.
                </p>
              )}
              {g.entries.some((r) => r.explanation && !r.timing) && (
                <details data-completeness="" tabIndex={-1}>
                  <summary>
                    How did missing data and participant changes affect the estimates?
                  </summary>
                  {g.entries
                    .filter((r) => r.explanation && !r.timing)
                    .map((r) => (
                      <p key={r.turn}>
                        <strong>{r.label}</strong> · {r.explanation} {gapSummary(r)}
                      </p>
                    ))}
                </details>
              )}
            </section>
          ))}
          <button
            type="button"
            className="subtle"
            onClick={() => {
              if (ref.current) saveHistory(data, ref.current)
            }}
          >
            Download history report
          </button>
          {data.groups.some((g) => g.method === 'Marginal coefficient') && (
            <details data-timing="" tabIndex={-1}>
              <summary>Did visit timing affect the shift?</summary>
              {!data.groups.some((g) => g.entries.some((r) => r.timing)) && (
                <p>
                  No visit timing comparison was recorded. Monitor a repeated outcome with elapsed
                  time as the first predictor, one roster, one visit table and a schedule with a
                  nonzero window.
                </p>
              )}
              {data.groups.map((g) =>
                g.entries
                  .filter((r) => r.timing)
                  .map((r) => (
                    <div key={r.turn} data-timing-turn={r.turn}>
                      <p>
                        <button type="button" className="link" onClick={() => jump(r.turn)}>
                          {r.label}
                        </button>{' '}
                        · {g.outcome} by {r.timing?.clock}. {r.explanation}
                      </p>
                      {r.timing?.rows && (
                        <EstimateIntervals
                          rows={[
                            {
                              label: 'Original',
                              n: g.reference.used,
                              term: g.reference.term,
                              digests: [],
                            },
                            r.timing.rows[0],
                            { ...r, label: 'Release' },
                            r.timing.rows[1],
                          ]}
                          ratio={false}
                          scale={g.method}
                        />
                      )}
                    </div>
                  )),
              )}
            </details>
          )}
          <details data-visits="" tabIndex={-1}>
            <summary>Which scheduled visits were missed?</summary>
            <p>
              Each attempt uses its own roster and study protocol. A recorded visit can still have
              missing measurements.
            </p>
            {data.attempts.map((a) => (
              <p key={a.turn}>
                <button type="button" className="link" onClick={() => jump(a.turn)}>
                  {a.label}
                </button>
                {a.status === 'failed' && ' · Failed'} · {visitSummary(a)}
                {a.schedule && <small>{scheduleText(a.schedule)}</small>}
                {a.protocol && (
                  <small>
                    {a.protocol.name} v{a.protocol.number}
                  </small>
                )}
              </p>
            ))}
          </details>
          <details open data-alerts="" tabIndex={-1}>
            <summary>Release checks and alert reasons</summary>
            <ol>
              {data.attempts.map((a) => (
                <li key={a.turn}>
                  <button type="button" className="link" onClick={() => jump(a.turn)}>
                    {a.label}
                  </button>
                  {' · '}
                  {new Date(a.created).toLocaleString()}
                  {a.status === 'failed' ? ' · Failed' : ''} · {a.detail}
                  <br />
                  <small>{versionSummary(a)}</small>
                </li>
              ))}
            </ol>
          </details>
          <button
            type="button"
            className="link"
            onClick={() =>
              download('study-history.json', JSON.stringify(data, null, 2), 'application/json')
            }
          >
            Download history JSON
          </button>
        </>
      )}
    </details>
  )
}
