import { MixedStudy } from './MixedStudy'
import {
  asksForGuidance,
  clarificationChoices,
  inspectTable,
  missingRepair,
  privateColumn,
  type Advice,
} from './tableGuide'
import { RegressionStudy } from './RegressionStudy'
import { regressionForTable } from './regressionPlan'
import { MeasurementStudy } from './MeasurementStudy'
import { studyColumns } from './studyAnalysis'
import { ExploratoryStudy } from './InquiryPanel'
import { tableExecution, type PythonRoute } from './execution'
import { GeneratedAnalysis } from './GeneratedStudy'
import type { GeneratedGoal } from './generatedAnalysis'
import { analysisGoal } from './toolSuggestions'
import { InvestigationAnalysis } from './InvestigationAnalysis'
import { measurementIntent } from './measurementPlan'
import { ImportWorkflow } from './WorkflowManifest'
import { ReplayAnalysis, ReviewTable } from './DataAnalysis'
import { CohortPanel } from './CohortPanel'
import { wantsCohort, isCohortExample } from './cohort'
import { NextCheck } from './NextCheck'
import type { ReusedSkill } from './skillHistory'
import type { ReusedWorkflow } from './workflowHistory'
import { PlanControls, WorkflowPanel } from './WorkflowPanel'
import {
  exampleQuestion,
  modelWorkflow,
  suggestsWorkflow,
  startWorkflow,
  type WorkflowDraft,
} from './tableWorkflow'
import type { ReopenedRun } from './chatReplay'
import { ExpressionPanel } from './ExpressionPanel'
import { AssociationFilePanel } from './AssociationFilePanel'
import { ProteinPanel } from './ProteinPanel'
import { chatSkill } from './skillCatalog'
import { wantsExpression } from './expressionIntent'
import type { TableSkill } from './skillCatalog'
import { Survival } from './SurvivalPanel'
import { wantsSurvival } from './survival'
import { ForestPlot } from './ForestPlot'
import { isStudyExample, wantsForest } from './forest'
import { FitPanel, FitView, type FitDraft } from './FitPanel'
import { methods, fitPlan, suggestFit, wantsFit, type FitResult } from './fit'
import { SaveAnalysis, type SaveOptions } from './ProjectArtifacts'
import type { Saved, Reopened } from './artifacts'
import { ReplayBootstrap } from './ReplayBootstrap'
import { compareBootstrap } from './bootstrapReplay'
import { Provenance } from './DatasetImport'
import { publicBundle, type PublicSession } from './publicTables'
import { BootstrapHistory, BootstrapResult, BootstrapFigure } from './BootstrapResult'
import type { ReviewedRun, Verified } from './bootstrap'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  ArrowUp,
  ChartNoAxesCombined,
  ChevronLeft,
  FileSpreadsheet,
  FolderPlus,
  Layers,
  MonitorCheck,
  Settings2,
  Sparkles,
  X,
} from 'lucide-react'
import { download, request, versionLabel, type ToolVersion, type ResearchModel } from './api'
import { callLabel, type CallUsage } from './usage'
import { Modal } from './Dialogs'
import type { ReactNode } from 'react'
import type { FigureSettings, Replay, Result } from './replay'
import { VisitComparison, VisitReview } from './VisitPilot'
import type { VisitArtifact, Restored } from './visits'
import { AnalysisResults, defaultFigure } from './AnalysisResults'
import { readDataset, type Dataset } from './dataset'
import { profile } from './descriptive'
import {
  calculate,
  id,
  checkPlan,
  columnKind,
  coverage,
  index,
  directPlot,
  localPlan,
  modelPlan,
  operations,
  projection,
  fieldsFromProfile,
  type Field,
  type Plan,
  type Revision,
} from './dataPlans'
import { PythonDraft } from './PythonDraftReview'
import { tools, pythonPlan, type PythonPlan, type Suggestion } from './pythonDraft'
import './dataset-chat.css'

type Props = {
  linkEvidence?: (goal: string) => void
  investigation?: { id: string; question: string }
  fromChat?: ReopenedRun
  verifiedTable?: Dataset
  tableSkill?: TableSkill
  sample?: boolean
  saveOptions?: SaveOptions
  reopened?: Reopened
  projectWorkflow?: ReusedWorkflow
  projectSkill?: ReusedSkill
  publicSession?: PublicSession
  bootstrapPilot?: boolean
  visitPilot?: boolean
  restored?: Restored
  file: File
  initial: string
  columnPlan?: 'browser' | 'workflow'
  model?: ResearchModel
  reasoning: string
  exit: () => void
  attachText?: (question: string) => void
  planMeasurement?: (table: Dataset, question: string) => void
}

export function DatasetChat(props: Props) {
  const routedSkill =
    props.tableSkill ??
    (!props.columnPlan &&
      !props.projectSkill &&
      !props.investigation &&
      !props.restored &&
      !props.reopened &&
      !props.publicSession &&
      !props.fromChat &&
      !props.sample &&
      chatSkill(props.initial))
  const proteomics = routedSkill === 'proteomics'
  const association = routedSkill === 'association'
  const expression =
    props.projectSkill?.kind === 'expression' ||
    props.tableSkill === 'differential_expression' ||
    (!props.columnPlan &&
      !props.investigation &&
      !props.fromChat &&
      !props.tableSkill &&
      !props.sample &&
      !props.reopened &&
      !props.restored &&
      !props.publicSession &&
      wantsExpression(props.initial))
  const [table, setTable] = useState<Dataset | undefined>(props.fromChat?.table ?? props.verifiedTable)
  const [error, setError] = useState('')
  useEffect(() => {
    if (props.fromChat || props.verifiedTable || association) return
    let live = true
    readDataset(props.file, expression || proteomics)
      .then((data) => {
        if (live) setTable(data)
      })
      .catch((e) => {
        if (live) setError(e.message)
      })
    return () => {
      live = false
    }
  }, [props.file, expression, proteomics, association, props.fromChat, props.verifiedTable])
  if (association) return <AssociationFilePanel file={props.file} exit={props.exit} />
  if (!table)
    return (
      <div className="line-length dataset-loading">
        <p role={error ? 'alert' : 'status'}>{error || 'Reading table in this browser…'}</p>
        <button className="link" onClick={props.exit}>
          Close analysis
        </button>
        {error && !expression && !proteomics && !association && props.attachText && (
          <button className="subtle" onClick={() => props.attachText?.(props.initial)}>
            Attach as text to send with a question
          </button>
        )}
      </div>
    )
  if (props.investigation)
    return (
      <InvestigationAnalysis
        table={table}
        question={props.investigation.question}
        example={!!props.sample}
        model={props.model}
        reasoning={props.reasoning}
        exit={props.exit}
      />
    )
  const restored = props.fromChat?.calculation
  if (props.projectSkill?.kind === 'survival')
    return (
      <Survival
        table={table}
        project={props.projectSkill}
        saveOptions={props.saveOptions}
        exit={props.exit}
        back={props.exit}
      />
    )
  if (proteomics) return <ProteinPanel table={table} question={props.initial} exit={props.exit} />
  if (expression)
    return (
      <ExpressionPanel
        question={props.initial}
        saveOptions={props.publicSession ? undefined : props.saveOptions}
        project={props.projectSkill}
        replay={restored?.kind === 'expression' ? restored : undefined}
        table={table}
        exit={props.exit}
      />
    )
  return <Conversation {...props} table={table} />
}

