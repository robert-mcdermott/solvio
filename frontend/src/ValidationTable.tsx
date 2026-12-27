import { id } from './dataPlans'
import { siteCandidates, siteKeys } from './siteValidation'
import { useState } from 'react'
import { readDataset, type Dataset } from './dataset'
import { originalTable, tableTypes } from './tableFiles'

function useTable(
  role: 'Validation' | 'Calibration' | 'Test' | 'Comparison',
  expected?: string,
  onChange?: () => void,
  testSites = false,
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
      const data = await readDataset(await originalTable(file, expected))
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
      <h3>{role === 'Comparison' ? 'Second file (B)' : role + ' cohort'}</h3>
      {!expected && role === 'Validation' && (
        <p>
          The first file trains the model. Choose a separate CSV, TSV or Excel table with the same column names
          and category labels. Column order can differ. Both files stay in this tab.
        </p>
      )}
      <label>
        {role} table
        <input
          type="file"
          accept={tableTypes}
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
          {testSites && 'The test sites were absent from training and calibration. '}
          The cohorts have no participants in common and use the same units, coding and outcome
          definition.
        </label>
      )}
    </div>
  )
  return {
    fields,
    choose,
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
  sites = false,
  longitudinal = false,
  comparison = false,
) {
  const [choice, select] = useState('')
  const third = useTable(
    'Test',
    expectedTest,
    () => {
      select('')
      onChange?.()
    },
    sites,
  )
  const second = useTable(
    comparison ? 'Comparison' : transport ? 'Calibration' : 'Validation',
    expected,
    () => {
      third.clear()
      select('')
      onChange?.()
    },
  )
  if (sites) {
    const table = transport ? third.table : second.table
    const candidates = table ? siteCandidates(table) : []
    const site = choice || (candidates.length === 1 ? candidates[0] : '')
    let labels: string[] = []
    let error = ''
    if (table && site) {
      try {
        labels = siteKeys(table, site)
      } catch (e) {
        error = (e as Error).message
      }
    }
    return {
      ...second,
      site,
      test: transport ? third.table : undefined,
      clear() {
        second.clear()
        third.clear()
        select('')
      },
      ready: second.ready && (!transport || third.ready) && !!labels.length,
      fields: (
        <>
          {longitudinal ? (
            <p>
              Combine 2–12 independent validation sites in one table. Use the same site column in
              both tables, distinct participant IDs and one site per participant. Solvio tests
              corrections learned from the other validation sites. Site names stay in this tab.
            </p>
          ) : transport ? (
            <p>
              Choose a calibration table, then a separate test table with a site column. Reserve at
              least two test sites absent from training and calibration. Use consistent site codes
              across files. All tables stay in this tab.
            </p>
          ) : (
            <p>
              Combine all validation sites in one file with a site column. Use one independent row
              per participant. Site names stay in your browser.
            </p>
          )}
          {!expected && transport && (
            <p>
              Choose an alternative model and ridge penalty on calibration rows. Check those
              predictions, recalibration and multiple imputation on separate test data.
            </p>
          )}
          {second.fields}
          {transport && second.ready && third.fields}
          {table && (
            <label>
              Site column
              <select
                value={site}
                onChange={(e) => {
                  select(e.target.value)
                  onChange?.()
                }}
              >
                <option value="" disabled>
                  Choose the grouping field
                </option>
                {table.columns.map((c, i) => (
                  <option key={i} value={id(i)}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
          )}
          {error && <p role="alert">{error}</p>}
          {!!labels.length && <SiteKey labels={labels} />}
        </>
      ),
    }
  }
  if (!transport) return { ...second, site: undefined, test: undefined }
  return {
    fields: (
      <>
        {!expected && <p>
          Train on the original file. Choose an alternative model, ridge penalty and correction on
          the second. Test on the third file and check multiple imputation for missing predictors.
          All three tables stay in your browser. Match headers, units and category labels.
        </p>}
        {second.fields}
        {second.ready && third.fields}
      </>
    ),
    site: undefined,
    choose: second.choose,
    chooseTest: third.choose,
    ready: second.ready && third.ready,
    table: second.table,
    test: third.table,
    clear() {
      second.clear()
      third.clear()
    },
  }
}

function SiteKey({ labels }: { labels: string[] }) {
  return (
    <p>
      Local key · {labels.map((name, i) => 'Site ' + (i + 1) + ' = ' + name).join(' · ')}. Keep this
      key with your data.
    </p>
  )
}

export function LocalSiteKey({ table, site }: { table?: Dataset; site?: string }) {
  return table && site ? <SiteKey labels={siteKeys(table, site)} /> : null
}
