import { useState } from 'react'
import { useReplayInput, SettingsPreview } from './RunReplay'
import { InteractiveOption, ResultCard } from './ChatResult'
import { changes, matchInput } from './chatReplay'
import { previewRevision, type Proposal } from './chatRevisions'
import type { Snapshot } from './resultSummary'

export function RevisionDialog({
  source,
  localFile,
  proposal,
  question,
  close,
  save,
}: {
  localFile?: File
  source: Snapshot
  proposal: Proposal
  question: string
  close: () => void
  save: (result: Snapshot) => Promise<void>
}) {
  const { fields, input, error, fail, pending, wait } = useReplayInput(source, localFile)
  const [result, show] = useState<Awaited<ReturnType<typeof previewRevision>>>()
  const [interactive, include] = useState(!!proposal.pathways || !!source.figure || source.chart.synthetic)
  const run = source.run
  if (!run) return null
  const currentFile = proposal.adjustment && !source.chart.synthetic ? localFile : undefined
  async function apply() {
    if (!run || (!input && !currentFile) || pending) return
    fail('')
    wait(true)
    try {
      if (result)
        await save({ ...result.snapshot, figure: interactive ? result.snapshot.figure : undefined })
      else if (input || currentFile) {
        const table = input?.table ?? await matchInput(currentFile!, run)
        show(await previewRevision(table, source, proposal))
      }
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const settings = result?.snapshot.run.settings ?? proposal.settings
  return (
    <section className="inline-restore exchange">
      <div className="question">{question}</div>
      <div className="study-actions">
        <h3>{result ? 'Review revised result' : 'Review analysis change'}</h3>
        <button className="subtle" disabled={pending} onClick={close}>
          Cancel
        </button>
      </div>
      <div className="revision-dialog">
        <h3>{source.chart.title}</h3>
        <div className="run-revision">
          <strong>{changes(run.settings, settings).join(' · ')}</strong>
          <div>{proposal.note}</div>
          {result?.detail && <strong>{result.detail}</strong>}
        </div>
        {!result ? (
          <div className="run-replay">
            <SettingsPreview settings={proposal.settings} input={run.input} />
            {currentFile && !error ? (
              <p>Verify {currentFile.name} from this tab and repeat the original calculation locally. No file upload or model call.</p>
            ) : fields}
          </div>
        ) : (
          <>
            <p role="status">Original result verified. This preview is local.</p>
            <ResultCard preview result={result.snapshot} />
            <SettingsPreview {...result.snapshot.run} />
            {result.snapshot.figure && (
              <InteractiveOption
                figure={result.snapshot.figure}
                interactive={interactive}
                include={include}
                busy={pending}
              />
            )}
            {result.oversize && (
              <p>
                The interactive chart exceeds the size limit. Only the summary and replay settings
                can be saved.
              </p>
            )}
            <p>
              Saving adds your request, summary, settings and fingerprints to this chat. The
              original stays available.{' '}
              {result.snapshot.figure && !interactive
                ? 'The interactive chart will be left out.'
                : ''}
            </p>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <button
          key={result ? 'save' : 'verify'}
          className="primary"
          type="button"
          disabled={(!input && !currentFile) || pending}
          onClick={() => void apply()}
        >
          {result
            ? pending
              ? 'Saving…'
              : 'Save revision to chat'
            : pending
              ? 'Checking…'
              : 'Verify and preview change'}
        </button>
      </div>
    </section>
  )
}
