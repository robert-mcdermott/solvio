// The worker accepts one typed calculation. No script, names, labels, URLs or packages.
export function checkedPayload(message) {
  const invalid = () => Error('Invalid bootstrap request')
  if (!message || Object.keys(message).sort().join(',') !== 'data,operation,seed') throw invalid()
  const { data, operation, seed } = message
  if (
    !['bootstrap_mean', 'bootstrap_median', 'paired_change'].includes(operation) ||
    !Number.isInteger(seed) ||
    seed < 0 ||
    seed > 4294967295 ||
    typeof data !== 'string' ||
    data.length > 240000
  )
    throw invalid()
  const rows = JSON.parse(data)
  if (!Array.isArray(rows) || rows.length > 10000) throw invalid()
  let complete = 0
  for (const row of rows) {
    if (!Array.isArray(row) || row.length !== (operation === 'paired_change' ? 2 : 1))
      throw invalid()
    if (row.every((value) => value === null)) continue
    if (!row.every((value) => Number.isFinite(value) && Math.abs(value) <= 1e100)) throw invalid()
    complete++
  }
  if (complete < 2 || complete > 2000) throw invalid()
  return JSON.stringify([rows, operation, seed])
}
