import { useRef, useState } from 'react'
import { ScreeningAudit } from './ScreeningAudit'
import { auditCsv, inspectable, type Trace } from './screeningTrace'
import type { Branch } from './screeningCounts'
import { download } from './api'
import {
  flowCsv,
  flowLines,
  screeningFlow,
  type ScreeningCounts,
  type Flow,
  type Stage,
} from './screeningCounts'
import type { ReviewTable } from './reviewTable'

type Metric = Stage['main']
const boxHeight = (metric: Metric) => 50 + metric.details.length * 21
const column = 284
const rowGap = 24
const ink = '#18364a'
const muted = '#486579'
const line = '#78909c'

function Box({
  metric,
  x,
  y,
  branch = false,
  final = false,
}: {
  metric: Metric
  x: number
  y: number
  branch?: boolean
  final?: boolean
}) {
  const { label, count, details } = metric
  const color = final ? '#ffffff' : branch ? '#674627' : ink
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect
        width={column}
        height={boxHeight(metric)}
        rx="9"
        fill={final ? '#135b59' : branch ? '#fcf6ee' : '#eef5fa'}
        stroke={final ? '#135b59' : branch ? '#e7d8c3' : '#c5d8e3'}
      />
      <text x="14" y="31" fontSize="16" fontWeight="600" fill={color}>
        {label}
      </text>
      <text x={column - 14} y="32" textAnchor="end" fontSize="22" fontWeight="700" fill={color}>
        {count}
      </text>
      {details.map(([name, n], i) => (
        <g key={name} transform={`translate(0 ${51 + i * 21})`}>
          <text x={i && !branch ? 26 : 14} fontSize="13" fill={branch ? '#74512e' : muted}>
            {name}
          </text>
          <text x={column - 14} fontSize="14" textAnchor="end" fill={color}>
            {n}
          </text>
        </g>
      ))}
    </g>
  )
}

function diagramRows({ stages }: Flow) {
  let top = 83
  const boxes: { metric: Metric; x: number; y: number }[] = []
  const rows = stages.map(({ main, branches }, i) => {
    const height = boxHeight(main)
    const branchHeight = branches.reduce((n, m) => n + boxHeight(m) + 8, -8)
    const span = Math.max(height, branchHeight)
    const y = top + (span - height) / 2
    const mid = y + height / 2
    const final = i === stages.length - 1
    let offset = top + (span - branchHeight) / 2
    boxes.push({ metric: main, x: 24, y })
    const sides = branches.map((m) => {
      const start = offset
      boxes.push({ metric: m, x: 360, y: start })
      const center = start + boxHeight(m) / 2
      offset += boxHeight(m) + 8
      return (
        <g key={m.label}>
          <path
            d={`M308 ${mid} H335 V${center} H354`}
            stroke={line}
            fill="none"
            strokeWidth="1.6"
          />
          <path d={`M352 ${center - 4} l8 4 -8 4Z`} fill={line} />
          <Box x={360} y={start} metric={m} branch />
        </g>
      )
    })
    const next = top + span + rowGap
    const previous = top - rowGap
    top = next
    return (
      <g key={main.label}>
        {i > 0 && (
          <>
            <path d={`M166 ${previous} V${y - 5}`} stroke={line} strokeWidth="1.8" />
            <path d={`M161 ${y - 7} l5 7 5 -7Z`} fill={line} />
          </>
        )}
        {!final && (
          <path d={`M166 ${y + height} V${next - rowGap}`} stroke={line} strokeWidth="1.8" />
        )}
        {sides}
        <Box x={24} y={y} metric={main} final={final} />
      </g>
    )
  })
  return { rows, boxes, bottom: top - rowGap }
}

