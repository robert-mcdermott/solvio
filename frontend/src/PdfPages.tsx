import { useEffect, useRef, useState } from 'react'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import { ZoomIn, ZoomOut } from 'lucide-react'
import { request } from './api'
import './pdf-pages.css'

export type PageMark = {
  page: number
  // In points from the top left of the page.
  left: number
  top: number
  right: number
  bottom: number
  now: boolean
}
type Size = { width: number; height: number }

const SIZES = [1, 1.35, 1.8, 2.5]
// Browsers refuse to draw on a canvas with more pixels than this.
const MOST_PIXELS = 16_000_000

function Page({ pdf, number, size, width, near, marks }: {
  pdf: PDFDocumentProxy
  number: number
  size: Size
  // In pixels of the page, or 0 before the panel was measured.
  width: number
  // Pages far from the visible ones give their memory back.
  near: boolean
  marks: PageMark[]
}) {
  const sheet = useRef<HTMLDivElement>(null)
  const [failed, fail] = useState(false)
  useEffect(() => {
    const place = sheet.current
    if (!near || !width || !place) return
    let task: RenderTask | undefined
    let live = true
    async function draw() {
      const page = await pdf.getPage(number)
      if (!live) return
      const sharp = Math.min(
        (width / size.width) * (window.devicePixelRatio || 1),
        Math.sqrt(MOST_PIXELS / (size.width * size.height)),
      )
      const viewport = page.getViewport({ scale: sharp })
      const canvas = document.createElement('canvas')
      canvas.width = Math.floor(viewport.width)
      canvas.height = Math.floor(viewport.height)
      task = page.render({ canvas, viewport })
      await task.promise
      // The decoded pictures of a scan are large, and only this drawing needed them.
      page.cleanup()
      // The old picture stays until the new one is complete.
      if (live) place!.replaceChildren(canvas)
    }
    fail(false)
    draw().catch(() => live && fail(true))
    return () => {
      live = false
      task?.cancel()
    }
  }, [pdf, number, near, width])
  useEffect(() => {
    if (!near) sheet.current?.replaceChildren()
  }, [near])
  return (
    <div
      className="pdf-page"
      data-page={number}
      role="img"
      aria-label={'Page ' + number}
      style={{ width: width || '100%', aspectRatio: size.width + ' / ' + size.height }}
    >
      <div ref={sheet} />
      {failed && <p className="fine">This page can’t be shown. Download the PDF to see it.</p>}
      {marks.map((mark, i) => (
        <span
          key={i}
          className="pdf-mark"
          data-now={mark.now || undefined}
          style={{
            left: (mark.left / size.width) * 100 + '%',
            top: (mark.top / size.height) * 100 + '%',
            width: ((mark.right - mark.left) / size.width) * 100 + '%',
            height: ((mark.bottom - mark.top) / size.height) * 100 + '%',
          }}
        />
      ))}
    </div>
  )
}

