import { engineName } from './runner'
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
  matchesReview,
} from './bootstrap'
import { hash } from './visits'
import { useEffect, useMemo, useState } from 'react'
import { api, download } from './api'
import type { Field } from './dataPlans'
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
import './python-draft.css'

type Props = {
  table: Dataset
  fields: Field[]
  suggestion?: Suggestion
  open: boolean
  previous?: ReviewedRun
  launch?: (key: string) => void
  close: () => void
}

export function PythonDraft({ table, fields, suggestion, open, close, launch, previous }: Props) {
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
      : (suggestion?.plan ?? {
          operation: 'bootstrap_mean',
          x: '',
          y: null,
          missing: 'blank',
        }),
  )
  const [unit, setUnit] = useState(saved?.unit ?? '')
  const [edits, setEdits] = useState<string>()
  const [review, setReview] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const paired = plan.operation === 'paired_change'
  const [seedText, setSeedText] = useState(String(saved?.seed ?? 42))
  const [ticket, setTicket] = useState<Ticket>()
  const [catalog, setCatalog] = useState<Catalog>()
  const [lookupError, setLookupError] = useState('')
  const [choice, setChoice] = useState<Figure | undefined>(suggestion?.plan.figure)
  const canRun = !!launch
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
  const figure = selectedFigure(catalog?.options ?? [], choice, previous)
  const installed = catalog?.options.find((item) => item.figure === figure)
  const seed = seedText.trim() === '' ? NaN : Number(seedText)
  const validSeed = Number.isInteger(seed) && seed >= 0 && seed <= 4294967295
  const generated = validSeed ? draftSource(template, plan.operation, seed) : ''
  const source = edits ?? generated
  const changed = source !== generated
  const input = useMemo(() => {
    if (!plan.x || (paired && !plan.y)) return
    try {
      return draftInput(table, suggestion?.fields ?? fields, plan)
    } catch (e) {
      return { problem: (e as Error).message }
    }
  }, [table, fields, suggestion, plan, paired])
  if (!open) return null
  const data = input && 'data' in input ? input.data : undefined

  function invalidate() {
    setTicket(undefined)
    setReview('')
    setError('')
  }
  function update(next: Partial<PythonPlan>) {
    invalidate()
    setEdits(undefined)
    setPlan({ ...plan, ...next })
  }
  async function approve() {
    if (!data || busy) return
    setBusy(true)
    try {
      setReview(await reviewRecord(table, plan, unit, source, data, template, seed, suggestion))
    } catch {
      setError('A secure browser context and SHA-256 file fingerprint are required for review.')
    } finally {
      setBusy(false)
    }
  }
  async function submit() {
    if (!launch || !catalog || !installed || busy || changed || !data || !validSeed || !unit.trim())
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
  return (
    <Modal
      title={launch ? 'Bootstrap analysis' : 'Python draft'}
      close={() => {
        if (!busy) {
          invalidate()
          close()
        }
      }}
    >
      <div className="data-analysis python-draft">
        <p>
          {launch ? (
            <>
              Review a local Python run or export the draft. Only the generated template can run in
              the offline container. Free-form edits are download-only.
            </>
          ) : (
            <>
              <strong>Review and export only.</strong> Solvio won’t run or upload this script or its
              input. Drafts clear when you leave data chat.
            </>
          )}
        </p>
        {suggestion && (
          <p>
            Suggested by {suggestion.model} · {suggestion.reasoning} reasoning
            {suggestion.usage ? ' · ' + suggestion.usage : ''}. Only selected numeric columns are
            available.
          </p>
        )}
        {retry && <RunRecovery run={retry} />}
        <fieldset disabled={busy || changed || !!retry}>
          <label>
            Estimate
            <select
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
        {launch &&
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
                <small>Installed · Image {installed.image.slice(0, 12)}… · No downloads</small>
              ) : (
                <div role="status">
                  <p>
                    This environment is unavailable.{' '}
                    {catalog.options.length > 0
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
        {!launch && suggestion?.plan.figure === 'histogram' && (
          <p>
            The model suggested a histogram. The exported analysis script computes the interval
            only. The histogram requires the optional local Seaborn runner.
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
        {launch && installed && !changed && (
          <section className="draft-contract">
            {ticket ? (
              <>
                {retry && <RetryReview prior={retry.profile} current={ticket.profile} />}
                <strong>Ready for your approval · Python {ticket.profile.python}</strong>
                <div>
                  Local {engineName(ticket.profile)} · Offline · 1 CPU · 512 MiB · 20 seconds ·
                  Image {ticket.profile.image.slice(0, 12)}…
                </div>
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
              disabled={busy || !data || !unit.trim() || !validSeed}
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
                className="primary"
                onClick={approve}
                disabled={busy || !source.trim() || !data || !unit.trim()}
              >
                Mark reviewed for export
              </button>
            </>
          )}
        </div>
      </div>
    </Modal>
  )
}