function promptExamples(fields: Field[]) {
  const numbers = fields.filter(
    (f) => f.kind === 'number' && !/^(id|visit|row|index)$/i.test(f.label),
  )
  const group = fields.find((f) => f.kind === 'label')
  const a = numbers[0],
    b = numbers[1]
  const examples = []
  if (a && b) examples.push('Plot ' + b.label + ' versus ' + a.label + '. Treat NA as missing.')
  if (a && group)
    examples.push('Compare ' + (b || a).label + ' by ' + group.label + '. Treat NA as missing.')
  if (a) examples.push('Summarize ' + a.label + '. Treat NA as missing.')
  if (group) examples.push('Count categories in ' + group.label)
  return examples.slice(0, 3)
}

type Version = Revision & {
  saved?: Saved
  base?: Saved
  figure: FigureSettings
  coverage: string
  fit?: FitResult
  visits?: VisitArtifact
}
function title(v: Version) {
  if (v.fit) return methods[v.fit.plan.operation] + ' · Python fit'
  return v.visits ? 'Repeated visits' : operations[v.plan.operation]
}

function recover({ data, artifact }: Restored): Version[] {
  const r = data.report
  const plan: Plan = {
    operation: 'scatter',
    x: id(r.column.position - 1),
    y: id(r.yColumn.position - 1),
    missing: r.missingRule,
    unit: r.column.unit,
    yUnit: r.yColumn.unit,
  }
  return [
    {
      plan,
      source: 'Recalculated from matching table',
      question: 'Plot ' + r.yColumn.name + ' versus ' + r.column.name + '.',
      parent: null,
      figure: defaultFigure(),
      coverage: r.observed + ' of ' + r.input.rows + ' complete pairs',
    },
    {
      plan,
      source: 'Restored Python run · SciPy ' + artifact.profile.libraries.scipy,
      question: 'Compare participant means',
      parent: 0,
      figure: { ...defaultFigure(), width: 85 },
      coverage: r.observed + ' visits · ' + artifact.output.means.length + ' participants',
      visits: artifact,
    },
  ]
}

function TableReview({
  guide,
  primary,
  secondary,
  choose,
  notice,
  openAdvice,
}: {
  guide: ReturnType<typeof inspectTable>
  primary?: number
  secondary?: number
  choose: (primary?: number, secondary?: number) => void
  notice: string
  openAdvice: (advice: Advice) => void
}) {
  return (
    <section className="table-guide" aria-label="Table review">
      <h2>
        {guide.options.length > 1
          ? 'Suggested analyses'
          : guide.options.length
            ? 'Suggested analysis'
            : 'What would you like to explore?'}
      </h2>
      <small>
        Checked in this browser · {guide.missing.toLocaleString()} missing cells (blank, NA, N/A or
        NULL)
      </small>
      {guide.warnings.map((w) => (
        <p className="notice" key={w}>
          {w}
        </p>
      ))}
      {notice && <p role="status">{notice}</p>}
      {guide.focusable.length > 0 && (
        <div className="guide-focus">
          {['Primary measurement', 'Second measurement (optional)'].map((label, i) =>
            i && primary === undefined ? null : (
              <label key={label}>
                {label}
                <select
                  value={(i ? secondary : primary) ?? ''}
                  onChange={(e) => {
                    const index = e.target.value === '' ? undefined : Number(e.target.value)
                    if (i) choose(primary, index)
                    else choose(index)
                  }}
                >
                  <option value="">{i ? 'One measurement only' : 'Choose a measurement…'}</option>
                  {guide.focusable
                    .filter((c) => !i || c.index !== primary)
                    .map((c) => (
                      <option key={c.index} value={c.index}>
                        {c.name} · {c.missing} missing
                      </option>
                    ))}
                </select>
              </label>
            ),
          )}
        </div>
      )}
      {guide.options.map((option) => (
        <button className="table-suggestion" key={option.title} onClick={() => openAdvice(option)}>
          <ChartNoAxesCombined size={20} />
          <span>
            <strong>{option.title}</strong>
            <small>{option.reason}</small>
          </span>
          <ArrowRight size={17} />
        </button>
      ))}
      {!guide.options.length && !notice && (
        <p>
          Describe the outcome and variables you want to compare. You can review the method before
          running it.
        </p>
      )}
      {guide.options.length > 0 && (
        <small>Choose a suggestion to review it, or ask your own question below.</small>
      )}
    </section>
  )
}