/** The original pages of a PDF in Files. */
export function PdfPages({ version, marks = [], focus }: {
  version: string
  marks?: PageMark[]
  // Changes when a passage should come into view. Nothing while the pages are hidden.
  focus?: unknown
}) {
  const box = useRef<HTMLDivElement>(null)
  const [file, setFile] = useState<{ pdf: PDFDocumentProxy; sizes: Size[] }>()
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [zoom, setZoom] = useState(0)
  const [space, setSpace] = useState(0)
  const [near, setNear] = useState<ReadonlySet<number>>(new Set())
  const [page, setPage] = useState(1)

  useEffect(() => {
    let live = true
    let close = () => {}
    setFile(undefined)
    setProblem('')
    async function open() {
      const [{ openPdf }, answer] = await Promise.all([
        import('./pdf'),
        request('files/versions/' + version + '?view=1'),
      ])
      const data = await answer.arrayBuffer()
      if (!live) return
      const task = openPdf(data)
      close = () => void task.destroy()
      const pdf = await task.promise
      // Every page gets its place first, so that nothing moves while the pages are drawn.
      const sizes = await Promise.all(
        Array.from({ length: pdf.numPages }, async (_, i) => {
          const { width, height } = (await pdf.getPage(i + 1)).getViewport({ scale: 1 })
          return { width, height }
        }),
      )
      if (live) setFile({ pdf, sizes })
    }
    open().catch((e) => {
      if (!live) return
      const status = e instanceof Error && 'status' in e ? e.status : 0
      setProblem(
        status === 404
          ? 'This file was removed, or your access to it ended.'
          : status
            ? (e as Error).message
            : 'The pages of this PDF can’t be shown here. You can still download it.',
      )
    })
    return () => {
      live = false
      close()
    }
  }, [version, attempt])

  useEffect(() => {
    const element = box.current
    if (!element || !file) return
    const measure = new ResizeObserver(() => {
      const style = getComputedStyle(element)
      const inner = element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
      // The panel is hidden while the text is shown.
      if (inner > 0) setSpace(Math.floor(inner))
    })
    measure.observe(element)
    const watch = new IntersectionObserver(
      (entries) =>
        setNear((old) => {
          const next = new Set(old)
          for (const entry of entries) {
            const n = Number((entry.target as HTMLElement).dataset.page)
            if (entry.isIntersecting) next.add(n)
            else next.delete(n)
          }
          return next
        }),
      { root: element, rootMargin: '900px 0px' },
    )
    element.querySelectorAll('.pdf-page').forEach((p) => watch.observe(p))
    return () => {
      measure.disconnect()
      watch.disconnect()
    }
  }, [file])

  useEffect(() => {
    const element = box.current
    const mark = element?.querySelector<HTMLElement>('[data-now]')
    if (!element || !mark || !space || !focus) return
    const at = mark.getBoundingClientRect()
    const frame = element.getBoundingClientRect()
    element.scrollTo({
      top: element.scrollTop + at.top - frame.top - frame.height / 3,
      left: element.scrollLeft + at.left - frame.left - 24,
    })
  }, [file, focus, space > 0])

  function follow() {
    const element = box.current
    if (!element) return
    const middle = element.scrollTop + element.clientHeight / 2
    const pages = [...element.querySelectorAll<HTMLElement>('.pdf-page')]
    const index = pages.findIndex((p) => p.offsetTop + p.offsetHeight > middle)
    setPage(index < 0 ? pages.length : index + 1)
  }
  function resize(by: number) {
    const element = box.current
    const part = element ? element.scrollTop / element.scrollHeight : 0
    setZoom(zoom + by)
    requestAnimationFrame(() => {
      if (element) element.scrollTop = part * element.scrollHeight
    })
  }
  if (problem)
    return (
      <p className="pdf-problem" role="alert">
        {problem}{' '}
        <button type="button" className="link" onClick={() => setAttempt(attempt + 1)}>
          Try again
        </button>
      </p>
    )
  if (!file)
    return (
      <p className="pdf-problem" role="status">
        Opening the pages…
      </p>
    )
  return (
    <div className="pdf-view">
      <div className="pdf-bar">
        <span>
          Page {page} of {file.sizes.length}
        </span>
        <button type="button" className="icon" title="Smaller" disabled={!zoom} onClick={() => resize(-1)}>
          <ZoomOut />
        </button>
        <button
          type="button"
          className="icon"
          title="Larger"
          disabled={zoom === SIZES.length - 1}
          onClick={() => resize(1)}
        >
          <ZoomIn />
        </button>
      </div>
      <div
        ref={box}
        className="pdf-pages"
        tabIndex={0}
        role="region"
        aria-label="Pages of the PDF"
        onScroll={follow}
      >
        {file.sizes.map((size, i) => (
          <Page
            key={i}
            pdf={file.pdf}
            number={i + 1}
            size={size}
            width={Math.floor(space * SIZES[zoom])}
            near={near.has(i + 1)}
            marks={marks.filter((m) => m.page === i + 1)}
          />
        ))}
      </div>
    </div>
  )
}
