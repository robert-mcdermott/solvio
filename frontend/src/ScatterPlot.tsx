import { useRef, useState, useMemo } from 'react'
import { Download, RotateCcw, Rotate3D } from 'lucide-react'
import { download } from './api'
import { camera, normalize, type Point } from './xyz'

const home = { yaw: 35, pitch: 24 }
const axes = ['X', 'Y', 'Z']
const ticks = [-1, -0.5, 0, 0.5, 1]
const palette = [
  '#35478d',
  '#345fa2',
  '#247997',
  '#138b8a',
  '#119e80',
  '#49ad70',
  '#8cb952',
  '#d4bd41',
  '#eea128',
]
const format = (v: number) => Number(v.toPrecision(4)).toString()
const clamp = (v: number) => Math.max(-80, Math.min(80, v))
export default function ScatterPlot({ points, seed }: { points: Point[]; seed: number }) {
  const svg = useRef<SVGSVGElement>(null)
  const drag = useRef<{ x: number; y: number; yaw: number; pitch: number; id: number } | null>(null)
  const [view, setView] = useState(home)
  const [color, setColor] = useState(2)
  const [hover, setHover] = useState<number>()
  const { ranges, positions } = useMemo(() => normalize(points), [points])
  const project = useMemo(() => camera(view.yaw, view.pitch), [view])
  const sorted = useMemo(
    () => positions.map((p, i) => ({ ...project(p), i })).sort((a, b) => a.depth - b.depth),
    [positions, project],
  )
  const line = (p: Point, q: Point, accent = false) => {
    const a = project(p),
      b = project(q)
    return (
      <line
        x1={a.x}
        y1={a.y}
        x2={b.x}
        y2={b.y}
        stroke={accent ? '#7a969d' : '#d7e3e5'}
        style={{ strokeWidth: accent ? 1.6 : 1 }}
      />
    )
  }
  const xSide = Math.sin((view.yaw * Math.PI) / 180) >= 0 ? -1 : 1
  const ySide = Math.cos((view.yaw * Math.PI) / 180) >= 0 ? -1 : 1
  const base = view.pitch >= 0 ? -1 : 1
  const labelPositions: Point[] = [
    [0, 1.28 * ySide, 1.15 * base],
    [1.28 * xSide, 0, 1.15 * base],
    [1.15 * xSide, -1.15 * ySide, 0],
  ]
  function save() {
    const image = svg.current!.cloneNode(true) as SVGSVGElement
    image.setAttribute('width', '900')
    image.setAttribute('height', '660')
    image.removeAttribute('tabindex')
    image.setAttribute(
      'aria-label',
      points.length + ' synthetic XYZ points, colored by ' + axes[color],
    )
    download('solvio-xyz.svg', new XMLSerializer().serializeToString(image), 'image/svg+xml')
  }
  return (
    <div className="xyz-chart">
      <div className="xyz-bar">
        <label>
          Color by{' '}
          <select value={color} onChange={(e) => setColor(Number(e.target.value))}>
            {axes.map((axis, i) => (
              <option key={axis} value={i}>
                {axis}
              </option>
            ))}
          </select>
        </label>
        <button onClick={() => setView(home)}>
          <RotateCcw size={15} />
          Reset view
        </button>
        <button onClick={save}>
          <Download size={15} />
          SVG
        </button>
      </div>
      <svg
        ref={svg}
        viewBox="0 0 600 440"
        role="img"
        aria-label={
          '3D scatter of ' +
          points.length +
          ' synthetic points. Use arrow keys to rotate and Home to reset.'
        }
        tabIndex={0}
        fontFamily="Arial, sans-serif"
        fill="#234450"
        textAnchor="middle"
        onKeyDown={(e) => {
          const { yaw, pitch } = view
          if (e.key === 'Home') setView(home)
          else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight')
            setView({ pitch, yaw: yaw + (e.key === 'ArrowRight' ? 10 : -10) })
          else if (e.key === 'ArrowUp' || e.key === 'ArrowDown')
            setView({ yaw, pitch: clamp(pitch + (e.key === 'ArrowUp' ? 5 : -5)) })
          else return
          e.preventDefault()
        }}
        onPointerDown={(e) => {
          if (!e.isPrimary || e.button !== 0) return
          drag.current = { x: e.clientX, y: e.clientY, ...view, id: e.pointerId }
          e.currentTarget.setPointerCapture(e.pointerId)
          setHover(undefined)
        }}
        onPointerMove={(e) => {
          const d = drag.current
          if (d && d.id === e.pointerId)
            setView({
              yaw: d.yaw + (e.clientX - d.x) * 0.55,
              pitch: clamp(d.pitch - (e.clientY - d.y) * 0.45),
            })
        }}
        onLostPointerCapture={() => {
          drag.current = null
        }}
        onPointerLeave={() => setHover(undefined)}
      >
        <title>
          {points.length} synthetic XYZ points · Seed {seed}
        </title>
        <rect width="600" height="440" fill="white" />
        <text x="18" y="24" textAnchor="start" fontSize="14" fontWeight="bold">
          {points.length.toLocaleString()} synthetic points
        </text>
        <text x="582" y="24" textAnchor="end" fontSize="13">
          Seed {seed}
        </text>
        {ticks.map((v) => (
          <g key={v}>
            {line([-1, v, base], [1, v, base])}
            {line([v, -1, base], [v, 1, base])}
            {line([-xSide, v, -1], [-xSide, v, 1])}
            {line([v, -ySide, -1], [v, -ySide, 1])}
            {line([-1, -ySide, v], [1, -ySide, v])}
            {line([-xSide, -1, v], [-xSide, 1, v])}
          </g>
        ))}
        {line([-1, ySide, base], [1, ySide, base], true)}
        {line([xSide, -1, base], [xSide, 1, base], true)}
        {line([xSide, -ySide, -1], [xSide, -ySide, 1], true)}
        {sorted.map(({ x, y, i }) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={hover === i ? 6 : 3.85}
            fill={palette[Math.round((positions[i][color] + 1) * 4)]}
            fillOpacity="0.9"
            stroke={hover === i ? '#122e3a' : 'white'}
            style={{ strokeWidth: 0.65 }}
            onPointerEnter={() => {
              if (!drag.current) setHover(i)
            }}
            onPointerLeave={() => setHover(undefined)}
          />
        ))}
        {labelPositions.map((p, i) => {
          const { x, y } = project(p)
          const end: Point = [0, 0, 0]
          end[i] = 1
          const delta = project(end)
          const angle = (Math.atan2(delta.y - 217, delta.x - 300) * 180) / Math.PI
          return (
            <g key={i}>
              <text
                x={x}
                y={y}
                fontSize="16"
                fontWeight="bold"
                stroke="white"
                paintOrder="stroke"
                style={{ strokeWidth: 4 }}
              >
                {axes[i]}
              </text>
              <path
                d="M 10 0 H 21 M 17 -4 L 21 0 L 17 4"
                transform={`translate(${x} ${y - 5}) rotate(${angle})`}
                fill="none"
                stroke="#234450"
                strokeWidth="1.8"
              />
            </g>
          )
        })}
        {ranges.map(({ min, max }, i) => (
          <text key={i} x={100 + 200 * i} y={428} fontSize="13" fill="#405d68">
            {axes[i]} {format(min)} to {format(max)}
          </text>
        ))}
        <g transform="translate(25 175)" fontSize="12" textAnchor="start">
          <text fontWeight="bold" y="-25">
            {axes[color]}
          </text>
          <text y="-7">{format(ranges[color].max)}</text>
          {palette.map((fill, i) => (
            <rect key={i} y={(8 - i) * 11} width="13" height="11.3" fill={fill} />
          ))}
          <text y="115">{format(ranges[color].min)}</text>
        </g>
      </svg>
      <div className="xyz-tip">
        {hover === undefined ? (
          <>
            <Rotate3D size={17} /> Drag or use arrow keys to rotate · Hover to inspect
          </>
        ) : (
          <>
            #{hover + 1}{' '}
            {points[hover].map((v, i) => (
              <span key={i}>
                {axes[i]} {format(v)}
              </span>
            ))}
          </>
        )}
      </div>
    </div>
  )
}
