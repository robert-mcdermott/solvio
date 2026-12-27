import { explorationAgreement, type ExploreOutput } from './exploration'
import { useState } from 'react'
import { api, download } from './api'
import { hash } from './visits'
import { libraryFile } from './libraryInput'
import { readDataset } from './dataset'
import { originalTable, tableTypes } from './tableFiles'
import { rAgreement, replayMatrix, type Prepared, type GeneratedOutput } from './generatedAnalysis'
import type { Snapshot } from './resultSummary'

export function GeneratedReplay({ snapshot }: { snapshot: Snapshot }) {
  const { figure, librarySource: pin } = snapshot
  const [error, fail] = useState('')
  const [receipt, setReceipt] = useState('')
  const [checking, setChecking] = useState(false)
  if ((figure?.kind !== 'regression' && figure?.kind !== 'exploration') || !figure.pythonJob)
    return null
  const explorationCheck =
    figure?.kind === 'exploration' &&
    ((figure.method === 'groups' &&
      /^Python and R [\d.]+ agreed on group estimates, Welch intervals and Holm p-values · /m.test(
        snapshot.text,
      )) ||
      (figure.method === 'curve' &&
        /^Python and R [\d.]+ agreed on curve coefficients, leave-one-out errors and residual bins · /m.test(
          snapshot.text,
        )))
  async function exportRun(part: 'record' | 'code' | 'rows' | 'check', original?: File) {
    if (
      (figure?.kind !== 'regression' && figure?.kind !== 'exploration') ||
      !figure.pythonJob ||
      !/^[a-f0-9]{32}$/.test(figure.pythonJob)
    )
      return
    fail('')
    setReceipt('')
    setChecking(true)
    let rebuilding = false
    try {
      const job = await api<{
        code: string
        key: string
        state: string
        sha256: string
        selection: Prepared['selection'] & { script: string }
        output: GeneratedOutput | ExploreOutput
      }>('analysis/generated/' + figure.pythonJob)
      if (
        job.state !== 'completed' ||
        job.key !== figure.pythonJob ||
        (await hash(job.code)) !== job.selection.script ||
        !snapshot.text.includes('Script SHA-256 ' + job.selection.script) ||
        job.output.n !== figure.n
      )
        throw Error()
      const output = job.output
      if (figure.kind === 'exploration') {
        if (
          !('series' in output) ||
          !('method' in job.selection) ||
          job.selection.method !== figure.method ||
          !!job.selection.verify_r !== explorationCheck ||
          (job.selection.verify_r
            ? !explorationAgreement(figure.method, output, figure)
            : output.r_values != null) ||
          JSON.stringify(output.series) !== JSON.stringify(figure.series) ||
          JSON.stringify(output.metrics) !== JSON.stringify(figure.metrics)
        )
          throw Error()
      } else {
        if (
          !('intervals' in output) ||
          'method' in job.selection ||
          !!job.selection.verify_r !== snapshot.text.includes('Python SVD and R ') ||
          (job.selection.verify_r && !rAgreement(output, output)) ||
          output.intervals.length !== figure.intervals.length ||
          figure.intervals.some(({ estimate, lower, upper }, i) => {
            const bounds = output.intervals[i]
            return estimate !== bounds[0] || lower !== bounds[1] || upper !== bounds[2]
          })
        )
          throw Error()
      }
      if (pin && pin.sha256 !== job.selection.table) throw Error()
      const labels =
        figure.kind === 'exploration'
          ? figure.labels
          : [
              figure.outcome,
              figure.exposure,
              ...figure.intervals.slice(3).map((i) => i.label.slice(5)),
            ]
      const levels = figure.kind === 'exploration' ? figure.levels : undefined
      if (part === 'code') return download('analysis.py', job.code)
      if (part === 'rows' || part === 'check') {
        rebuilding = true
        const file = pin
          ? await libraryFile(
              { ...pin, format: /\.tsv$/i.test(pin.name) ? 'tsv' : 'csv' },
              pin.name,
            )
          : original && await originalTable(original, job.selection.table)
        if (!file) throw Error()
        const data = await replayMatrix(await readDataset(file), job, labels, levels)
        setReceipt(
          'Verified ' +
            figure.n +
            ' rows against the original input and saved estimates in this browser. No new job ran.',
        )
        if (part === 'rows') download('measurements.json', data, 'application/json')
        return
      }
      download(
        'analysis.json',
        JSON.stringify({ job, labels, levels }, null, 2),
        'application/json',
      )
    } catch {
      fail(
        rebuilding
          ? 'Could not recheck the original file, numeric input and results. Check file access and version. No other version was used.'
          : 'Could not verify the original run. Use the original account or guest session with the same runner within 24 hours. The saved figure and report remain available.',
      )
    } finally {
      setChecking(false)
    }
  }

  return (
    <>
      <button
        type="button"
        className="subtle"
        disabled={checking}
        onClick={() => exportRun('record')}
      >
        {snapshot.text.includes('Python SVD and R ') || explorationCheck
          ? 'Python, R and run JSON'
          : 'Python and run JSON'}
      </button>
      <details>
        <summary>Replay files</summary>
        <p>
          Available with the original runner record for up to 24 hours. Protect numeric downloads as
          study data.
        </p>
        <button
          type="button"
          className="subtle"
          disabled={checking}
          onClick={() => exportRun('code')}
        >
          Download analysis.py
        </button>
        {pin ? (
          <>
            <p>
              Rebuild the input from {pin.name} v{pin.number} and check the saved results in this
              browser.
            </p>
            <button
              type="button"
              className="subtle"
              disabled={checking}
              onClick={() => exportRun('check')}
            >
              Recheck in browser
            </button>
            <button
              type="button"
              className="subtle"
              disabled={checking}
              onClick={() => exportRun('rows')}
            >
              Recheck and download numeric input
            </button>
          </>
        ) : (
          <>
            <p>
              Select the exact original table. The browser checks the data and results locally
              before downloading the numeric input.
            </p>
            <label>
              Original table for replay
              <input
                type="file"
                accept={tableTypes}
                disabled={checking}
                onChange={(e) => {
                  const file = e.currentTarget.files?.[0]
                  e.currentTarget.value = ''
                  if (file) void exportRun('rows', file)
                }}
              />
            </label>
          </>
        )}
        {(checking || receipt) && (
          <p role="status">{checking ? 'Checking the original run…' : receipt}</p>
        )}
      </details>
      {error && <p role="alert">{error}</p>}
    </>
  )
}
