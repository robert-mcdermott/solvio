import { loadPyodide } from './pyodide.mjs'

// Only the fixed implementation from the content-addressed runtime is executable.
// The saved plan and table are inputs, never source text.
async function start() {
  const indexURL = new URL('./', self.location.href).href
  const paired = new URL(self.location.href).searchParams.get('compare') === '1'
  async function load(name) {
    const response = await fetch(indexURL + name, { credentials: 'omit' })
    if (!response.ok) throw Error()
    return response.text()
  }
  const source = await load('workflow.py')
  const driver = paired ? await load('workflow_compare.py') : undefined
  const py = await loadPyodide({ indexURL })
  const globals = py.toPy({ __name__: 'solvio_workflow' })
  self.onmessage = ({ data }) => {
    self.onmessage = null
    try {
      if (
        !(data.bytes instanceof ArrayBuffer) ||
        data.bytes.byteLength > 1048576 ||
        typeof data.plan !== 'string' ||
        data.plan.length > 512 ||
        (paired && (!(data.second instanceof ArrayBuffer) || data.second.byteLength > 1048576))
      )
        throw Error()
      py.FS.writeFile('/original', new Uint8Array(data.bytes))
      globals.set('recipe', data.plan)
      py.runPython(source, { globals })
      if (paired) {
        py.FS.writeFile('/second', new Uint8Array(data.second))
        py.runPython(driver, { globals })
      }
      const output = py.runPython(
        paired
          ? 'json.dumps(compare(analyze("/original", json.loads(recipe)[0]), analyze("/second", json.loads(recipe)[1])), allow_nan=False)'
          : 'json.dumps(analyze("/original", json.loads(recipe)), allow_nan=False)',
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
    driver,
    version: py.version,
    python: py.runPython('import platform; platform.python_version()'),
  })
}
start().catch(() => postMessage({ failed: true }))
