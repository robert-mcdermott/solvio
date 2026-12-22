import { strategyGoal } from './regressionPlan'
import { LocalSiteKey, useValidationTable } from './ValidationTable'
import { useEffect, useState } from 'react'
import { useReplayInput, SettingsPreview } from './RunReplay'
import { InteractiveOption, ResultCard } from './ChatResult'
import { changes, matchInput } from './chatReplay'
import { previewRevision, type Proposal } from './chatRevisions'
import type { Snapshot } from './resultSummary'
import type { Dataset } from './dataset'
import { StudyDownloads } from './StudyDownloads'

export function RevisionDialog({
  source,
  localFile,
  proposal,
  question,
  study,
  close,
  save,
}: {
  localFile?: File
  source: Snapshot
  proposal: Proposal
  question: string
  study: (file: File, table: Dataset) => void
  close: () => void
  save: (result: Snapshot, file?: File) => Promise<void>
}) {
  const { fields, input, error, fail, pending, wait } = useReplayInput(source, localFile)
  const prior = source.run?.settings
  const validation = useValidationTable(prior?.kind==='regression'?prior.plan.external:undefined,undefined,proposal.transport,undefined,proposal.sites,prior?.kind==='mixed')
  const [result, show] = useState<Awaited<ReturnType<typeof previewRevision>>>()
  const [interactive, include] = useState(
    !!proposal.external || !!proposal.patterns || !!proposal.model || !!proposal.pathways || !!source.figure || source.chart.synthetic,
  )
  const run = source.run
  // The parent keys the dialog by the source turn and submitted request. Capture
  // that request once so unrelated chat rerenders never refit a model.
  const [automatic] = useState(() =>
    (proposal.model || proposal.patterns || proposal.inquiry || proposal.newStudy) && localFile && run && !source.chart.synthetic
      ? { file: localFile, run, source, proposal, study }
      : undefined,
  )
  useEffect(() => {
    if (!automatic) return
    let active = true
    wait(true)
    matchInput(automatic.file, automatic.run)
      .then((table) => {
        if (!active) return
        if (automatic.proposal.newStudy) {
          automatic.study(automatic.file, table)
          return
        }
        return previewRevision(table, automatic.source, automatic.proposal)
      })
      .then((preview) => {
        if (active && preview) show(preview)
      })
      .catch((e) => {
        if (active) fail(e.message)
      })
      .finally(() => {
        if (active) wait(false)
      })
    return () => {
      active = false
    }
  }, [automatic, wait, fail])
  if (!run) return null
  async function apply() {
    if (!run || (!input && !result) || pending) return
    fail('')
    wait(true)
    try {
      if (result)
        await save(
          { ...result.snapshot, figure: interactive ? result.snapshot.figure : undefined },
          input?.file,
        )
      else if (input && proposal.newStudy) study(input.file, input.table)
      else if (input) show(await previewRevision(input.table, source, proposal, validation.table,validation.test,validation.site))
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
        <h3>
          {proposal.transport && strategyGoal(question) ? 'Compare models' : proposal.sites ? 'Site comparison' : proposal.transport ? 'Test recalibration' : proposal.external ? 'External validation' : proposal.newStudy
            ? 'New analysis on the same table'
            : result
              ? 'Review revised result'
              : 'Review analysis change'}
        </h3>
        <button className="subtle" disabled={pending} onClick={close}>
          {error && !result ? 'Edit request' : 'Cancel'}
        </button>
      </div>
      <div className="revision-dialog">
        {!result?.modelSummary && <h3>{source.chart.title}</h3>}
        <div className="run-revision">
          <strong>{result?.modelSummary || changes(run.settings, settings).join(' · ')}</strong>
          <div>{proposal.note}</div>
          {result?.detail && <strong>{result.detail}</strong>}
        </div>
        {!result ? (
          <div className="run-replay">
            {!proposal.newStudy && !proposal.model && !proposal.patterns && (
              <SettingsPreview settings={proposal.settings} input={run.input} />
            )}
            {automatic && !error && !input ? (
              <p role="status">Checking {automatic.file.name} in this tab…</p>
            ) : automatic && error && !input ? (
              <details>
                <summary>Reselect the original file</summary>
                {fields}
              </details>
            ) : (
              fields
            )}
            {proposal.external && input && validation.fields}
          </div>
        ) : (
          <>
            <p role="status">
              Original result verified.{' '}
              {settings.kind === 'regression' && 'Fitted values and residual scores checked. '}This
              preview is local.
            </p>
            <LocalSiteKey table={validation.test ?? validation.table} site={validation.site} />
            <ResultCard preview result={result.snapshot} />
            {(proposal.external || proposal.model || proposal.patterns || proposal.inquiry) && <StudyDownloads snapshot={result.snapshot} />}
            <SettingsPreview {...result.snapshot.run} compact={!!result.modelSummary} />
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
        {(!automatic || result || input) && (
          <button
            key={result ? 'save' : 'verify'}
            className="primary"
            type="button"
            disabled={(!input && !result) || pending || (!!proposal.external && !validation.ready)}
            onClick={() => void apply()}
          >
            {result
              ? pending
                ? 'Saving…'
                : 'Save revision to chat'
              : pending
                ? 'Checking…'
                : proposal.transport && strategyGoal(question) ? 'Compare models on independent data' : proposal.sites && proposal.transport ? 'Test recalibration across sites' : proposal.sites ? 'Compare sites' : proposal.transport ? 'Recalibrate and test model' : proposal.external ? 'Validate on second cohort' : proposal.newStudy
                  ? 'Review new analysis'
                  : 'Verify and preview change'}
          </button>
        )}
      </div>
    </section>
  )
}
