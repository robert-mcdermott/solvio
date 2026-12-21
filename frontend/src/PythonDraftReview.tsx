import { checkParticipants, skills } from './skillCatalog'
import { engineName } from './runner'
import { routeLabel, type PythonRoute } from './execution'
import { RunRecovery, RetryReview } from './RunRecovery'
import template from '../../deploy/analysis/bootstrap.py?raw'
import figureSource from '../../deploy/analysis/histogram.py?raw'
import {
  checkFigure,
  checkSelection,
  selectedFigure,
  type Catalog,
  describe,
  endpoint,
  projection,
  type Ticket,
  type Job,
  type ReviewedRun,
  type Verified,
  matchesReview,
} from './bootstrap'
import { hash } from './visits'
import { useEffect, useMemo, useState, useRef } from 'react'
import { api, download, exclusions } from './api'
import { missingPairs } from './measurementData'
import { index, type Field } from './dataPlans'
import type { Dataset } from './dataset'
import { Modal } from './Dialogs'
import {
  draftInput,
  draftSource,
  reviewRecord,
  tools,
  type PythonPlan,
  type Figure,
  type Suggestion,
} from './pythonDraft'
import { reviewBrowser, runBrowser, type Runtime, type BrowserReview } from './browserBootstrap'
import { Monitor, Server } from 'lucide-react'
import './python-draft.css'

declare const __BROWSER_PYTHON__: Runtime
const runtime = __BROWSER_PYTHON__

type Props = {
  interval?: PythonPlan
  route?: PythonRoute
  pairedSkill?: boolean
  pairedExample?: boolean
  table: Dataset
  fields: Field[]
  suggestion?: Suggestion
  open: boolean
  previous?: ReviewedRun
  completed: (entry: Verified) => void
  launch?: (key: string) => void
  close: () => void
}

