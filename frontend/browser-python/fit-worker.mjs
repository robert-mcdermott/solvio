import { loadPyodide } from './pyodide.mjs'
import { fitProgram, fitPayload } from './fit-program.mjs'

self.onmessage = async ({ data: recipe }) => {
  self.onmessage = null
  try {
    const source = fitProgram(recipe)
    const py = await loadPyodide({ indexURL: new URL('./', self.location.href).href })
    const globals = py.toPy({ __name__: 'solvio_fit' })
    self.onmessage = ({ data }) => {
      self.onmessage = null
      try {
        globals.set('payload', fitPayload(recipe.operation, data))
        py.runPython(source, { globals })
        const output = py.runPython('json.dumps(analyze(json.loads(payload)),allow_nan=False)', {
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
      source,
      version: py.version,
      python: py.runPython('import platform; platform.python_version()'),
    })
  } catch {
    postMessage({ failed: true })
  }
}
