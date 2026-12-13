import { loadPyodide } from './pyodide.mjs'
import { checkedPayload } from './contract.mjs'

async function start() {
  const indexURL = new URL('./', self.location.href).href
  const response = await fetch(indexURL + 'bootstrap.py', { credentials: 'omit' })
  if (!response.ok) throw Error()
  const source = await response.text()
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(source))
  const bootstrap = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join(
    '',
  )
  const py = await loadPyodide({ indexURL })
  const globals = py.toPy({ __name__: 'solvio_bootstrap' })
  py.runPython(source, { globals })
  self.onmessage = ({ data }) => {
    self.onmessage = null
    try {
      globals.set('payload', checkedPayload(data))
      const output = py.runPython('json.dumps(analyze(*json.loads(payload)), allow_nan=False)', {
        globals,
      })
      postMessage({ output })
    } catch {
      postMessage({ failed: true })
    } finally {
      globals.destroy()
      self.close()
    }
  }
  postMessage({
    bootstrap,
    version: py.version,
    python: py.runPython('import platform; platform.python_version()'),
  })
}
start().catch(() => postMessage({ failed: true }))
