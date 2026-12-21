import { useState } from 'react'
import { readDataset, type Dataset } from './dataset'

function useTable(
  role: 'Validation' | 'Calibration' | 'Test',
  expected?: string,
  onChange?: () => void,
) {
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
      if (!data.sha256) throw Error('Use a secure browser context to verify these files.')
      if (expected && data.sha256 !== expected)
        throw Error(
          role +
            ' fingerprint differs. Choose the unchanged ' +
            (role === 'Test' ? 'third' : 'second') +
            ' file.',
        )
      setTable(data)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const fields = (
    <div className="run-replay">
      <h3>{role} cohort</h3>
      {!expected && role === 'Validation' && (
        <p>
          The first file trains the model. Choose a separate CSV or TSV with the same column names
          and category labels. Column order can differ. Both files stay in this tab.
        </p>
      )}
      <label>
        {role} table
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
          {table.name} · {table.rows.length} rows{expected && ' · ' + role + ' fingerprint matches'}
        </p>
      )}
      {!expected && table && role !== 'Calibration' && (
        <label>
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => confirm(e.currentTarget.checked)}
          />{' '}
          {role === 'Test'
            ? 'All three cohorts are independent. The test cohort was reserved before model selection. '
            : ''}
          The cohorts have no participants in common and use the same units, coding and outcome
          definition.
        </label>
      )}
    </div>
  )
  return {
    fields,
    table,
    ready: !!table && (!!expected || confirmed || role === 'Calibration'),
    clear,
  }
}

export function useValidationTable(
  expected?: string,
  onChange?: () => void,
  transport = false,
  expectedTest?: string,
) {
  const third = useTable('Test', expectedTest, onChange)
  const second = useTable(transport ? 'Calibration' : 'Validation', expected, () => {
    third.clear()
    onChange?.()
  })
  if (!transport) return { ...second, test: undefined }
  return {
    fields: (
      <>
        <p>
          Train on the original file. Use the second file to choose a correction and the third to
          measure whether it helps. All three tables stay in your browser. Match headers, units and
          category labels.
        </p>
        {second.fields}
        {second.ready && third.fields}
      </>
    ),
    ready: second.ready && third.ready,
    table: second.table,
    test: third.table,
    clear() {
      second.clear()
      third.clear()
    },
  }
}