function Conversation({
  linkEvidence,
  columnPlan,
  fromChat,
  projectWorkflow,
  tableSkill,
  sample,
  file,
  saveOptions,
  reopened,
  publicSession,
  restored,
  table,
  initial,
  exit,
  attachText,
  planMeasurement,
  visitPilot,
  bootstrapPilot,
  model,
  reasoning,
}: Props & { table: Dataset }) {
  const pairedSkill = tableSkill === 'paired_outcomes'
  const forestExample = useMemo(() => isStudyExample(table), [table])
  const [skillView, showSkillView] = useState<Exclude<TableSkill, 'paired_outcomes'> | undefined>(
    () => {
      if (tableSkill === 'forest_plot' || tableSkill === 'kaplan_meier') return tableSkill
      if (columnPlan || fromChat || sample || tableSkill || restored || reopened || publicSession)
        return
      if (wantsForest(initial)) return 'forest_plot'
      if (wantsSurvival(initial)) return 'kaplan_meier'
    },
  )
  const example =
    sample &&
    !reopened &&
    !publicSession &&
    !restored &&
    file.name === 'synthetic-oncology-fatigue.csv'
  const common = useMemo(() => profile(table, 'common'), [table])
  const fields = useMemo(() => fieldsFromProfile(common), [common])
  const [[primary, secondary], setFocus] = useState<[number?, number?]>([])
  const guideEnabled = !(
    sample ||
    fromChat ||
    restored ||
    reopened ||
    projectWorkflow ||
    publicSession ||
    tableSkill
  )
  const [execution] = useState(() => guideEnabled ? tableExecution(initial, fields) : undefined)
  const [mixed, setMixed] = useState(() =>
    execution?.kind === 'mixed' || fromChat?.calculation.kind === 'mixed' ? initial : undefined,
  )
  const [inquiry, investigate] = useState(() =>
    execution?.kind === 'exploratory' || fromChat?.calculation.kind === 'exploratory' ? initial : undefined,
  )
  const [generated, generate] = useState<{goal: GeneratedGoal; text: string} | undefined>(
    execution?.kind === 'generated' ? {goal: execution.goal, text: initial} : undefined,
  )
  const projectNotice = 'This Nextflow task requires a project with measurement workflows enabled. No file was sent.'
  const guide = useMemo(
    () => (guideEnabled ? inspectTable(table, primary, secondary, common) : undefined),
    [table, common, guideEnabled, primary, secondary],
  )
  const [manual, setManual] = useState<'columns' | Replay>()
  const [cohort, showCohort] = useState(
    () =>
      fromChat?.calculation.kind === 'cohort' ||
      (!tableSkill &&
        !fromChat &&
        !reopened &&
        !restored &&
        !publicSession &&
        !projectWorkflow &&
        !columnPlan &&
        ((sample && isCohortExample(table)) || wantsCohort(initial))),
  )
  const [saving, setSaving] = useState(false)
  const restoredChat = fromChat?.calculation
  const replay =
    reopened?.replay ??
    publicSession?.replay ??
    (restoredChat?.kind === 'table'
      ? {
          plan: restoredChat.plan,
          result: restoredChat.result,
          figure: undefined,
          verification: { matched: true },
        }
      : undefined)
  const [regression, reviewRegression] = useState(() =>
    restoredChat?.kind === 'regression'
      ? 'Reproduced from chat'
      : execution?.kind === 'multivariable' || (guideEnabled && !execution && regressionForTable(initial, common)) ? initial : undefined,
  )
  const [study, reviewStudy] = useState(() => {
    if (restoredChat?.kind === 'table' && restoredChat.method) {
      const question = 'Reproduced from chat'
      const choices = studyColumns(
        common,
        question,
        restoredChat.method === 'correlation' ? 'scatter' : 'groups',
      )
      if (choices) return { question, choices: { ...choices, plan: restoredChat.plan } }
    }
    if (!guideEnabled || execution || columnPlan === 'workflow') return
    const choices = studyColumns(common, initial)
    if (choices) return { question: initial, choices }
  })
  const [workflow, setWorkflow] = useState<WorkflowDraft | undefined>(() =>
    projectWorkflow
      ? {
          source: projectWorkflow.base.item.title + ' · v' + projectWorkflow.base.item.version,
          question: '',
          plan: projectWorkflow.plan,
        }
      : restoredChat?.kind === 'workflow'
        ? {
            question: '',
            source: 'Reproduced from chat',
            plan: restoredChat.plan,
            completed: { results: restoredChat.results, checks: restoredChat.checks ?? [] },
          }
        : execution?.kind === 'workflow'
          ? execution.workflow
          : undefined,
  )
  const proposal = publicSession?.suggestion
  const [question, setQuestion] = useState(
    proposal || replay ? '' : (publicSession?.question ?? initial),
  )
  const [versions, setVersions] = useState<Version[]>(() =>
    restored
      ? recover(restored)
      : replay
        ? [
            {
              question: reopened
                ? reopened.item.title
                : fromChat
                  ? 'Reproduced from chat'
                  : 'Replay saved public analysis',
              saved: reopened,
              source: reopened
                ? 'Recalculated from project table'
                : fromChat
                  ? 'Recalculated from matching table'
                  : 'Recalculated from verified CSV',
              plan: replay.plan,
              parent: null,
              figure: replay.figure ?? defaultFigure(),
              coverage: coverage(table, replay.plan),
            },
          ]
        : [],
  )
  const [current, setCurrent] = useState<number | null>(restored ? 1 : replay ? 0 : null)
  const [draft, setDraft] = useState<Revision | undefined>(() => {
    if (proposal) return { ...proposal, parent: null }
    if (columnPlan !== 'browser' || replay || restored || execution) return
    const match = directPlot(initial, fields)
    if (
      match &&
      !fields.some(
        (f) => (f.id === match.plan.x || f.id === match.plan.y) && privateColumn(f.label),
      )
    )
      return match
  })
  const [notice, setNotice] = useState(
    execution?.kind === 'blocked' ? execution.message :
    execution?.kind === 'project' && !planMeasurement ? projectNotice : '',
  )
  const [browserRuns, setBrowserRuns] = useState<Verified[]>([])
  const [bootstrap, setBootstrap] = useState<string>()
  const local = browserRuns.find((entry) => entry.run.key === bootstrap)
  function reviseBootstrap(run: ReviewedRun) {
    setScript({ version: script.version + 1, previous: run })
    setPanel('script')
  }
  const [script, setScript] = useState<{
    version: number
    interval?: PythonPlan
    route?: PythonRoute
    pairedExample?: boolean
    pairedSkill?: boolean
    suggestion?: Suggestion
    previous?: ReviewedRun
  }>(() => ({
    version: 0,
    pairedSkill,
    pairedExample: pairedSkill && example,
    ...(execution?.kind === 'python' ? execution : {}),
  }))
  const [fitDraft, setFitDraft] = useState<FitDraft>()
  const [panel, setPanel] = useState<
    'replay' | 'script' | 'model' | 'artifacts' | 'data' | 'python' | 'fit' | undefined
  >(pairedSkill || script.interval ? 'script' : columnPlan && !draft && !execution && !workflow ? 'model' : undefined)
  const [error, setError] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const revision = current === null ? undefined : versions[current]
  const [result, setResult] = useState<Result | undefined>(restored?.data ?? replay?.result)
  const missing = draft?.plan.missing ?? revision?.plan.missing ?? 'common'
  const columns = useMemo(
    () => (missing === 'common' ? common : profile(table, missing)),
    [table, common, missing],
  )
  const problem = draft ? checkPlan(table, draft.plan, columns) : ''
  useEffect(() => {
    scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
    scroll.current?.scrollTo(0, 0)
    if (!draft && !revision) input.current?.focus({ preventScroll: true })
  }, [draft?.question, current, skillView, manual, cohort])
  function addBrowserRun(entry: Verified) {
    setBrowserRuns((previous) => [entry, ...previous].slice(0, 10))
    showBootstrap(entry.run.key)
  }
  function showBootstrap(key: string) {
    if (script.previous?.failure) setScript({ version: script.version + 1 })
    setBootstrap(key)
    setPanel(undefined)
    setCurrent(null)
    setResult(undefined)
    setQuestion('')
    setDraft(undefined)
    setError('')
    setNotice('')
    scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
    scroll.current?.scrollTo(0, 0)
  }
  function review(text: string, plan: Plan, source: string, message = '') {
    setBootstrap(undefined)
    setDraft({ question: text, plan, source, parent: current })
    setError('')
    setNotice(message)
    setPanel(undefined)
    setQuestion('')
  }
  const canCompareVisits =
    visitPilot && result && 'points' in result && !revision?.visits && fields.length > 2
  const wantsComparison =
    /^(?:compare (?:participant means|repeated visits)|one point per participant)[.!?]?$/i.test(
      question.trim(),
    )
  function beginFit(text: string) {
    const prior = revision?.fit?.plan
    const plan = suggestFit(text, fields, revision?.plan, prior)
    setFitDraft({ question: text || 'Fit a line', source: 'Browser suggestion', plan })
    setPanel('fit')
  }
  function openAdvice(advice: Advice, goal = advice.title) {
    if ('skill' in advice) return showSkillView(advice.skill)
    const source = 'Suggested from this table'
    if ('workflow' in advice) return setWorkflow({ question: goal, source, plan: advice.workflow })
    if (advice.plan.operation === 'groups') {
      const choices = studyColumns(common, advice.title, 'groups')
      const plan = advice.plan
      if (
        choices?.outcomes.some((c) => id(c.index) === plan.x) &&
        choices.partners.some((c) => id(c.index) === plan.y)
      )
        return reviewStudy({ question: advice.title, choices: { ...choices, plan } })
    }
    review(goal, advice.plan, source, advice.reason)
  }
  function propose() {
    const goal = question.trim()
    if (!goal) return
    const text = intro && linkEvidence && goal.length <= 2000 ? analysisGoal(goal) : goal
    if (text !== goal) {
      linkEvidence?.(goal)
      setQuestion(text)
    }
    const target = tableExecution(text, fields)
    if (target?.kind === 'mixed') return setMixed(text)
    if (target?.kind === 'multivariable') return reviewRegression(text)
    if (target?.kind === 'exploratory') return investigate(text)
    if (target?.kind === 'generated') return generate({goal:target.goal,text})
    if (target?.kind === 'blocked') return setNotice(target.message)
    if (target?.kind === 'project') {
      if (planMeasurement && intro) return planMeasurement(table, text)
      return setNotice(projectNotice)
    }
    if (target?.kind === 'python') {
      setScript({ version: script.version + 1, ...target })
      setPanel('script')
      return
    }
    if (target?.kind === 'workflow') return setWorkflow(target.workflow)
    if (intro && guide && wantsSurvival(text)) return showSkillView('kaplan_meier')
    if (intro && guide && regressionForTable(text, common)) return reviewRegression(text)
    const choices = intro && guide && studyColumns(common, text)
    if (choices) return reviewStudy({ question: text, choices })
    if (intro && guide && asksForGuidance(text)) {
      if (guide.options.length === 1) return openAdvice(guide.options[0], text)
      setNotice(
        guide.options.length
          ? 'Choose the question that best fits your study below.'
          : 'Which outcome or comparison matters to you? Name the columns you want to explore.',
      )
      return
    }
    if (planMeasurement && intro && measurementIntent(text)) return planMeasurement(table, text)
    if (example && text === exampleQuestion) return setWorkflow(startWorkflow(true))
    if (wantsCohort(text)) return showCohort(true)
    const skill = chatSkill(text)
    if (skill === 'association' || skill === 'proteomics') return showSkillView(skill)
    if (wantsExpression(text)) return showSkillView('differential_expression')
    if (wantsSurvival(text)) return showSkillView('kaplan_meier')
    if (wantsForest(text)) return showSkillView('forest_plot')
    if (/\bbootstrap(?:ping)?\b/i.test(text)) {
      setPanel(model ? 'model' : 'script')
      return
    }
    if (
      wantsFit(text) ||
      (revision?.fit && /\b(log10|robust|both axes|linear scale|refit)\b/i.test(text))
    )
      return beginFit(text)
    if (canCompareVisits && wantsComparison) {
      setPanel('python')
      return
    }
    if (suggestsWorkflow(text)) {
      if (model) return setPanel('model')
      return setWorkflow({ ...startWorkflow(false), question: text })
    }
    const { plan, notice } = localPlan(text, fields, revision?.plan)
    review(text, plan, 'Browser suggestion', notice)
  }
  function change(patch: Partial<Plan>) {
    if (!draft) return
    setNotice('')
    setError('')
    setDraft({ ...draft, plan: { ...draft.plan, ...patch } })
  }
  function run() {
    if (!draft || problem) return
    try {
      setResult(calculate(table, draft.plan))
      setVersions([
        ...versions,
        {
          ...draft,
          base: revision?.saved ?? revision?.base,
          coverage: coverage(table, draft.plan),
          figure: revision?.figure ?? defaultFigure(),
        },
      ])
      setCurrent(versions.length)
      setDraft(undefined)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  function openVersion(i: number) {
    setBootstrap(undefined)
    if (i !== current) setResult(versions[i].fit ? undefined : calculate(table, versions[i].plan))
    setCurrent(i)
    setDraft(undefined)
    setPanel(undefined)
    scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
    scroll.current?.scrollTo(0, 0)
  }
  const view =
    revision?.fit && current !== null ? (
      <FitView
        key={current}
        result={revision.fit}
        table={table}
        figure={revision.figure}
        onFigure={(figure) =>
          setVersions((all) => all.map((v, i) => (i === current ? { ...v, figure } : v)))
        }
        revise={() => {
          setFitDraft({
            plan: revision.fit!.plan,
            source: 'Revising v' + (current + 1),
            question: revision.question,
          })
          setPanel('fit')
        }}
      />
    ) : (
      result &&
      revision &&
      current !== null &&
      (revision.visits && 'points' in result ? (
        <VisitComparison
          key={current}
          table={table}
          data={result}
          artifact={revision.visits}
          figure={revision.figure}
          onFigure={(figure) =>
            setVersions((all) => all.map((v, i) => (i === current ? { ...v, figure } : v)))
          }
        />
      ) : (
        <AnalysisResults
          plan={revision.plan}
          key={current}
          table={table}
          analysis={result}
          verification={current === 0 ? replay?.verification : undefined}
          controls={{
            figure: revision.figure,
            onFigure: (figure) =>
              setVersions((all) =>
                all.map((v, i) =>
                  i === current ? { ...v, figure, base: v.saved ?? v.base, saved: undefined } : v,
                ),
              ),
          }}
          back={() => review(revision.question, revision.plan, 'Revising v' + (current + 1))}
        />
      ))
    )
  const plan = draft?.plan
  const repair = problem && plan && missingRepair(table, plan, common)
  const questionShown = draft?.question ?? revision?.question
  const intro = !draft && !revision && !bootstrap
  if (mixed !== undefined) return <MixedStudy table={table} text={mixed}
    verified={restoredChat?.kind === 'mixed' ? restoredChat.plan : undefined}
    back={() => { setQuestion(mixed); setMixed(undefined); setPanel(undefined) }} />
  if (inquiry !== undefined) return <ExploratoryStudy fields={fields} table={table} text={inquiry}
    verified={restoredChat?.kind === 'exploratory' ? restoredChat.plan : undefined}
    back={() => {
      setQuestion(inquiry)
      investigate(undefined)
      setPanel(undefined)
    }} />
  if (generated) return <GeneratedAnalysis {...generated} fields={fields} table={table}
    enabled={!!bootstrapPilot} back={() => {
      setQuestion(generated.text)
      generate(undefined)
      setPanel(undefined)
    }} />
  if (manual)
    return (
      <div className="data-analysis">
        <ReviewTable
          table={table}
          sample={!!example}
          report={manual === 'columns' ? undefined : manual}
          back={() => setManual(undefined)}
        />
      </div>
    )
  if (regression)
    return (
      <RegressionStudy
        table={table}
        columns={common}
        question={regression}
        verified={restoredChat?.kind === 'regression' ? restoredChat.plan : undefined}
        exit={exit}
        back={() => {
          reviewRegression(undefined)
          reviewStudy(undefined)
          setPanel(undefined)
          setQuestion(regression)
        }}
      />
    )
  if (cohort)
    return (
      <CohortPanel
        table={table}
        question={question}
        replay={restoredChat?.kind === 'cohort' ? restoredChat : undefined}
        back={() => showCohort(false)}
        exit={exit}
      />
    )
  if (study && !skillView)
    return (
      <MeasurementStudy
        table={table}
        columns={common}
        {...study}
        verified={restoredChat?.kind === 'table' ? restoredChat.method : undefined}
        exit={exit}
        back={() => {
          reviewStudy(undefined)
          setPanel(undefined)
          setQuestion(study.question)
        }}
      />
    )
  if (workflow)
    return (
      <WorkflowPanel
        draft={workflow}
        projectWorkflow={projectWorkflow}
        saveOptions={publicSession ? undefined : saveOptions}
        table={table}
        fields={fields}
        model={model}
        reasoning={reasoning}
        exit={exit}
        back={projectWorkflow ? exit : () => setWorkflow(undefined)}
      />
    )
  if (skillView === 'association')
    return <AssociationFilePanel file={table} exit={exit} back={() => showSkillView(undefined)} />
  if (skillView === 'proteomics')
    return <ProteinPanel table={table} exit={exit} back={() => showSkillView(undefined)} />
  if (skillView === 'differential_expression')
    return (
      <ExpressionPanel
        question={question}
        saveOptions={publicSession ? undefined : saveOptions}
        table={table}
        exit={exit}
        back={() => showSkillView(undefined)}
      />
    )
  if (skillView === 'kaplan_meier')
    return (
      <Survival
        goal={question}
        saveOptions={publicSession ? undefined : saveOptions}
        replay={restoredChat?.kind === 'survival' ? restoredChat : undefined}
        table={table}
        back={() => showSkillView(undefined)}
        exit={exit}
      />
    )
  if (skillView === 'forest_plot')
    return (
      <ForestPlot
        restored={restoredChat?.kind === 'forest' ? restoredChat.report : undefined}
        table={table}
        example={forestExample}
        back={() => showSkillView(undefined)}
        exit={exit}
      />
    )
  const modelReview = panel === 'model' && model && (
    <ModelReview
      columnPlan={columnPlan}
      fields={fields}
      question={question.trim()}
      model={model}
      reasoning={reasoning}
      close={() => setPanel(undefined)}
      accept={review}
      acceptWorkflow={(next) => {
        setPanel(undefined)
        setWorkflow(next)
      }}
      acceptFit={(draft) => {
        setFitDraft(draft)
        setPanel('fit')
      }}
      acceptScript={(suggestion) => {
        setScript({ version: script.version + 1, suggestion })
        setPanel('script')
      }}
    />
  )
  const pythonReview = (
    <PythonDraft
      key={script.version}
      interval={script.interval}
      route={script.route}
      table={table}
      fields={fields}
      completed={addBrowserRun}
      pairedSkill={script.pairedSkill}
      launch={bootstrapPilot && !script.pairedSkill ? showBootstrap : undefined}
      pairedExample={script.pairedExample}
      previous={script.previous}
      suggestion={script.suggestion}
      open={panel === 'script'}
      close={() => {
        if (script.previous?.failure) setScript({ version: script.version + 1 })
        setPanel(undefined)
      }}
    />
  )
  if (panel === 'script' && script.interval) return pythonReview
  if (columnPlan && modelReview) return modelReview
  return (
    <div className="dataset-chat">
      {execution?.kind === 'project' && planMeasurement && question === initial && (
        <button className="primary" onClick={() => planMeasurement(table, initial)}>
          Review this table for the project workflow
        </button>
      )}
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          {reopened ? 'Back to project' : 'Close analysis'}
        </button>
        <span>
          <MonitorCheck size={16} />{' '}
          {revision?.saved && !draft
            ? 'Saved · v' + revision.saved.item.version
            : 'Not yet saved to chat'}
        </span>
        {fields.length >= 2 && (
          <button
            className="subtle"
            disabled={!!draft}
            onClick={() => setWorkflow(startWorkflow(!!example))}
          >
            Build workflow
          </button>
        )}
        {fields.filter((f) => f.kind === 'number').length >= 2 && (
          <button className="subtle" disabled={!!draft} onClick={() => beginFit(question.trim())}>
            Fit line
          </button>
        )}
        {fields.some((f) => f.kind === 'number') && (
          <button className="subtle" onClick={() => setPanel('script')}>
            Bootstrap
          </button>
        )}
        <button className="subtle" disabled={!!draft} onClick={() => setPanel('artifacts')}>
          <Layers size={16} />
          Artifacts
          {versions.length + browserRuns.length
            ? ' · ' + (versions.length + browserRuns.length)
            : ''}
        </button>
      </div>
      <div className="transcript" ref={scroll}>
        <div className="line-length dataset-body">
          <div className="dataset-badge">
            <span>
              <FileSpreadsheet size={22} />
            </span>
            <div>
              <strong>{table.name}</strong>
              <small>
                {table.rows.length.toLocaleString()} rows · {fields.length} columns ·{' '}
                {table.delimiter === ',' ? 'CSV' : 'TSV'}
              </small>
            </div>
            <button className="link" onClick={() => setPanel('data')}>
              View data
            </button>
          </div>
          {publicSession && <Provenance data={publicSession.snapshot} replayed={!!replay} />}
          {intro && (
            <>
              {guide ? (
                <TableReview
                  {...{ guide, primary, secondary, notice, openAdvice }}
                  choose={(a, b) => {
                    setFocus([a, b])
                    setNotice('')
                  }}
                />
              ) : (
                <>
                  <h2>What would you like to explore?</h2>
                  {example ? (
                    <p>
                      How did fatigue change over eight weeks in this synthetic oncology cohort?
                      Each row represents one participant. Higher scores indicate more fatigue on a
                      fictional 0–100 scale.
                    </p>
                  ) : (
                    <p>
                      Ask for a summary, group comparison, scatter plot or line fit. You’ll review
                      the columns and missing values before anything runs.
                    </p>
                  )}
                </>
              )}
              <details className="table-alternatives" open={!guide}>
                <summary>All analysis methods and replay options</summary>
                <div className="table-methods">
                  <button className="subtle" onClick={() => setManual('columns')}>
                    Choose columns manually
                  </button>
                  {fields.length >= 2 && (
                    <button className="subtle" onClick={() => showCohort(true)}>
                      Table 1 & visit coverage
                    </button>
                  )}
                  {!example && fields.length >= 3 && (
                    <button
                      className="subtle"
                      onClick={() => showSkillView('differential_expression')}
                    >
                      Differential expression
                    </button>
                  )}
                  {!example && fields.length >= 3 && (
                    <button className="subtle" onClick={() => showSkillView('association')}>
                      Variant associations
                    </button>
                  )}
                  {!example && fields.length >= 5 && (
                    <button className="subtle" onClick={() => showSkillView('proteomics')}>
                      Protein abundance
                    </button>
                  )}
                  {!example && fields.length >= 3 && (
                    <button className="subtle" onClick={() => showSkillView('kaplan_meier')}>
                      Kaplan–Meier survival
                    </button>
                  )}
                  {!example && fields.length >= 4 && (
                    <button className="subtle" onClick={() => showSkillView('forest_plot')}>
                      Forest plot
                    </button>
                  )}
                  {!example && fields.filter((f) => f.kind === 'number').length >= 2 && (
                    <button
                      className="subtle"
                      onClick={() => {
                        setScript({ version: script.version + 1, pairedSkill: true })
                        setPanel('script')
                      }}
                    >
                      Check paired outcomes
                    </button>
                  )}

                  {example && (
                    <button
                      className="subtle"
                      onClick={() => {
                        setScript({ version: script.version + 1, pairedExample: true, pairedSkill })
                        setPanel('script')
                      }}
                    >
                      Review paired change
                    </button>
                  )}
                </div>
                <div className="table-replays">
                  <ImportWorkflow table={table} open={setWorkflow} />
                  <ReplayAnalysis table={table} open={setManual} />
                  <button className="link" onClick={() => setPanel('replay')}>
                    Replay a bootstrap run
                  </button>
                </div>
              </details>
              <div className="dataset-columns">
                {fields.slice(0, 8).map((f) => (
                  <span key={f.id}>{f.label}</span>
                ))}
                {fields.length > 8 && <span>+{fields.length - 8} more</span>}
              </div>
              {!guide && (
                <div className="dataset-examples">
                  {[
                    ...promptExamples(fields),
                    ...(example
                      ? [
                          'Compare Baseline fatigue by whether Week 8 fatigue is missing. Treat NA as missing.',
                          exampleQuestion,
                        ]
                      : []),
                  ].map((q, i) => (
                    <button
                      key={i}
                      onClick={() => {
                        setQuestion(q)
                        input.current?.focus()
                      }}
                    >
                      <ChartNoAxesCombined size={17} />
                      <span>{q}</span>
                      <ArrowUp size={16} />
                    </button>
                  ))}
                </div>
              )}
              <small>
                Leaving or reloading clears unsaved results.{' '}
                {(visitPilot || bootstrapPilot) &&
                  'Container runs are saved locally for 24 hours. '}
                Save a chart or summary to this chat for follow-up questions, or download the
                results. Use public, non-sensitive data only.
              </small>
              {attachText && (
                <details>
                  <summary>Use as a text attachment instead</summary>
                  <p>
                    This sends the table text and filename to the model when you submit a regular
                    chat. The text is stored with the question.
                  </p>
                  <button className="subtle" onClick={() => attachText(question)}>
                    Attach as text
                  </button>
                </details>
              )}
            </>
          )}
          {local ? (
            <BootstrapFigure verified={local} table={table} revise={reviseBootstrap} />
          ) : (
            bootstrap && (
              <BootstrapResult
                key={bootstrap}
                table={table}
                jobKey={bootstrap}
                completed={addBrowserRun}
                revise={reviseBootstrap}
              />
            )
          )}
          {questionShown && <div className="question">{questionShown}</div>}
          {draft && plan && (
            <section className="plan-card data-analysis">
              <div className="row">
                <h3>Review analysis</h3>
                <Settings2 size={18} />
              </div>
              <small>{draft.source} · Calculation in this browser</small>
              {notice && <p role="status">{notice}</p>}
              {plan.operation === 'scatter' && plan.x && !plan.y && (
                <div className="analysis-actions">
                  {clarificationChoices(fields, plan, draft.question).map((f) => (
                    <button
                      className="subtle"
                      key={f.id}
                      onClick={() => change({ y: f.id, yUnit: '' })}
                    >
                      Compare with {f.label}
                    </button>
                  ))}
                </div>
              )}
              {guide?.warnings.map((w) => (
                <p className="notice" key={w}>
                  {w}
                </p>
              ))}
              <PlanControls {...{ fields, plan, change }} />
              {repair && (
                <button className="subtle" onClick={() => change({ missing: 'common' })}>
                  {repair}
                </button>
              )}
              {problem || error ? (
                <p role="alert" className="notice">
                  {problem || error}
                </p>
              ) : (
                <p>
                  <strong>{coverage(table, plan)}</strong>. Each row counts once. Check for repeated
                  visits, coded identifiers and mixed units.
                </p>
              )}
              <div className="analysis-actions">
                <button
                  className="link"
                  onClick={() => {
                    setNotice('')
                    setQuestion(draft.question)
                    setDraft(undefined)
                  }}
                >
                  Edit question
                </button>
                {columnPlan && model && (
                  <button
                    className="subtle"
                    onClick={() => {
                      setQuestion(draft.question)
                      setPanel('model')
                    }}
                  >
                    Review with model
                  </button>
                )}
                <button className="primary" disabled={!!problem} onClick={run}>
                  Run analysis
                  <ArrowRight size={16} />
                </button>
              </div>
            </section>
          )}
          {!draft && (result || revision?.fit) && revision && current !== null && (
            <>
              <div className="artifact-caption">
                <Layers size={16} />
                Session v{current + 1} · {title(revision)}
                {revision.parent !== null ? ' · from v' + (revision.parent + 1) : ''}
                {saveOptions && !publicSession && result && !revision.visits && (
                  <button className="subtle" onClick={() => setSaving(true)}>
                    <FolderPlus size={15} />
                    {revision.saved || revision.base ? 'Save version' : 'Save to project'}
                  </button>
                )}
              </div>
              {revision.saved && (
                <p className="artifact-saved" role="status">
                  Saved in{' '}
                  {saveOptions?.ws.projects.find((p) => p.id === revision.saved?.project)?.title ??
                    'project'}{' '}
                  → Artifacts · {revision.saved.item.title} · v{revision.saved.item.version}
                </p>
              )}
              {saving && result && saveOptions && (
                <SaveAnalysis
                  options={saveOptions}
                  base={revision.saved ?? revision.base}
                  file={file}
                  result={result}
                  figure={revision.figure}
                  close={() => setSaving(false)}
                  done={(saved: Saved) => {
                    setVersions((all) => all.map((v, i) => (i === current ? { ...v, saved } : v)))
                    setSaving(false)
                  }}
                />
              )}
              {result && !revision.visits && !revision.fit && !saving && (
                <NextCheck
                  key={current + '-' + model?.version + '-' + reasoning}
                  table={table}
                  steps={[revision.plan]}
                  results={[result]}
                  model={model}
                  reasoning={reasoning}
                  accept={(next) =>
                    setWorkflow({
                      question: revision.question,
                      source: 'From session v' + (current + 1),
                      plan: next.plan,
                      completed: { results: next.results, checks: next.checks },
                    })
                  }
                />
              )}
              {canCompareVisits && (
                <div className="visit-action">
                  <span>Multiple visits per participant?</span>
                  <button className="subtle" onClick={() => setPanel('python')}>
                    Compare participant means <ArrowRight size={15} />
                  </button>
                </div>
              )}
              <div className="data-analysis inline-analysis">{view}</div>
              {publicSession && result && !revision.visits && (
                <div className="public-tables">
                  <strong>Reproduce this analysis</strong>
                  <p>
                    Save the verified public CSV, settings and results together. Reopen under Tools
                    → Data → Import a public dataset. The question and chat are omitted.
                  </p>
                  <button
                    className="subtle"
                    onClick={() =>
                      download(
                        publicSession.snapshot.source.id + '-analysis.json',
                        publicBundle(publicSession.snapshot, result, revision.figure),
                        'application/json',
                      )
                    }
                  >
                    Public analysis JSON
                  </button>
                </div>
              )}
              {panel === 'python' && result && 'points' in result && (
                <VisitReview
                  table={table}
                  data={result}
                  close={() => setPanel(undefined)}
                  accept={(visits) => {
                    setVersions([
                      ...versions,
                      {
                        ...revision,
                        parent: current,
                        visits,
                        question: wantsComparison
                          ? question.trim()
                          : 'Compare all visits with one mean point per participant.',
                        coverage:
                          result.points.length +
                          ' visits · ' +
                          visits.output.means.length +
                          ' participants',
                        source: 'Python · SciPy ' + visits.profile.libraries.scipy,
                        figure: { ...revision.figure, width: 85 },
                      },
                    ])
                    setCurrent(versions.length)
                    if (wantsComparison) setQuestion('')
                    setPanel(undefined)
                  }}
                />
              )}
            </>
          )}
        </div>
      </div>
      {!draft && (
        <div className={'dock line-length' + (intro ? ' table-prompt' : '')}>
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault()
              propose()
            }}
          >
            <textarea
              aria-label="Ask about this table"
              value={question}
              ref={input}
              rows={2}
              maxLength={2000}
              placeholder={
                revision ? 'Ask a follow-up about this table…' : 'Describe the analysis you need…'
              }
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  propose()
                }
              }}
            />
            <div className="compose-actions">
              <span className="dataset-local">
                <MonitorCheck size={16} />
                In browser
              </span>
              {planMeasurement && intro && (
                <button
                  type="button"
                  className="source-button"
                  onClick={() => planMeasurement(table, question.trim())}
                >
                  Project visits
                </button>
              )}
              {model && (
                <button
                  className="source-button"
                  type="button"
                  disabled={!question.trim()}
                  onClick={() =>
                    planMeasurement && intro && measurementIntent(question)
                      ? planMeasurement(table, question.trim())
                      : setPanel('model')
                  }
                >
                  <Sparkles size={16} />
                  Ask model to plan
                </button>
              )}
              <button
                type="submit"
                className="send"
                disabled={!question.trim()}
                title="Review analysis"
              >
                <ArrowUp size={20} />
              </button>
            </div>
          </form>
        </div>
      )}
      {(panel === 'artifacts' || panel === 'data') && (
        <Artifacts
          replayRun={() => setPanel('replay')}
          browserRuns={browserRuns}
          openBrowser={showBootstrap}
          openBootstrap={bootstrapPilot ? showBootstrap : undefined}
          removeBootstrap={(key) => {
            setBrowserRuns((previous) => previous.filter((entry) => entry.run.key !== key))
            if (key === bootstrap) setBootstrap(undefined)
          }}
          view={
            local ? (
              <BootstrapFigure verified={local} table={table} revise={reviseBootstrap} />
            ) : (
              view
            )
          }
          local={local}
          columns={columns}
          missing={missing}
          dataOnly={!!draft}
          startData={panel === 'data'}
          table={table}
          versions={versions}
          current={current}
          open={openVersion}
          close={() => setPanel(undefined)}
        />
      )}
      {panel === 'replay' && (
        <ReplayBootstrap
          table={table}
          completed={addBrowserRun}
          close={() => setPanel(undefined)}
        />
      )}
      {pythonReview}
      {panel === 'fit' && fitDraft && (
        <FitPanel
          table={table}
          fields={fields}
          draft={fitDraft}
          close={() => setPanel(undefined)}
          accept={(fit, source) => {
            const { x, y, missing } = fit.plan
            const plan: Plan = { operation: 'scatter', x, y, missing, unit: '', yUnit: '' }
            setVersions([
              ...versions,
              {
                fit,
                source,
                plan,
                question: fitDraft.question,
                parent: current,
                coverage: coverage(table, plan),
                figure: revision?.figure ?? defaultFigure(),
              },
            ])
            setCurrent(versions.length)
            setResult(undefined)
            setBootstrap(undefined)
            setDraft(undefined)
            setPanel(undefined)
            setQuestion('')
            setError('')
            setNotice('')
            scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
            scroll.current?.scrollTo(0, 0)
          }}
        />
      )}
      {modelReview}
    </div>
  )
}

