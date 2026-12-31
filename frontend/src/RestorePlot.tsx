import { fileIssue, isAnnData } from './anndata'
import { useEffect, useState } from 'react'
import { ResultCard } from './ChatResult'
import { disclosure } from './chatFigures'
import { recoverExample, restorePlot, plotNames, plotKind } from './chartRecall'
import { useReplayInput } from './RunReplay'
import { tableTypes } from './tableFiles'
import type { Snapshot } from './resultSummary'

export function ChartRecall({
  source,
  anndataPilot,
  close,
  save,
  restart,
}: {
  source: Snapshot
  anndataPilot?: boolean
  close: () => void
  save: (result: Snapshot) => Promise<void>
  restart: (file: File) => void
}) {
  const { fields, input, pending, wait, error, fail } = useReplayInput(source)
  const [result, show] = useState<Snapshot>()
  const [checking, check] = useState(!source.run)
  const kind = plotKind(source)!
  useEffect(() => {
    if (source.run) return
    let live = true
    recoverExample(source)
      .then((next) => {
        if (live) show(next)
      })
      .catch((e) => {
        if (live) fail(e.message)
      })
      .finally(() => {
        if (live) check(false)
      })
    return () => {
      live = false
    }
  }, [source.run, source.text])
  async function apply() {
    wait(true)
    fail('')
    try {
      if (result) await save(result)
      else if (input) show(await restorePlot(source, input.table))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <section className="inline-restore exchange">
      <div className="study-actions">
        <h3>Restore {plotNames[kind]}</h3>
        <button className="subtle" disabled={pending} onClick={close}>
          Cancel
        </button>
      </div>
      <div className="revision-dialog">
        {checking ? (
          <p role="status">Checking the saved summary…</p>
        ) : result?.figure ? (
          <>
            <p>
              {source.run
                ? 'Verified against the original input and saved results.'
                : 'Rebuilt from the built-in synthetic dataset. The selected gene, estimates and summary match the saved example.'}
            </p>
            <ResultCard preview result={result} />
            <p>
              Save a new result in this chat with replay settings, fingerprints and the interactive
              chart. {disclosure(result.figure)} The original summary stays unchanged. No model
              call.
            </p>
            <button className="primary" disabled={pending} onClick={apply}>
              Save chart to chat
            </button>
          </>
        ) : kind === 'anndata' ? (
          <>
            <p>
              This chat has a summary only. If you saved the review, open it in project Artifacts to
              save its chart in a new chat. Otherwise, review the original file again. A new run
              cannot be verified against this summary.
            </p>
            {anndataPilot ? (
              <label>
                Choose an AnnData file
                <input
                  type="file"
                  accept=".h5ad"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (!file) return
                    const issue = !anndataPilot
                      ? 'This needs AnnData inspection with local Podman, which is off here.'
                      : isAnnData(file)
                      ? fileIssue(file, true)
                      : 'Choose an AnnData (.h5ad) file.'
                    if (issue) fail(issue)
                    else restart(file)
                  }}
                />
              </label>
            ) : (
              <p>Reanalysis requires the local AnnData pilot in a personal workspace.</p>
            )}
          </>
        ) : source.run ? (
          <>
            <p>This chat has the summary and replay settings. Rebuild the full chart locally.</p>
            {fields}
            <button className="primary" disabled={pending || !input} onClick={apply}>
              Verify and show chart
            </button>
          </>
        ) : (
          <>
            <p>
              This chat only has a summary. To plot all observations, reopen the original table and
              review the settings. Solvio cannot verify this file against the earlier run.
            </p>
            <label>
              Choose table for a new analysis
              <input
                type="file"
                accept={tableTypes}
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) restart(file)
                }}
              />
            </label>
          </>
        )}
        {error && <p role="alert">{error}</p>}
      </div>
    </section>
  )
}