export function PythonDraft({
  interval,
  route,
  pairedSkill: skillRequest,
  pairedExample,
  table,
  fields,
  suggestion,
  open,
  close,
  launch,
  previous,
  completed,
}: Props) {
  const pairedSkill = skillRequest || interval?.operation === 'paired_change'
  const eligible = (suggestion?.fields ?? fields).filter((f) => f.kind === 'number')
  const retry = previous?.failure && previous.canRetry ? previous : undefined
  const saved = previous?.selection
  const [plan, setPlan] = useState<PythonPlan>(
    saved
      ? {
          x: 'c' + (saved.x + 1),
          y: saved.y === null ? null : 'c' + (saved.y + 1),
          operation: saved.operation,
          missing: saved.missing,
        }
      : pairedExample
        ? { operation: 'paired_change', x: 'c2', y: 'c3', missing: 'common' }
        : skillRequest
          ? { operation: 'paired_change', x: '', y: '', missing: 'common' }
          : (interval ?? suggestion?.plan ?? {
              operation: 'bootstrap_mean',
              x: '',
              y: null,
              missing: 'blank',
            }),
  )
  const [participant, setParticipant] = useState(pairedExample ? 'c1' : '')
  const [confirmed, confirm] = useState(false)
  const [unit, setUnit] = useState(saved?.unit ?? (pairedExample ? 'points' : ''))
  const [edits, setEdits] = useState<string>()
  const [review, setReview] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const paired = plan.operation === 'paired_change'
  const [seedText, setSeedText] = useState(String(saved?.seed ?? 42))
  const [ticket, setTicket] = useState<Ticket>()
  const [catalog, setCatalog] = useState<Catalog>()
  const [lookupError, setLookupError] = useState('')
  const [choice, setChoice] = useState<Figure | undefined>(
    route?.histogram ? 'histogram' : suggestion?.plan.figure,
  )
  const [fallback, acceptFallback] = useState(false)
  const [inTab, setBrowser] = useState(
    route ? route.target === 'browser' : !launch ||
      (previous ? previous.profile.engine === 'pyodide' : suggestion?.plan.figure !== 'histogram'),
  )
  const browser = !launch || inTab
  const missingRunner = !!route && route.target !== 'browser' && !launch
  const missingFigure = route?.histogram && browser
  const [browserReview, setBrowserReview] = useState<BrowserReview>()
  const reviewPanel = useRef<HTMLElement>(null)
  useEffect(() => {
    if (browserReview || ticket) reviewPanel.current?.scrollIntoView({ block: 'nearest' })
  }, [browserReview, ticket])
  const [progress, setProgress] = useState('')
  const controller = useRef<AbortController | null>(null)
  useEffect(
    () => () => {
      controller.current?.abort()
    },
    [],
  )
  const canRun = !!launch && !browser
  useEffect(() => {
    if (!open || !canRun) return
    let live = true
    setCatalog(undefined)
    setLookupError('')
    api<Catalog>(endpoint + '/environments').then(
      (result) => {
        if (live) setCatalog(result)
      },
      (e) => {
        if (live) setLookupError((e as Error).message)
      },
    )
    return () => {
      live = false
    }
  }, [open, canRun])
  const required = route?.target === 'docker' || route?.target === 'podman' ? route.target : undefined
  const compatible = catalog?.options.filter((item) => !required || item.engine === required)
  const figure = selectedFigure(compatible ?? [], choice, previous)
  const installed = compatible?.find((item) => item.figure === figure)
  const seed = seedText.trim() === '' ? NaN : Number(seedText)
  const validSeed = Number.isInteger(seed) && seed >= 0 && seed <= 4294967295
  const generated = validSeed ? draftSource(template, plan.operation, seed) : ''
  const source = edits ?? generated
  const changed = source !== generated
  const input = useMemo(() => {
    if (!plan.x || (paired && !plan.y)) return
    try {
      const draft = draftInput(table, suggestion?.fields ?? fields, plan)
      return {
        ...draft,
        missingPairs: plan.y
          ? missingPairs(table, index(plan.x), index(plan.y), plan.missing)
          : undefined,
      }
    } catch (e) {
      return { problem: (e as Error).message }
    }
  }, [table, fields, suggestion, plan, paired])
  if (!open) return null
  const issue = pairedSkill ? checkParticipants(table, participant, plan) : ''
  const data = input && 'data' in input ? input.data : undefined

  function invalidate() {
    confirm(false)
    setTicket(undefined)
    setBrowserReview(undefined)
    setReview('')
    setError('')
  }
  function update(next: Partial<PythonPlan>) {
    invalidate()
    setEdits(undefined)
    setPlan({ ...plan, ...next })
  }
  async function approve() {
    if (!data || busy || (pairedSkill && (issue || !confirmed))) return
    setBusy(true)
    try {
      setReview(await reviewRecord(table, plan, unit, source, data, template, seed, suggestion))
    } catch {
      setError('A secure browser context and SHA-256 file fingerprint are required for review.')
    } finally {
      setBusy(false)
    }
  }
  async function submitBrowser() {
    if (pairedSkill && (issue || !confirmed)) return
    if (!browser || busy || !data || !validSeed || changed || !unit.trim() || retry) return
    setBusy(true)
    setError('')
    const handle = new AbortController()
    controller.current = handle
    try {
      if (!browserReview) {
        const reviewed = await reviewBrowser(table, plan, unit, seed, template, runtime)
        if (reviewed.spec.selection.script !== (await hash(source)))
          throw Error('The program changed. Review it again.')
        if (!handle.signal.aborted) setBrowserReview(reviewed)
      } else {
        const entry = await runBrowser({
          table,
          plan,
          unit,
          seed,
          template,
          runtime,
          review: browserReview,
          signal: handle.signal,
          progress: setProgress,
        })
        if (!handle.signal.aborted) {
          invalidate()
          completed(
            pairedSkill
              ? {
                  ...entry,
                  skill: {
                    id: 'paired_outcomes',
                    version: skills.paired_outcomes.version,
                    participants: table.rows.length,
                    idColumn: index(participant),
                  },
                }
              : entry,
          )
        }
      }
    } catch (e) {
      setBrowserReview(undefined)
      if (!handle.signal.aborted)
        setError((e as Error).message + ' No calculation was sent to a server.')
    } finally {
      controller.current = null
      setProgress('')
      setBusy(false)
    }
  }
  async function submit() {
    if (pairedSkill && (issue || !confirmed)) return
    if (
      browser ||
      !launch ||
      !catalog ||
      !installed ||
      busy ||
      changed ||
      !data ||
      !validSeed ||
      !unit.trim()
    )
      return
    setError('')
    setBusy(true)
    try {
      if (!ticket) {
        const spec = await describe(table, plan, unit, seed, template)
        if (
          (retry && !matchesReview(spec, retry)) ||
          spec.sha256 !== (await hash(projection(data)))
        )
          throw Error('The input changed. Check the table again.')
        const checked = await api<Ticket>(endpoint + '/review', 'POST', {
          ...spec,
          retry_of: retry?.key,
          profile: installed.profile,
        })
        checkSelection(installed, checked.profile, catalog.request)
        if (
          checked.profile.mode !== 'bootstrap' ||
          checked.profile.bootstrap !== (await hash(template))
        )
          throw Error('This runner uses a different Python template.')
        await checkFigure(checked.profile, figureSource)
        setTicket(checked)
      } else {
        const job = await api<Job>(endpoint, 'POST', {
          approval: ticket.approval,
          data: projection(data),
        })
        if (job.key !== ticket.key) throw Error('Unexpected job identifier. Check Artifacts.')
        setTicket(undefined)
        launch(job.key)
      }
    } catch (e) {
      setError((e as Error).message)
      setTicket(undefined)
    } finally {
      setBusy(false)
    }
  }
  function column(axis: 'x' | 'y', label: string) {
    return (
      <label>
        {label}
        <select value={plan[axis] ?? ''} onChange={(e) => update({ [axis]: e.target.value })}>
          <option value="">Choose a column</option>
          {eligible.map((f) => (
            <option key={f.id} value={f.id}>
              {f.id} · {fields.find((c) => c.id === f.id)?.label}
            </option>
          ))}
        </select>
      </label>
    )
  }
  function cancel() {
    if (!busy || controller.current) {
      controller.current?.abort()
      invalidate()
      close()
    }
  }
  if (route && !fallback && (missingRunner || missingFigure))
    return (
      <section className="task-plan">
        <h2>Review execution options</h2>
        <p role="status">
          {missingRunner
            ? routeLabel(route) + ' is unavailable in this workspace. '
            : 'Browser Python cannot generate the requested Seaborn histogram. '}
          No measurements have left this tab.
        </p>
        <p>
          Browser Python can compute the same 95% bootstrap interval and plot the observations
          {route.histogram ? ' without the extra histogram' : ''}. Review the generated script first.
        </p>
        <div className="analysis-actions">
          <button className="primary" onClick={() => acceptFallback(true)}>Review browser alternative</button>
          <button className="link" onClick={cancel}>Back to table</button>
        </div>
      </section>
    )
  const body = (
      <div className="data-analysis python-draft">
        {!retry && (
          <div className="execution-choice">
            {launch && (
              <div className="analysis-mode" role="group" aria-label="Run location">
                <button
                  disabled={busy}
                  aria-pressed={browser}
                  onClick={() => {
                    invalidate()
                    acceptFallback(true)
                    setBrowser(true)
                  }}
                >
                  <Monitor size={16} />
                  This browser
                </button>
                <button
                  disabled={busy}
                  aria-pressed={!browser}
                  onClick={() => {
                    invalidate()
                    setBrowser(false)
                  }}
                >
                  <Server size={16} />
                  Server container
                </button>
              </div>
            )}
            {browser ? (
              <p>
                <strong>Run in this browser.</strong> Measurements stay in this tab. Solvio loads
                Python on demand from this site. Download results before leaving.
              </p>
            ) : (
              <p>
                {route?.histogram && figure === 'histogram' && 'The extra histogram needs a container with Seaborn. '}
                Run the reviewed template in an offline container on the Solvio server. Approved
                numeric inputs leave this browser.
              </p>
            )}
          </div>
        )}
        {suggestion && (
          <p>
            Suggested by {suggestion.model} · {suggestion.reasoning} reasoning
            {suggestion.usage ? ' · ' + suggestion.usage : ''}. Only selected numeric columns are
            available.
          </p>
        )}
        {retry && <RunRecovery run={retry} />}
        {pairedSkill && (
          <div className="draft-contract">
            <strong>Check paired outcomes · v{skills.paired_outcomes.version}</strong>
            <div>
              Use one row per independent participant. IDs are checked locally as text before
              exclusions.
            </div>
            {issue ? (
              <div role="status">{issue}</div>
            ) : (
              <div>{table.rows.length} unique participant IDs · No missing IDs</div>
            )}
          </div>
        )}
        <fieldset disabled={busy || changed || !!retry}>
          {pairedSkill && (
            <label>
              Participant ID
              <select
                value={participant}
                onChange={(e) => {
                  invalidate()
                  setParticipant(e.target.value)
                }}
              >
                <option value="">Choose a column</option>
                {fields.map((f) => (
                  <option value={f.id} key={f.id}>
                    {f.id} · {f.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Estimate
            <select
              disabled={pairedSkill}
              value={plan.operation}
              onChange={(e) => {
                const operation = e.target.value as PythonPlan['operation']
                update({
                  operation,
                  y: operation === 'paired_change' ? '' : null,
                })
              }}
            >
              {Object.entries(tools).map(([id, name]) => (
                <option
                  key={id}
                  value={id}
                  disabled={id === 'paired_change' && eligible.length < 2}
                >
                  {name}
                </option>
              ))}
            </select>
          </label>
          {column('x', paired ? 'Before' : 'Measurement')}
          {paired && column('y', 'After')}
          <label>
            Missing values
            <select
              value={plan.missing}
              onChange={(e) => update({ missing: e.target.value as PythonPlan['missing'] })}
            >
              <option value="blank">Blanks only</option>
              <option value="common">Blanks, NA, N/A, NULL</option>
            </select>
          </label>
          <label>
            {paired ? 'Shared unit' : 'Unit'}
            <input
              placeholder="e.g. points"
              maxLength={50}
              value={unit}
              onChange={(e) => {
                invalidate()
                setUnit(e.target.value)
              }}
            />
          </label>
          <label>
            Random seed
            <input
              type="number"
              step="1"
              min="0"
              max="4294967295"
              value={seedText}
              onChange={(e) => {
                invalidate()
                setSeedText(e.target.value)
              }}
            />
          </label>
        </fieldset>
        {canRun &&
          !changed &&
          (catalog ? (
            <section className="runner-choice" aria-label="Local environment">
              <strong>Offline environment</strong>
              <div className="analysis-mode">
                {(['none', 'histogram'] as const).map((option) => (
                  <button
                    key={option}
                    disabled={busy}
                    aria-pressed={figure === option}
                    onClick={() => {
                      invalidate()
                      setChoice(option)
                    }}
                  >
                    {option === 'none' ? 'Standard' : 'With histogram'}
                  </button>
                ))}
              </div>
              {suggestion?.plan.figure === 'histogram' && (
                <small>
                  Model suggestion · Include a histogram of{' '}
                  {paired ? 'within-pair changes' : 'the observed measurements'}.
                </small>
              )}
              <p>
                {figure === 'histogram'
                  ? `Seaborn ${catalog.request.version} adds a 300 dpi histogram of ${paired ? 'paired differences' : 'complete observations'} to the interval plot.`
                  : 'The standard image computes the same interval and shows individual observations without an extra package.'}
              </p>
              {installed ? (
                <small>Installed · {engineName(installed)} · Image {installed.image.slice(0, 12)}… · No downloads</small>
              ) : (
                <div role="status">
                  <p>
                    This environment is unavailable.{' '}
                    {required && !compatible?.length
                      ? 'No matching ' + engineName({ engine: required }) + ' image. Choose This browser to review a local alternative.'
                      : compatible?.length
                      ? `Choose ${figure === 'histogram' ? 'Standard' : 'With histogram'} to use the installed image.`
                      : 'Check the local bootstrap runner.'}
                  </p>
                  {figure === 'histogram' && (
                    <>
                      <button
                        className="subtle"
                        onClick={() =>
                          download(
                            'solvio-histogram-request.json',
                            JSON.stringify(catalog.request, null, 2),
                            'application/json',
                          )
                        }
                      >
                        Download package request
                      </button>
                      <p>
                        Give this file to the administrator for review. It contains the package,
                        version, checksum and purpose. No prompt, labels or data are included.
                        Nothing is installed or sent.
                      </p>
                    </>
                  )}
                </div>
              )}
            </section>
          ) : (
            <p role="status">{lookupError || 'Checking local environments…'}</p>
          ))}
        {browser && (route?.histogram || suggestion?.plan.figure === 'histogram') && (
          <p>
            Browser Python produces an interval plot only. The
            histogram requires the optional Seaborn container.
          </p>
        )}
        {!validSeed && <small role="alert">Choose an integer seed from 0 to 4294967295.</small>}
        <section className="draft-contract">
          {input && 'problem' in input ? (
            <strong role="alert">{input.problem}</strong>
          ) : input ? (
            <>
              <strong>
                {input.included} complete · {input.excluded} excluded · {table.rows.length} in data
                export
              </strong>
              {input.missingPairs && (
                <div>
                  {exclusions(input.missingPairs)}. Only complete pairs contribute to mean change.
                </div>
              )}
              <div>
                JSON input · {paired ? '[before, after]' : '[value]'} per row · null for missing
              </div>
              <code>{input.preview}</code> <small>First rows</small>
            </>
          ) : (
            <strong>
              Choose {paired ? 'two measurements in the same unit' : 'a numeric column'} to preview
              the input.
            </strong>
          )}
          <div>
            Template output · JSON counts,{' '}
            {paired ? 'mean change (after − before)' : tools[plan.operation].toLowerCase()}{' '}
            {unit.trim() && '(' + unit.trim() + ')'} and a 95% percentile bootstrap interval.
          </div>
        </section>
        <p>
          Use independent rows{paired ? ', one pair per participant' : ''}. The template drops
          incomplete rows and resamples 2,000 times with seed {validSeed ? seed : '…'}. Small
          samples can give unreliable intervals. Collapsed intervals return null.
        </p>
        <div className="row">
          <strong>analysis.py · Python 3.12+ · standard library</strong>
          {changed && (
            <button disabled={busy} className="link" onClick={() => update({})}>
              Discard edits
            </button>
          )}
        </div>
        {(!data || !unit.trim()) && (
          <small>Choose valid measurements and enter a unit to edit the script.</small>
        )}
        <textarea
          aria-label="Python source"
          spellCheck={false}
          wrap="off"
          value={source}
          maxLength={30000}
          disabled={busy}
          readOnly={!!retry || !data || !unit.trim() || !validSeed}
          onChange={(e) => {
            invalidate()
            setEdits(e.target.value)
          }}
        />
        {changed && (
          <p role="status">
            Edits are unverified and may change requirements or results. Discard edits to unlock
            template settings.
          </p>
        )}
        {pairedSkill && (
          <label className="skill-confirm">
            <input
              type="checkbox"
              disabled={busy || !!issue || !data || !unit.trim()}
              checked={confirmed}
              onChange={(e) => {
                invalidate()
                confirm(e.target.checked)
              }}
            />{' '}
            I checked the participant IDs, independent rows, visit order and shared unit. Change is
            after minus before.
          </label>
        )}
        {browser && !changed && (
          <section ref={reviewPanel} className="draft-contract browser-run">
            {browserReview ? (
              <>
                <strong>Ready to run in this browser</strong>
                <div>
                  {tools[plan.operation]} · {unit.trim()} · {browserReview.spec.selection.included}{' '}
                  complete · Seed {seed}
                </div>
                <small>
                  Pyodide {runtime.version} · {(runtime.bytes / 1048576).toFixed(1)} MiB on first
                  use · 30-second limit
                </small>
                <p>
                  Only complete observations and missing-row markers go to the worker. The last 10
                  browser runs stay in Artifacts until you leave this data chat.
                </p>
                <details>
                  <summary>Review fingerprints</summary>
                  <code>Script · {browserReview.spec.selection.script}</code>
                  <code>Input · {browserReview.spec.sha256}</code>
                  <code>Runtime · {runtime.digest}</code>
                </details>
              </>
            ) : (
              <p>Review the fixed template before running. Free-form edits are download-only.</p>
            )}
            {progress ? (
              <div className="row">
                <strong role="status">{progress}</strong>
                <button
                  className="subtle"
                  onClick={() => {
                    controller.current?.abort()
                    setBrowserReview(undefined)
                    setError('Browser run canceled.')
                  }}
                >
                  Cancel run
                </button>
              </div>
            ) : (
              <button
                className="primary"
                disabled={
                  busy ||
                  !data ||
                  !unit.trim() ||
                  !validSeed ||
                  (pairedSkill && (!!issue || !confirmed))
                }
                onClick={submitBrowser}
              >
                {busy
                  ? 'Checking…'
                  : browserReview
                    ? 'Approve & run in browser'
                    : 'Review browser run'}
              </button>
            )}
          </section>
        )}
        {canRun && installed && !changed && (
          <section ref={reviewPanel} className="draft-contract">
            {ticket ? (
              <>
                {retry && retry.profile.engine !== 'pyodide' && (
                  <RetryReview prior={retry.profile} current={ticket.profile} />
                )}
                <strong>Ready for your approval · Python {ticket.profile.python}</strong>
                <div>
                  Local {engineName(ticket.profile)} · Offline · 1 CPU · 512 MiB · 20 seconds
                  {ticket.profile.pipeline ? ' per step' : ''} · Image{' '}
                  {ticket.profile.image.slice(0, 12)}…
                </div>
                {ticket.profile.pipeline && (
                  <p>
                    {retry?.stage === 'histogram' &&
                    retry.profile.profile === ticket.profile.profile
                      ? 'Resume at step 2. Solvio will check the saved interval and render the histogram without resampling.'
                      : 'Two offline steps. Solvio checks the estimate, counts and interval bounds before saving a checkpoint and rendering the histogram.'}
                  </p>
                )}
                {ticket.profile.environment && (
                  <details className="figure-review">
                    <summary>
                      Includes a histogram · Seaborn {ticket.profile.environment.wheel.version}
                    </summary>
                    <p>
                      This image already includes Seaborn. The same approved numeric rows produce a
                      300 dpi histogram. The run record includes the PNG.
                    </p>
                    <code>Wheel SHA-256 · {ticket.profile.environment.wheel.sha256}</code>
                    <textarea readOnly aria-label="Histogram Python source" value={figureSource} />
                  </details>
                )}
                <p>
                  Approval sends the complete measurements ({plan.x}
                  {plan.y ? ' and ' + plan.y : ''}) to the local runner. Missing rows and incomplete
                  pairs send only nulls. No values go to the model. Results and settings expire
                  after 24 hours.
                </p>
              </>
            ) : (
              <p>
                Review sends the selected environment ID, settings, unit, row counts and file, input
                and script fingerprints to the local server. Numeric rows stay in this tab until you
                approve.
              </p>
            )}
            <button
              className="primary"
              disabled={busy || !data || !unit.trim() || !validSeed || (pairedSkill && (!!issue || !confirmed))}
              onClick={submit}
            >
              {busy
                ? 'Working…'
                : ticket
                  ? retry
                    ? 'Approve retry'
                    : 'Approve & run in ' + engineName(ticket.profile)
                  : retry
                    ? 'Review retry'
                    : 'Review local run'}
            </button>
          </section>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="analysis-actions">
          {review && data ? (
            <>
              <button className="subtle" onClick={() => download('analysis.py', source)}>
                Script .py
              </button>
              <button
                className="subtle"
                onClick={() => download('review.json', review, 'application/json')}
              >
                Review record
              </button>
              <button
                className="subtle"
                onClick={() => download('input.json', data, 'application/json')}
              >
                Numeric data · all rows
              </button>
            </>
          ) : (
            <>
              <small>Check the code, units and input before exporting.</small>
              <button
                className="subtle"
                onClick={approve}
                disabled={
                  busy ||
                  !source.trim() ||
                  !data ||
                  !unit.trim() ||
                  (pairedSkill && (!!issue || !confirmed))
                }
              >
                Mark reviewed for export
              </button>
            </>
          )}
        </div>
      </div>
  )
  if (interval)
    return (
      <section className="task-plan">
        <div className="row">
          <h2>Review bootstrap analysis</h2>
          <button className="link" onClick={cancel} disabled={busy && !controller.current}>
            Back to table
          </button>
        </div>
        <p>
          {pairedSkill
            ? 'Choose the participant ID and check the order. Each change is After minus Before.'
            : interval.x ? 'Check the matched measurement.' : 'Choose the intended numeric column.'}
          {' '}Enter a unit to review the calculation. No model request is needed.
        </p>
        {body}
      </section>
    )
  return <Modal title="Bootstrap analysis" close={cancel}>{body}</Modal>
}
