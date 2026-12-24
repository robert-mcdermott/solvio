import { loadPyodide } from './pyodide.mjs'

// Only the fixed implementation from the content-addressed runtime is executable.
// The saved plan and table are inputs, never source text.
async function start() {
  const indexURL = new URL('./', self.location.href).href
  const response = await fetch(indexURL + 'workflow.py', { credentials: 'omit' })
  if (!response.ok) throw Error()
  const source = await response.text()
  const py = await loadPyodide({ indexURL })
  const globals = py.toPy({ __name__: 'solvio_workflow' })
  self.onmessage = ({ data }) => {
    self.onmessage = null
    try {
      if (
        !(data.bytes instanceof ArrayBuffer) ||
        data.bytes.byteLength > 1048576 ||
        typeof data.plan !== 'string' ||
        data.plan.length > 512
      )
        throw Error()
      py.FS.writeFile('/original', new Uint8Array(data.bytes))
      globals.set('recipe', data.plan)
      py.runPython(source, { globals })
      const output = py.runPython(
        'json.dumps(analyze("/original", json.loads(recipe)), allow_nan=False)',
        { globals },
      )
      postMessage({ output })
    } catch {
      postMessage({ failed: true })
    } finally {
      globals.destroy()
      self.close()
    }
  }
  postMessage({
    source,
    version: py.version,
    python: py.runPython('import platform; platform.python_version()'),
  })
}
start().catch(() => postMessage({ failed: true }))