export function ScreeningFlow({
  input,
  selected,
  table,
  trace,
  report = false,
}: {
  input: ScreeningCounts
  selected: number
  table?: ReviewTable
  trace?: Trace
  report?: boolean
}) {
  const [branch, select] = useState<Branch>()
  const panel = useRef<HTMLElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const image = useRef<SVGSVGElement>(null)
  const flow = screeningFlow(input, selected, table)
  if (!flow) return <p>Screening counts could not be reconciled. Check the saved decisions.</p>
  const { rows, boxes, bottom } = diagramRows(flow)
  const targets = trace ? boxes.filter(({ metric }) => inspectable(trace, metric.id)) : []
  const active = targets.find(({ metric }) => metric.id === branch)?.metric
  const title =
    flow.screenings + ' finalized ' + (flow.screenings === 1 ? 'screening' : 'screenings')
  const height = bottom + 76
  const figure = (
    <svg
      ref={image}
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label={'Screening flow · ' + title + '. ' + flowLines(flow).join('. ')}
      viewBox={`0 0 668 ${height}`}
      width="668"
      height={height}
      fontFamily="Arial, Helvetica, sans-serif"
      style={{ display: 'block', maxWidth: '100%', height: 'auto' }}
    >
      <title>Screening flow · {title}</title>
      <rect width="668" height={height} fill="#fff" rx="12" />
      <text x="24" y="36" fontSize="22" fontWeight="700" fill={ink}>
        Screening flow
      </text>
      <text x="644" y="35" textAnchor="end" fontSize="14" fill={muted}>
        {title}
      </text>
      <text x="24" y="68" fontSize="12" fontWeight="700" letterSpacing="1.3" fill="#135b59">
        SELECTION
      </text>
      <text x="360" y="68" fontSize="12" fontWeight="700" letterSpacing="1.3" fill="#81532c">
        OUTSIDE NEXT STAGE
      </text>
      {rows}
      <text x="24" y={bottom + 30} fontSize="13" fill={muted}>
        Counts begin at project screening. Resolved decisions remain in the screened total.
      </text>
      <text x="24" y={bottom + 51} fontSize="13" fill={muted}>
        Each distinct PMID counts once. Different publications can share participants.
      </text>
    </svg>
  )
  if (report) return <div style={{ breakInside: 'avoid' }}>{figure}</div>
  return (
    <details className="screening-flow">
      <summary>
        Screening flow · {selected} of {input.included} eligible{' '}
        {input.included === 1 ? 'paper' : 'papers'} selected
      </summary>
      <div className="flow-actions">
        <button
          className="subtle"
          type="button"
          onClick={() => {
            if (image.current)
              download(
                'solvio-screening-flow.svg',
                new XMLSerializer().serializeToString(image.current),
                'image/svg+xml',
              )
          }}
        >
          Download SVG
        </button>
        <button
          className="subtle"
          type="button"
          onClick={() => download('solvio-screening-flow.csv', flowCsv(flow), 'text/csv')}
        >
          Download counts CSV
        </button>
        {trace && 'audit' in trace && (
          <button
            className="subtle"
            type="button"
            onClick={() => download('solvio-screening-audit.csv', auditCsv(trace), 'text/csv')}
          >
            Download full audit CSV
          </button>
        )}
      </div>
      {trace && (
        <p>
          {'audit' in trace
            ? 'Select any box to inspect its records. The full audit includes every screening entry and the current selection, regardless of filters.'
            : 'Select “Selected for synthesis” or a passage count to inspect saved sources. Earlier screening records stay in the project.'}
        </p>
      )}
      <div className="flow-diagram">
        <div className="flow-figure">
          {figure}
          {targets.map(({ metric, x, y }) => (
            <button
              key={metric.id}
              className="flow-target"
              type="button"
              style={{
                left: (x / 668) * 100 + '%',
                top: (y / height) * 100 + '%',
                width: (column / 668) * 100 + '%',
                height: (boxHeight(metric) / height) * 100 + '%',
              }}
              aria-label={'Inspect ' + metric.label + ' · ' + metric.count}
              aria-expanded={branch === metric.id}
              onClick={(event) => {
                trigger.current = event.currentTarget
                select(metric.id)
                requestAnimationFrame(() => {
                  panel.current?.focus({ preventScroll: true })
                  panel.current?.scrollIntoView({ block: 'nearest' })
                })
              }}
            />
          ))}
        </div>
      </div>
      {trace && active && (
        <ScreeningAudit
          panelRef={panel}
          key={active.id}
          metric={active}
          trace={trace}
          table={table}
          close={() => {
            select(undefined)
            trigger.current?.focus()
          }}
        />
      )}
    </details>
  )
}
