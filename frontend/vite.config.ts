import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// Keep the worker, interpreter and fixed script together under one immutable URL.
// They must never enter the client import graph or be prefetched on page load.
function browserPython(): Plugin {
  const read = (path: string) => readFileSync(new URL(path, import.meta.url))
  const files = new Map<string, Buffer>()
  for (const name of [
    'pyodide.mjs',
    'pyodide.asm.mjs',
    'pyodide.asm.wasm',
    'pyodide-lock.json',
    'python_stdlib.zip',
  ])
    files.set(name, read('./node_modules/pyodide/' + name))
  for (const name of ['worker.mjs', 'contract.mjs', 'fit-worker.mjs', 'fit-program.mjs'])
    files.set(name, read('./browser-python/' + name))
  files.set('workflow-worker.mjs', read('./browser-python/workflow-worker.mjs'))
  files.set('workflow.py', read('./browser-python/workflow.py'))
  files.set('workflow_compare.py', read('./browser-python/workflow_compare.py'))
  files.set('bootstrap.py', read('../deploy/analysis/bootstrap.py'))
  const hash = (bytes: Buffer) => createHash('sha256').update(bytes).digest('hex')
  const manifest = Buffer.from(
    JSON.stringify(Object.fromEntries([...files].map(([name, data]) => [name, hash(data)]))),
  )
  const digest = hash(manifest)
  const folder = 'assets/python-' + digest + '/'
  const version = JSON.parse(read('./node_modules/pyodide/package.json').toString()).version
  const python = JSON.parse(files.get('pyodide-lock.json')!.toString()).info.python
  const bytes = [...files.values()].reduce((n, data) => n + data.length, 0)
  return {
    name: 'solvio-browser-python',
    config: () => ({
      define: { __BROWSER_PYTHON__: JSON.stringify({ digest, version, python, bytes }) },
    }),
    generateBundle() {
      for (const [name, source] of files)
        this.emitFile({ type: 'asset', fileName: folder + name, source })
      this.emitFile({ type: 'asset', fileName: folder + 'manifest.json', source: manifest })
    },
    configureServer(server) {
      server.middlewares.use('/' + folder, (req, res) => {
        const name = req.url?.slice(1).split('?')[0] ?? ''
        const data = files.get(name)
        if (!data) {
          res.statusCode = 404
          res.end()
          return
        }
        res.setHeader(
          'Content-Type',
          name.endsWith('.mjs')
            ? 'text/javascript'
            : name.endsWith('.wasm')
              ? 'application/wasm'
              : 'application/octet-stream',
        )
        res.end(data)
      })
    },
  }
}

// The fonts, character maps, colors and decoders that some PDFs need, and the reader that the server
// runs. The page view fetches a file only when a PDF asks for it.
function pdfFiles(): Plugin {
  const root = new URL('./node_modules/pdfjs-dist/', import.meta.url)
  const { version } = JSON.parse(readFileSync(new URL('package.json', root), 'utf8'))
  const folder = 'assets/pdf-' + version + '/'
  const names = ['cmaps', 'iccs', 'standard_fonts', 'wasm'].flatMap((part) =>
    readdirSync(new URL(part, root)).map((name) => part + '/' + name),
  )
  const read = (name: string) => readFileSync(new URL(name, root))
  return {
    name: 'solvio-pdf-files',
    config: () => ({ define: { __PDF_FILES__: JSON.stringify('/' + folder) } }),
    generateBundle() {
      for (const name of [...names, 'legacy/build/pdf.min.mjs', 'legacy/build/pdf.worker.min.mjs'])
        this.emitFile({ type: 'asset', fileName: folder + name, source: read(name) })
    },
    configureServer(server) {
      server.middlewares.use('/' + folder, (req, res) => {
        const name = req.url?.slice(1).split('?')[0] ?? ''
        if (!names.includes(name)) {
          res.statusCode = 404
          res.end()
          return
        }
        res.setHeader('Content-Type', name.endsWith('.js') ? 'text/javascript'
          : name.endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream')
        res.end(read(name))
      })
    },
  }
}

// Pin the parser, method dispatch and numerical implementations independently of UI builds.
const tableEngine = createHash('sha256')
for (const module of [
  'dataset',
  'dataPlans',
  'descriptive',
  'comparison',
  'correlation',
  'tableWorkflow',
]) {
  const source = readFileSync(new URL('./src/' + module + '.ts', import.meta.url), 'utf8')
  tableEngine.update(module + '\0' + source.replaceAll('\r\n', '\n') + '\0')
}

export default defineConfig({
  define: { __TABLE_ENGINE__: JSON.stringify(tableEngine.digest('hex')) },
  build: { assetsInlineLimit: 0 },
  plugins: [react(), browserPython(), pdfFiles()],
  server: { proxy: { '/api': 'http://127.0.0.1:8430' } },
})
