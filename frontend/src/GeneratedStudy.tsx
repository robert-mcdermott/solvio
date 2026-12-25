import { exploreTitles, type ExploreOutput } from './exploration'
import { useState, useMemo, useEffect, useRef, useContext } from 'react'
import { api, ApiError, download } from './api'
import type { Catalog, Installed } from './bootstrap'
import { ResultBridge, BringToChat, ResultCard } from './ChatResult'
import type { Dataset } from './dataset'
import type { Field } from './dataPlans'
import { engineName } from './runner'
import { hash } from './visits'
import { StudyDownloads } from './StudyDownloads'
import {
  prepareAnalysis,
  verifiedAnalysis,
  type GeneratedGoal,
  type GeneratedOutput,
  type Prepared,
} from './generatedAnalysis'

const endpoint = 'analysis/generated'
type Settings = Prepared['selection'] & { script: string }
type Ticket = {
  source?: import('./api').Attachment['librarySource']
  key: string
  code: string
  approval: string
  selection: Settings
  sha256: string
  profile: string
}
type Job = {
  key: string
  state: string
  failure?: string
  selection: Settings
  sha256: string
  profile: Installed
  output: GeneratedOutput | ExploreOutput
}
type Result = ReturnType<typeof verifiedAnalysis>

function matches(selection: Settings, local: Prepared['selection']) {
  return (
    ('method' in selection ? selection.method : undefined) ===
      ('method' in local ? local.method : undefined) &&
    ('verify_r' in selection && !!selection.verify_r) ===
      ('verify_r' in local && !!local.verify_r) &&
    selection.table === local.table &&
    selection.included === local.included &&
    selection.excluded === local.excluded &&
    JSON.stringify(selection.columns) === JSON.stringify(local.columns) &&
    JSON.stringify(selection.transforms) === JSON.stringify(local.transforms)
  )
}

