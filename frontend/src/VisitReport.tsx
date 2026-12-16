import { useEffect, useMemo, useRef, useState } from 'react'
import { api, download, type MeasurementSpec, type MeasurementResult } from './api'
import { ProjectTrajectories } from './ProjectTrajectories'
import {
  contrast,
  coverageSummary,
  sameSchedule,
  type LongitudinalData,
  type Coverage,
} from './longitudinal'
import { fit } from './PlotTools'
import './visit-report.css'

const fmt = (value: number | null) => (value === null ? '—' : String(Number(value.toPrecision(4))))
const pct = (n: number, total: number) => Number(((100 * n) / total).toFixed(1)) + '%'

function VisitChart({ data, coverage }: { data: LongitudinalData; coverage: Coverage }) {
  const [change, setChange] = useState(false)
  const [focus, setFocus] = useState<number>()
  const svg = useRef<SVGSVGElement>(null)
  const { days, endpoint, tolerance } = data.schedule
  const rows = useMemo(
    () =>
      data.tracks.map((track) =>
        track.map((cell) => {
          const baseline = track[0]?.score
          if (cell?.score == null || (change && baseline == null)) return null
          return change ? cell.score - baseline! : cell.score
        }),
      ),
    [data, change],
  )
  const values = rows.flat().filter((n) => n !== null)
  const low = Math.min(...values),
    high = Math.max(...values)
  const step = 554 / (days.length - 1)
  const x = (i: number) => 80 + i * step
  const y = (v: number) => (low === high ? 162 : 262 - 200 * ((v - low) / (high - low)))
  const ticks =
    low === high ? [low] : Array.from({ length: 5 }, (_, i) => low + ((high - low) * i) / 4)
  const offset = new Set(ticks.map(fmt)).size < ticks.length ? low : 0
  const base = coverage.visits[0].observed
  function participant(i: number, active = false) {
    const row = rows[i]
    const color = active ? '#b45218' : '#33728e'
    return (
      <g
        key={i}
        data-track={active ? undefined : i + 1}
        stroke={color}
        fill={color}
        pointerEvents={active ? 'none' : undefined}
        opacity={
          active
            ? 1
            : focus !== undefined
              ? 0.15
              : Math.max(0.09, Math.min(0.48, 2 / Math.sqrt(rows.length)))
        }
        onPointerEnter={() => setFocus(i)}
        onClick={() => setFocus(i)}
      >
        {row.map((v, j) => {
          if (v === null) return null
          const prev = row[j - 1]
          return (
            <g key={j}>
              {prev != null && (
                <line
                  x1={x(j - 1)}
                  y1={y(prev)}
                  x2={x(j)}
                  y2={y(v)}
                  strokeWidth={active ? 3 : 1.5}
                />
              )}
              <circle cx={x(j)} cy={y(v)} r={active ? 5 : 3} stroke="white" />
            </g>
          )
        })}
      </g>
    )
  }
  return (
    <>
      <div className="visit-fields">
        <label>
          View
          <select
            value={change ? 'delta' : 'scores'}
            onChange={(e) => setChange(e.target.value === 'delta')}
          >
            <option value="scores">Observed scores</option>
            <option value="delta">Change from baseline</option>
          </select>
        </label>
        <label>
          Inspect participant
          <select
            value={focus ?? ''}
            onChange={(e) => setFocus(e.target.value === '' ? undefined : Number(e.target.value))}
          >
            <option value="">All participants</option>
            {rows.map((_, i) => (
              <option key={i} value={i}>
                Participant {i + 1}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div
        className="visit-scroll"
        tabIndex={0}
        role="group"
        aria-label="Longitudinal trajectories. Arrow keys inspect participants. Escape clears the selection."
        onKeyDown={(e) => {
          if (e.key === 'Escape') setFocus(undefined)
          if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return
          e.preventDefault()
          const next = e.key === 'ArrowRight' ? (focus ?? -1) + 1 : (focus ?? 0) - 1
          setFocus((next + rows.length) % rows.length)
        }}
      >
        <svg
          ref={svg}
          viewBox="0 0 708 356"
          xmlns="http://www.w3.org/2000/svg"
          role="img"
          aria-label="Individual trajectories across scheduled visits"
          fontFamily="Arial, sans-serif"
          fontSize="12"
          fill="#233c49"
        >
          <title>
            {endpoint} ({data.unit}) · {change ? 'Change from baseline' : 'Observed scores'} ·{' '}
            {rows.length} participants
          </title>
          <rect width="708" height="356" fill="white" />
          <text x="18" y="24" fontWeight="bold" fontSize="15">
            {fit(endpoint, 240, 15)} · {change ? 'Change from baseline' : 'Observed scores'} (
            {fit(data.unit, 90, 15)})
          </text>
          <text x="690" y="24" textAnchor="end">
            {focus === undefined ? rows.length + ' participants' : 'Participant ' + (focus + 1)}
          </text>
          <text x="18" y="44">
            Scheduled visits · ±{tolerance} days{offset !== 0 ? ' · Axis offset ' + offset : ''}
          </text>
          <text x="690" y="44" textAnchor="end" fill="#076b5f">
            ◆ {change ? 'Mean paired change' : 'Visit mean'}
          </text>
          {ticks.map((t, i) => (
            <g key={i}>
              <line x1="72" x2="653" y1={y(t)} y2={y(t)} stroke="#d9e5e9" />
              <text x="66" y={y(t) + 4} textAnchor="end">
                {fmt(t - offset)}
              </text>
            </g>
          ))}
          {change && (
            <line x1="72" x2="653" y1={y(0)} y2={y(0)} stroke="#698391" strokeDasharray="4 3" />
          )}
          {rows.map((_, i) => participant(i))}
          {focus !== undefined && participant(focus, true)}
          {coverage.visits.map((v, i) => {
            const mean = change ? v.change : v.mean
            const width = (52 * v.retained) / base
            return (
              <g key={i} textAnchor="middle" pointerEvents="none">
                {mean !== null && (
                  <path
                    d="M0 -7 L7 0 L0 7 L-7 0Z"
                    transform={'translate(' + x(i) + ',' + y(mean) + ')'}
                    fill="#076b5f"
                    stroke="white"
                    strokeWidth="1.4"
                  />
                )}
                <text x={x(i)} y="284" fontWeight="bold">
                  D{v.day}
                </text>
                <rect x={x(i) - 26} y="294" width="52" height="6" rx="3" fill="#e3eeec" />
                <rect x={x(i) - 26} y="294" width={width} height="6" rx="3" fill="#087e78" />
                <text x={x(i)} y="317">
                  {v.retained}/{base}
                </text>
              </g>
            )
          })}
          <text x="354" y="341" textAnchor="middle">
            Baseline participants with a score at each visit · Gaps indicate missing measurements
          </text>
        </svg>
      </div>
      <p role="status">
        {focus === undefined
          ? 'Hover over a trajectory or use the arrow keys. Visit spacing is categorical.'
          : 'Participant ' +
            (focus + 1) +
            ' · ' +
            data.tracks[focus]
              .map((cell, i) =>
                !cell
                  ? 'Day ' + days[i] + ' absent'
                  : 'Day ' +
                    cell.day +
                    ' ' +
                    (cell.score === null
                      ? 'missing'
                      : rows[focus][i] === null
                        ? 'no baseline'
                        : fmt(rows[focus][i])),
              )
              .join(' · ')}
      </p>
      <button
        className="subtle"
        onClick={() =>
          download(
            'visit-trajectories.svg',
            new XMLSerializer().serializeToString(svg.current!),
            'image/svg+xml',
          )
        }
      >
        Save visit SVG
      </button>
      <small>
        {' '}
        Includes individual trajectories. Numbers follow first appearance in the source table.
      </small>
    </>
  )
}

export function VisitReport({
  spec,
  coverage,
  result,
  current,
  draft,
}: {
  spec: MeasurementSpec
  coverage: Coverage
  result?: MeasurementResult
  current: boolean
  draft?: (s: string) => void
}) {
  const [requested, request] = useState(false)
  const [data, setData] = useState<LongitudinalData>()
  const [failed, fail] = useState(false)
  const load = requested || current || !!result
  const digest = spec.paired?.digest
  useEffect(() => {
    if (!load) {
      setData(undefined)
      return
    }
    fail(false)
    let live = true
    api<LongitudinalData>('projects/' + spec.project + '/artifacts/' + spec.artifact)
      .then((d) => {
        if (
          d.pairDigest !== digest ||
          !sameSchedule(d.schedule, coverage.schedule) ||
          d.tracks.length !== coverage.participants ||
          d.unit !== spec.unit
        )
          throw Error()
        if (live) setData(d)
      })
      .catch(() => {
        if (live) {
          setData(undefined)
          fail(true)
        }
      })
    return () => {
      live = false
    }
  }, [spec.project, spec.artifact, spec.unit, digest, coverage, load])
  const input = useMemo(
    () =>
      data && {
        baseline: 'Day 0',
        followup: 'Day ' + data.schedule.target,
        unit: data.unit,
        confirmed: true,
        pairs: contrast(data),
        pairDigest: data.pairDigest,
      },
    [data],
  )
  const c = coverage,
    base = c.visits[0].observed
  return (
    <section className="visit-report" aria-label="Longitudinal visit report">
      <h4>Visit coverage · {c.participants} participants</h4>
      <p>
        {c.complete} complete across all visits · {c.intermittent} with an internal gap ·{' '}
        {c.trailing} missing at the end after an observed score · {c.unobserved} without any score.
        Patterns may overlap. {c.outside} rows fell outside the ±{c.schedule.tolerance} day windows.
      </p>
      {data && input ? (
        <VisitChart data={data} coverage={c} />
      ) : failed ? (
        <p role="alert">
          The saved input is no longer accessible or has changed. The coverage summary remains
          available.
        </p>
      ) : load ? (
        <p>Loading trajectories…</p>
      ) : (
        <button className="subtle" onClick={() => request(true)}>
          Show trajectories
        </button>
      )}
      <div className="visit-scroll">
        <table>
          <caption>Coverage and change by scheduled day · {spec.unit}</caption>
          <thead>
            <tr>
              {[
                'Day',
                'Scored',
                'No record',
                'Blank score',
                'Baseline retained',
                'Mean',
                'Mean change',
              ].map((h) => (
                <th key={h} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {c.visits.map((v) => (
              <tr key={v.day}>
                <th scope="row">{v.day}</th>
                <td>
                  {v.observed}/{c.participants}
                </td>
                <td>{v.absent}</td>
                <td>{v.missingScore}</td>
                <td>
                  {v.retained}/{base} ({pct(v.retained, base)})
                </td>
                <td>{fmt(v.mean)}</td>
                <td>{v.day ? fmt(v.change) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Retention counts baseline participants with a score in each window. Mean change uses these
        same pairs. A gap does not establish withdrawal. No scores are imputed.
      </p>
      <button
        className="subtle"
        onClick={() =>
          download(
            'visit-coverage.json',
            JSON.stringify({ unit: spec.unit, version: spec.version, digest, coverage }, null, 2),
            'application/json',
          )
        }
      >
        Coverage JSON
      </button>
      {draft && (
        <button
          className="subtle"
          onClick={() =>
            draft(
              coverageSummary(c, spec.unit) +
                '\n\nHow could missing assessments affect interpretation?',
            )
          }
        >
          Draft coverage follow-up
        </button>
      )}
      {input && (result || current) && (
        <details open={!result}>
          <summary>Day {c.schedule.target} change from baseline</summary>
          <ProjectTrajectories input={input} spec={spec} result={result} />
        </details>
      )}
    </section>
  )
}
