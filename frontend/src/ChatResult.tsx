import { bindingText } from './clinicalMapping'
import { ReviewedColumns } from './WorkflowColumnReview'
import { PairedCoverage } from './PairedCoverage'
import { ExplanationCard } from './ExplanationCard'
import { MappingValidation, LockedValidation } from './MappingValidation'
import { DictionaryCard } from './DictionaryCard'
import { FactorPlot } from './FactorPlot'
import { ValidationScores } from './ValidationScores'
import { StoragePipeline } from './StoragePipeline'
import { StoredEstimates } from './StoredEstimates'
import { LibraryHistogram } from './LibraryHistogram'
import { SplineResults } from './SplinePlot'
import { AdjustedPlot } from './AdjustedPlot'
import { StudyDownloads, StudyText } from './StudyDownloads'
import { proteinInterpretation } from './proteomics'
import { FindingInvestigation, type FindingAction } from './FindingInvestigation'
import { plotKind, plotNames } from './chartRecall'
import { RunReplay, SettingsPreview, type OpenRun } from './RunReplay'
import { makeRecord, type RunSource } from './chatReplay'
import { coverageNote } from './requestMatch'
import { createContext, useContext, useState } from 'react'
import { MessagesSquare, ArrowUpRight } from 'lucide-react'
import { ChatFigureView } from './ChatFigureView'
import { download } from './api'
import { VolcanoPlot } from './VolcanoPlot'
import type { ComparisonExport } from './ProjectComparison'
import {
  disclosure,
  fitsChat,
  initialIndex,
  selectedValue,
  type ChatFigure,
  type Focus,
} from './chatFigures'
import { createPortal } from 'react-dom'
import type { Snapshot } from './resultSummary'
import './chat-context.css'

export const ResultDock = createContext<HTMLDivElement | null>(null)
export const ResultBridge = createContext<((result: Snapshot) => Promise<void>) | null>(null)

function PipelineRecord({
  proof,
  figure,
  index,
  authorize,
}: {
  authorize?: ComparisonExport
  proof: NonNullable<Snapshot['pipelineResult']>
  figure: Extract<ChatFigure, { kind: 'volcano' }>
  index: number
}) {
  const [error, fail] = useState('')
  const run = JSON.parse(proof.record)
  const item = run.comparisons[proof.comparison]
  const { higher, lower } = item.counts
  async function save(format: 'svg' | 'json' | 'tsv') {
    fail('')
    try {
      const response = await authorize?.(format)
      if (format === 'json') {
        download(
          'verified.json',
          response ? await response.blob() : proof.record,
          'application/json',
        )
        return
      }
      if (format === 'tsv' && response) {
        download(proof.comparison + '_study.limma.results.tsv', await response.blob())
        return
      }
      const current = response ? ((await response.json()).snapshot as Snapshot).figure : figure
      if (current?.kind !== 'volcano') throw Error()
      const { renderToStaticMarkup } = await import('react-dom/server')
      const genes = current.genes.map((g, row) => ({ ...g, row }))
      download(
        proof.comparison + '-volcano.svg',
        renderToStaticMarkup(
          <VolcanoPlot
            report={{ plan: current, genes, synthetic: true }}
            filters={current}
            selected={genes[index]}
          />,
        ),
        'image/svg+xml',
      )
    } catch {
      fail('Could not export the comparison.')
    }
  }
  return (
    <details className="pipeline-record">
      <summary>
        Verified run · {run.pipeline} {run.version} · {higher} higher, {lower} lower
      </summary>
      <p>
        limma · {run.samples} synthetic samples · {run.features} genes · Nextflow {run.nextflow}
      </p>
      <p>
        Positive log₂ fold change means higher in {item.target} relative to {item.reference}. BH ≤{' '}
        {figure.alpha} and |log₂ FC| ≥ {figure.minimum}.
      </p>
      <p>Adaptations · {run.adaptations.join(' · ')}</p>
      <p>
        Revision <code>{run.revision}</code>
      </p>
      <p>
        Table <code>{item.table}</code>
      </p>
      <p>
        Table SHA-256 <code>{run.outputs[item.table]}</code>
      </p>
      <p>
        Record SHA-256 <code>{proof.digest}</code>
      </p>
      <button type="button" className="subtle" onClick={() => save('json')}>
        Run record JSON
      </button>{' '}
      {authorize && (
        <button type="button" className="subtle" onClick={() => save('tsv')}>
          Results TSV
        </button>
      )}{' '}
      <button type="button" className="subtle" onClick={() => save('svg')}>
        Volcano SVG
      </button>
      {error && <p role="alert">{error}</p>}
    </details>
  )
}