export function GeneratedAnalysis({
  table,
  source,
  fields,
  goal,
  text,
  enabled,
  back,
}: {
  table: Dataset
  source?: import('./api').Attachment['librarySource']
  fields: Field[]
  goal: GeneratedGoal
  text: string
  enabled: boolean
  back: () => void
}) {
  const save = useContext(ResultBridge)
  const [runner, setRunner] = useState<Installed>()
  const [unavailable, explain] = useState('')
  const [ticket, review] = useState<Ticket>()
  const [result, show] = useState<Result>()
  const [record, store] = useState('')
  const [error, fail] = useState('')
  const [progress, update] = useState('')
  const [pending, track] = useState(false)
  const [finished, stop] = useState(false)
  const [revision, refresh] = useState(0)
  const alive = useRef(true)
  const saveOnCompletion = useRef(false)
  const checked = useMemo(() => {
    try {
      return { plan: prepareAnalysis(goal, fields, table) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [goal, fields, table])
  const plan = checked.plan
  useEffect(() => {
    alive.current = true
    let stale = false
    if (!enabled) explain('Container analysis is disabled or the local runner is offline.')
    else if (plan)
      api<Catalog>('analysis/bootstrap/environments').then(
        (data) => {
          if (stale) return
          const found = data.options.find(
            (item) =>
              item.generated &&
              (!goal.verifyR || !!item.r_version) &&
              item.figure === 'none' &&
              (!goal.engine || goal.engine === item.engine),
          )
          if (found) setRunner(found)
          else
            explain(
              'No compatible ' +
                (goal.engine ? engineName({ engine: goal.engine }) + ' ' : '') +
                (goal.verifyR
                  ? 'image with R verification. The local runner needs the optional R installation.'
                  : 'image. Start the local runner with a current standard analysis image.'),
            )
        },
        (e) => {
          if (!stale) explain(e.message)
        },
      )
    return () => {
      alive.current = false
      stale = true
    }
  }, [enabled, goal, plan, revision])

  if (!plan)
    return (
      <section className="task-plan">
        <h2>Check the analysis request</h2>
        <p role="alert">{checked.error}</p>
        <button className="subtle" onClick={back}>
          Revise question
        </button>
      </section>
    )
  const { selection, labels, data } = plan
  const profile = plan.method === 'profile'
  async function preview() {
    if (!plan || !runner) return
    update('Checking the installed analysis image…')
    fail('')
    try {
      const sha256 = await hash(data)
      const response = await api<Ticket>(endpoint + '/review', 'POST', {
        source,
        sha256,
        selection,
        profile: runner.profile,
      })
      if (
        response.source?.id !== source?.id ||
        response.source?.number !== source?.number ||
        response.source?.name !== source?.name ||
        response.source?.sha256 !== source?.sha256 ||
        response.profile !== runner.profile ||
        response.sha256 !== sha256 ||
        !matches(response.selection, selection) ||
        (await hash(response.code)) !== response.selection.script
      )
        throw Error('The program or selected input changed. Review the plan again.')
      review(response)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      update('')
    }
  }

  async function run(saveFigure: boolean) {
    if (!ticket || !runner || !plan) return
    fail('')
    update(pending ? 'Reconnecting…' : 'Submitting the approved numeric columns…')
    const path = endpoint + '/' + ticket.key
    try {
      if (!pending) {
        saveOnCompletion.current = saveFigure
        track(true)
        try {
          await api(endpoint, 'POST', { approval: ticket.approval, data })
        } catch (e) {
          if (e instanceof ApiError && [400, 403, 404, 409, 413, 429].includes(e.status)) {
            track(false)
            stop(true)
            throw e
          }
          // A response can be lost after the queue accepted the job.
          // Reconcile by key without resubmitting measurements.
          update('Checking whether the runner accepted this job…')
        }
      }
      let failures = 0
      while (alive.current) {
        let job: Job
        try {
          job = await api<Job>(path)
          failures = 0
        } catch {
          if (++failures > 3)
            throw Error(
              'Could not confirm job status. Reconnect to this run before starting another one.',
            )
          update('Connection interrupted. Checking the same job…')
          await new Promise((resolve) => setTimeout(resolve, 500 * failures))
          continue
        }
        if (!alive.current) return
        if (job.state === 'running' || job.state === 'queued') {
          update(
            job.state === 'queued'
              ? 'Waiting for the container…'
              : 'Calculating and checking the results…',
          )
          await new Promise((resolve) => setTimeout(resolve, 850))
          continue
        }
        track(false)
        stop(true)
        if (job.state !== 'completed')
          throw Error(
            job.failure === 'validation'
              ? 'The result failed validation. Check scales, column roles and collinearity. No figure was saved.'
              : 'The run stopped (' +
                  (job.failure || job.state) +
                  '). Check the runner and review the analysis again.',
          )
        if (
          job.key !== ticket.key ||
          job.sha256 !== ticket.sha256 ||
          job.profile.profile !== ticket.profile ||
          job.profile.image !== runner.image ||
          job.profile.engine !== runner.engine ||
          (goal.verifyR && job.profile.r_version !== runner.r_version) ||
          job.selection.script !== ticket.selection.script ||
          !matches(job.selection, selection)
        )
          throw Error('Run identity or inputs changed. No results displayed.')
        const verified = verifiedAnalysis(
          plan,
          job.output,
          (goal.verifyR
            ? plan.method === 'groups'
              ? 'Python and R ' +
                runner.r_version +
                ' agreed on group estimates, Welch intervals and Holm p-values · '
              : plan.method === 'curve'
                ? 'Python and R ' +
                  runner.r_version +
                  ' agreed on curve coefficients, leave-one-out errors and residual bins · '
                : 'Python SVD and R ' + runner.r_version + ' QR agreed on slopes and intervals · '
            : 'Generated Python · ') +
            engineName(runner) +
            ' · ' +
            job.output.attempts +
            (plan.method
              ? ' attempt(s). Independently checked in the browser. Script SHA-256 '
              : ' attempt(s). Slopes and intervals checked by browser QR. Script SHA-256 ') +
            ticket.selection.script,
        )
        verified.figure.pythonJob = ticket.key
        store(JSON.stringify({ job, labels, levels: plan.levels }, null, 2))
        show(verified)
        if (saveOnCompletion.current && save) {
          update('Saving the checked figure…')
          await save(verified)
        }
        return
      }
    } catch (e) {
      fail((e as Error).message)
    } finally {
      update('')
    }
  }
  return (
    <section className="data-analysis analysis-start" aria-label="Generated Python analysis">
      <div className="analysis-actions">
        <button className="link" disabled={!!progress} onClick={back}>
          {source ? 'Return to question' : 'Back to table'}
        </button>
        <small>
          {plan.method ? exploreTitles[plan.method] : 'Linear regression'} · {selection.included}{' '}
          {profile ? 'rows' : 'complete rows'} · {selection.excluded} excluded
        </small>
      </div>
      <h2>{text}</h2>
      <p>
        {plan.method ? (
          plan.reason
        ) : (
          <>
            Estimate the change in <strong>{labels[0]}</strong> per unit of{' '}
            <strong>{labels[1]}</strong>
            {labels.length > 2 ? ' adjusting for ' + labels.slice(2).join(', ') : ''}. Compare
            conventional and HC3 intervals
            {labels.length > 2 ? ' and refit without each adjustment' : ''} on the same complete
            rows.
          </>
        )}
      </p>
      {goal.verifyR && (
        <p>
          {plan.method === 'groups'
            ? 'Check group estimates, all pairwise Welch intervals and raw and Holm-adjusted p-values in Python, R and this browser before showing the figure.'
            : plan.method === 'curve'
              ? 'Check both fits, leave-one-out prediction errors and residual bins in Python, R and this browser before showing the figure.'
              : 'Fit the same model independently in Python and R. Compare slopes and all sensitivity intervals with the browser calculation before showing the figure.'}
        </p>
      )}
      {!result && (
        <>
          <p>
            {!profile && 'Check that each row is independent and the outcome is continuous. '}
            {!plan.method && 'I’ll treat every predictor as numeric and fit an intercept. '}Only use
            public, non-sensitive data.
          </p>
          <details open={!profile}>
            <summary>{labels.length} selected columns</summary>
            <ol>
              {labels.map((label, i) => (
                <li key={i}>
                  {label} · {selection.transforms[i]}
                </li>
              ))}
            </ol>
          </details>
          {unavailable ? (
            <>
              <p role="status">
                {plan.method &&
                !goal.verifyR &&
                !goal.engine &&
                !/\b(?:python|container|background)\b/i.test(text)
                  ? 'Ready to calculate locally. Your rows stay in this browser. Independent container verification is unavailable.'
                  : goal.verifyR
                    ? unavailable + ' No R check was run.'
                    : unavailable +
                      ' The same analysis can run in this browser without an independent Python check.'}
              </p>
              {!goal.verifyR && (
                <button
                  className="subtle"
                  onClick={() =>
                    show(
                      verifiedAnalysis(
                        plan,
                        plan.expected,
                        plan.method
                          ? 'Browser calculation only. No container run or independent verification.'
                          : 'Browser QR only. No container run or independent verification.',
                      ),
                    )
                  }
                >
                  Calculate in browser only
                </button>
              )}
              {enabled && (
                <button
                  className="link"
                  onClick={() => {
                    explain('')
                    refresh(revision + 1)
                  }}
                >
                  Check runner again
                </button>
              )}
            </>
          ) : runner ? (
            <>
              <p>
                {engineName(runner)} · Offline image {runner.image.slice(0, 12)}… · No model call.
              </p>
              {!ticket ? (
                <>
                  <p>
                    Review sends column positions, transformations, counts and fingerprints to the
                    local server. {source && 'Review also checks the file name and version. '}
                    Measurements are sent to the runner only after approval.
                  </p>
                  <button className="primary" disabled={!!progress} onClick={preview}>
                    {goal.verifyR ? 'Review Python and R' : 'Review generated Python'}
                  </button>
                </>
              ) : (
                <>
                  <details>
                    <summary>
                      {goal.verifyR
                        ? 'Inspect analysis.py and embedded R code'
                        : 'Inspect analysis.py'}
                    </summary>
                    <pre>{ticket.code}</pre>
                  </details>
                  <p>
                    Approval sends {selection.included}{' '}
                    {profile
                      ? 'rows with numeric values, category codes and missing markers'
                      : 'complete numeric rows'}{' '}
                    to the local server. One automatic retry is allowed for a transport error or
                    timeout. The browser checks the returned estimates before displaying a result.
                  </p>
                  {save && (
                    <p>
                      Saving keeps the figure, labels and methods in this chat.{' '}
                      {source
                        ? 'The source stays in the library.'
                        : 'The original table stays in this tab.'}{' '}
                      {plan.method && 'Small groups, ranges or bins can reveal individual values.'}
                    </p>
                  )}
                  <div className="analysis-actions">
                    {finished ? (
                      <button
                        className="subtle"
                        onClick={() => {
                          review(undefined)
                          stop(false)
                          fail('')
                        }}
                      >
                        Review again
                      </button>
                    ) : pending ? (
                      <button className="subtle" disabled={!!progress} onClick={() => run(false)}>
                        Reconnect to run
                      </button>
                    ) : (
                      <>
                        {save && (
                          <button
                            className="primary"
                            disabled={!!progress}
                            onClick={() => run(true)}
                          >
                            Approve, run and save figure to chat
                          </button>
                        )}
                        <button className="subtle" disabled={!!progress} onClick={() => run(false)}>
                          Approve and run without saving
                        </button>
                      </>
                    )}
                  </div>
                </>
              )}
            </>
          ) : (
            <p>Checking container availability…</p>
          )}
        </>
      )}
      {progress && <p role="status">{progress}</p>}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {result && (
        <>
          {record && (
            <p role="status">Verified against an independent calculation in this browser.</p>
          )}
          <ResultCard result={result} preview />
          <StudyDownloads snapshot={result} preview />
          <BringToChat build={() => result} plot={() => result.figure} />
        </>
      )}
      {ticket && (
        <div className="analysis-actions">
          <button className="link" onClick={() => download('analysis.py', ticket.code)}>
            Download Python
          </button>
          <button
            className="link"
            onClick={() => download('measurements.json', data, 'application/json')}
          >
            Numeric input
          </button>
          {record && (
            <button
              className="link"
              onClick={() => download('analysis.json', record, 'application/json')}
            >
              Run JSON
            </button>
          )}
        </div>
      )}
    </section>
  )
}
