import { libraryFile } from './libraryInput'
import { originalTable, tableTypes } from './tableFiles'
import { LocalSiteKey, useValidationTable } from './ValidationTable'
import { RegressionPlot } from './RegressionPlot'
import { studyMethods } from './studyAnalysis'
import { cohortFile } from './cohort'
import { useState } from 'react'
import { RotateCcw, CheckCircle2 } from 'lucide-react'
import { Modal } from './Dialogs'
import { matchInput, reproduce, changes, type Settings, type ReopenedRun } from './chatReplay'
import { readDataset, walkingFile, type Dataset } from './dataset'
import type { Snapshot } from './resultSummary'
import type { Attachment } from './api'
import { skillExample } from './ResearchSkills'
import './run-replay.css'

export type OpenRun = (file: File, run: Omit<ReopenedRun, 'source'>) => string | undefined

const examples = {
  exploratory: 'paired_outcomes',
  regression: 'paired_outcomes',
  table: 'paired_outcomes',
  workflow: 'paired_outcomes',
  forest: 'forest_plot',
  expression: 'differential_expression',
  survival: 'kaplan_meier',
} as const
const methods = {
  moderated: 'Moderated t-test',
  welch: 'Welch t-test',
  import: 'Imported estimates',
  summary: 'Numeric summary',
  counts: 'Category counts',
  groups: 'Group comparison',
  followup: 'Baseline by follow-up status',
  scatter: 'Correlation',
}
function describe(s: Settings) {
  switch (s.kind) {
    case 'factors': return s.plan.transport ? ['Training, calibration and independent test', 'Paired correction checks'] : s.plan.external ? ['Frozen predictors','Independent cohort','Paired validation checks'] : ['Competing predictors', 'Five-fold comparison', 'Complete rows', 'Influence check']
    case 'adjustedCohorts': return s.plan.transport ? ['Frozen spline correction','Train A · select B · test C'] : [s.plan.binary?'Logistic regression':'Linear regression', 'A then B', 'Complete rows and sensitivity checks']
    case 'workflowComparison': return [s.plan.first.steps.length + ' steps on each file', 'A then B', 'Descriptive differences']
    case 'survivalValidation': return ['External Cox validation', s.plan.horizon+' '+s.plan.unit, 'Training and validation cohorts', 'Breslow ties']
    case 'mixed': return s.plan.compare ? ['Trajectory model comparison', 'Recorded visit times', 'Maximum likelihood and AIC', ...(s.plan.pool ? ['20 imputations for eligible gaps'] : []), ...(s.plan.external ? ['Separate validation cohort'] : [])] : ['Linear mixed model', 'Participant random intercept', 'Final outcome sensitivity']
    case 'exploratory':
      return ['Exploratory investigation', s.plan.outcome + ' by ' + s.plan.predictor, 'Complete rows and sensitivity refit']
    case 'regression':
      return [
        s.plan.site && s.plan.transport ? 'Recalibration · test site column '+s.plan.site.slice(1):s.plan.site?'Validation by site · column '+s.plan.site.slice(1):s.plan.transport?'Training, calibration and independent test':s.plan.external ? 'Separate validation cohort' : '',
        s.plan.refine ? 'Joint fit and five-fold cross-validation' : '',
        s.plan.patterns ? (s.plan.patterns === 'both' ? 'Interactions and curvature' : s.plan.patterns) : '',
        s.plan.investigation ? 'Multivariable investigation' : '',
        s.plan.event === undefined ? 'Linear regression' : 'Binary logistic regression',
        s.plan.outcome + ' on ' + s.plan.exposure,
        s.plan.adjust.length ? 'Adjusted for ' + s.plan.adjust.join(', ') : 'Unadjusted',
        'Complete rows',
      ]
    case 'cohort':
      return [
        'Cohort review',
        s.plan.numeric.length + s.plan.categories.length + ' baseline variables',
        s.plan.visits.length + ' visits',
        'Missing values · ' + s.plan.missing,
      ]
    case 'expression':
      return [
        methods[s.plan.method],
        s.plan.contrast + ' vs ' + s.plan.baseline,
        s.plan.correction + ' ≤ ' + s.filters.alpha,
        '|log₂ FC| ≥ ' + s.filters.minimum,
      ]
    case 'forest':
      return [
        s.plan.outcome,
        s.plan.comparison,
        s.plan.measure + ' · ' + s.plan.level + '% CI',
        s.omitted.length + ' excluded by reviewer',
      ]
    case 'survival':
      return [
        s.plan.endpoint,
        s.plan.competing ? 'Competing event · ' + s.plan.competing.name : '',
        s.plan.unit + ' from ' + s.plan.origin,
        s.time === null ? 'Cohort comparison' : 'Follow-up ' + s.time,
        s.plan.risks?.fineGray ? 'Fine–Gray' : '',
        s.plan.risks?.causeSpecific ? 'Cause-specific Cox' : '',
        s.plan.comparison?.cox ? 'Cox regression' : '',
        s.plan.comparison?.logRank ? 'Log-rank' : '',
      ]
    case 'workflow':
      return [
        s.plan.steps.length + ' steps',
        'Chart from step ' + (s.plan.focus + 1),
        ...s.plan.steps.map((step) => methods[step.operation]),
      ]
    case 'table':
      return [
        s.method ? studyMethods[s.method] : methods[s.plan.operation],
        [s.plan.x, s.plan.y].filter(Boolean).join(' and '),
        'Missing values · ' + s.plan.missing,
      ]
  }
}
export function SettingsPreview({
  settings,
  input,
  output,
  compact,
}: {
  settings: Settings
  input: string
  output?: string
  compact?: boolean
}) {
  return (
    <div className="run-settings">
      {!compact && <p>{describe(settings).filter(Boolean).join(' · ')}</p>}
      <details>
        <summary>Settings and fingerprints</summary>
        <p>
          Input SHA-256 <code>{input}</code>
        </p>
        {(settings.kind==='adjustedCohorts'||settings.kind==='workflowComparison') && <p>Second file SHA-256 <code>{settings.plan.external}</code></p>}
        {(settings.kind==='mixed'||settings.kind==='survivalValidation')&&settings.plan.external&&<p>Validation SHA-256 <code>{settings.plan.external}</code></p>}
        {(settings.kind === 'regression'||settings.kind==='factors') && settings.plan.external && (
          <p>{settings.plan.transport?'Calibration':'Validation'} SHA-256 <code>{settings.plan.external}</code></p>
        )}
        {(settings.kind === 'regression'||settings.kind==='factors'||settings.kind==='adjustedCohorts') && settings.plan.transport && (
          <p>Test SHA-256 <code>{settings.plan.transport}</code></p>
        )}
        {output && (
          <p>
            Result SHA-256 <code>{output}</code>
          </p>
        )}
        <p>
          {['table', 'workflow', 'workflowComparison', 'adjustedCohorts', 'regression', 'exploratory'].includes(settings.kind)
            ? 'Column c1 is the first column.'
            : 'Column indexes start at zero. −1 means no column selected.'}
        </p>
        <pre>{JSON.stringify(settings, null, 2)}</pre>
      </details>
    </div>
  )
}
export function RevisionLink({
  previous,
  current,
  jump,
}: {
  previous: Attachment
  current: Attachment
  jump: () => void
}) {
  if (previous.storedPlan && current.storedPlan)
    return <button type="button" className="link" onClick={jump}>↖ Previous investigation</button>
  if (!previous.run || !current.run) return null
  const diff = changes(previous.run.settings, current.run.settings)
  return (
    <div className="run-revision">
      <button type="button" className="link" onClick={jump}>
        ↖ Previous result
      </button>
      <span>
        {diff.length
          ? 'Changed settings · ' + diff.join(', ')
          : previous.run.output === current.run.output
            ? 'Same settings and result fingerprint'
            : 'Same settings · different calculation'}
      </span>
      <details>
        <summary>Compare summaries</summary>
        <div>
          {[previous, current].map((item, i) => (
            <section key={i}>
              <strong>{i ? 'This result' : 'Previous result'}</strong>
              <p>{item.text}</p>
            </section>
          ))}
        </div>
      </details>
    </div>
  )
}
export function useReplayInput(snapshot: Snapshot, localFile?: File) {
  const [input, setInput] = useState<{ file: File; table: Dataset }>()
  const [pending, wait] = useState(false)
  const [error, fail] = useState('')
  const run = snapshot.run
  function clear() {
    setInput(undefined)
    fail('')
  }
  async function choose(picked: File) {
    if (!run) return
    clear()
    wait(true)
    try {
      const file = await originalTable(picked, run.input)
      setInput({ file, table: await matchInput(file, run) })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }

  async function chooseExample() {
    if (!run) return
    const kind = run.settings.kind
    if (kind === 'adjustedCohorts' || kind === 'workflowComparison' || kind === 'factors' || kind === 'survivalValidation') return
    if (kind === 'mixed') return choose(walkingFile())
    if (kind === 'cohort') return choose(cohortFile())
    if (kind === 'table' || kind === 'workflow' || kind === 'regression' || kind === 'exploratory') {
      const file = walkingFile()
      if ((await readDataset(file)).sha256 === run.input) return choose(file)
    }
    return choose(skillExample(examples[kind]))
  }

  async function fromLibrary(second?: (f: File) => Promise<void>,third?:(f:File)=>Promise<void>) {
    if (!run?.files) return
    clear()
    wait(true)
    try {
      const [source, validation, test] = await Promise.all(run.files.map(pin => libraryFile(pin)))
      if (validation) await second?.(validation)
      if(test) await third?.(test)
      await choose(source)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const fields = run && (
    <>
      <p>
        Choose the unchanged original table. Solvio checks its SHA-256 fingerprint and repeats
        the calculation in this tab. No file upload or model call.
      </p>
      {localFile && !snapshot.chart.synthetic && (
        <button
          type="button"
          className="subtle"
          disabled={pending}
          onClick={() => void choose(localFile)}
        >
          Use table from this tab
        </button>
      )}
      {snapshot.chart.synthetic && run.settings.kind !== 'workflowComparison' && (
        <button type="button" className="subtle" disabled={pending} onClick={chooseExample}>
          Use built-in example
        </button>
      )}
      <label>
        Original table
        <input
          type="file"
          accept={tableTypes}
          disabled={pending}
          onChange={(e) => {
            const f = e.currentTarget.files?.[0]
            if (f) void choose(f)
            e.currentTarget.value = ''
          }}
        />
      </label>
      {input && (
        <p role="status">
          <CheckCircle2 size={16} /> Input matches · {input.file.name} · {input.table.rows.length}{' '}
          rows
        </p>
      )}
    </>
  )
  return { fields, input, clear, error, fail, pending, wait, fromLibrary }
}
export function RunReplay({ snapshot, open }: { snapshot: Snapshot; open: OpenRun }) {
  const [visible, show] = useState(false)
  const { fields, input, clear, error, fail, pending, wait, fromLibrary } = useReplayInput(snapshot)
  const [verified, setVerified] = useState<ReopenedRun['calculation']>()
  const run = snapshot.run
  const external = (run?.settings.kind === 'adjustedCohorts'||run?.settings.kind === 'workflowComparison'||run?.settings.kind === 'regression'||run?.settings.kind==='mixed'||run?.settings.kind==='factors'||run?.settings.kind==='survivalValidation') && run.settings.plan.external
  const transport = run?.settings.kind === 'regression'||run?.settings.kind==='factors'||run?.settings.kind==='adjustedCohorts' ? run.settings.plan.transport : undefined
  const validation = useValidationTable(
    external || undefined, undefined, !!transport, transport, false, false,
    run?.settings.kind === 'adjustedCohorts'||run?.settings.kind === 'workflowComparison',
  )
  if (!run) return null
  async function verify() {
    if (!input) return
    wait(true)
    fail('')
    try {
      setVerified(await reproduce(input.table, snapshot, validation.table,validation.test))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <button
        type="button"
        className="subtle"
        onClick={() => {
          clear()
          validation.clear()
          setVerified(undefined)
          show(true)
          if (run.files) void fromLibrary(validation.choose,'chooseTest' in validation ? validation.chooseTest : undefined)
        }}
      >
        <RotateCcw size={15} /> Reproduce analysis
      </button>
      {run.files && <small>Library input · {run.files.map(f => 'v' + f.number).join(' / ')}</small>}
      {visible && (
        <Modal
          title="Reproduce analysis"
          close={() => {
            if (!pending) {
              clear()
              validation.clear()
              setVerified(undefined)
              show(false)
            }
          }}
        >
          <div className="run-replay">
            <h3>{snapshot.chart.title}</h3>
            <SettingsPreview {...run} />
            {!verified && fields}
            {!verified && external && validation.fields}
            {error && <p role="alert">{error}</p>}
            {verified && input ? (
              <>
                <p role="status">
                  <CheckCircle2 size={16} /> Result fingerprint and saved values match. Check the
                  method and assumptions before interpretation.
                </p>
                {run.settings.kind==='regression' && <LocalSiteKey table={validation.test ?? validation.table} site={run.settings.plan.site} />}
                {verified.kind==='adjustedCohorts' ? <p>{verified.plan.transport?'All three files reproduce the selection and independent test.':'Both files reproduce the adjusted estimates and sensitivity checks.'}</p> : verified.kind==='workflowComparison' ? <p>Both files reproduce the saved estimates and row coverage.</p> : verified.kind==='factors' ? <p>The factor comparisons and prediction errors match the saved result.</p> : verified.kind==='survivalValidation' ? <p>The training model and external validation match the saved analysis.</p> : external && verified.kind==='mixed'? <><LocalSiteKey table={validation.table} site={verified.plan.site}/><p>The training fit and independent cohort scores match the saved chat result.</p></> : external && verified.kind === 'regression' ?
                  <RegressionPlot figure={verified.report.figure} /> :
                <button
                  type="button"
                  className="primary"
                  onClick={() => {
                    const issue = open(input.file, { table: input.table, calculation: verified })
                    if (issue) return fail(issue)
                    clear()
                    setVerified(undefined)
                    show(false)
                  }}
                >
                  Open full analysis
                </button>}
              </>
            ) : (
              <button
                type="button"
                className="primary"
                disabled={!input || pending || (!!external && !validation.ready)}
                onClick={() => void verify()}
              >
                {pending ? 'Checking…' : 'Recalculate in browser'}
              </button>
            )}
          </div>
        </Modal>
      )}
    </>
  )
}
