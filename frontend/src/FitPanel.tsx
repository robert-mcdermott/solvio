import { BringToChat } from './ChatResult'
import { snapshot, isSample } from './resultSummary'
import { useState, useRef, useEffect, useMemo } from 'react'
import { Modal } from './Dialogs'
import type { Runtime } from './browserBootstrap'
import { download } from './api'
import type { Dataset } from './dataset'
import { index, type Field } from './dataPlans'
import { fit, PlotTools, type FigureProps } from './PlotTools'
import { diagnosticsCsv, methods, prepareFit, runFit, type FitResult, type FitPlan } from './fit'
import './fit.css'

declare const __BROWSER_PYTHON__: Runtime
const runtime = __BROWSER_PYTHON__

export type FitDraft = { plan: FitPlan; source: string; question: string }

export function FitPanel({
  table,
  fields,
  draft,
  close,
  accept,
}: {
  table: Dataset
  fields: Field[]
  draft: FitDraft
  close: () => void
  accept: (fit: FitResult, source: string) => void
}) {
  const [plan, setPlan] = useState(draft.plan)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const preview = useMemo(() => {
    try {
      return { review: prepareFit(table, plan) }
    } catch (e) {
      return { problem: (e as Error).message }
    }
  }, [table, plan])
  const { review, problem } = preview
  const numeric = fields.filter((f) => f.kind === 'number')
  function change(patch: Partial<FitPlan>) {
    setError('')
    setPlan({ ...plan, ...patch })
  }
  async function approve() {
    if (!review || busy) return
    const abort = new AbortController()
    controller.current = abort
    setBusy(true)
    setError('')
    try {
      const result = await runFit(review, runtime, abort.signal)
      if (!abort.signal.aborted)
        accept(
          result,
          draft.source + (JSON.stringify(draft.plan) === JSON.stringify(plan) ? '' : ' · edited'),
        )
    } catch (e) {
      if (!abort.signal.aborted) {
        setError((e as Error).message)
        setBusy(false)
      }
    }
  }
  return (
    <Modal title="Review Python fit" close={close}>
      <div className="data-analysis fit-review">
        <p>
          {draft.source} · {draft.question}
        </p>
        <p>
          Fit one straight line. Verify the axes and scales. No adjustment for other variables or
          repeated observations.
        </p>
        <fieldset disabled={busy}>
          {(['x', 'y'] as const).map((axis) => {
            const scale = axis === 'x' ? 'xScale' : 'yScale'
            return (
              <div className="fit-fields" key={axis}>
                <label>
                  {axis === 'x' ? 'X · Predictor' : 'Y · Response'}
                  <select value={plan[axis]} onChange={(e) => change({ [axis]: e.target.value })}>
                    <option value="">Choose column</option>
                    {numeric.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {axis.toUpperCase()} scale
                  <select value={plan[scale]} onChange={(e) => change({ [scale]: e.target.value })}>
                    <option value="linear">Linear</option>
                    <option value="log10">Log10</option>
                  </select>
                </label>
              </div>
            )
          })}
          <label>
            Method
            <select
              value={plan.operation}
              onChange={(e) => change({ operation: e.target.value as FitPlan['operation'] })}
            >
              <option value="ols">Ordinary least squares</option>
              <option value="theil_sen">Theil–Sen · robust median slope</option>
            </select>
          </label>
          <label>
            Missing values
            <select
              value={plan.missing}
              onChange={(e) => change({ missing: e.target.value as FitPlan['missing'] })}
            >
              <option value="blank">Blanks only</option>
              <option value="common">Blanks, NA, N/A, NULL</option>
            </select>
          </label>
        </fieldset>
        {problem && <p role="status">{problem}</p>}
        {review && (
          <>
            <p>
              <strong>
                {review.points.length} complete pairs · {table.rows.length - review.points.length}{' '}
                excluded
              </strong>
              <br />
              {plan.operation === 'ols'
                ? 'Minimize squared residuals. Extreme values can strongly affect the line.'
                : 'Median of slopes between pairs with distinct X. Intercept is the median of Y − slope × X.'}
            </p>
            <details>
              <summary>Review the Python program</summary>
              <pre>{review.source}</pre>
            </details>
            <p>
              Only complete numeric pairs go to Python {runtime.python} in this tab. The runtime
              downloads on demand ({Math.ceil(runtime.bytes / 1e6)} MB). This result stays in
              session history until you leave.
            </p>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="fit-actions">
          <button className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={busy || !review} onClick={approve}>
            {busy ? 'Running in browser…' : 'Approve and run fit'}
          </button>
        </div>
      </div>
    </Modal>
  )
}

const fmt = (v: number) => String(Number(v.toPrecision(5)))

function axis(values: number[], start: number, end: number) {
  const min = Math.min(...values),
    max = Math.max(...values)
  const span = max === min ? Math.abs(min) || 1 : max - min
  const low = min === max ? min - span / 2 : min
  const offset = Math.abs(low) > span * 100 ? low : 0
  const ticks = [low, low + span / 2, low + span]
  const labels = ticks.map((v) => String(Number((v - offset).toPrecision(3))))
  return {
    at: (v: number) => start + (end - start) * ((v - low) / span),
    ticks: Array.from(new Set(ticks)),
    label: (v: number) => labels[ticks.indexOf(v)],
    suffix: offset ? ' · offset ' + offset : '',
    min,
    max,
  }
}

export function FitView({
  result,
  table,
  figure,
  onFigure,
  revise,
}: FigureProps & { result: FitResult; table: Dataset; revise: () => void }) {
  const [focus, setFocus] = useState<number>()
  const ref = useRef<SVGSVGElement>(null)
  const { diagnostics: points, plan, slope, intercept, rmse, excluded } = result
  const label = (key: string, scale: string) =>
    scale === 'linear' ? table.columns[index(key)] : 'log10(' + table.columns[index(key)] + ')'
  const xl = label(plan.x, plan.xScale),
    yl = label(plan.y, plan.yScale)
  const name = methods[plan.operation]
  const w = (figure.width * 72) / 25.4
  const compact = figure.width === 85
  const font = compact ? 7 : 9
  const left = compact ? 55 : 78,
    right = w - (compact ? 24 : 34)
  const top = 24,
    bottom = compact ? 142 : 188,
    base = bottom + 34,
    end = base + (compact ? 52 : 80),
    h = end + 39
  const color = figure.palette === 'mono' ? '#384048' : '#087d78'
  const ink = '#20353b'
  const x = axis(
    points.map((p) => p.x),
    left,
    right,
  )
  const y = axis(
    points.flatMap((p) => [p.y, p.fitted]),
    bottom,
    top,
  )
  const bound = Math.max(...points.map((p) => Math.abs(p.residual)))
  const r = axis([-bound, bound], end, base)
  const a = points.find((p) => p.x === x.min)!,
    b = points.find((p) => p.x === x.max)!
  const current = focus === undefined ? undefined : points[focus]
  function inspect(e: React.KeyboardEvent) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault()
      const step = e.key === 'ArrowLeft' ? -1 : 1
      setFocus(((focus ?? (step > 0 ? -1 : 0)) + step + points.length) % points.length)
    }
  }
  return (
    <section className="fit-view">
      <h3>
        {name} · {yl} vs {xl}
      </h3>
      <BringToChat
        build={() =>
          snapshot(
            name,
            'Fitted slope',
            [{ label: 'Slope', value: slope }],
            [
              yl + ' vs ' + xl,
              points.length + ' pairs · ' + (table.rows.length - points.length) + ' excluded',
              'Intercept ' + intercept + ' · RMSE ' + rmse,
            ],
            isSample(table),
          )
        }
      />
      <dl className="summary-stats">
        {[
          ['Pairs', points.length],
          ['Slope', fmt(slope)],
          ['Intercept', fmt(intercept)],
          ['RMSE', fmt(rmse)],
        ].map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <div
        className="box-proof"
        role="group"
        aria-label="Line and residual plots. Use arrow keys to inspect data rows."
        tabIndex={0}
        onKeyDown={inspect}
        onBlur={() => setFocus(undefined)}
        onPointerLeave={() => setFocus(undefined)}
      >
        <svg
          ref={ref}
          xmlns="http://www.w3.org/2000/svg"
          role="img"
          aria-label={name + ' fit and residuals'}
          width={figure.width + 'mm'}
          height={(h * 25.4) / 72 + 'mm'}
          viewBox={'0 0 ' + w + ' ' + h}
          fontFamily="Arial, sans-serif"
          fontSize={font}
          fill={ink}
        >
          <title>
            {name} fit of {yl} against {xl} and residuals · n = {points.length}
          </title>
          <rect width={w} height={h} fill="white" />
          {[y, r].map((scale, i) => (
            <g key={i}>
              <text x={left} y={i ? base - 11 : top - 11} fontWeight="bold">
                {fit(
                  i ? 'Residuals · observed − fitted' : yl,
                  right - left - scale.suffix.length * font * 0.6,
                  font,
                )}
                {scale.suffix}
              </text>
              {scale.ticks.map((v, j) => (
                <g key={j}>
                  <line
                    x1={left - 5}
                    x2={right + 5}
                    y1={scale.at(v)}
                    y2={scale.at(v)}
                    stroke="#dce3e4"
                    strokeWidth=".6"
                  />
                  <text x={left - 9} y={scale.at(v) + font * 0.34} textAnchor="end">
                    {scale.label(v)}
                  </text>
                </g>
              ))}
            </g>
          ))}
          {x.ticks.map((v, j) => (
            <text key={j} x={x.at(v)} y={end + 13} textAnchor="middle">
              {x.label(v)}
            </text>
          ))}
          <text x={(left + right) / 2} y={end + 28} textAnchor="middle" fontWeight="bold">
            {fit(xl, right - left - x.suffix.length * font * 0.6, font)}
            {x.suffix}
          </text>
          <line
            x1={left}
            x2={right}
            y1={r.at(0)}
            y2={r.at(0)}
            stroke={ink}
            strokeDasharray="3 2"
            strokeWidth=".85"
          />
          <line
            x1={left}
            x2={right}
            y1={y.at(a.fitted)}
            y2={y.at(b.fitted)}
            stroke={ink}
            strokeWidth="1.3"
          />
          {points.map((p, i) => (
            <g
              key={p.row}
              fill={color}
              fillOpacity=".62"
              onPointerEnter={() => setFocus(i)}
              onClick={() => setFocus(i)}
            >
              <circle cx={x.at(p.x)} cy={y.at(p.y)} r={compact ? 1.75 : 2.5} />
              <circle cx={x.at(p.x)} cy={r.at(p.residual)} r={compact ? 1.75 : 2.5} />
            </g>
          ))}
          {current && (
            <g className="fit-cursor" fill="none" stroke="none" pointerEvents="none">
              <line
                x1={x.at(current.x)}
                x2={x.at(current.x)}
                y1={y.at(current.y)}
                y2={r.at(current.residual)}
                strokeDasharray="2 2"
              />
              <circle cx={x.at(current.x)} cy={y.at(current.y)} r={4} />
              <circle cx={x.at(current.x)} cy={r.at(current.residual)} r={4} />
            </g>
          )}
        </svg>
      </div>
      <p role="status" className="chart-instructions">
        {current
          ? 'Row ' +
            current.row +
            ' · X ' +
            fmt(current.x) +
            ' · Y ' +
            fmt(current.y) +
            ' · Fitted ' +
            fmt(current.fitted) +
            ' · Residual ' +
            fmt(current.residual)
          : 'Hover over a point or use the left and right arrow keys to inspect a row in both panels.'}
      </p>
      <PlotTools figure={figure} onFigure={onFigure} svgRef={ref} filename="solvio-fit" />
      <p>
        Root mean squared error uses all {points.length} complete pairs on the displayed scales.
        This descriptive fit does not establish causation or account for repeated observations.
      </p>
      <details>
        <summary>{table.rows.length - points.length} excluded · missing values</summary>
        <p>
          X only · {excluded.missingXOnly.join(', ') || 'None'}
          <br />Y only · {excluded.missingYOnly.join(', ') || 'None'}
          <br />
          Both · {excluded.missingBoth.join(', ') || 'None'}
        </p>
      </details>
      <div className="fit-actions">
        <button className="subtle" onClick={revise}>
          Revise fit
        </button>
        <button
          className="subtle"
          onClick={() => download('solvio-diagnostics.csv', diagnosticsCsv(result), 'text/csv')}
        >
          Diagnostics CSV
        </button>
      </div>
      <details>
        <summary>Reproduce in Python</summary>
        <p>
          Python {result.runtime.python} · Pyodide {result.runtime.version}. The input contains
          complete measurement pairs in original units. Keep these files private.
        </p>
        <pre>uv run --no-project solvio-fit.py &lt; pairs.json</pre>
        <div className="fit-actions">
          <button className="subtle" onClick={() => download('solvio-fit.py', result.source)}>
            Python script
          </button>
          <button
            className="subtle"
            onClick={() => download('pairs.json', result.input, 'application/json')}
          >
            Input JSON
          </button>
        </div>
        <p>
          Script SHA-256 · {result.programHash}
          <br />
          Input SHA-256 · {result.inputHash}
        </p>
        <pre>{result.source}</pre>
      </details>
    </section>
  )
}