export function ResultCard({
  sensitivity,
  siteFindings,
  result,
  ask,
  investigate,
  preview = false,
  restore,
  open,
  initial,
  authorize,
  children,
}: {
  sensitivity?: import('./ReleaseComparison').Sensitivity
  siteFindings?: import('./api').Turn['plan']['siteFindings']
  authorize?: ComparisonExport
  children?: React.ReactNode
  result: Snapshot
  investigate?: FindingAction
  ask?: (focus?: Focus) => void
  preview?: boolean
  restore?: () => void
  open?: OpenRun
  initial?: number
}) {
  const { chart, figure } = result
  // The saved text opens with any part of the question this result leaves out.
  const limitation = coverageNote(result.run?.uncovered)
  const text = result.text.slice(limitation.length)
  const kind = plotKind(result)
  const comparison = figure?.kind === 'regression' && (figure.comparison || figure.external)
  const study = figure?.kind === 'trajectory' || figure?.kind === 'mixed' || figure?.kind === 'regression' || figure?.kind === 'exploration'
  const factors = result.run?.settings.kind === 'factors'
  const validationRun = result.run?.settings.kind === 'survivalValidation'
  const expanded = !comparison && (
    preview || study || !!chart.bounds ||
    (result.run?.settings.kind === 'survival' && !!result.run.settings.plan.comparison?.kmCheck) ||
    (result.run?.settings.kind === 'table' && !!result.run.settings.method)
  )
  const [picked, select] = useState<number | undefined>(initial)
  if (result.mappingTest?.followup) return <ExplanationCard result={result} ask={ask} replay={!preview && !!open}>{children}</ExplanationCard>
  if (result.mappingTest) return <LockedValidation result={result} ask={ask} replay={!preview && !!open}>{children}</LockedValidation>
  if (result.mappingRun) return <MappingValidation result={result} ask={ask} replay={!preview && !!open}>{children}</MappingValidation>
  if (result.dictionaryReview) return <DictionaryCard result={result} ask={ask} replay={!preview && !!open}>{children}</DictionaryCard>
  if (result.inspection) return (
    <section className="result-card" aria-label="File inspection">
      <small>{result.storedFit || result.storedPipeline ? 'Stored analysis' : 'File inspection'} · {result.inspection.name} · v{result.inspection.number}</small>
      {result.joinedSource && result.storedPlan?.key && <p>
        Linked with <strong>{result.joinedSource.name}</strong> v{result.joinedSource.number}
        {result.additionalSources?.map(p=><span key={p.id}>, <strong>{p.name}</strong> v{p.number}</span>)} on {result.storedPlan.key}
        {result.storedFit?.panel && <> · {result.storedFit.panel.matched} matched visits for {result.storedFit.panel.participants} participants</>}
        {result.storedFit && !result.storedFit.panel && <> · {result.storedFit.used + result.storedFit.missing} matched
        {' '}· {result.storedFit.left_only + result.storedFit.right_only} unmatched</>}
      </p>}
      <h3>{chart.title}</h3>
      {result.storedFit?.investigation ? <>
        <p>{text.split('\n')[0].split(' · ').slice(0, 3).join(' · ')}</p>
        <details><summary>Data selection and methods</summary><p>{text.split('\n')[0]}</p>
          {result.storedPlan?.bindings?.map((binding,i) => <p key={i}>{bindingText(binding)}</p>)}
        </details>
      </> : <p>{text.split('\n')[0]}</p>}
      {chart.axis==='Histogram · records' && <LibraryHistogram chart={chart} />}
      {result.joinedSource && <details><summary>Second input · {result.joinedSource.name} v{result.joinedSource.number}</summary>SHA-256 <code>{result.joinedSource.sha256}</code></details>}
      {result.additionalSources?.map((p,i)=><details key={p.id}><summary>Input {i+3} · {p.name} v{p.number}</summary>SHA-256 <code>{p.sha256}</code></details>)}
      {result.storedPipeline ? <StoragePipeline data={result.storedPipeline} file={result.inspection.name} text={text} /> : chart.axis === 'Workflow steps' ? <>
        <ol>{text.split('\n').slice(1, -2).map((step, i) => <li key={i}>{step}</li>)}</ol>
        {text.split('\n').slice(-2).map((line,i) => <p key={i}>{line}</p>)}
        {!preview && <p>Immediately after this preview, type <strong>Run it on @</strong> and choose one or two CSV or TSV files from the same folder.</p>}
      </> : result.storedFit ? <StoredEstimates sensitivity={sensitivity} siteFindings={siteFindings} plan={result.storedPlan} fit={result.storedFit} title={chart.title} summary={text} sources={result.joinedSource ? [result.inspection, result.joinedSource,...(result.additionalSources??[])] : [result.inspection]} /> : chart.axis === 'First dimension' ? (
        <table>
          <thead><tr><th>Field</th><th>Shape</th><th>Type</th></tr></thead>
          <tbody>{text.split('\nLocal Podman ·')[0].split('\n').slice(1).map(line => {
            const [name, shape, kind] = line.split(' · ')
            return <tr key={name}><th scope="row">{name}</th><td>{shape}</td><td>{kind}</td></tr>
          })}</tbody>
        </table>
      ) : (
        <table><tbody>{chart.rows.map(row => <tr key={row.label}>
          <th scope="row">{row.label}</th><td>{row.value.toLocaleString()}</td>
        </tr>)}</tbody></table>
      )}
      {text.includes('\nLocal Podman ·') && <details><summary>Runner and method</summary>
        <pre>{text.slice(text.indexOf('\nLocal Podman ·') + 1)}</pre>
      </details>}
      <details><summary>File fingerprint</summary>SHA-256 <code>{result.inspection.sha256}</code></details>
      {investigate && result.storedPlan && result.storedFit?.investigation && !chart.synthetic && <>
        {investigate.linked && <button type="button" className="link" onClick={() => investigate.jump(investigate.linked!.id)}>View literature comparison</button>}
        <FindingInvestigation stored action={investigate} variant={false}
          point={{index: 0, label: result.storedPlan.predictors![0], detail: 'Primary exposure'}}
          endpoint={result.storedPlan.event || result.storedPlan.field || 'Outcome'} />
      </>}
      {ask && <button type="button" className="subtle" onClick={() => ask()}>Ask about this summary</button>}
    </section>
  )
  const index = picked ?? (figure ? initialIndex(figure) : 0)
  const selected = selectedValue(chart, figure, index)
  const contrast = result.run?.settings.kind === 'workflowComparison'
  const workflow = result.run?.settings.kind === 'workflow' && result.run.files?.length
    ? text.split(/\n\n(?=Step \d+ · |Missing-data sensitivity · )/)
    : undefined
  const detail = factors && text.split('\n').slice(4,4+chart.rows.length)[index]
  const point = detail ? {...selected, detail: selected.detail + ' · ' + detail} : selected
  const coefficients =
    figure?.kind === 'scatter' &&
    chart.rows.length > 0 &&
    chart.rows.every((r) => ['Pearson r', 'Spearman ρ'].includes(r.label) && Math.abs(r.value) <= 1)
      ? chart.rows.map(({ label, value }, i) => ({
          index: i,
          label,
          detail: figure.x + ' vs ' + figure.y + ' · ' + label + ' = ' + value,
        }))
      : undefined
  const lo = Math.min(0, ...chart.rows.map((r) => r.value)),
    hi = Math.max(0, ...chart.rows.map((r) => r.value))
  const percent = (v: number) => (100 * (v - lo)) / (hi - lo || 1)
  return (
    <section className="result-card" aria-label="Analysis snapshot">
      <div className="result-figure">
        <small>
          {chart.synthetic ? 'Synthetic example · ' : ''}
          {figure || chart.bounds ? 'Interactive chart' : 'Analysis snapshot'}
        </small>
        <h3>{chart.title}</h3>
        {limitation && <p className="notice" role="note">{limitation.trim()}. Solvio ran the method named above on every row with the needed values.</p>}
        {result.librarySource && <details><summary>Library input · {result.librarySource.name} v{result.librarySource.number}</summary>SHA-256 <code>{result.librarySource.sha256}</code></details>}
        {workflow && <p>{workflow[0]}</p>}
        <ReviewedColumns settings={result.run?.settings} />
        {result.run?.template && <details><summary>Workflow template · v{result.run.template.number}</summary>SHA-256 <code>{result.run.template.sha256}</code></details>}
        {(workflow || contrast) && result.run?.pythonCheck && (
          <small>At save time, the browser reported matching estimates and contributing rows{contrast ? ' in both files and matching differences' : ''} in Python {result.run.pythonCheck.python}.</small>
        )}
        {factors && <><p>{text.split('\n')[1]}</p><p>{text.split('\n')[2]}</p></>}
        {validationRun && <p>{text.split('\n')[1]}</p>}
        {comparison && <StudyText snapshot={result} lead />}
        {result.pipelineResult && figure?.kind === 'volcano' && (
          <PipelineRecord
            proof={result.pipelineResult}
            figure={figure}
            index={index}
            authorize={authorize}
          />
        )}
        {result.run?.settings.kind==='adjustedCohorts' && result.run.settings.plan.spline &&
          <SplineResults plan={result.run.settings.plan} curve={result.run.settings.plan.spline} text={text} preview={preview}/>}
        {chart.bounds ? <AdjustedPlot chart={chart} select={preview ? undefined : select} picked={picked}/> : contrast ? <PairedCoverage chart={chart}/> : factors ? <FactorPlot chart={chart} select={preview ? undefined : select} picked={picked} /> : validationRun ? <ValidationScores chart={chart} select={preview ? undefined : select} picked={picked} /> : figure ? (
          <div className="chat-figure">
            <ChatFigureView
              figure={figure}
              synthetic={chart.synthetic}
              index={index}
              select={select}
            />
          </div>
        ) : (
          <>
            <p>{chart.axis}</p>
            <div className="result-bars">
              {chart.rows.map(({ label, value }, i) => (
                <div key={i} data-selected={picked === i}>
                  <span>
                    {preview ? (
                      label
                    ) : (
                      <button
                        className="link"
                        type="button"
                        aria-pressed={picked === i}
                        onClick={() => select(i)}
                      >
                        {label}
                      </button>
                    )}
                  </span>
                  <div aria-hidden="true">
                    <i
                      style={{
                        left: percent(Math.min(value, 0)) + '%',
                        width: Math.abs(percent(value) - percent(0)) + '%',
                        background: value < 0 ? '#5784cd' : undefined,
                      }}
                    />
                    <b style={{ left: percent(0) + '%' }} />
                  </div>
                  <strong title={String(value)}>{+value.toPrecision(5)}</strong>
                </div>
              ))}
            </div>
          </>
        )}
        {(figure || picked !== undefined) && (
          <div className="chart-choice">
            <div aria-live="polite">
              <strong>{point.label}</strong>
              <p>{point.detail}</p>
              {figure?.kind === 'proteomics' && (
                <p>{proteinInterpretation(figure.proteins[index])}</p>
              )}
            </div>
            {ask && (
              <button type="button" className="subtle" onClick={() => ask(point)}>
                Ask about selection <ArrowUpRight size={15} />
              </button>
            )}
          </div>
        )}
      </div>
      {investigate?.refit && !chart.synthetic && (
        <button type="button" className="subtle" onClick={investigate.refit}>
          Test an alternative on the original data
        </button>
      )}
      {investigate?.methods && !chart.synthetic && (
        <button type="button" className="subtle" onClick={investigate.methods}>
          Check robustness with PubMed
        </button>
      )}
      {investigate?.planned && !chart.synthetic && (
        <div className="task-progress">
          <strong>Analysis saved</strong>
          {investigate.linked ? (
            <button className="link" onClick={() => investigate.jump(investigate.linked!.id)}>
              PubMed investigation ·{' '}
              {investigate.linked.status === 'complete' && !investigate.linked.sources.length
                ? 'No records retained'
                : investigate.linked.status}{' '}
              ↗
            </button>
          ) : figure?.kind === 'scatter' && !coefficients ? (
            <span>
              No correlation coefficient is available. Save a summary with an estimate to compare.
            </span>
          ) : (
            <span>Next · Review a finding and choose public search terms.</span>
          )}
        </div>
      )}
      {investigate &&
        !chart.synthetic &&
        (figure?.kind !== 'scatter' || !!coefficients) &&
        (figure || picked !== undefined || chart.rows.length === 1 || investigate.planned) && (
          <FindingInvestigation
            key={coefficients ? 'coefficients' : figure?.kind === 'survival' || figure?.kind === 'regression' ? figure.kind : index}
            action={investigate}
            endpoint={
              figure?.kind === 'survival'
                ? [figure.endpoint + ' from ' + figure.origin,
                    figure.competing && 'competing event ' + figure.competing,
                    figure.adjusted?.checks?.predictors.length && 'adjusted for ' + figure.adjusted.checks.predictors.join(', '),
                  ].filter(Boolean).join(' · ')
                : figure?.kind === 'regression' ? figure.outcome : undefined
            }
            statistics={coefficients}
            pathways={figure?.kind === 'volcano' ? figure.pathways : undefined}
            point={point}
            variant={figure?.kind === 'association'}
          />
        )}
      {figure?.kind === 'volcano' && figure.pathways && investigate?.anotherCohort && (
        <button type="button" className="subtle" onClick={investigate.anotherCohort}>
          Analyze another cohort
        </button>
      )}
      {contrast ? <section aria-label="Compared workflow findings">
        {text.split('\n'+chart.axis+'\n')[0].split('\n\n').map((block,i)=>{
          const [label,...lines] = block.split('\n')
          return <div key={i}>{i>0 && <strong>{label}</strong>}<p style={{whiteSpace:'pre-line'}}>{lines.join('\n')}</p></div>
        })}
      </section> : workflow ? (
        <section aria-label="Workflow findings">
          {workflow.slice(1).map((step, i) => {
            const [title, ...lines] = step.split('\n')
            return <div key={i}><strong>{title}</strong><p>{lines.join('\n')}</p></div>
          })}
        </section>
      ) : <details open={expanded}>
        <summary>
          {comparison
            ? 'Competing explanations, sensitivity and methods'
            : factors ? (result.run?.settings.kind==='factors' && result.run.settings.plan.transport ? 'Strategy selection, uncertainty and test results' : 'Competing explanations, model checks and methods') : validationRun ? 'Calibration, case mix and model checks' : chart.bounds ? 'Population differences, sensitivity and methods' : study ? 'Model results and methods' : 'Summary and values'}
        </summary>
        {validationRun || factors ? text.split('\n').slice(factors ? 3 : 2, -chart.rows.length - 1).map((line,i) => <p key={i}>{line}</p>) : study || chart.bounds ? <StudyText snapshot={result} /> : <p>{text}</p>}
      </details>}
      {ask && (
        <button type="button" className="subtle" onClick={() => ask()}>
          Ask about this result <ArrowUpRight size={15} />
        </button>
      )}
      {!figure && kind && restore && (
        <button type="button" className="subtle" onClick={restore}>
          Restore {plotNames[kind]}
        </button>
      )}
      {!preview && !result.run && !result.pipelineResult && kind === 'volcano' && (
        <p>
          Saved without replay settings. To change the analysis, use /expression with the original
          table and save the chart and settings together.
        </p>
      )}
      {!preview && (result.run || study) && <StudyDownloads snapshot={result} />}
      {result.run && open && <RunReplay snapshot={result} open={open} />}
      {children}
    </section>
  )
}

