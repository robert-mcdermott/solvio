import type { RefObject } from 'react'
import { Download } from 'lucide-react'
import { download } from './api'
import type { FigureSettings } from './replay'

export type FigureProps = { figure: FigureSettings; onFigure: (figure: FigureSettings) => void }

// Fit long labels in the proof. The accompanying table and SVG description retain full labels.
export function fit(text: string, points: number, fontSize: number) {
  let result = ''
  let remaining = points / fontSize
  for (const ch of text) {
    remaining -= /[a-z0-9 .,()]/.test(ch) ? 0.62 : 1
    if (remaining < 1) return result + '…'
    result += ch
  }
  return result
}

export function PlotTools({
  figure,
  onFigure,
  svgRef: ref,
  filename,
  exportLabel,
}: FigureProps & {
  svgRef: RefObject<SVGSVGElement | null>
  filename: string
  exportLabel?: string
}) {
  const mm = figure.width
  function save() {
    if (!ref.current) return
    const svg = new XMLSerializer().serializeToString(ref.current)
    // A UTF-8 cell may contain control characters forbidden by XML 1.0.
    download(
      filename + '-' + mm + 'mm.svg',
      svg.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/gu, '�'),
      'image/svg+xml',
    )
  }

  return (
    <div className="plot-tools">
      {!exportLabel && <PlotSettings figure={figure} onFigure={onFigure} />}
      <button className="subtle" onClick={save}>
        <Download aria-hidden="true" />
        {exportLabel ?? 'Figure SVG'}
      </button>
    </div>
  )
}

export function PlotSettings({ figure, onFigure }: FigureProps) {
  const mm = figure.width
  const mono = figure.palette === 'mono'
  return (
    <>
      {' '}
      <label>
        Print width
        <select
          value={mm}
          onChange={(e) => onFigure({ ...figure, width: e.target.value === '85' ? 85 : 175 })}
        >
          <option value="85">85 mm</option>
          <option value="175">175 mm</option>
        </select>
      </label>
      <label>
        Palette
        <select
          value={mono ? 'mono' : 'teal'}
          onChange={(e) =>
            onFigure({ ...figure, palette: e.target.value === 'mono' ? 'mono' : 'teal' })
          }
        >
          <option value="teal">Teal</option>
          <option value="mono">Monochrome</option>
        </select>
      </label>
    </>
  )
}
