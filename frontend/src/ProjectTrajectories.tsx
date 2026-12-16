import { MeasurementMethods } from './MeasurementMethods'
import { useEffect, useRef, useState } from 'react'
import {
  api,
  download,
  measurementSummary,
  type MeasurementSpec,
  type MeasurementResult,
} from './api'
import { TrajectoryFigure } from './PairedFigure'
import { pairCounts, type PairedData } from './measurementData'
import type { Dataset } from './dataset'
import type { Run } from './bootstrap'
import { reviewBrowser, runBrowser, type Runtime } from './browserBootstrap'
import template from '../../deploy/analysis/bootstrap.py?raw'
import { hash } from './visits'
import './python-draft.css'

declare const __BROWSER_PYTHON__: Runtime

async function loadPairs(spec: MeasurementSpec, supplied?: PairedData) {
  const data =
    supplied ?? (await api<PairedData>('projects/' + spec.project + '/artifacts/' + spec.artifact))
  const p = spec.paired!
  if (
    !data.pairs ||
    p.digest !== data.pairDigest ||
    p.baseline !== data.baseline ||
    p.followup !== data.followup ||
    spec.unit !== data.unit
  )
    throw Error()
  const counts = pairCounts(data.pairs)
  if (
    counts.included !== spec.included ||
    counts.missingBaseline !== p.missingBaseline ||
    counts.missingFollowup !== p.missingFollowup ||
    counts.missingBoth !== p.missingBoth
  )
    throw Error()
  return data
}

async function preview(data: PairedData, signal: AbortSignal, progress: (message: string) => void) {
  const rows = data.pairs.map((p) => (Array.isArray(p) ? p.map(String) : ['', '']))
  const table: Dataset = {
    name: 'paired.csv',
    columns: [data.baseline, data.followup],
    rows,
    delimiter: ',',
    sha256: await hash(JSON.stringify(rows)),
  }
  const plan = { operation: 'paired_change', x: 'c1', y: 'c2', missing: 'common' } as const
  const runtime = __BROWSER_PYTHON__
  const review = await reviewBrowser(table, plan, data.unit, 42, template, runtime)
  const verified = await runBrowser({
    review,
    table,
    plan,
    unit: data.unit,
    seed: 42,
    template,
    runtime,
    progress,
    signal,
  })
  return { output: verified.run.output, profile: verified.run.profile }
}

export function ProjectTrajectories({
  spec,
  result,
  input,
}: {
  input?: PairedData
  spec: MeasurementSpec
  result?: MeasurementResult
}) {
  const [requested, setRequested] = useState(false)
  const [display, setDisplay] = useState<{
    data: PairedData
    output: Run['output']
    preview?: Pick<Run, 'output' | 'profile'>
  }>()
  const [status, progress] = useState('')
  const [failed, fail] = useState(false)
  const svg = useRef<SVGSVGElement>(null)
  useEffect(() => {
    if (!result && !requested) return
    const controller = new AbortController()
    const { signal } = controller
    const update = (message: string) => {
      if (!signal.aborted) progress(message)
    }
    async function load() {
      fail(false)
      update('Checking saved pairs…')
      let data: PairedData | undefined
      try {
        data = await loadPairs(spec, input)
        signal.throwIfAborted()
        if (result) setDisplay({ data, output: result })
        else {
          const calculation = await preview(data, signal, update)
          if (!signal.aborted)
            setDisplay({ data, output: calculation.output, preview: calculation })
        }
      } catch (e) {
        if (signal.aborted) return
        fail(true)
        update(
          data
            ? (e as Error).message
            : 'The paired input changed or is no longer accessible. Trajectories are unavailable.',
        )
      }
    }
    void load()
    return () => controller.abort()
  }, [spec, result, requested, input])
  if (!display) {
    if (!result && !requested)
      return (
        <div>
          <button className="subtle" onClick={() => setRequested(true)}>
            Calculate in browser
          </button>
          <p>
            Preview trajectories and a confidence interval with Pyodide. This temporary result
            cannot be used for verified comparisons.
          </p>
        </div>
      )
    return <p role={failed ? 'alert' : 'status'}>{status}</p>
  }
  const { data, output } = display
  const pairs = data.pairs.flatMap((p, i) =>
    Array.isArray(p) ? [{ row: i + 1, before: p[0], after: p[1], change: p[1] - p[0] }] : [],
  )
  const missing = {
    missingBaseline: 'Baseline only',
    missingFollowup: 'Follow-up only',
    missingBoth: 'Both visits',
  }
  return (
    <>
      {!result && (
        <>
          <strong>Browser preview · Temporary</strong>
          <p>{measurementSummary(spec, output, false)}</p>
          {display.preview && <MeasurementMethods spec={spec} execution={display.preview} />}
        </>
      )}
      <TrajectoryFigure
        participantNumbers={!!input}
        pairs={pairs}
        before={data.baseline}
        after={data.followup}
        unit={data.unit}
        output={output}
        svg={svg}
      />
      {output.excluded > 0 && (
        <details>
          <summary>Missing visits by {input ? 'participant number' : 'data row'}</summary>
          {Object.entries(missing).map(([key, label]) => (
            <p key={key}>
              {label} missing ·{' '}
              {data.pairs.flatMap((p, i) => (p === key ? [i + 1] : [])).join(', ') || 'None'}
            </p>
          ))}
        </details>
      )}
      <button
        className="subtle"
        onClick={() =>
          download(
            'paired-change-v' + spec.version + '.svg',
            new XMLSerializer().serializeToString(svg.current!),
            'image/svg+xml',
          )
        }
      >
        Save trajectories SVG
      </button>
      <small>
        {' '}
        Includes individual measurements by {input ? 'participant number' : 'row number'}. The
        interval describes the mean change across participants.
      </small>
    </>
  )
}