export function BringToChat({
  build,
  note = 'The file stays local.',
  allowSynthetic = false,
  proteinInput,
  plot,
  source,
}: {
  note?: string
  allowSynthetic?: boolean
  proteinInput?: import('./proteomics').ProteinFigure['recheck']
  build: () => Snapshot
  plot?: () => ChatFigure
  source?: () => RunSource
}) {
  const save = useContext(ResultBridge)
  const dock = useContext(ResultDock)
  const [synthetic, mark] = useState(false)
  const [keep, choose] = useState<boolean>()
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  if (!save) return null
  let summary: Snapshot
  let figure: ChatFigure | undefined
  let record: RunSource | undefined
  try {
    summary = build()
    if (allowSynthetic && synthetic)
      summary = {
        ...summary,
        chart: { ...summary.chart, synthetic: true },
        text: 'Synthetic example · ' + summary.text,
      }
    record = source?.()
    const data = plot?.()
    if (data && fitsChat(data)) figure = data
  } catch (e) {
    return <p role="status">{(e as Error).message}</p>
  }
  const validation = record?.settings.kind === 'regression' && !!record.settings.plan.external
  const replay = keep ?? summary.chart.synthetic
  const editable = !!(record?.input || proteinInput) && !!figure && !summary.chart.synthetic
  async function storeResult(withChart: boolean, withSettings = replay) {
    if (!save || busy) return
    wait(true)
    fail('')
    try {
      const run = record?.input && withSettings ? await makeRecord(record) : undefined
      const selected = figure?.kind === 'proteomics' && withSettings && proteinInput
        ? { ...figure, recheck: proteinInput } : figure
      await save({ ...summary, figure: withChart ? selected : undefined, run })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const actions = (
    <section className="chart-save" aria-label="Keep result in chat">
      <div className="chart-save-actions">
        <strong>
          <MessagesSquare size={16} /> Continue in chat
        </strong>
        {(validation ? !!figure : editable && !replay) && (
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => void storeResult(true, true)}
          >
            Save chart and settings
          </button>
        )}
        {figure && !validation && (
          <button
            type="button"
            className={editable && !replay ? 'subtle' : 'primary'}
            disabled={busy}
            onClick={() => void storeResult(true)}
          >
            {editable && !replay ? 'Save chart only' : 'Save chart to chat'}
          </button>
        )}
        <button
          type="button"
          className={figure ? 'subtle' : 'primary'}
          disabled={busy}
          onClick={() => void storeResult(false, validation ? false : replay)}
        >
          Save summary only
        </button>
      </div>
      {editable && !validation && (
        <small>
          For follow-up changes, save settings with the chart. Chat stores settings and
          fingerprints. The original file stays in this tab. Keep it for replay after leaving.
        </small>
      )}
      <small>
        {validation
          ? 'Charts save aggregate results, labels, settings and file fingerprints. Keep the originals for replay. Check small groups before saving.'
          : figure
          ? disclosure(figure)
          : plot
            ? 'Chart too large for chat. Export it before leaving.'
            : 'Review the summary before saving.'}{' '}
        {validation ? 'Files stay local.' : note} Saving calls no model.
      </small>
      <details>
        <summary>Review summary and settings</summary>
        {allowSynthetic && (
          <label className="save-interactive">
            <input
              type="checkbox"
              checked={synthetic}
              onChange={(e) => mark(e.target.checked)}
              disabled={busy}
            />
            Mark as synthetic example
          </label>
        )}
        <p>{summary.text}</p>
        <p>
          Check for sensitive labels and small groups. Only the summary and a selection you choose
          go to the model when you ask about this result. Export full results before saving.
        </p>
        {validation && record?.input && <SettingsPreview settings={record.settings} input={record.input} />}
        {!validation && record?.input && (
          <>
            <label className="save-interactive">
              <input
                type="checkbox"
                checked={replay}
                disabled={busy}
                onChange={(e) => choose(e.target.checked)}
              />
              <span>
                Save settings for replay
                <small>
                  Store column positions, settings and fingerprints. Keep your original file.
                </small>
              </span>
            </label>
            {replay && <SettingsPreview settings={record.settings} input={record.input} />}
          </>
        )}
      </details>
      {error && <p role="alert">{error}</p>}
    </section>
  )
  return dock ? createPortal(actions, dock) : actions
}

export function InteractiveOption({
  figure,
  interactive,
  busy,
  include,
}: {
  figure: ChatFigure
  interactive: boolean
  busy: boolean
  include: (on: boolean) => void
}) {
  return (
    <label className="save-interactive">
      <input
        type="checkbox"
        disabled={busy}
        checked={interactive}
        onChange={(e) => include(e.target.checked)}
      />
      <span>
        <strong>Include interactive chart</strong>
        <small>Also store on this Solvio server · {disclosure(figure)}</small>
      </span>
    </label>
  )
}
