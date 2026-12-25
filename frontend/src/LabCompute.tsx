import { useEffect, useRef, useState } from 'react'
import { api, download, request, type Lab } from './api'
import { ExplorePlot } from './ExplorePlot'
import { exploreDetail, type ExploreOutput } from './exploration'
import type { Inventory } from './libraryInput'
import type { Pipeline } from './workflowPipeline'

type Step = {
  labels: string[]
  levels: string[]
  selection: { method: 'groups' | 'curve'; included: number; excluded: number }
}
type Info = {
  name: string
  version: number
  plan: { source: string; steps: Step[]; environment: { image: string; r_version: string } }
}
type Run = Info & {
  id: string
  own: boolean
  origin?: string
  author: string
  state: string
  created: string
  updated: string
  note: string
  results: { output: ExploreOutput }[]
  events: { at: string; step: number; attempt: number; note: string }[]
}
export type LabReview = { origin: string; project: string; thread: string } & (
  { run: Run } | (Info & { approval: string; codes: string[] })
)

export async function reviewLab(
  project: string,
  thread: string,
  origin: string,
  source: string,
  pipeline: Pipeline,
): Promise<LabReview> {
  const preview = await api<LabReview>('compute/' + project, 'POST', { origin })
  const { plan } = 'run' in preview ? preview.run : preview
  if (
    plan.source !== source ||
    plan.steps.length !== pipeline.stages.length ||
    plan.steps.some(({ labels, selection }, i) => {
      const stage = pipeline.stages[i]
      return (
        stage.rows !== selection.included ||
        stage.analysis.explore?.method !== selection.method ||
        JSON.stringify(labels) !== JSON.stringify(stage.analysis.explore.names)
      )
    })
  )
    throw Error(
      'The project file and browser analysis disagree. Review the selected columns and rows.',
    )
  return { ...preview, project, thread, origin }
}

