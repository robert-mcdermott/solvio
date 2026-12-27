import { externalTrajectory, trajectorySites } from './trajectoryIntent.ts'
import { mixedGoal } from './mixed.ts'
import { requestsPathways } from './expressionIntent'
import { useEffect, useRef, useState } from 'react'
import { Route, X } from 'lucide-react'
import { request, type ResearchModel } from './api'
import { providerNames } from './ResearchOptions'
import { callLabel, type CallUsage } from './usage'
import { skills } from './skillCatalog'
import { intervalExecution, routeLabel } from './execution'
import { autoMissingGoal, poolingGoal, multivariableGoal, siteGoal, transportGoal, validationGoal } from './regressionPlan'
import { exploratoryGoal } from './exploratoryGoal'
import { generatedGoal } from './generatedAnalysis'
import { isTable, tableTypes } from './tableFiles'
import { asksAboutData } from './toolSuggestions'
import type { Method, SearchPlan, SuggestedPlan } from './toolSuggestions'

function needsColumns(id: Method): id is 'plan_browser' | 'plan_workflow' {
  return id === 'plan_browser' || id === 'plan_workflow'
}
type Plan = SuggestedPlan | { kind: 'clarify'; question: string; id: string }

export function ChatPlanner({
  model,
  initial,
  inspectTable,
  submitGoal,
  source,
  pubmed,
  reasoning,
  policy,
  goal,
  edit,
  close,
  review,
  analyze,
  methods,
}: {
  inspectTable: (file: File) => void
  submitGoal?: boolean
  initial?: SuggestedPlan
  source?: File
  pubmed: boolean
  model: ResearchModel
  reasoning: string
  policy: string
  goal: string
  edit: (text: string) => void
  close: () => void
  review: (plan: SearchPlan) => void
  analyze: (method: Method, file?: File, evidence?: boolean) => void
  methods: () => void
}) {
  const picker = useRef<HTMLInputElement>(null)
  const [plan, setPlan] = useState<Plan | undefined>(initial)
  const [local, setLocal] = useState(!!initial)
  const interval = plan?.kind === 'table' && plan.id === 'plan_browser' && intervalExecution(goal)
  const generated = plan?.kind === 'table' && plan.id === 'plan_browser' && generatedGoal(goal)
  const multi = plan?.kind === 'table' && plan.id === 'plan_browser' && multivariableGoal(goal)
  const external = mixedGoal(goal)?externalTrajectory(goal):multi && validationGoal(goal)
  const sites=external && siteGoal(goal)
  const transport = external && transportGoal(goal)
  const inquiry = plan?.kind === 'table' && plan.id === 'plan_browser' && exploratoryGoal(goal)
  const offerTable = !plan || plan.kind === 'clarify'
  const [error, setError] = useState('')
  const [usage, setUsage] = useState('')
  const [busy, setBusy] = useState(false)
  const controller = useRef<AbortController | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    input.current?.focus({ preventScroll: true })
    // Only a direct Send enables this. Preview, edits and retries stay manual.
    const start = submitGoal ? window.setTimeout(() => void suggest(), 0) : undefined
    return () => {
      window.clearTimeout(start)
      controller.current?.abort()
    }
  }, [])
  async function suggest() {
    if (busy || plan || !goal.trim() || goal.length > 2000) return
    const token = new AbortController()
    controller.current = token
    setLocal(false)
    setBusy(true)
    setPlan(undefined)
    setUsage('')
    setError('')
    try {
      const response = await request(
        'analysis/plan',
        'POST',
        {
          target: 'chat',
          question: goal.trim(),
          route: model.id,
          model: model.model,
          modelVersion: model.version,
          provider: model.provider,
          reasoning,
          searchPolicy: policy,
        },
        token.signal,
      )
      const reply: {
        toolId: string
        toolVersion: number
        plan: Plan
        usage: CallUsage[]
      } = await response.json()
      if (reply.toolId !== 'plan_chat' || reply.toolVersion !== 2)
        throw new Error('The planner changed. Refresh before trying again.')
      setPlan(reply.plan)
      setUsage(reply.usage.map(callLabel).join(' · '))
    } catch (e) {
      if (!token.signal.aborted) setError((e as Error).message)
    } finally {
      if (!token.signal.aborted) setBusy(false)
    }
  }
  function select(source: File) {
    if (plan?.kind !== 'table') return
    const large = plan.id === 'association'
    if (large ? !/\.(csv|tsv)(\.gz)?$/i.test(source.name) : !isTable(source.name))
      return setError(
        large
          ? 'Choose a CSV or TSV table for this method.'
          : 'Choose a CSV, TSV or Excel table for this method.',
      )
    analyze(plan.id, source, plan.evidence)
  }
  return (
    <section className="task-plan" aria-label="Plan a task">
      <header>
        <h2>
          <Route size={20} /> Plan a task
        </h2>
        <button className="link" onClick={close}>
          <X size={16} /> Back to chat
        </button>
      </header>
      <label htmlFor="task-goal">What do you want to find out?</label>
      <textarea
        id="task-goal"
        ref={input}
        rows={3}
        maxLength={2000}
        value={goal}
        disabled={busy}
        placeholder="Describe a dataset and comparison, or ask a question about published research."
        onChange={(e) => {
          setPlan(undefined)
          setError('')
          setUsage('')
          edit(e.target.value)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
            e.preventDefault()
            void suggest()
          }
        }}
      />
      {offerTable && !busy && (asksAboutData(goal) || error || plan?.kind === 'clarify') && (
        <div className="task-step">
          <strong>Are you working from a table?</strong>
          <p>
            Start with a public CSV, TSV or Excel file. Solvio checks the columns and missing values in your
            browser. You can review the method before running it.
          </p>
          <input
            ref={picker}
            hidden
            type="file"
            aria-label="Table for local review"
            accept={tableTypes}
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) inspectTable(file)
            }}
          />
          <div className="task-actions">
            <button className="primary" onClick={() => picker.current?.click()}>
              Check my table
            </button>
            {pubmed && goal.trim() && goal.length <= 2000 && asksAboutData(goal) && (
              <button
                className="subtle"
                onClick={() => {
                  setPlan({ kind: 'search', sources: ['PubMed'] })
                  setLocal(true)
                  setError('')
                  setUsage('')
                }}
              >
                Look for published evidence instead
              </button>
            )}
          </div>
        </div>
      )}
      {plan && local ? (
        <small>
          Suggested in this browser · No model call.{' '}
          <button className="link" onClick={() => setPlan(undefined)}>
            Use model planning instead
          </button>
        </small>
      ) : (
        <small>
          One call to {providerNames[model.provider] || model.provider} / {model.model} with this
          goal and available tools. No files or chat history. The planner considers approved
          research databases and excludes general web search.
        </small>
      )}
      {goal.length > 2000 && <p role="alert">Shorten the goal to 2,000 characters.</p>}
      {!plan && (
        <div className="task-actions">
          <button
            className="primary"
            disabled={busy || !goal.trim() || goal.length > 2000}
            onClick={suggest}
          >
            {busy ? 'Choosing tools…' : error ? 'Retry planning' : 'Suggest a plan'}
          </button>
        </div>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      <div aria-live="polite">
        {plan && (
          <small>
            Proposed only · No search or calculation has run
            {usage && ' · ' + usage}
          </small>
        )}
        {plan?.kind === 'clarify' && (
          <div className="task-step">
            <strong>{plan.question}</strong>
            <p>Update your goal above to try again.</p>
            <button className="subtle" onClick={() => input.current?.focus()}>
              Edit goal
            </button>
          </div>
        )}
        {plan?.kind === 'table' && (
          <div
            className="task-step"
            onDrop={(e) => {
              e.preventDefault()
              e.stopPropagation()
              if (e.dataTransfer.files.length === 1) select(e.dataTransfer.files[0])
              else setError('Drop one table at a time.')
            }}
            onDragOver={(e) => {
              e.preventDefault()
              e.stopPropagation()
              e.dataTransfer.dropEffect = 'copy'
            }}
          >
            <strong>
              {mixedGoal(goal) || multi || inquiry || generated ? plan.name : interval
                ? 'Bootstrap interval for the ' + interval.request.statistic + ' · ' + routeLabel(interval.route)
                : plan.id === 'plan_workflow'
                  ? 'Multi-step table analysis'
                  : plan.id === 'plan_browser'
                    ? 'Descriptive analysis'
                    : plan.name}
            </strong>
            <ol>
              <li>{external ? 'Start with the training CSV or TSV.' : (plan.id === 'association' ? 'Choose or drop a CSV or TSV here.' : 'Choose or drop a CSV, TSV or Excel file here.')} {plan.requires.replace(/\.$/, '')}.</li>
              <li>
                {mixedGoal(goal) ? 'Review the participant ID, numeric time, continuous outcome and optional group.' : poolingGoal(goal) && autoMissingGoal(goal) ? 'Inspect missingness and check which methods are supported.' : poolingGoal(goal) ? 'Check outcome coding and predictors. Only continuous predictors with nested gaps can be imputed.' : sites && transport ? 'Choose a separate calibration table to compare alternative models and corrections.' : sites ? 'Choose one independent validation table containing a site column and the same measurements as training.' : transport ? 'Confirm the model and choose a second table to compare alternative models and corrections.' : external ? 'Review the outcome, predictor and adjustments. Then choose a second cohort with matching headers, units and coding.' : multi ? 'Check the proposed adjustments and confirm that they precede the exposure. Solvio compares models on the same rows.' : inquiry ? 'Solvio profiles the table and checks the roles of the columns in this browser.' : generated ? 'Check the selected method, columns and missing values. The browser independently checks the Python results.' : interval
                  ? 'Check the measurement, unit and missing values. Review the Python calculation before approving a run.'
                  : plan.id === 'plan_browser'
                    ? 'Review the suggested calculation here. If the columns are unclear, you can review labels before asking the model. Rows stay in the browser.'
                    : plan.id === 'plan_workflow'
                      ? 'Review the steps matched to your columns. If anything is unclear, review labels before asking the model for help. Rows stay in the browser.'
                      : 'Review the columns and analysis settings in this chat.'}
              </li>
              <li>
                {mixedGoal(goal) ? trajectorySites(goal)?'Reserve at least two other sites in a second table. Compare population, measurement and missingness patterns and test corrections.':external?'Fit on the first cohort and score the frozen model on the second.':'Compare time trends and check uncertainty from missing visits.' : poolingGoal(goal) && autoMissingGoal(goal) ? 'Compare complete cases with pooled fits when supported. Review any exclusions before fitting.' : poolingGoal(goal) ? 'Fit 20 completed datasets, pool uncertainty and compare against complete cases.' : sites && transport ? 'Add one untouched test table with a site column. Compare the frozen models at each site.' : sites ? 'Compare errors across sites without changing the training model. Both tables stay in this browser.' : transport ? 'Supply a third, untouched cohort to evaluate the frozen alternatives and missing predictor strategies.' : external ? 'Compare predictions on the second cohort and check population differences. Both files stay in this browser.' : multi ? 'Inspect changes in the estimate, missing data and influential rows. Export the full report or save it in chat.' : inquiry ? 'Review the primary analysis, sensitivity check and illustrated report. Save the results to this chat when ready.' : generated || (interval && interval.route.target !== 'browser')
                  ? 'Check the installed runner. Only approved numeric inputs go to a container.'
                  : 'Run in this browser and inspect the results.'}
                {!plan.evidence && !needsColumns(plan.id) && (
                  <div>
                    <small>{skills[plan.id].output}</small>
                  </div>
                )}
              </li>
              {plan.id === 'differential_expression' && requestsPathways(goal) && (
                <li>
                  Test Reactome pathways against all matched human gene symbols. Review coverage and
                  adjusted p-values.
                </li>
              )}
              {plan.evidence && (
                <li>
                  {plan.id === 'differential_expression' && requestsPathways(goal)
                    ? 'Save the chart and settings. Review one finding or up to three enriched pathways, then approve the PubMed searches.'
                    : 'Save the result and goal to this chat. Pick one finding, review two public search terms and approve a PubMed comparison.'}{' '}
                  The file stays in this browser.
                </li>
              )}
            </ol>
            {pubmed && (
              <label className="task-evidence">
                <input
                  type="checkbox"
                  checked={!!plan.evidence}
                  onChange={(event) => setPlan({ ...plan, evidence: event.target.checked })}
                />
                Compare a saved finding with published evidence
              </label>
            )}
            <div className="task-actions">
              <input
                hidden
                ref={file}
                type="file"
                aria-label="Planned analysis table"
                accept={plan.id === 'association' ? '.csv,.tsv,.csv.gz,.tsv.gz' : tableTypes}
                onChange={(e) => {
                  const source = e.target.files?.[0]
                  e.target.value = ''
                  if (source) select(source)
                }}
              />
              {source && (
                <button className="primary" onClick={() => select(source)}>
                  Use {source.name}
                </button>
              )}
              <button
                className={source ? 'subtle' : 'primary'}
                onClick={() => file.current?.click()}
              >
                {external
                  ? 'Choose training table'
                  : plan.id === 'association'
                    ? 'Choose CSV or TSV'
                    : 'Choose CSV, TSV or Excel'}
              </button>
              {!plan.evidence && !needsColumns(plan.id) && (
                <button className="subtle" onClick={() => analyze(plan.id)}>
                  Try synthetic data
                </button>
              )}
            </div>
          </div>
        )}
        {(plan?.kind === 'search' || plan?.kind === 'investigation') && (
          <div className="task-step">
            <strong>{plan.kind === 'search' ? 'Focused search' : 'Adaptive investigation'}</strong>
            <ol>
              <li>
                {plan.kind === 'search' ? 'Prepare terms for' : 'Plan up to three searches from'}{' '}
                {plan.sources.join(', ')}.
              </li>
              <li>Check the proposed terms and sources before allowing any public lookup.</li>
              <li>
                {plan.kind === 'search'
                  ? 'Review retrieved records and citations in chat.'
                  : 'Use the first results to choose among approved searches or stop early. Review evidence and gaps in chat.'}
              </li>
            </ol>
            <p>
              Continuing adds a turn to this chat. Preparing queries may use another model call
              {plan.kind === 'search' ? ' and recent questions from this chat.' : '.'}
            </p>
            <button className="primary" onClick={() => review(plan)}>
              Prepare searches for review
            </button>
          </div>
        )}
      </div>
      <button className="link" onClick={methods} disabled={busy}>
        Choose a table method myself
      </button>
    </section>
  )
}
