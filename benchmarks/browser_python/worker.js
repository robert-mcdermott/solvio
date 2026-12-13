// Only the checked-in routine and fixed synthetic fixtures can run here.
function equivalent(actual, expected) {
  if (typeof expected === 'number')
    return Number.isFinite(actual) && Math.abs(actual - expected) <= 1e-10
  if (expected === null) return actual === null
  return (
    actual &&
    Array.isArray(expected) === Array.isArray(actual) &&
    Object.keys(actual).length === Object.keys(expected).length &&
    Object.entries(expected).every(([key, value]) => equivalent(actual[key], value))
  )
}

async function benchmark() {
  const { loadPyodide } = await import('/pyodide.mjs')
  const py = await loadPyodide({ indexURL: self.location.origin + '/' })
  const source = await (await fetch('/bootstrap.py', { credentials: 'omit' })).text()
  const fixtures = await (await fetch('/fixtures.json', { credentials: 'omit' })).json()
  const globals = py.toPy({ __name__: 'solvio_benchmark' })
  py.runPython(source, { globals })
  const runtime = performance
    .getEntriesByType('resource')
    .filter((r) => !r.name.endsWith('fixtures.json') && !r.name.endsWith('bootstrap.py'))
    .reduce((total, r) => total + r.decodedBodySize, 0)
  const log = [
    `Pyodide ${py.version} · Ready in ${Math.round(performance.now())} ms · ${(runtime / 1048576).toFixed(2)} MiB decoded runtime`,
  ]
  for (const { operation, rows, expected } of fixtures) {
    const begin = performance.now()
    globals.set('payload', JSON.stringify([rows, operation, 42]))
    const answer = JSON.parse(
      py.runPython('json.dumps(analyze(*json.loads(payload)), allow_nan=False)', { globals }),
    )
    if (!equivalent(answer, expected)) throw Error('Mismatch in ' + operation)
    log.push(
      `${operation} · ${answer.included} complete · ${answer.excluded} excluded · ${Math.round(performance.now() - begin)} ms`,
    )
  }
  globals.destroy()
  return [...log, 'All fixtures match native Python.'].join('\n')
}
benchmark()
  .then((result) => postMessage(result))
  .catch((error) => postMessage('Failed: ' + error.message))