function Artifacts({
  replayRun,
  local,
  browserRuns,
  openBrowser,
  openBootstrap,
  removeBootstrap,
  table,
  view,
  columns,
  missing,
  dataOnly,
  startData,
  versions,
  current,
  open,
  close,
}: {
  table: Dataset
  replayRun: () => void
  local?: Verified
  browserRuns: Verified[]
  openBrowser: (key: string) => void
  openBootstrap?: (key: string) => void
  removeBootstrap: (key: string) => void
  view: ReactNode
  columns: ReturnType<typeof profile>
  missing: Plan['missing']
  dataOnly: boolean
  startData: boolean
  versions: Version[]
  current: number | null
  open: (i: number) => void
  close: () => void
}) {
  const hasRuns = !!openBootstrap || browserRuns.length > 0
  const [tab, setTab] = useState(
    startData ? 'Data' : current === null ? (hasRuns ? 'Python runs' : 'Data') : 'History',
  )
  const [page, setPage] = useState(0)
  const item = current === null ? undefined : versions[current]
  return (
    <Modal title="Artifacts" close={close}>
      <div className="artifact-drawer">
        <strong>{table.name}</strong>
        <p>
          Unsaved versions stay in this tab. Download results before leaving.
          {versions.some((v) => v.visits) &&
            ' Saved Python runs are available under Tools → Data → Recent runs for 24 hours.'}
        </p>
        {!dataOnly && (
          <div className="analysis-mode">
            {['History', 'Figure', 'Data', 'Methods', 'Python runs'].map((label) => (
              <button key={label} aria-pressed={label === tab} onClick={() => setTab(label)}>
                {label}
              </button>
            ))}
          </div>
        )}
        {tab === 'Python runs' && (
          <button className="subtle" onClick={replayRun}>
            Replay a bootstrap run
          </button>
        )}
        {tab === 'Python runs' && browserRuns.length > 0 && (
          <div className="boot-history">
            <p>This tab · Last 10 browser runs · Cleared when you leave</p>
            {browserRuns.map(({ run, saved }) => (
              <div key={run.key} className="row">
                <button className="artifact-entry" onClick={() => openBrowser(run.key)}>
                  <strong>
                    {tools[run.selection.operation]} · {table.columns[run.selection.x]}
                    {run.selection.y !== null && ' → ' + table.columns[run.selection.y]}
                  </strong>
                  <small>
                    {saved &&
                      (compareBootstrap(saved, run.output).match
                        ? 'Replay matched · '
                        : 'Replay differed · ')}
                    {run.pairs} complete · Seed {run.selection.seed} ·{' '}
                    {new Date(run.created * 1000).toLocaleTimeString()}
                  </small>
                </button>
                <button
                  className="subtle"
                  aria-label="Remove browser result"
                  onClick={() => {
                    if (
                      window.confirm(
                        'Remove this result from the tab? Saved downloads are unchanged.',
                      )
                    )
                      removeBootstrap(run.key)
                  }}
                >
                  <X size={16} />
                </button>
              </div>
            ))}
          </div>
        )}
        {tab === 'Python runs' && openBootstrap && (
          <BootstrapHistory table={table} open={openBootstrap} remove={removeBootstrap} />
        )}
        {tab === 'Figure' &&
          (view ? (
            <div className="data-analysis">{view}</div>
          ) : (
            <p>Run an analysis to see its figure.</p>
          ))}
        {tab === 'History' &&
          (!versions.length ? (
            <p>
              {hasRuns
                ? 'Find bootstrap analyses under Python runs.'
                : 'Your first analysis will appear here.'}
            </p>
          ) : (
            versions
              .map((v, i) => (
                <button
                  key={i}
                  className="artifact-entry"
                  aria-pressed={current === i}
                  onClick={() => open(i)}
                >
                  <strong>
                    v{i + 1} · {title(v)}
                  </strong>
                  <span>{v.question}</span>
                  <small>
                    {v.coverage}
                    {v.parent !== null ? ' · from v' + (v.parent + 1) : ''}
                  </small>
                </button>
              ))
              .reverse()
          ))}
        {tab === 'Data' && (
          <>
            <div className="row">
              <p>
                Rows {page * 10 + 1}–{Math.min((page + 1) * 10, table.rows.length)} of{' '}
                {table.rows.length}
              </p>
              <div>
                <button
                  className="icon"
                  title="Previous rows"
                  disabled={!page}
                  onClick={() => setPage(page - 1)}
                >
                  <ChevronLeft />
                </button>
                <button
                  className="icon"
                  title="Next rows"
                  disabled={(page + 1) * 10 >= table.rows.length}
                  onClick={() => setPage(page + 1)}
                >
                  <ArrowRight />
                </button>
              </div>
            </div>
            <small>
              Column types are inferred. Missing values include{' '}
              {missing === 'blank' ? 'only blanks' : 'blanks, NA, N/A and NULL'}.
            </small>
            <div className="table-wrap" tabIndex={0}>
              <table aria-label="Dataset preview">
                <thead>
                  <tr>
                    <th>Row</th>
                    {columns.map((col) => (
                      <th key={col.name}>
                        {col.name}
                        <small>
                          {columnKind(col)} · {col.missing} missing
                        </small>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {table.rows.slice(page * 10, page * 10 + 10).map((r, i) => (
                    <tr key={i}>
                      <th scope="row">{page * 10 + i + 1}</th>
                      {r.map((cell, j) => (
                        <td key={j}>{cell || <i>Blank</i>}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        {tab === 'Methods' && (
          <>
            {local ? (
              <>
                <h3>
                  {tools[local.run.selection.operation]} · {local.run.selection.unit}
                </h3>
                <p>
                  Resample {local.run.pairs} complete{' '}
                  {local.run.selection.y === null
                    ? 'observations'
                    : 'within-row differences (after − before)'}{' '}
                  with replacement 2,000 times. The 95% interval uses the 2.5th and 97.5th
                  percentiles.
                </p>
                <p>
                  {local.run.selection.excluded} excluded. Missing values include{' '}
                  {local.run.selection.missing === 'common'
                    ? 'blanks, NA, N/A and NULL'
                    : 'only blanks'}
                  . No imputation.
                </p>
                <p>
                  In this browser · Python {local.run.profile.python} · Seed{' '}
                  {local.run.selection.seed}
                </p>
                <details>
                  <summary>Reviewed Python</summary>
                  <pre>{local.source}</pre>
                </details>
              </>
            ) : item ? (
              <>
                <h3>
                  v{current! + 1} · {title(item)}
                </h3>
                <p>{item.source}</p>
                {item.fit && (
                  <>
                    <p>
                      X scale · {item.fit.plan.xScale} · Y scale · {item.fit.plan.yScale} · Browser
                      Python {item.fit.runtime.python}
                    </p>
                    <details>
                      <summary>Reviewed Python</summary>
                      <pre>{item.fit.source}</pre>
                    </details>
                  </>
                )}
                {item.visits && (
                  <p>
                    Average both measurements over complete pairs for each{' '}
                    {table.columns[item.visits.id]}. Compare Pearson and Spearman coefficients
                    across visits and participant means. The run record includes the Python source
                    and image ID.
                  </p>
                )}
                <p>
                  {table.columns[index(item.plan.x)]}
                  {item.plan.unit && ' (' + item.plan.unit + ')'}
                  {item.plan.y && ' · ' + table.columns[index(item.plan.y)]}
                  {item.plan.yUnit && ' (' + item.plan.yUnit + ')'}
                </p>
                <p>
                  {item.coverage}. Missing values include{' '}
                  {item.plan.missing === 'blank' ? 'only blanks' : 'blanks, NA, N/A and NULL'}. No
                  imputation.
                </p>
                <button className="subtle" onClick={close}>
                  View result and downloads
                </button>
              </>
            ) : (
              <p>Run an analysis to see its method.</p>
            )}
            <p>Input SHA-256</p>
            <code>{table.sha256 ?? 'Unavailable'}</code>
          </>
        )}
      </div>
    </Modal>
  )
}

function ModelReview({
  columnPlan,
  question,
  fields,
  model,
  reasoning,
  close,
  accept,
  acceptScript,
  acceptFit,
  acceptWorkflow,
}: {
  columnPlan?: 'browser' | 'workflow'
  acceptWorkflow: (draft: WorkflowDraft) => void
  acceptFit: (draft: FitDraft) => void
  acceptScript: (suggestion: Suggestion) => void
  question: string
  fields: Field[]
  model: ResearchModel
  reasoning: string
  close: () => void
  accept: (q: string, plan: Plan, source: string, message?: string) => void
}) {
  const [target, setTarget] = useState(
    columnPlan ??
      (wantsFit(question)
        ? 'fit'
        : /\bbootstrap(?:ping)?\b/i.test(question)
          ? 'python'
          : suggestsWorkflow(question)
            ? 'workflow'
            : 'browser'),
  )
  const python = target === 'python'
  const [text, setText] = useState(question)
  const [columns, setColumns] = useState(() =>
    fields.map((f) => (privateColumn(f.label) ? { ...f, label: '' } : f)),
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const abort = useRef<AbortController | null>(null)
  useEffect(() => () => abort.current?.abort(), [])
  const selected = columns.filter((f) => f.label.trim())
  async function submit() {
    if (!text.trim() || !selected.length || busy) return
    const controller = new AbortController()
    abort.current = controller
    setBusy(true)
    setError('')
    try {
      const body = {
        ...projection(text.trim(), selected, model, reasoning),
        target,
        modelVersion: model.version,
      }
      const response = await request('analysis/plan', 'POST', body, controller.signal)
      const result: ToolVersion & { plan: unknown; usage: CallUsage[] } = await response.json()
      if (controller.signal.aborted) return
      if (target === 'workflow') {
        acceptWorkflow({
          plan: modelWorkflow(result.plan, selected),
          question: text.trim(),
          source: [
            model.model + ' proposal' + versionLabel(result),
            ...result.usage.map(callLabel),
          ].join(' · '),
        })
        return
      }
      if (target === 'fit') {
        acceptFit({
          plan: fitPlan(result.plan, selected),
          source:
            model.model +
            ' proposal' +
            versionLabel(result) +
            ' · ' +
            result.usage.map(callLabel).join(' · '),
          question: text.trim(),
        })
        return
      }
      if (python) {
        acceptScript({
          plan: pythonPlan(result.plan, selected),
          toolId: result.toolId,
          toolVersion: result.toolVersion,
          fields: selected,
          route: model.id,
          provider: model.provider,
          model: model.model,
          reasoning,
          usage: result.usage.map(callLabel).join(' · '),
        })
        return
      }
      accept(
        text.trim(),
        modelPlan(result.plan, selected),
        model.model + ' proposal' + versionLabel(result),
        result.usage.map(callLabel).join(' · '),
      )
    } catch (e) {
      if (!controller.signal.aborted) setError((e as Error).message)
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  const content = (
    <div className="data-analysis model-disclosure">
      <p>
        <strong>
          {model.provider} · {model.model}
        </strong>{' '}
        · {reasoning} reasoning
      </p>
      <p>
        Only the question below and listed column IDs, labels and types go to the model. No rows,
        filename or chat history. This uses one model request. Check for sensitive text.
      </p>
      <div className="analysis-mode">
        <button
          disabled={busy}
          aria-pressed={target === 'browser'}
          onClick={() => setTarget('browser')}
        >
          Browser analysis
        </button>
        <button
          disabled={busy}
          aria-pressed={target === 'workflow'}
          onClick={() => setTarget('workflow')}
        >
          Workflow
        </button>
        <button disabled={busy} aria-pressed={python} onClick={() => setTarget('python')}>
          Python draft
        </button>
        <button disabled={busy} aria-pressed={target === 'fit'} onClick={() => setTarget('fit')}>
          Python fit
        </button>
      </div>
      {target === 'workflow' && (
        <p>
          Ask for two to four summaries, category counts, group comparisons, follow-up checks or
          scatter plots on this table. Each step uses the original rows. You can edit the plan
          before running it locally.
        </p>
      )}
      {target === 'fit' && (
        <p>
          Propose a straight line using two numeric columns, linear or log10 scales, and ordinary
          least squares or Theil–Sen. Review the built-in Python program before running it in this browser.
        </p>
      )}
      {python && (
        <p>
          Ask for a bootstrap interval on a mean, median or mean paired change. The model picks a
          template and columns. You can also ask for a histogram of measurements or paired changes.
          Solvio checks for a matching environment locally. Planning replaces the current draft and
          edits. It cannot install packages or run code.
        </p>
      )}
      <label>
        Question
        <textarea
          disabled={busy}
          rows={3}
          maxLength={2000}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      {text.length > 2000 && (
        <p role="alert">Shorten the question to 2,000 characters for model planning.</p>
      )}
      <p>
        Rename a label or clear it to omit that column. Likely identifiers start blank. Check the
        question and labels for sensitive information.
      </p>
      <div className="field-projection">
        {columns.map((f, i) => (
          <label key={f.id}>
            {f.id}
            <input
              disabled={busy}
              aria-label={'Label for ' + f.id}
              maxLength={120}
              value={f.label}
              onChange={(e) =>
                setColumns(columns.map((c, j) => (j === i ? { ...c, label: e.target.value } : c)))
              }
            />
            <small>{f.label.trim() ? f.kind : 'omitted'}</small>
          </label>
        ))}
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      <div className="analysis-actions">
        <button className="link" onClick={close}>
          <X size={15} />
          {busy ? 'Cancel' : 'Keep in browser'}
        </button>
        {columnPlan && target === 'workflow' && !busy && (
          <button
            className="subtle"
            onClick={() => acceptWorkflow({ ...startWorkflow(false), question: text.trim() })}
          >
            Build steps manually
          </button>
        )}
        <button
          className="primary"
          disabled={!text.trim() || text.length > 2000 || !selected.length || busy}
          onClick={submit}
        >
          {busy ? 'Planning…' : 'Send for planning'}
        </button>
      </div>
    </div>
  )
  return columnPlan ? (
    <section className="task-plan">
      <h2>Review columns for analysis planning</h2>
      {content}
    </section>
  ) : (
    <Modal title="Review model request" close={close}>
      {content}
    </Modal>
  )
}
