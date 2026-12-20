import { negLog, xLimit, yLimit, columns, rows, type Overview } from './volcanoOverview'
import { useMemo, useState } from 'react'
import { direction, type ExpressionReport, type Gene, type Filters } from './expression'
const colors = { Lower: '#315fa4', Higher: '#ad3d2d', Other: '#91a4b4' }
const left = 71,
  top = 75,
  right = 627,
  bottom = 375
export const pLabel = (x: number) =>
  x === 0 ? '0*' : x < 0.001 ? x.toExponential(2) : String(+x.toPrecision(4))
export const effectLabel = (v: number) =>
  v !== 0 && (Math.abs(v) < 0.001 || Math.abs(v) >= 1000) ? v.toExponential(2) : v.toFixed(3)
export const titleFor = ({
  plan,
}: {
  plan: Pick<ExpressionReport['plan'], 'contrast' | 'baseline'>
}) => plan.contrast + ' vs ' + plan.baseline
type Mark = Pick<Gene, 'row' | 'name' | 'effect' | 'adjusted' | 'p'>
type Props<G extends Mark> = {
  report: {
    overview?: Overview
    plan: Pick<ExpressionReport['plan'], 'contrast' | 'baseline' | 'correction'>
    synthetic: boolean
    genes: G[]
  }
  filters: Filters
  selected: G
  pick?: (g: G) => void
}
export function VolcanoPlot<G extends Mark>({ report, filters, selected, pick }: Props<G>) {
  const [hover, inspect] = useState<G>()
  const [cell, setCell] = useState<number>()
  const bin = cell === undefined ? undefined : report.overview?.bins.find(([id]) => id === cell)
  const { genes, plan, overview } = report
  const geom = useMemo(() => {
    const extent = overview?.extent ?? xLimit(genes)
    const ceiling = yLimit(genes[0].adjusted, filters.alpha)
    const x = (v: number) => left + ((1 + v / extent) * (right - left)) / 2
    const y = (v: number) => bottom - ((bottom - top) * v) / ceiling
    const paths = { Other: '', Lower: '', Higher: '' }
    const points = genes.map((g) => {
      const kind = direction(g, filters)
      const u = x(g.effect),
        v = y(negLog(g.adjusted))
      // Batched round line caps keep even transcriptome-scale plots to three paths.
      paths[kind] += 'M' + u.toFixed(2) + ' ' + v.toFixed(2) + 'h0.01'
      return { g, u, v }
    })
    return { x, y, paths, points, extent, ceiling }
  }, [genes, filters, overview])
  const { x, y, paths, points, extent, ceiling } = geom
  const density = useMemo(() => {
    if (!overview) return []
    const width = (right - left) / columns,
      height = (bottom - top) / rows
    const layers = new Map<string, string>()
    for (const [cell, other, lower, higher] of overview.bins) {
      const total = other + lower + higher
      const x = left + (cell % columns) * width
      let y = bottom - Math.floor(cell / columns) * height
      for (const [i, n] of [other, lower, higher].entries()) {
        if (!n) continue
        const h = (height * n) / total
        const key = i + '-' + Math.min(5, Math.floor(Math.log2(total)))
        layers.set(
          key,
          (layers.get(key) ?? '') +
            'M' +
            x.toFixed(2) +
            ' ' +
            y.toFixed(2) +
            'h' +
            width.toFixed(2) +
            'v-' +
            h.toFixed(3) +
            'h-' +
            width.toFixed(2) +
            'Z',
        )
        y -= h
      }
    }
    return [...layers]
  }, [overview])
  const tested = overview?.tested ?? genes.length
  const focus = hover ?? selected
  const annotations = [
    focus,
    ...genes.slice(0, 8).filter((g) => g !== focus && direction(g, filters) !== 'Other'),
  ]
  const boxes: { x: number; y: number; width: number }[] = []
  const label = titleFor(report)
  function nearest(e: React.PointerEvent<SVGSVGElement> | React.MouseEvent<SVGSVGElement>) {
    const matrix = e.currentTarget.getScreenCTM()
    if (!matrix) return
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse())
    let best = 144,
      target: G | undefined
    for (const { g, u, v } of points) {
      if (Math.abs(p.x - u) > 12 || Math.abs(p.y - v) > 12) continue
      const d = (p.x - u) ** 2 + (p.y - v) ** 2
      if (d < best) {
        target = g
        best = d
      }
    }
    if (overview && e.type === 'pointermove') {
      const col = Math.floor((columns * (p.x - left)) / (right - left))
      const row = Math.floor((rows * (bottom - p.y)) / (bottom - top))
      setCell(
        !target && col >= 0 && col < columns && row >= 0 && row < rows
          ? row * columns + col
          : undefined,
      )
    }
    return target
  }
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="155mm"
      height="110mm"
      viewBox="0 0 650 460"
      role="img"
      aria-label={'Volcano plot · ' + label}
      fontFamily="Arial, sans-serif"
      fill="#1e3a49"
      fontSize="13"
      onPointerMove={pick ? (e) => inspect(nearest(e)) : undefined}
      onPointerLeave={
        pick
          ? () => {
              inspect(undefined)
              setCell(undefined)
            }
          : undefined
      }
      onClick={
        pick
          ? (e) => {
              const g = nearest(e)
              if (g) pick(g)
            }
          : undefined
      }
      style={pick ? { cursor: hover ? 'pointer' : 'crosshair' } : undefined}
    >
      <title>{label + ' · ' + tested + ' features tested'}</title>
      <desc>
        {
          'Select a gene in the linked table. Horizontal axis is log2 fold change. Vertical axis is negative log10 adjusted p-value.'
        }
      </desc>
      <rect width="650" height="460" fill="white" />
      <text x="20" y="23" letterSpacing="1.4" fontSize="11.5" fill="#086e68" fontWeight="bold">
        {report.synthetic ? 'SYNTHETIC EXAMPLE  /  ' : ''}DIFFERENTIAL EXPRESSION
      </text>
      <text x="20" y="51" fontWeight="bold" fontSize={Math.min(21, 590 / label.length)}>
        {label}
      </text>
      {overview && (
        <text x={20} y={67} fontSize={11}>
          {bin
            ? 'Binned tests in cell · ' +
              bin[1] +
              ' other · ' +
              bin[2] +
              ' lower · ' +
              bin[3] +
              ' higher'
            : genes.length +
              ' exact points · Remaining tests binned · Darker cells indicate more tests'}
        </text>
      )}
      {[0, 1, 2, 3, 4].map((i) => {
        const v = (ceiling * i) / 4,
          u = extent * (i / 2 - 1)
        return (
          <g key={i}>
            <path
              d={'M' + left + ' ' + y(v) + 'H' + right + 'M' + x(u) + ' ' + top + 'V' + bottom}
              stroke="#e2e9ed"
              fill="none"
            />
            <text x={left - 11} y={y(v) + 4} textAnchor="end">
              {v}
            </text>
            <text x={x(u)} y={bottom + 20} textAnchor="middle">
              {Math.abs(u) >= 1000 ? u.toExponential(1) : u}
            </text>
          </g>
        )
      })}
      <path d={'M' + left + ' ' + top + 'V' + bottom + 'H' + right} stroke="#879ea9" fill="none" />
      <text transform="translate(17 225) rotate(-90)" textAnchor="middle">
        {'−log₁₀ (' + plan.correction + ' adjusted p)'}
      </text>
      <text x="350" y="418" textAnchor="middle">
        log₂ fold change
      </text>
      <g stroke="#799397" strokeDasharray="5 4">
        {filters.minimum <= extent &&
          [-1, 1].map((s) => (
            <line
              key={s}
              x1={x(s * filters.minimum)}
              x2={x(s * filters.minimum)}
              y1={top}
              y2={bottom}
            />
          ))}
        <line x1={left} x2={right} y1={y(negLog(filters.alpha))} y2={y(negLog(filters.alpha))} />
      </g>
      {density.map(([key, path]) => (
        <path
          key={key}
          d={path}
          opacity={0.26 + Number(key[2]) * 0.13}
          fill={[colors.Other, colors.Lower, colors.Higher][Number(key[0])]}
        />
      ))}
      {(['Other', 'Lower', 'Higher'] as const).map((k, i) => (
        <g key={k}>
          <path
            d={paths[k]}
            strokeLinecap="round"
            strokeWidth={k === 'Other' ? 4.5 : 6.5}
            stroke={colors[k]}
            opacity={k === 'Other' ? 0.72 : 0.94}
            fill="none"
          />
          <circle cx={28 + i * 83} cy={441} r="4" fill={colors[k]} />
          <text x={38 + i * 83} y="445">
            {k}
          </text>
        </g>
      ))}
      <text x={right} y={445} fontSize="12" textAnchor="end">
        {tested +
          ' tests · ' +
          plan.correction +
          ' ≤ ' +
          filters.alpha +
          ' · |log₂ FC| ≥ ' +
          filters.minimum}
      </text>
      {annotations.map((g, i) => {
        const u = x(g.effect),
          v = y(negLog(g.adjusted))
        const name =
          Array.from(g.name).length > 20 ? Array.from(g.name).slice(0, 19).join('') + '…' : g.name
        const w = Array.from(name).length * 8.6 + 14
        const a = Math.max(left, Math.min(right - w, u < 345 ? u + 8 : u - w - 8))
        const b = Math.min(bottom - 20, Math.max(top - 11, v - 25))
        if (
          i &&
          (boxes.length >= 5 ||
            boxes.some((r) => a < r.x + r.width + 6 && a + w + 6 > r.x && Math.abs(b - r.y) < 23))
        )
          return null
        boxes.push({ x: a, y: b, width: w })
        return (
          <g key={g.row} pointerEvents="none">
            {!i && <circle cx={u} cy={v} r="6" stroke="#152e3c" strokeWidth="1.7" fill="none" />}
            <rect x={a} y={b} width={w} height="19" fill={i ? '#ffffffec' : '#193b4b'} rx="4" />
            <text
              x={a + w / 2}
              y={b + 14}
              fontSize="12"
              fontWeight="bold"
              textAnchor="middle"
              fill={i ? '#264556' : 'white'}
            >
              {name}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export function SampleProfile({ groups }: { groups: { values: number[]; name: string }[] }) {
  const values = groups.flatMap((g) => g.values)
  const min = Math.min(...values),
    max = Math.max(...values)
  const x = (v: number) => 18 + 224 * ((v - min) / (max - min || 1))
  return (
    <svg
      viewBox="0 0 260 148"
      role="img"
      aria-label="Individual normalized log2 expression measurements and means"
      fontSize="11"
      fill="currentColor"
    >
      {groups.map(({ name, values }, i) => {
        const mean = values.reduce((a, b) => a + b, 0) / values.length
        return (
          <g key={i} transform={'translate(0 ' + i * 53 + ')'}>
            <text x="10" y="17" fontWeight="bold">
              {Array.from(name).slice(0, 21).join('') + ' · n=' + values.length}
            </text>
            <text x="250" y="17" textAnchor="end">
              {effectLabel(mean)}
            </text>
            <path d="M18 36H242" stroke="currentColor" opacity=".16" />
            {values.map((v, j) => (
              <circle
                key={j}
                cx={x(v)}
                cy={36 + ((j % 3) - 1) * 5}
                r="4.2"
                fill={i ? '#cb6749' : '#457fc4'}
              >
                <title>{name + ' · ' + v}</title>
              </circle>
            ))}
            <line x1={x(mean)} x2={x(mean)} y1={25} y2={47} stroke="currentColor" strokeWidth="2" />
          </g>
        )
      })}
      <text x="12" y="122">
        {+min.toPrecision(3)}
      </text>
      <text x="248" y="122" textAnchor="end">
        {+max.toPrecision(3)}
      </text>
      <text x="130" y="139" textAnchor="middle">
        Normalized log₂ · bars mark means
      </text>
    </svg>
  )
}
