import { useState } from 'react'
import { readDataset, type Dataset } from './dataset'

export function useValidationTable(expected?: string, onChange?: () => void) {
  const [table, setTable] = useState<Dataset>()
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const [confirmed, confirm] = useState(false)
  function clear() {
    setTable(undefined)
    confirm(false)
    fail('')
  }
  async function choose(file: File) {
    onChange?.()
    clear()
    wait(true)
    try {
      const data = await readDataset(file)
      if (!data.sha256) throw Error('Use a secure browser context to verify both files.')
      if (expected && data.sha256 !== expected)
        throw Error('Validation fingerprint differs. Choose the unchanged second file.')
      setTable(data)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const fields = (
    <div className="run-replay">
      <h3>Validation cohort</h3>
      {!expected && (
        <p>
          The first file trains the model. Choose a separate CSV or TSV with the same column names
          and category labels. Column order can differ. Both files stay in this tab.
        </p>
      )}
      <label>
        Validation table
        <input
          type="file"
          accept=".csv,.tsv"
          disabled={busy}
          onChange={(e) => {
            const file = e.currentTarget.files?.[0]
            if (file) void choose(file)
            e.currentTarget.value = ''
          }}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      {table && (
        <p role="status">
          {table.name} · {table.rows.length} rows{expected && ' · Validation fingerprint matches'}
        </p>
      )}
      {!expected && table && (
        <label>
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => confirm(e.currentTarget.checked)}
          />{' '}
          The cohorts have no participants in common and use the same units, coding and outcome
          definition.
        </label>
      )}
    </div>
  )
  return { fields, table, ready: !!table && (!!expected || confirmed), clear }
}
