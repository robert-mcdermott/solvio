import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, Download, FlaskConical } from 'lucide-react'
import { download, request } from './api'
import { Modal } from './Dialogs'
import { displayNumber } from './boxPlot'
import { PlotSettings } from './PlotTools'
import { ScatterFigure } from './ScatterView'
import { hash, participantPlot, projectVisits, type Profile, type VisitArtifact } from './visits'
import type { Dataset } from './dataset'
import type { Correlation } from './correlation'
import type { FigureProps } from './PlotTools'
import './visit-pilot.css'

type Props = { table: Dataset; data: Correlation }
const path = 'analysis/visits'

export function VisitReview({
  table,
  data,
  close,
  accept,
}: Props & { close: () => void; accept: (artifact: VisitArtifact) => void }) {
  const choices = table.columns
    .map((name, i) => ({ name, i }))
    .filter(({ i }) => ![data.report.column.position, data.report.yColumn.position].includes(i + 1))
  const [id, select] = useState(
    choices.find(({ name }) => /^(participant|subject|person)([ _-]?id)?$/i.test(name))?.i ?? -1,
  )
  const [profile, setProfile] = useState<Profile>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const abort = useRef<AbortController | null>(null)
  useEffect(() => {
    const ctl = new AbortController()
    abort.current = ctl
    request(path, 'GET', undefined, ctl.signal)
      .then((r) => r.json())
      .then(async (p: Profile) => {
        if ((await hash(p.code)) !== p.script) throw Error('Script check failed.')
        if (!ctl.signal.aborted) setProfile(p)
      })
      .catch((e) => {
        if (!ctl.signal.aborted) setError(e.message)
      })
    return () => ctl.abort()
  }, [])
  const input = useMemo(() => {
    try {
      return projectVisits(table, data, id)
    } catch (e) {
      return (e as Error).message
    }
  }, [table, data, id])
  async function run() {
    if (!profile || typeof input === 'string' || busy) return
    const signal = abort.current!.signal
    setBusy(true)
    setError('')
    try {
      const sha256 = await hash(input.data)
      const response = await request(
        path,
        'POST',
        { profile: profile.profile, sha256, data: input.data },
        signal,
      )
      const output = await response.json()
      participantPlot(data, output, input.visits)
      if (!signal.aborted)
        accept({ profile, id, sha256, output, timestamp: new Date().toISOString() })
    } catch (e) {
      if (!signal.aborted) {
        setError((e as Error).message)
        setBusy(false)
      }
    }
  }
  return (
    <Modal title="Review repeated visits" close={close}>
      <div className="data-analysis visit-review">
        <p>
          Compare all complete visits with one mean point per participant. Check that each ID refers
          to one person across visits. Use only public or synthetic data.
        </p>
        <label>
          Participant ID
          <select
            value={id}
            disabled={busy}
            onChange={(e) => {
              select(Number(e.target.value))
              if (profile) setError('')
            }}
          >
            <option value={-1}>Choose a column</option>
            {choices.map(({ i, name }) => (
              <option key={i} value={i}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {typeof input === 'string' ? (
          <p role="status">{input}</p>
        ) : (
          <>
            <p>
              <strong>
                {data.points.length} visits · {input.visits.length} participants ·{' '}
                {data.report.missing} excluded rows
              </strong>
            </p>
            <p>
              Run sends a temporary participant number, {data.report.column.name} and{' '}
              {data.report.yColumn.name} for each complete pair to the local Solvio server and its
              Podman runner. Original IDs, file name and column names stay here. No model receives
              this request.
            </p>
            <details>
              <summary>Inspect the numeric rows to send</summary>
              <pre>{input.data}</pre>
            </details>
          </>
        )}
        {profile ? (
          <>
            <p className="analysis-local">
              <FlaskConical size={17} />
              Rootless Podman · Python {profile.python} · SciPy {profile.libraries.scipy}
            </p>
            <small>One CPU · 512 MiB · 20 seconds · No network · Temporary storage</small>
            <details open>
              <summary>Python script</summary>
              <pre>{profile.code}</pre>
            </details>
            <details>
              <summary>Image, libraries and execution limits</summary>
              <pre>{JSON.stringify({ ...profile, code: undefined }, null, 2)}</pre>
            </details>
          </>
        ) : (
          !error && <p role="status">Checking local runner…</p>
        )}
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <div className="analysis-actions">
          <button className="link" onClick={close}>
            {busy ? 'Cancel run' : 'Back'}
          </button>
          <button
            className="primary"
            onClick={run}
            disabled={typeof input === 'string' || !profile || busy}
          >
            {busy ? 'Running in Podman…' : 'Run in Podman'}
            <ArrowRight size={16} />
          </button>
        </div>
      </div>
    </Modal>
  )
}

export function VisitComparison({
  table,
  data,
  artifact,
  figure,
  onFigure,
}: Props & { artifact: VisitArtifact } & FigureProps) {
  const { output, id, profile } = artifact
  const { visits } = useMemo(() => projectVisits(table, data, id), [table, data, id])
  const means = useMemo(() => participantPlot(data, output, visits), [data, output, visits])
  const [selected, choose] = useState<number[]>([])
  const selectedIDs = useMemo(() => new Set(selected), [selected])
  const selectedRows = selected.flatMap((i) => visits[i - 1])
  const rows = useRef<HTMLDivElement>(null)
  const r = data.report
  const reverse = (r.pearson ?? 0) * (means.report.pearson ?? 0) < 0
  function save() {
    const manifest = {
      version: 'solvio-visits-1',
      profile,
      timestamp: artifact.timestamp,
      projectionSha256: artifact.sha256,
      output,
      figure,
      source: r.input,
      participantColumn: id + 1,
      x: r.column,
      y: r.yColumn,
      missingRule: r.missingRule,
      excluded: data.excluded,
    }
    download('solvio-visits.json', JSON.stringify(manifest, null, 2) + '\n', 'application/json')
  }
  return (
    <section className="visit-comparison">
      <div className="data-review-heading">
        <h3>How repeated visits affect correlation</h3>
        <small>Python · SciPy {profile.libraries.scipy}</small>
      </div>
      <p>
        {reverse && <strong>Pearson’s r changes sign. </strong>}Across {r.observed} visits,{' '}
        <span className="visit-stat">r = {displayNumber(r.pearson)}</span>. Across {visits.length}{' '}
        participant means,{' '}
        <span className="visit-stat">r = {displayNumber(means.report.pearson)}</span>. {r.missing}{' '}
        {r.missing === 1 ? 'row excluded for a missing pair' : 'rows excluded for missing pairs'}.
      </p>
      <div className="visit-charts">
        {[data, means].map((plot, i) => (
          <div key={i}>
            <strong>{i ? 'Participant means' : 'Pooled visits'}</strong>
            <ScatterFigure
              data={plot}
              domain={data.points}
              exportLabel={i ? 'Means SVG' : 'Visits SVG'}
              filename={i ? 'solvio-participant-means' : 'solvio-pooled-visits'}
              figure={figure}
              onFigure={onFigure}
              selection={
                selected.length
                  ? { label: 'Linked points', rows: i ? selected : selectedRows }
                  : undefined
              }
              inspect={({ rows }) => {
                const hits = new Set(rows)
                choose(
                  i
                    ? rows
                    : visits.flatMap((group, k) => (group.some((n) => hits.has(n)) ? [k + 1] : [])),
                )
              }}
              showRows={() => rows.current?.focus()}
            />
            {plot.report.reason && <small>{plot.report.reason}</small>}
          </div>
        ))}
      </div>
      <div className="plot-tools visit-settings">
        <PlotSettings figure={figure} onFigure={onFigure} />
      </div>
      <p>
        Both panels use the same scales. Select a point to highlight that participant’s visits and
        mean. Display choices apply to both figures.
      </p>
      <div tabIndex={-1} ref={rows}>
        {selected.length > 0 && (
          <button className="link" onClick={() => choose([])}>
            Clear selection
          </button>
        )}
        <div className="table-wrap" tabIndex={0}>
          <table aria-label="Participant means and source rows">
            <thead>
              <tr>
                <th>Number</th>
                <th>Visits</th>
                <th>Mean X</th>
                <th>Mean Y</th>
                <th>Data rows</th>
              </tr>
            </thead>
            <tbody>
              {output.means
                .filter(([who]) => !selected.length || selectedIDs.has(who))
                .map(([who, n, x, y]) => (
                  <tr key={who}>
                    <th>{who}</th>
                    <td>{n}</td>
                    <td>{displayNumber(x)}</td>
                    <td>{displayNumber(y)}</td>
                    <td>{visits[who - 1].join(', ')}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>
      <p>
        The pooled plot counts each complete visit once. The second plot groups by{' '}
        {table.columns[id]} and averages both measurements across the same visits. Neither estimate
        measures within-person change.{' '}
        {visits.length === 2 && 'Two nonconstant points always give a perfect correlation.'}
      </p>
      <small>
        The run record contains derived values, column names, excluded row numbers, settings and
        script. SVGs reveal plotted values. Keep the original file for reproduction.
      </small>
      <div className="analysis-actions">
        <button className="subtle" onClick={() => download('visits.py', profile.code)}>
          <Download size={15} />
          Python script
        </button>
        <button className="subtle" onClick={save}>
          <Download size={15} />
          Run record
        </button>
      </div>
    </section>
  )
}
