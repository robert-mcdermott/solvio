import { download } from './api'

// Serialize only the chart. Remove selection markers, hit targets and tooltips
// so the file does not carry sample identifiers or depend on workspace styles.
export function savePlot(
  source: SVGSVGElement | null,
  filename: string,
  title: string,
  notes: string[],
  synthetic: boolean,
) {
  if (!source) return
  const svg = source.cloneNode(true) as SVGSVGElement
  svg.querySelectorAll('title, [data-inspector]').forEach((node) => node.remove())
  const palette: Record<string, string> = {
    currentColor: '#172e36',
    'var(--strong-accent)': '#006d74',
    'var(--muted)': '#76809e',
    'var(--warning)': '#b74713',
  }
  for (const attr of ['stroke', 'fill']) {
    svg.querySelectorAll('[' + attr + ']').forEach((el) => {
      const color = el.getAttribute(attr)!
      if (Object.hasOwn(palette, color)) el.setAttribute(attr, palette[color])
    })
  }
  const box = source.viewBox.baseVal
  const width = box.width < 350 ? 85 : 175
  const height = box.height + 32 + notes.length * 16
  svg.setAttribute('viewBox', [box.x, -30, box.width, height].join(' '))
  svg.setAttribute('width', width + 'mm')
  svg.setAttribute('height', ((width * height) / box.width).toFixed(2) + 'mm')
  svg.setAttribute('font-family', 'Arial, Helvetica, sans-serif')
  svg.setAttribute('fill', palette.currentColor)
  svg.setAttribute('role', 'img')
  const ns = 'http://www.w3.org/2000/svg'
  const paper = document.createElementNS(ns, 'rect')
  paper.setAttribute('x', String(box.x))
  paper.setAttribute('y', '-30')
  paper.setAttribute('width', String(box.width))
  paper.setAttribute('height', String(height))
  paper.setAttribute('fill', 'white')
  svg.prepend(paper)
  const heading = synthetic ? title + ' · SYNTHETIC EXAMPLE' : title
  svg.setAttribute('aria-label', heading)
  for (const [i, line] of [heading, ...notes].entries()) {
    const text = document.createElementNS(ns, 'text')
    text.setAttribute('x', String(box.x + 10))
    text.setAttribute('y', String(i ? box.height + 16 * i - 4 : -10))
    text.setAttribute('font-size', i || width === 85 ? '11' : '14')
    if (!i) text.setAttribute('font-weight', 'bold')
    text.textContent = line
    svg.append(text)
  }
  download(filename + '.svg', new XMLSerializer().serializeToString(svg), 'image/svg+xml')
}
