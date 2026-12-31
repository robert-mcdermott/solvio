// Reads one PDF from standard input and writes its words with their places as JSON.
//
// Solvio starts this file in a process of its own, because a damaged file could stop or slow the
// program that opens it. The process may read only its own code, and can't start others or use the
// network. It uses the same library as the page view in the browser, so both agree on where a word
// stands.
import dgram from 'node:dgram'
import net from 'node:net'
import { pathToFileURL } from 'node:url'

const [, , library, limit = '400'] = process.argv

const refuse = () => {
  throw Error('No network')
}
net.Socket.prototype.connect = net.Server.prototype.listen = refuse
dgram.Socket.prototype.bind = dgram.Socket.prototype.send = dgram.Socket.prototype.connect = refuse
for (const name of ['fetch', 'WebSocket', 'EventSource']) delete globalThis[name]

const say = (data) => process.stdout.write(JSON.stringify(data))
// The library writes warnings about odd fonts. Only the result belongs on standard output.
console.log = console.warn = console.info = () => {}

const round = (n) => Math.round(n * 100) / 100

async function input() {
  const parts = []
  for await (const part of process.stdin) parts.push(part)
  return new Uint8Array(Buffer.concat(parts))
}

const times = (m, n) => [
  m[0] * n[0] + m[2] * n[1],
  m[1] * n[0] + m[3] * n[1],
  m[0] * n[2] + m[2] * n[3],
  m[1] * n[2] + m[3] * n[3],
  m[0] * n[4] + m[2] * n[5] + m[4],
  m[1] * n[4] + m[3] * n[5] + m[5],
]

// The thin lines on a page. In a table they separate the headings and the rows.
function linesOf(list, OPS, start) {
  const found = []
  const kept = []
  let now = start
  list.fnArray.forEach((fn, i) => {
    const args = list.argsArray[i]
    if (fn === OPS.save) kept.push(now)
    else if (fn === OPS.restore) now = kept.pop() ?? now
    else if (fn === OPS.transform) now = times(now, args)
    else if (fn === OPS.paintFormXObjectBegin) {
      kept.push(now)
      if (args[0]) now = times(now, args[0])
    } else if (fn === OPS.paintFormXObjectEnd) now = kept.pop() ?? now
    else if (fn === OPS.constructPath && args[2] && args[0] !== OPS.endPath && found.length < 4000) {
      const [a, b, c, d] = args[2]
      const p = [now[0] * a + now[2] * b + now[4], now[1] * a + now[3] * b + now[5]]
      const q = [now[0] * c + now[2] * d + now[4], now[1] * c + now[3] * d + now[5]]
      const box = [Math.min(p[0], q[0]), Math.min(p[1], q[1]), Math.max(p[0], q[0]), Math.max(p[1], q[1])]
      const [w, h] = [box[2] - box[0], box[3] - box[1]]
      if ((h <= 1.6 && w >= 8) || (w <= 1.6 && h >= 8)) found.push(box.map(round))
    }
  })
  return found
}

// A page as its size, its pieces of text in the order of the file, and its lines. Each piece names
// its font by its place in the list of fonts.
async function readPage(page, OPS, fonts) {
  const view = page.getViewport({ scale: 1 })
  // Fonts get their real names only once the page's instructions were read.
  const list = await page.getOperatorList({ annotationMode: 0 })
  const content = await page.getTextContent({ includeMarkedContent: false })
  const styles = {}
  for (const id of new Set(content.items.map((item) => item.fontName))) {
    const font = page.commonObjs.has(id) ? page.commonObjs.get(id) : {}
    const name = String(font.name ?? '').replace(/^[A-Z]{6}\+|\+\w{1,3}$/g, '').slice(0, 80)
    if (!fonts.has(name)) fonts.set(name, fonts.size)
    styles[id] = fonts.get(name)
  }
  const [a, b, c, d, e, f] = view.transform
  const items = []
  for (const item of content.items) {
    if (!item.str) continue
    const [m0, m1, m2, m3, x, y] = item.transform
    // Where the baseline starts and which way it runs, from the top left of the upright page.
    const dx = a * m0 + c * m1
    const dy = b * m0 + d * m1
    const turn = Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 0 : 2) : dy > 0 ? 1 : 3
    const size = Math.hypot(m2, m3) || Math.hypot(m0, m1)
    items.push([
      item.str,
      round(a * x + c * y + e),
      round(b * x + d * y + f),
      round(item.width),
      round(size),
      turn,
      styles[item.fontName],
    ])
  }
  page.cleanup()
  return {
    size: [round(view.width), round(view.height)],
    items,
    lines: linesOf(list, OPS, view.transform),
  }
}

const build = (name) => pathToFileURL(library + '/legacy/build/' + name).href
const { getDocument, GlobalWorkerOptions, OPS } = await import(build('pdf.min.mjs'))
GlobalWorkerOptions.workerSrc = build('pdf.worker.min.mjs')

const task = getDocument({
  data: await input(),
  cMapUrl: library + '/cmaps/',
  cMapPacked: true,
  standardFontDataUrl: library + '/standard_fonts/',
  isEvalSupported: false,
  useSystemFonts: false,
  disableFontFace: true,
  // Without this the fonts have no names, and headings are harder to tell from text.
  fontExtraProperties: true,
  useWasm: false,
  // Pictures are never needed here, and a huge one would only cost memory.
  maxImageSize: 1,
  verbosity: 0,
})
let locked = false
task.onPassword = () => {
  locked = true
  task.destroy()
}
try {
  const file = await task.promise
  if (file.numPages > Number(limit)) {
    say({ error: 'long' })
    process.exit()
  }
  const about = (await file.getMetadata().catch(() => null)) ?? {}
  const pages = []
  const fonts = new Map()
  for (let n = 1; n <= file.numPages; n++) {
    pages.push(await readPage(await file.getPage(n), OPS, fonts))
  }
  say({
    count: file.numPages,
    title: String(about.info?.Title ?? '').slice(0, 500),
    doi: String(about.metadata?.get?.('prism:doi') ?? about.metadata?.get?.('dc:identifier') ?? '').slice(0, 200),
    fonts: [...fonts.keys()],
    pages,
  })
} catch (error) {
  say({ error: locked || error?.name === 'PasswordException' ? 'locked' : 'damaged' })
}