const active = (run: Run) => ['queued', 'running', 'waiting'].includes(run.state)
function CopyInput({
  path,
  project,
  run,
  index,
}: {
  path: string
  project: string
  run: Run
  index: number
}) {
  const [reference, setReference] = useState('')
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  async function copy() {
    wait(true)
    fail('')
    try {
      const rows = await api<number[][]>(path + '/' + run.id + '/inputs/' + index)
      const step = run.plan.steps[index]
      if (
        rows.length !== step.selection.included ||
        rows.some((row) => row.length !== 2 || !row.every(Number.isFinite))
      )
        throw Error('The numeric input does not match the selected step.')
      const columns = [
        'measurement',
        step.selection.method === 'groups' ? 'group_code' : 'predictor',
      ]
      const csv = [columns.join(','), ...rows.map((row) => row.join(','))].join('\n') + '\n'
      const form = new FormData()
      const name = 'analysis-' + run.id.slice(0, 12) + '-step-' + (index + 1) + '.csv'
      form.set('project', project)
      form.set('file', new File([csv], name, { type: 'text/csv' }))
      const { files } = await api<Inventory>('files', 'POST', form)
      const saved = files.find((f) => f.project === project && f.name === name)
      if (!saved) throw Error('Check the project library for the saved file.')
      setReference(saved.mention + '#v1')
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return reference ? (
    <p role="status">
      Saved a separate CSV · <code>{reference}</code> · Ask about measurement by{' '}
      {run.plan.steps[index].selection.method === 'groups' ? 'group_code' : 'predictor'}.
    </p>
  ) : (
    <>
      <button className="link" disabled={busy} onClick={copy}>
        Save step {index + 1} as project CSV
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  )
}

function StepView({ step, output }: { step: Step; output?: ExploreOutput }) {
  const [selected, select] = useState(0)
  const {
    labels,
    levels,
    selection: { method, included, excluded },
  } = step
  const figure = output && { ...output, kind: 'exploration' as const, method, labels, levels }
  return (
    <div>
      <strong>
        {method === 'groups' ? 'Welch comparisons' : 'Linear and quadratic fits'} ·{' '}
        {labels.join(' by ')}
      </strong>
      <p>
        {included} complete rows · {excluded} excluded
        {levels.length > 0 && ' · ' + levels.map((v, i) => i + ' = ' + v).join(', ')}
      </p>
      {figure && (
        <>
          <ExplorePlot figure={figure} index={selected} select={select} />
          <p>{exploreDetail(figure, selected)}</p>
          {method === 'curve' && (
            <p>
              Leave-one-out RMSE · Linear {+figure.metrics[0][6].toPrecision(4)} · Quadratic{' '}
              {+figure.metrics[0][7].toPrecision(4)}. Lower error favors prediction on similar
              observations.
            </p>
          )}
        </>
      )}
    </div>
  )
}

export function LabCompute({
  project,
  lab,
  review,
  clear,
  origins,
}: {
  project: string
  lab: Lab
  review?: LabReview
  clear: () => void
  origins: string[]
}) {
  const [runs, setRuns] = useState<Run[]>([])
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const [revision, reload] = useState(0)
  const [selected, select] = useState('')
  const anchor = useRef<HTMLDivElement>(null)
  const path = 'compute/' + project
  useEffect(() => {
    let current = true
    let timer: number
    async function refresh() {
      try {
        const { runs } = await api<{ runs: Run[] }>(path)
        if (!current) return
        setRuns(runs)
        if (runs.some(active)) timer = window.setTimeout(refresh, 2500)
      } catch (e) {
        if (current) {
          setRuns([])
          fail((e as Error).message)
        }
      }
    }
    if (!busy) void refresh()
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [path, revision, busy])
  useEffect(() => {
    if (!review) return
    fail('')
    if ('run' in review) {
      select(review.run.id)
      reload((i) => i + 1)
    }
    anchor.current?.scrollIntoView({ block: 'nearest' })
  }, [review])
  async function perform(action: () => Promise<void>) {
    wait(true)
    fail('')
    try {
      await action()
      reload((i) => i + 1)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const focus = selected || runs.find((r) => r.origin && origins.includes(r.origin))?.id
  const current = runs.find((r) => r.id === focus)
  const draft = review && !('run' in review) && review
  const change = (action: string) =>
    current &&
    perform(async () => {
      await api(path + '/' + current.id, action === 'remove' ? 'DELETE' : 'POST', { action })
      if (action === 'remove') select('')
    })
  if (!runs.length && !review && !error) return null
  return (
    <div
      ref={anchor}
      className="task-plan lab-compute"
      role="region"
      aria-label="Project computations"
    >
      {error && (
        <p role="alert">
          {error}{' '}
          <button
            className="link"
            onClick={() => {
              fail('')
              reload((i) => i + 1)
            }}
          >
            Refresh runs
          </button>
        </p>
      )}
      {draft && (
        <>
          <strong>
            Run in this project · {draft.name} · v{draft.version}
          </strong>
          <p>
            Python and R {draft.plan.environment.r_version} will check each step. Project members
            can see your account name, results and numeric inputs. This shares no chat messages.
          </p>
          {draft.plan.steps.map((step, i) => (
            <div key={i}>
              <StepView step={step} />
              <details>
                <summary>Review Python and R · Step {i + 1}</summary>
                <pre>{draft.codes[i]}</pre>
              </details>
            </div>
          ))}
          <p>
            Each step uses its own complete rows. The worker can retry interrupted steps twice. Use
            public, non-sensitive data only.
          </p>
          <button
            disabled={busy}
            onClick={() =>
              perform(async () => {
                const { run } = await api<{ run: Run }>(path, 'POST', {
                  origin: draft.origin,
                  approval: draft.approval,
                })
                select(run.id)
                setRuns((old) => [run, ...old.filter((r) => r.id !== run.id)])
                clear()
              })
            }
          >
            Approve and run in project
          </button>{' '}
          <button className="link" disabled={busy} onClick={clear}>
            Cancel
          </button>
        </>
      )}
      {!draft && current && (
        <>
          <strong>
            {current.name} · v{current.version} · {current.state}
          </strong>
          <p role="status">
            {current.note} {current.results.length} of {current.plan.steps.length} steps verified.
          </p>
          {active(current) && Date.now() - Date.parse(current.updated) > 60000 && (
            <p role="alert">
              No worker update for a minute. Ask the operator to check the lab worker. This run will
              reconnect automatically.
            </p>
          )}
          {((current.own && lab.role !== 'reader') || lab.role === 'owner') &&
            (active(current) ? (
              <button disabled={busy} className="link" onClick={() => change('pause')}>
                Pause pipeline
              </button>
            ) : (
              ['paused', 'blocked'].includes(current.state) && (
                <button disabled={busy} onClick={() => change('resume')}>
                  Resume pipeline
                </button>
              )
            ))}
          {current.plan.steps.map((step, i) => (
            <div key={current.id + i}>
              <StepView step={step} output={current.results[i]?.output} />
              <button
                className="link"
                disabled={busy}
                onClick={() =>
                  perform(async () => {
                    const response = await request(path + '/' + current.id + '/inputs/' + i)
                    download('step-' + (i + 1) + '.json', await response.blob())
                  })
                }
              >
                Download numeric input · Step {i + 1}
              </button>{' '}
              {lab.role !== 'reader' && (
                <CopyInput project={project} path={path} run={current} index={i} />
              )}
            </div>
          ))}
          <p>
            These models are unadjusted. Holm correction applies within each set of group
            comparisons only.
          </p>
          <details>
            <summary>Execution history · {current.author}</summary>
            <ol>
              {current.events.map((event, i) => (
                <li key={i}>
                  {new Date(event.at).toLocaleString()} · Step {event.step} · Attempt{' '}
                  {event.attempt} · {event.note}
                </li>
              ))}
            </ol>
            <button
              className="link"
              onClick={() =>
                download(
                  'run-' + current.id + '.json',
                  JSON.stringify(current, null, 2),
                  'application/json',
                )
              }
            >
              Download run record
            </button>
            {lab.role === 'owner' && ['complete', 'failed', 'unknown'].includes(current.state) && (
              <details>
                <summary>Remove project run</summary>
                <button disabled={busy} onClick={() => change('remove')}>
                  Permanently delete results and numeric inputs
                </button>
              </details>
            )}
          </details>
        </>
      )}
      {!!runs.length && (
        <details>
          <summary>Project runs · {runs.length}</summary>
          {runs.map((run) => (
            <div key={run.id}>
              <button
                className="link"
                disabled={busy || !!draft}
                onClick={() => {
                  clear()
                  select(run.id)
                }}
              >
                {run.name} · v{run.version} · {run.state} · {new Date(run.created).toLocaleString()}{' '}
                · {run.author}
              </button>
            </div>
          ))}
          <button className="link" onClick={() => reload((i) => i + 1)}>
            Refresh runs
          </button>
        </details>
      )}
    </div>
  )
}
