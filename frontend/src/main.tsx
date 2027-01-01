import { cohortGoal, planCohorts, previouslyAnalyzed, sharedFields } from './cohortPlanning'
import { asksPlanner, planComputation, planningFields, planningGoal, type Accepted as AcceptedGap } from './computationalPlan'
import { quoted, UncoveredRequest, uncoveredForPlanner } from './requestMatch'
import { clinicalStream, projectRegression, projectRoles, regressionFollowup, streamingRoles } from './projectRegression'
import { validationReferences } from './adjustedCohorts'
import { executionRequest, validationRequest, verifySurvival, trajectoryFollowup } from './libraryInput'
import { prepareSurvival } from './ProjectSurvival'
import { LabCompute, reviewStorage, reviewSingle, reviewSurvival, reviewLab, type LabReview, type Run as ComputeRun } from './LabCompute'
import type { Catalog as RunnerCatalog } from './bootstrap'
import { generatedRunner } from './runner'
import { adjustedTrialGoal, experimentGoal, iterativeRequest, type ModelChoice } from './experiment'
import { adjustedVerificationRequest, labInvestigationRequest, pipelineRequest, planPipeline, runnerAlternativeRequest } from './workflowPipeline'
import { reference, versionEntry } from './fileReferences'
import { WorkflowColumns } from './WorkflowColumnReview'
import { missingColumns, type Alias, type MissingColumn } from './workflowColumns'
import { recheckWorkflow, workflowProgram } from './workflowDownload'
import { checkWorkflow } from './workflowVerification'
import { previewFollowup, previewGoal, previewSource, readTemplate, templateName, templatePreview, templateRequest } from './workflowTemplate'
import { applyTemplate, codedGroupGoal, compareFollowup, comparisonGoal, compareLibraryInputs, compareLibraryResults, librarySteps, type Execution, runLibrarySteps, reviseWorkflow, workflowEdit, workflowDownloadIntent } from './libraryWorkflow'
import { storagePlan, type StoragePlan } from './storageSummary'
import { generatedGoal, requestsR } from './generatedAnalysis'
import { useBackgroundStudy } from './BackgroundStudy'
import { ReleaseHistory, type HistorySection } from './ReleaseHistoryView'
import { alertRequest, historyRequest, scaleRequest, timingRequest, visitHistoryRequest } from './releaseHistory'
import { useStudyUpdates } from './StudyUpdates'
import { preparationInputs } from './dataPreparation'
import { refitStored, storedRevision } from './storedRevision'
import { LibraryTask, submitStorage, type FileTask } from './LibraryTask'
import { reviewRequest, checkMappings, checkReviewedFactors } from './dictionaryReview'
import { loadDictionaries, readSources } from './DictionaryCard'
import { proposeAlternative, alternativeRequest, refitInput, methodsTerms, methodsRequest, localMethodsRequest } from './domainInvestigation'
import { estimateRequest } from './estimateEvidence'
import { replicationRequest } from './replication'
import { evaluateExplanations, register, registerExplanations, runExplanations } from './explanationTest'
import { lockIntent, lockMapping, threshold, testIntent, evaluateMapping } from './mappingTest'
import { applyIntent, applyMappings, requestModel } from './mappingRun'
import { hasMention, libraryFile, type Entry as LibraryEntry } from './libraryInput'
import { CodeOffer, type CodeOptions, type CodeRequest } from './CodeOffer'
import type { StudyRequest } from './SampleGroups'
import { ReproduceOffer, type ReproduceRequest } from './Reproduced'
import { MethodOffer, MethodSave, type MethodChoice, type MethodFile, type MethodRequest, type SaveRequest } from './MethodOffer'
import { LabMethods } from './LabMethods'
import { StepSummary } from './ResearchTask'
import { asksForSteps, latestTask, partOf, planOf, refreshed, stagesOf, taskSearches, underWay, type TaskAction } from './taskSteps'
import { readColumns, suggest, type LabMethod } from './methodMatch'
import { builtInReference } from './builtInReference'
import type { AskAgain } from './StudyRecord'
import { repeatRequest, type RepeatRequest, type Study, type StudyFinding } from './projectStudy'
import { FindStudy, RepeatFinding, type RepeatChoice } from './RepeatFinding'
import { Workers } from './Workers'
import { FilesPage } from './FilesPage'
import { UploadBadge } from './UploadList'
import { asksForCode, keepsDataLocal, namesRunner } from './generatedCode'
import { TableComposer } from './TableComposer'
import { addTables, bytes, isKept, isSavedTable, isTable, MAX_BYTES, needsProgram, MAX_TABLES, openTables, originalTable, tableTypes, withoutMentions, type TableDraft } from './tableFiles'
import { isWorkbook, reading as sheetReading, tableNotes } from './workbook'
import { calculateForChat, chatCalculationGoal, correctionFactors, needsValidationFile } from './chatCalculation'
import { predictionFollowup, intervalFollowup, outcomeFollowup } from './regressionPlan'
import { FastaPreview } from './FastaPreview'
import { fastaFile, fastaSummary, fastaTypes } from './fasta'
import type { PaperRequest } from './projectLinks'
import { composerOrigin, evidenceLink, type GrantChoice, type PaperChoice } from './evidenceLinks'
import { conversationRoute, noLookup, resumeMode, reusesEvidence } from './conversationRoute'
import { inventoryRoute } from './inventoryRouting'
import { requestsPathways } from './expressionIntent'
import { expressionCohorts, expressionComparisonRequest, investigationOrigins, reportRequest } from './investigationPlan'
import { measurementIntent } from './measurementPlan'
import { readDataset, walkingFile, type Dataset } from './dataset'
import { longitudinalRequest } from './longitudinal'
import { ComparisonPicker } from './CohortComparison'
import {
  comparisonRequest,
  discussionRequest,
  visitComparisonRequest,
} from './measurementComparison'
import { measurementRequest, pairedRequest } from './measurementData'
import { MeasurementPicker } from './Measurement'
import { NfCoreInventory } from './NfCoreInventory'
import {
  pipelineDestination,
  repeatWorkflowRequest,
  workflowFollowup,
  type ExpressionSelection,
} from './nfcore'
import { cohortFile } from './cohort'
import { ChartRecall } from './RestorePlot'
import { ResultsButton, ResultList } from './ResultList'
import { recallSource, plotNames, plotKind, savedResults } from './chartRecall'
import type { ReusedSkill } from './skillHistory'
import { RevisionDialog } from './RevisionDialog'
import {
  previewRevision,
  proposeRevision,
  exampleRevision,
  revisionSource,
  missingExpressionSettings,
} from './chatRevisions'
import { validationFollowup,correctionFollowup } from './factorValidation'
import { changes, matchInput, makeRecord, jsonFingerprint, recalculate, reproduce, type ReopenedRun } from './chatReplay'
import { modelSummary, type Focus } from './chatFigures'
import { recoveredDraft } from './RecoveredResult'
import type { RecoveredRef, PipelineRequest, PipelineReview } from './api'
import { ResultBridge, ResultDock } from './ChatResult'
import { snapshot as coverageSnapshot, type Snapshot as ChartSnapshot } from './resultSummary'
import { ContextPanel } from './ContextPanel'
import { historyFor, estimateInput, type MemoryChange } from './contextWindow'
import {
  automaticFollowup,
  comparisonParent,
  chatSkill,
  investigationRequest,
  type Skill,
  type TableSkill,
} from './skillCatalog'
import type { StudyTemplate } from './reviewTable'
import { ChatWorkflow } from './ChatWorkflow'
import { compareSavedVersions, savedTableRequest } from './savedTableRequest'
import { intervalExecution } from './execution'
import { ChatPlanner } from './ChatPlanner'
import {
  analysisGoal,
  asksAboutData,
  needsAnalysisPlan,
  suggestTool,
  tablePlotRequest,
  type SearchPlan,
  type SuggestedPlan,
} from './toolSuggestions'
import { ResearchSkills, skillExample } from './ResearchSkills'
import type { ReusedWorkflow } from './workflowHistory'
import type { Reopened } from './artifacts'
import { PublicTables } from './DatasetImport'
import { datasetIntent, type PublicSession } from './publicTables'
import { isScatterPrompt, plotFollowup, type PlotSource } from './xyz'
import type { ReviewChoice } from './followup'
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  ChartNoAxesColumn,
  ArrowUpRight,
  Bookmark,
  BookOpenText,
  ChevronDown,
  ChevronsUpDown,
  CircleHelp,
  Cloud,
  Monitor,
  Download,
  Ellipsis,
  Folder,
  FolderOpen,
  FolderPlus,
  History,
  Menu,
  ClipboardCheck,
  MessageSquare,
  PanelLeft,
  Palette,
  PencilLine,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  UserRound,
  X,
} from 'lucide-react'
import { ShareChat } from './SharedChats'
import { isPicture, namesPicture, picturesFor, staysOnPicture, type Picture } from './pictures'
import { papersFor, type PaperFile } from './paperFiles'
import { KeepFiles } from './SaveToFiles'
import { Labs, WorkspaceButton } from './Labs'
import {
  api,
  download,
  exportChat,
  labQuery,
  investigationType,
  nextRoundLimits,
  retryWithTerms,
  type Discovery,
  type Investigation,
} from './api'
import { addReview } from './trialComparison'
import type {
  Accepted,
  Reviewer,
  Snapshot,
  Mode,
  Workspace,
  Thread,
  Turn,
  Attachment,
  Source,
} from './api'
import { prompts, searchOptions, addWeb, withoutWeb, WEB } from './prompts'
import { Helix } from './Art'
import { useAppearance, Appearance, Brand } from './Appearance'
import { Account, Catalog, Info, Modal } from './Dialogs'
import type { Panel } from './Dialogs'
import { ReviewerPicker, ModelPicker, SourcePicker, effortName } from './ResearchOptions'
import { AnswerNote, ContextBar, CreateProject, ProjectPage } from './Projects'
import { latestDecisions, type ReviewSelection } from './publicationInventoryData'
import type { Project, Selection, PublicationScreen } from './api'
import { NotificationBell, Notifications, type Receipt } from './Notifications'
import { isAnnData, fileIssue } from './anndata'
import { AnnDataDestination } from './SaveAnnData'
import { AnnDataChat } from './AnnDataChat'
import { DatasetChat } from './DatasetChat'
import { VisitHistory } from './VisitHistory'
import { repeatSample, type Restored } from './visits'
import { sampleTable } from './dataset'
import { readDocument } from './documents'
import { RunCenter } from './RunCenter'
import { Composer } from './Composer'
import { hasReviewableClaims } from './citations'
import { Exchange, Records } from './Reading'
import { PaperReader } from './PaperReader'
import { DatasetPanel } from './PublicDatasets'
import { isStudy } from './geoStudies'
import { CompareDialog, type CompareRequest } from './CompareDialog'
import { aboutTable, choices, type Choice } from './comparePapers'
import { changeTable, type TableChange } from './PaperTable'
import { OpenPlace, type PaperPlace } from './PaperValues'
import { readPaper } from './wholePapers'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/source-serif-4'
import './style.css'
import './projects.css'
import './papers.css'

type LibraryRun = {
  goal: string; question?: string; test?: File; project?: string
  pins: import('./chatReplay').FilePin[]
}

function requestedReview({ mode, plan }: Turn) {
  if (mode === 'investigation' || plan.inventoryFrom) return false
  return plan.reviewRequested ?? !!plan.checkpoint
}

type AcceptedCode = Accepted & {
  question: string; plan: Turn['plan']; sources?: Turn['sources']
  // Nothing for a question in chat.
  mode?: Turn['mode']; tools?: string[]
}
const labels: Record<Panel, string> = {
  labs: 'Workspaces',
  createProject: 'New project',
  account: 'Researcher account',
  appearance: 'Appearance',
  model: 'Model and reasoning',
  sources: 'Research sources',
  privacy: 'Data privacy',
  help: 'Using Solvio',
  prompts: 'Prompt library',
  library: 'Saved sources',
  search: 'Search chats',
  runs: 'Research activity',
  skills: 'Research skills',
  methods: 'Saved methods',
  workers: 'Workers',
  context: 'Chat context',
  compact: 'Compact chat history',
  notifications: 'Notifications',
  edit: 'Manage chat',
  delete: 'Delete chat?',
}
const empty: Workspace = {
  unread: 0,
  name: '',
  signups: false,
  signInProviders: [],
  signInProvider: null,
  guests: true,
  guest: false,
  model: '',
  provider: '',
  cloud: false,
  projects: [],
  lab: null,
  labs: [],
  threads: [],
  models: [],
  tools: [],
  bookmarks: [],
}

const InvestigationReport = lazy(() => import('./InvestigationReport'))

function App() {
  const [ws, setWs] = useState(empty)
  const [startup, setStartup] = useState<'loading' | 'ready' | 'failed'>('loading')
  const appearance = useAppearance(ws.branding)
  const [watchTarget, setWatchTarget] = useState<{ id: string; key: number }>()
  const [watchSync, refreshWatches] = useState(0)
  const [sync, refreshCounts] = useState(0)
  const changeCount = useCallback((unread: number) => {
    setWs((w) => (w.unread === unread ? w : { ...w, unread }))
  }, [])
  const acknowledge = useCallback(
    async (items: Receipt[]) => {
      const receipts = items.map(({ id, status, delivered }) => ({
        id,
        status,
        delivered,
      }))
      const result = await api<{ unread: number }>('notifications/read', 'POST', {
        items: receipts,
      })
      setTurns((list) =>
        list.map((t) =>
          t.unread && receipts.some((r) => r.id === t.id && r.status === t.status)
            ? { ...t, unread: false }
            : t,
        ),
      )
      if (receipts.some((r) => r.status === 'watch')) refreshWatches((n) => n + 1)
      changeCount(result.unread)
      refreshCounts((n) => n + 1)
    },
    [changeCount],
  )
  const [panel, setPanel] = useState<Panel | null>(null)
  const [collapsed, setCollapsed] = useState(false)
  const [mobile, setMobile] = useState(false)
  const [text, setText] = useState('')
  const [mode, setMode] = useState<Mode>('research')
  const [route, setRoute] = useState('default')
  const [reasoning, setReasoning] = useState('default')
  const [reviewer, setReviewer] = useState<Reviewer>()
  const [chosenSources, select] = useState<string[]>([])
  const [extraWeb, addDiscovery] = useState(false)
  const sources = extraWeb ? addWeb(ws.tools, mode, chosenSources) : chosenSources
  function setSources(items: string[]) {
    select(items)
    addDiscovery(false)
  }
  const [group, setGroup] = useState(0)
  const { suggestions, pubmed, trials } = searchOptions(ws.tools)
  const shownSuggestions = Array.from(
    { length: Math.min(3, suggestions.length) },
    (_, i) => suggestions[(group + i) % suggestions.length],
  )
  const editable = ws.lab?.role !== 'reader'
  const target = ws.models.find((m) => m.id === route)
  const [dataset, setDataset] = useState<{
    investigation?: Pick<Turn, 'id' | 'question'>
    fromChat?: ReopenedRun
    verifiedTable?: Dataset
    file: File
    initial: string
    sample: boolean
    columnPlan?: 'browser' | 'workflow'
    evidenceGoal?: string
    tableSkill?: TableSkill
    publicSession?: PublicSession
    restored?: Restored
    reopened?: Reopened
    projectWorkflow?: ReusedWorkflow
    projectSkill?: ReusedSkill
  }>()
  const [workflowName, setWorkflowName] = useState<{ name: string; compare: boolean }>()
  const [showArtifacts, setShowArtifacts] = useState(false)
  const [contextOpen, setContextOpen] = useState(false)
  const [startSkill, setStartSkill] = useState<Skill>()
  const [measuring, setMeasuring] = useState<
    | false
    | {
        analysis: 'visits' | 'paired' | 'mean'
        question: string
        table?: Dataset
      }
    | { artifact?: string; visits?: boolean }
  >(false)
  // Hold only the latest explicitly replayable input while this chat stays open.
  const localInput = useRef<{ hash: string; file: File; validation?: File; direct?: boolean } | undefined>(undefined)
  const refitPicker = useRef<HTMLInputElement>(null)
  const requestedRefit = useRef<{id:string; question:string; serial:number} | undefined>(undefined)
  const pendingStorageReview = useRef<{ id:string; thread:string; project:string; source:string; roles:string[]; execution:Execution; stream?:string[] } | undefined>(undefined)
  const pendingLabReview = useRef<(Pick<Accepted, 'thread' | 'id'> & { project: string; table: Dataset; second?: Dataset; snapshot: ChartSnapshot; alternatives?: boolean; execution?: Execution; experiment?: ModelChoice }) | undefined>(undefined)
  const [labReview, setLabReview] = useState<LabReview>()
  const [fileTask, setFileTask] = useState<FileTask>()
  const [computeOffer, offerComputation] = useState<{
    goal: string; question: string; table: Dataset; source: File; second?: Dataset; reused?: boolean
    fields: ReturnType<typeof planningFields>; project?: string; pins?: import('./chatReplay').FilePin[]
    // Words no available method covers, shown before any model call.
    uncovered: string[]
  }>()
  // A calculation that would answer only part of the question waits here for a decision.
  const [partial, setPartial] = useState<{
    question: string; label: string; parts: string[]; selection?: unknown
    // Present for a direct calculation. Otherwise the open planning offer continues.
    input?: { source: File; validation?: File; library?: LibraryRun }
  }>()
  // Generated code waits here for one approval.
  const [codeOffer, offerCode] = useState<CodeRequest>()
  const [methods, setMethods] = useState<LabMethod[]>([])
  const [methodOffer, offerMethod] = useState<MethodRequest & { another?: () => void }>()
  const [saveOffer, offerSave] = useState<SaveRequest>()
  const [repeatOffer, offerRepeat] = useState<ReproduceRequest>()
  const [findingOffer, offerFinding] = useState<RepeatRequest>()
  const [openedMethod, openMethod] = useState<string>()
  // The question that someone chose to answer without the suggested method.
  const withoutMethod = useRef('')
  const withoutSteps = useRef('')
  const [elsewhere, askElsewhere] = useState('')
  const [computeStatus, setComputeStatus] = useState('')
  const [tableDraft, setTableDraft] = useState<TableDraft>()
  // A workbook with several sheets, where one table is needed.
  const [sheets, setSheets] = useState<{ name: string; tables: File[]; use: (sheet: File) => void }>()
  const [calculating, setCalculating] = useState(false)
  const [columnReview, setColumnReview] = useState<{
    question: string; goal: string; inputs: LibraryEntry[]; missing: MissingColumn[]
  }>()
  const [exportProgress, setExportProgress] = useState('')
  const [exportNotice, setExportNotice] = useState('')
  useEffect(() => {
    if (!exportNotice) return
    const timer = setTimeout(() => setExportNotice(''), 6500)
    return () => clearTimeout(timer)
  }, [exportNotice])
  const [workflowCheck, setWorkflowCheck] = useState<AbortController>()
  useEffect(() => () => workflowCheck?.abort(), [workflowCheck])
  const [planning, setPlanning] = useState<
    false | { initial?: SuggestedPlan; source?: File; submitGoal?: boolean }
  >(false)
  const [inventoryQuery, setInventoryQuery] = useState<string | null>()
  const [choosingData, setChoosingData] = useState<boolean | Pick<Turn, 'id' | 'question'>>(false)
  const [dragging, setDragging] = useState(false)
  const [memory, changeMemory] = useState<MemoryChange>()
  const [resultId, selectResult] = useState<string>()
  const [fasta, setFasta] = useState<File>()
  const [file, setFile] = useState<Attachment | null>(null)
  const [thread, setThread] = useState('')
  const [projectHome, setProjectHome] = useState('')
  // The Files page covers the open chat, which stays as it was.
  const [showFiles, setShowFiles] = useState(false)
  // The file that the Files page shows first.
  const [shownFile, setShownFile] = useState('')
  const [note, setNote] = useState<{ turn: Turn; project: string }>()
  const [draft, setDraft] = useState<Selection>()
  const [editing, setEditing] = useState<Thread>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [jump, setJump] = useState('')
  const [chartLinks, setChartLinks] = useState<Record<string, { index: number; revision: number }>>(
    {},
  )
  function jumpToResult(id: string, index?: number, point?: string) {
    setResultList(undefined)
    if (point) {
      const mark = document.getElementById('run-' + id)?.querySelector<SVGGElement>(
        '[data-point="' + CSS.escape(point) + '"]',
      )
      if (mark) {
        atEnd.current = false
        mark.focus({ preventScroll: true })
        mark.scrollIntoView({ block: 'center' })
        return
      }
    }
    if (index !== undefined)
      setChartLinks((old) => ({
        ...old,
        [id]: { index, revision: (old[id]?.revision ?? 0) + 1 },
      }))
    setJump(id)
  }
  const [progress, setProgress] = useState('')
  const active = turns.find((t) => t.status === 'running')
  const [rechecking, setRechecking] = useState(false)
  const [recordingPlan, setRecordingPlan] = useState(false)
  const pending = turns.find((t) => t.status === 'awaiting')
  // The server opens each step of a research task, so look for the next one.
  const research = underWay(turns)
  const between = !!research && !active && !pending
  // Only one run is followed live. Look at the others now and then.
  const several = !!research && turns.filter((t) => t.status === 'running').length > 1
  const stages = stagesOf(turns, active?.id, progress)
  const lastShown = useRef('')
  // Solvio's open question takes the next message, unless the researcher asks something else.
  const questioned = latestTask(turns)
  const openQuestion = questioned && questioned.id !== elsewhere && planOf(questioned)?.state === 'paused' &&
    planOf(questioned)?.asked ? questioned : undefined
  const busy = !!active || between || rechecking || recordingPlan || calculating
  const [studyTemplate, setStudyTemplate] = useState<StudyTemplate>('general')
  const [investigation, setInvestigation] = useState<Investigation>('compare')
  const [initialTerms, setInitialTerms] = useState<[string, string]>()
  const [discovery, setDiscovery] = useState<Discovery>()
  const [fixedPlan, setFixedPlan] = useState(false)
  const [startFresh, setStartFresh] = useState(false)
  const [planFrom, setPlanFrom] = useState<string>()
  const [publicationScreen, setPublicationScreen] = useState<PublicationScreen>()
  const [reviewSearch, setReviewSearch] = useState(false)
  const [deciding, setDeciding] = useState('')
  const [error, setError] = useState('')
  const [reading, setReading] = useState<{
    turn: string
    index: number
    // The citation or the passage that was chosen, and whether to list all sources instead of the paper.
    at?: number
    note?: number
    list?: boolean
    // A public study that the paper names, shown in its place, and where in the text it was opened.
    study?: string
    top?: number
  } | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const atEnd = useRef(true)
  const generation = useRef(0)
  const opening = useRef(0)
  const current = ws.threads.find((t) => t.id === thread)
  const project = ws.projects.find((p) => p.id === (thread ? current?.project_id : projectHome))
  const selection = project && draft?.project === project.id ? draft : undefined
  const [reviewing, reviewChange] = useState<string>()
  const [bypass, skipChange] = useState<string>()
  const planReady =
    (!file || (file.chart && resultId)) && !memory && !selection && !busy && !pending
  const canReviewPipeline = ws.pipelineReview && (!ws.lab || !!project) && planReady
  const canMeasure = ws.measurement && project && editable && planReady && !file
  const canPlanMeasurement = canMeasure && (!ws.lab || ws.lab.role === 'owner')
  function openMeasurement() {
    const q = text.trim().startsWith('/') ? text.trim().replace(/^\/\w*\s*/, '') : text.trim()
    const analysis = longitudinalRequest(q)
      ? 'visits'
      : pairedRequest(q)
        ? 'paired'
        : (measurementIntent(q) ?? (q && !measurementRequest(q) ? 'paired' : 'mean'))
    setMeasuring({
      analysis,
      question: canPlanMeasurement && !measurementRequest(q) ? q : '',
    })
    if (!choosingData) setText('')
    setChoosingData(false)
  }
  const canPropose = ws.lab && editable && project && planReady
  const lastReview = turns.at(-1)?.plan.pipelineReview
  const checkPlan =
    lastReview &&
    (lastReview.action === 'confirm' ||
      lastReview.action === 'readiness' ||
      lastReview.action === 'execute')
      ? turns.find((turn) => turn.id === lastReview.proposal)?.plan.pipelineReview
      : undefined
  const projectPlan =
    lastReview?.action === 'propose'
      ? lastReview
      : checkPlan?.action === 'propose'
        ? checkPlan
        : undefined
  const hasResult = !!(file?.chart || file?.recovered || file?.publishedPoint)
  const info = historyFor(turns, project?.id, target, file?.recovered, file?.selection?.index)
  const estimate = estimateInput(ws.systemEstimate ?? 1600, text, file, info, memory)
  const limit = target?.contextWindow
  const reserve = Math.min(
    limit ? Math.floor(limit / 2) : Infinity,
    ['none', 'off'].includes(reasoning) ? 4096 : (target?.defaultReserve ?? 4096),
  )
  const need = estimate.base + estimate.prior + reserve
  const warning = !!limit && need > limit
  const [skipScatter, setSkipScatter] = useState(false)
  const [plotSource, setPlotSource] = useState<PlotSource>()
  const [skipDataset, setSkipDataset] = useState('')
  const allowInvestigation = !!(pubmed && ws.searchPolicy && planReady && !file)
  const automatic = mode === 'research' && !sources.length
  const editSource = planReady && thread && skipDataset !== text && !file?.selection
    ? revisionSource(turns, project?.id, resultId)
    : undefined
  const editRun = editSource?.attachment?.run
  const editPin = editRun?.files?.length === 1 ? editRun.files[0] : undefined
  const cohortFollowup = (editRun?.settings.kind==='adjustedCohorts' && !!editRun.settings.plan.checks && !editRun.settings.plan.transport) || editRun?.settings.kind === 'workflowComparison' &&
    (editRun.settings.plan.investigation === 'auto' || editRun.settings.plan.investigation === 'verify')
  function experimentModel(request:string): ModelChoice | undefined {
    if(experimentGoal(request) === undefined) return
    if(!target?.version) throw Error('Choose a lab model for experiment planning.')
    return {route,version:target.version,reasoning,...(iterativeRequest(request)?{iterate:true as const}:{})}
  }
  const runnerAlternatives = editRun?.settings.kind !== 'adjustedCohorts' && runnerAlternativeRequest(text)
  const modelTrials = editRun?.settings.kind === 'adjustedCohorts' && adjustedTrialGoal(text) === ''
  const storedFollowup = project && editSource?.attachment?.storageRoles && editSource.attachment.inspection
    ? regressionFollowup(text) : undefined
  const singleFollowup =
    editPin &&
    project &&
    editRun?.settings.kind === 'regression' &&
    editRun.settings.plan.adjust.length &&
    !editRun.settings.plan.external &&
    !editRun.settings.plan.investigation &&
    !editRun.settings.plan.pool
      ? regressionFollowup(text)
      : undefined
  const pipelineFollowup =
    !!storedFollowup || !!singleFollowup ||
    ((cohortFollowup ||
      (editPin && editRun?.settings.kind === 'workflow' && editRun.settings.sharedRows)) &&
      (runnerAlternatives ||
        (editRun?.settings.kind === 'adjustedCohorts' &&
          (adjustedVerificationRequest(text) || modelTrials)) ||
        pipelineRequest(text) ||
        (ws.labCompute && labInvestigationRequest(text))))
  const workflowExport = editRun?.files && (editRun.settings.kind === 'workflowComparison' ||
    (editRun.settings.kind === 'workflow' && editRun.settings.rowCoverage && !editRun.settings.checks?.length))
    ? workflowDownloadIntent(text) : undefined
  const compareRuns = editRun?.files && (editRun.settings.kind === 'workflow' || editRun.settings.kind === 'workflowComparison')
    ? compareFollowup(text, editRun.settings.kind === 'workflowComparison') : undefined
  const checkComparison = compareRuns?.python || !!editRun?.pythonCheck || !!turns.at(-2)?.attachment?.run?.pythonCheck
  const workflowChange = editPin && editRun?.settings.kind === 'workflow' && editRun.settings.rowCoverage &&
    !editRun.settings.checks?.length ? workflowEdit(text) : undefined
  const verifyChange = !!workflowChange && !('error' in workflowChange) &&
    (workflowChange.python || !!editRun?.pythonCheck)
  const latest = turns.at(-1)
  // The coordinator only accepts a completed, persisted turn. Never start a job here.
  useEffect(() => {
    const storage = pendingStorageReview.current
    if (storage) {
      if (latest?.id !== storage.id || thread !== storage.thread) {
        pendingStorageReview.current = undefined
        return
      }
      if (!project || latest.status === 'running') return
      pendingStorageReview.current = undefined
      if (project.id !== storage.project || latest.status !== 'complete') return
      const serial = generation.current
      reviewStorage(
        storage.project,
        storage.thread,
        storage.id,
        storage.source,
        storage.roles,
        storage.execution,
        storage.stream,
      )
        .then((review) => {
          if (serial === generation.current) setLabReview(review)
        })
        .catch((e) => {
          if (serial === generation.current) report(e)
        })
      return
    }
    const intent = pendingLabReview.current
    if (!intent) return
    if (latest?.id !== intent.id || thread !== intent.thread) {
      pendingLabReview.current = undefined
      return
    }
    if (!project || latest.status === 'running') return
    pendingLabReview.current = undefined
    if (project.id !== intent.project || latest.status !== 'complete') return
    const serial = generation.current
    const check = intent.snapshot.run?.settings.kind === 'regression'
      ? reviewSingle(intent.project, intent.thread, intent.id, intent.table, intent.snapshot.run.settings.plan, intent.execution)
      : intent.snapshot.run?.settings.kind === 'survival'
      ? reviewSurvival(intent.project, intent.thread, intent.id, intent.snapshot.run.input)
      : planPipeline(intent.table, intent.snapshot, intent.second)
      .then(p => reviewLab(intent.project, intent.thread, intent.id, intent.snapshot.run!.input, p, intent.second?.sha256 ?? undefined, intent.alternatives, intent.experiment, intent.execution))
    check.then(review => { if (serial === generation.current) setLabReview(review) })
      .catch(e => { if (serial === generation.current) report(e) })
  }, [latest?.id, latest?.status, thread, project?.id])
  // Keep consecutive questions scoped to one saved comparison, even after a reload.
  const linkedResult = latest?.plan.analysisRef
    ? turns.find(t => t.id === latest.plan.analysisRef)
    : latest
  const comparison = linkedResult?.attachment?.figure
  const checkOutcome = comparison?.kind === 'trajectory' || comparison?.kind === 'mixed' || comparison?.kind === 'survival' || comparison?.kind === 'coverage' ||
    comparison?.kind === 'followup' || (comparison?.kind === 'cohort' && !!comparison.visits.length)
  const checkIntervals =
    (comparison?.kind === 'regression' && !comparison.transport?.strategies) ||
    comparison?.kind === 'forest' || comparison?.kind === 'bootstrap' ||
    (comparison?.kind === 'grouped' && comparison.welch) ||
    (comparison?.kind === 'exploration' && comparison.method === 'groups')
  const statisticResult =
    (automatic || mode === 'chat') && !file && !memory && !selection &&
    !info.active && skipDataset !== text &&
    latest?.status === 'complete' && linkedResult?.status === 'complete' && linkedResult.plan.savedAnalysis &&
    (linkedResult.project_origin ?? undefined) === project?.id &&
    (latest.project_origin ?? undefined) === project?.id &&
    ((comparison?.kind === 'regression' && comparison.transport?.strategies && predictionFollowup(text)) ||
      (checkOutcome && outcomeFollowup(text, comparison?.kind === 'survival', comparison?.kind === 'mixed', comparison?.kind === 'trajectory')) ||
      (checkIntervals && intervalFollowup(text))) ? linkedResult : undefined
  const discussionOnly = mode === 'chat' || noLookup(text) || !!statisticResult
  const canPlan = planReady && !file && target && ws.searchPolicy && (ws.name || ws.guests)
  const hint =
    canPlan && !info.active && skipDataset !== text && automatic && !discussionOnly
      ? suggestTool(
          text,
          ws.tools.map((tool) => tool.name),
        )
      : undefined
  // Undefined while switched off, or where no worker can run it.
  const codeWorker = ws.generatedCode?.enabled ? ws.generatedCode : undefined
  const openTable = hint?.kind === 'table' && !hint.evidence && !!codeWorker && !!target?.version &&
    asksForSteps(text) && !keepsDataLocal(text)
  const combined = hint?.kind === 'table' && hint.evidence
  const planAnalysis = needsAnalysisPlan(text)
  const askForTable = !planAnalysis && asksAboutData(text)
  const needsMethod =
    canPlan &&
    automatic &&
    !discussionOnly &&
    !info.active &&
    skipDataset !== text &&
    hint?.kind !== 'table' &&
    (askForTable || planAnalysis)
  // A request to investigate a table must not become a public literature query.
  const autoQuestion =
    !needsMethod &&
    hint?.kind !== 'table' &&
    !info.active &&
    !discussionOnly &&
    allowInvestigation &&
    skipDataset !== text &&
    (mode === 'investigation' || automatic)
      ? (investigationRequest(text, mode === 'research') ??
        (hint?.kind === 'investigation' ? text.trim() : undefined))
      : undefined
  const parent =
    automatic && thread && autoQuestion && !fixedPlan && !startFresh && !planFrom && !initialTerms
      ? comparisonParent(autoQuestion, turns.at(-1), ws.searchPolicy, project?.id)
      : undefined
  const priorLimits = nextRoundLimits(parent?.plan.discovery)
  const investigationLimits: Discovery | undefined =
    discovery ??
    (priorLimits ? { ...priorLimits, review: priorLimits.review || reviewSearch } : undefined) ??
    (automatic && autoQuestion && !fixedPlan && automaticFollowup(autoQuestion)
      ? { limit: 3, priority: 'conflicts', review: reviewSearch }
      : undefined)
  const activeInvestigation = autoQuestion ? 'auto' : investigation
  const pilot =
    !statisticResult &&
    !autoQuestion &&
    !memory &&
    !!ws.scatterPilot &&
    !ws.lab &&
    !project &&
    !file &&
    !skipScatter &&
    !/^\/investigate\b/i.test(text.trim()) &&
    (mode === 'chat' || (mode === 'research' && !reviewSearch && !sources.length))
  const followup = pilot ? plotFollowup(text, turns, route) : undefined
  const scatter = pilot && (!!followup || isScatterPrompt(text))
  const base = followup && plotSource?.turn === followup.turn ? plotSource : undefined
  const latestPlot = [...turns].reverse().find((t) => t.plan.scatterCode)?.id
  const [restore, setRestore] = useState<{ id: string; question?: string }>()
  const saved = useMemo(() => savedResults(turns, project?.id), [turns, project?.id])
  const reportChoices = useMemo(
    () =>
      saved.filter(
        ({ turn, source }) =>
          turn.mode === 'chat' &&
          !source.pipelineResult &&
          !turn.plan.pipelineReview &&
          !turn.plan.recoveredRef &&
          !turn.plan.analysisRef,
      ),
    [saved],
  )
  const linkedInvestigations = useMemo(() => {
    const links = new Map<string, Turn>()
    for (const turn of turns) {
      if (turn.plan.findingRef && !turn.plan.reviewOf) links.set(turn.plan.findingRef.turn, turn)
    }
    return links
  }, [turns])
  const reportOrigins = useMemo(
    () => investigationOrigins(turns, reportChoices, project?.id),
    [turns, reportChoices, project?.id],
  )
  const investigations = turns.filter((t) => t.mode === 'investigation' && reportOrigins.has(t.id))
  const [reportDraft, setReportDraft] = useState<{
    after: string
    run?: string
    question: string
    figures: boolean
    evidence: boolean
    results: string[]
    revision: number
  }>()
  const cohortChoices = useMemo(() => expressionCohorts(reportChoices), [reportChoices])
  const compareCohorts = expressionComparisonRequest(text) && cohortChoices.length >= 2
  const latestStudy = investigations.at(-1)
  const linkedFit = latestStudy?.id === turns.at(-1)?.id &&
    latestStudy?.plan.findingRef?.kind === 'stored' && !file && !noLookup(text) &&
    /^(?:(?:can|could|would) you )?(?:please )?(?:create|make|prepare|generate|compile|export|build|write|draft|show|give) (?:me )?(?:(?:an?|the|my|our) )?(?:(?:integrated|combined|cited|research|evidence-linked|final) )*report(?: with (?:citations|figures|the evidence))?[.?!]?$/i.test(text.trim())
    ? reportChoices.find(r => r.turn.id === latestStudy.plan.findingRef!.turn)
    : undefined
  const wantsReport =
    !busy &&
    !pending &&
    !selection &&
    !memory &&
    (!file || (file.chart && reportChoices.some((r) => r.turn.id === resultId))) &&
    skipDataset !== text &&
    (reportChoices.length || investigations.length)
      ? compareCohorts
        ? { figures: true, evidence: false, latest: false }
        : linkedFit ? { figures: true, evidence: true, latest: true } : reportRequest(text)
      : undefined
  const [resultList, setResultList] = useState<{
    query: string
    choices?: string[]
    request?: string
  }>()
  const choosingPlot = resultList?.request === text ? resultList.choices : undefined
  const canChooseResult =
    saved.length > 0 && !busy && !pending && !selection && !memory && (!file || !!file.chart)
  const restoreTurn =
    restore &&
    turns.find(
      (t) =>
        t.id === restore.id &&
        t.status === 'complete' &&
        t.plan.savedAnalysis &&
        (t.project_origin ?? undefined) === project?.id,
    )
  const restoring = restoreTurn?.attachment?.chart
    ? { ...restoreTurn.attachment, chart: restoreTurn.attachment.chart }
    : undefined
  const recall =
    !wantsReport &&
    !autoQuestion &&
    !busy &&
    !pending &&
    !selection &&
    !memory &&
    !scatter &&
    skipDataset !== text &&
    (!file || (file.chart && resultId)) &&
    (mode === 'chat' || file?.chart || (mode === 'research' && !reviewSearch && !sources.length))
      ? recallSource(turns, project?.id, text, resultId)
      : undefined
  const intent =
    !wantsReport &&
    !autoQuestion &&
    !recall &&
    !memory &&
    !file &&
    !project &&
    !scatter &&
    skipDataset !== text &&
    (mode === 'chat' || (mode === 'research' && !reviewSearch && !sources.length))
      ? datasetIntent(text, ws.datasets ?? [])
      : undefined
  const savedTable = planReady && ws.name && !file && skipDataset !== text
    ? savedTableRequest(text)
    : undefined
  const pairedInterval = hint?.kind === 'table' && hint.id === 'plan_browser' && intervalExecution(text)?.request.after
  const pipelineChat =
    !pairedInterval &&
    !autoQuestion &&
    planReady &&
    !recall &&
    !scatter &&
    skipDataset !== text &&
    (mode === 'chat' || (mode === 'research' && !reviewSearch && !sources.length))
  const nextStep =
    pipelineChat && !file && turns.at(-1)?.status === 'complete'
      ? workflowFollowup(text, lastReview)
      : undefined
  const pipelineIntent =
    pipelineChat && !nextStep
      ? !file &&
        !project &&
        !ws.lab &&
        turns.at(-1)?.status === 'complete' &&
        repeatWorkflowRequest(text, lastReview)
        ? null
        : pipelineDestination(text)
      : undefined
  const wantsPipeline = pipelineIntent !== undefined
  const [discussion, setDiscussion] = useState<{ id: string; topic: string }>()
  const discussionParent =
    pipelineChat && canMeasure && target && pubmed && ws.searchPolicy && thread
      ? [...turns]
          .reverse()
          .find(
            (t) =>
              t.project_origin === project.id &&
              t.status === 'complete' &&
              t.plan.pipelineReview?.action === 'compareMeans',
          )
      : undefined
  const wantsDiscussion = discussionParent && discussionRequest(text)
  const wantsVisits = pipelineChat && canMeasure && visitComparisonRequest(text)
  const wantsComparison = wantsVisits || (pipelineChat && canMeasure && comparisonRequest(text))
  const wantsMeasurement =
    pipelineChat &&
    canMeasure &&
    (measurementRequest(text) || (canPlanMeasurement && !!measurementIntent(text)))
  const pipelineHint = savedTable !== undefined
    ? 'Review saved table workflows · No job starts'
    : wantsDiscussion
      ? 'Draft a discussion from the latest verified comparison · Review search first'
      : wantsComparison
        ? wantsVisits
          ? 'Compare longitudinal cohorts'
          : 'Compare verified project results'
        : wantsMeasurement
          ? 'Choose a project measurement · No job starts'
          : nextStep
            ? 'Show the current workflow controls'
            : wantsPipeline
              ? pipelineIntent
                ? 'Check nf-core availability in chat'
                : 'Check pipeline and runner availability'
              : undefined
  const allowSkill =
    !wantsReport &&
    !busy && !pending && !file && !selection && !scatter && !intent && skipDataset !== text
  const suggestedSkill =
    allowSkill && !pairedInterval && !combined && !autoQuestion && !recall && !pipelineHint
      ? chatSkill(text, mode !== 'chat' && !automatic)
      : undefined
  const implicit =
    !autoQuestion &&
    !pipelineHint &&
    !file &&
    !resultId &&
    !selection &&
    !memory &&
    !scatter &&
    !intent &&
    (mode === 'chat' || (mode === 'research' && !reviewSearch && !sources.length)) &&
    !!text.trim()
  const attached =
    file?.chart && resultId
      ? revisionSource(turns, project?.id, resultId, true)
      : implicit
        ? revisionSource(turns, project?.id, undefined, true)
        : undefined
  const storedEdit = !busy && !pending && !selection && !memory && (!file || (file.chart && resultId))
    && skipDataset !== text && !noLookup(text) ? storedRevision(turns, project?.id, resultId, text) : undefined
  const updates=useStudyUpdates(
    JSON.stringify([ws.name,ws.lab?.id,project?.id,thread]),project?.id,
    !!thread && !!planReady && !!editable && !text.trim() && !fileTask && !!(ws.anndataPilot||ws.labInvestigations),
    setCalculating,
    (snapshot,question)=>persistResult(snapshot,question,''),
  )
  const studyWatch = useBackgroundStudy(thread, skipDataset === text ? '' : text,
    !!ws.name && turns.some(t=>!!t.attachment?.joinedSource && !!t.attachment?.storedPlan),
    turns, !!planReady && !text.trim() && !fileTask, setTurns, setError)
  const savedRun = attached?.attachment?.run
  const revisionKey = attached?.id + '|' + text
  const missingSettings = attached && !savedRun && missingExpressionSettings(text)
  const pinned = savedRun?.files?.length === 1 ? savedRun.files[0] : undefined
  const sameTable = pinned ?? (localInput.current?.direct && localInput.current.hash === savedRun?.input
    ? localInput.current.file : undefined)
  const proposal =
    pipelineFollowup || workflowExport || compareRuns || workflowChange || wantsReport || statisticResult || bypass === revisionKey
      ? undefined
      : savedRun
        ? proposeRevision(text, savedRun.settings) ??
          (sameTable && file?.chart && !file.selection && tablePlotRequest(text) &&
          ['table', 'regression', 'exploratory'].includes(savedRun.settings.kind) && chatCalculationGoal(text)
            ? { settings: savedRun.settings, newStudy: true, note: 'Plot a new pair from this table.' }
            : undefined)
        : missingSettings
          ? {
              error: attached.attachment?.pipelineResult
                ? 'This precomputed result has no browser analysis settings. Start a new comparison to change cutoffs.'
                : 'This chart was saved without analysis settings. Reopen your original table for a new comparison.',
            }
          : undefined
  const directInput =
    proposal && 'settings' in proposal &&
    (proposal.factor || proposal.model || (proposal.newStudy && chatCalculationGoal(text))) &&
    !attached?.attachment?.chart?.synthetic
      ? sameTable
      : undefined
  const matchedSkill = proposal ? undefined : suggestedSkill
  const canLink = (t: Turn) =>
    !!ws.searchPolicy &&
    !!target &&
    t.status === 'complete' &&
    !t.plan.reviewOf &&
    (t.project_origin ?? null) === (project?.id ?? null)
  const canCheckTrial = (t: Turn) =>
    canLink(t) && trials && !!pubmed && t.plan.policy === ws.searchPolicy
  const canFindPapers = (t: Turn) =>
    canLink(t) &&
    t.tools.includes('NIH RePORTER') &&
    ws.tools.some((x) => x.name === 'NIH RePORTER') &&
    pubmed === 'NCBI'
  const canSuggest =
    ws.searchPolicy &&
    !discussionOnly &&
    planReady &&
    !file &&
    !info.active &&
    !autoQuestion &&
    !pipelineHint &&
    !scatter &&
    !matchedSkill &&
    !recall &&
    !proposal &&
    !intent &&
    !publicationScreen &&
    skipDataset !== text
  const lastResult = turns.at(-1)
  // A web turn can inform a direct follow-up without becoming part of a
  // compacted history or crossing a model, project or attachment boundary.
  const previousSearch =
    lastResult?.status === 'complete' &&
    (lastResult.project_origin ?? null) === (project?.id ?? null) &&
    lastResult.route === target?.id && lastResult.contextVersion === target.version &&
    !lastResult.attachment && !Object.keys(lastResult.project_context ?? {}).length &&
    !lastResult.plan.reviewOf && !lastResult.plan.analysisRef
      ? lastResult
      : undefined
  // A follow-up shows the model the same pictures, until the researcher leaves them out.
  const [leftPictures, leavePictures] = useState('')
  const keptPictures =
    lastResult?.plan.pictures && lastResult.id !== leftPictures && ws.name && !ws.guest &&
    !file && !selection && !memory && !tableDraft && (automatic || mode === 'chat') &&
    (lastResult.project_origin ?? null) === (project?.id ?? null) &&
    staysOnPicture(text, ws.tools.map((tool) => tool.name))
      ? lastResult.plan.pictures
      : undefined
  // The same goes for the PDFs of the last question.
  const [leftPapers, leavePapers] = useState('')
  const keptPapers = useMemo(
    () =>
      lastResult?.plan.pdfs && !lastResult.plan.updateOf && !lastResult.plan.comparison && lastResult.id !== leftPapers && ws.name && !ws.guest &&
      !file && !selection && !memory && !tableDraft && (automatic || mode === 'chat') &&
      (lastResult.project_origin ?? null) === (project?.id ?? null) &&
      staysOnPicture(text, ws.tools.map((tool) => tool.name))
        ? lastResult.plan.pdfs.filter((p) => !p.problem)
        : undefined,
    [lastResult, leftPapers, ws, file, selection, memory, tableDraft, automatic, mode, project?.id, text],
  )
  // An update that failed leaves the answer before it as the one to go on from.
  const lastAnswer = turns.filter((t) => !t.plan.updateOf || ['complete', 'running'].includes(t.status)).at(-1)
  // A question after a table is about the table, unless it asks for a search.
  const keptTable =
    !!(lastResult?.plan.comparison || lastResult?.plan.tableOf) && !file && !selection && !memory && !tableDraft &&
    aboutTable(text, !staysOnPicture(text, ws.tools.map((tool) => tool.name)))
  const [comparing, compare] = useState<{
    question: string
    papers: Choice[]
    project?: string
    // The chosen PDFs get a chat of their own.
    fresh?: boolean
  }>()
  const [seeing, setSeeing] = useState<string[]>()
  const [picturesBlocked, blockPictures] = useState(false)
  const wantsSight = !!ws.name && !ws.guest && (!!keptPictures || namesPicture(text))
  useEffect(() => {
    if (!wantsSight) return
    let live = true
    api<{ models: string[]; supported: boolean }>('pictures/models')
      .then((found) => {
        if (!live) return
        setSeeing(found.models)
        blockPictures(!found.supported)
      })
      // The server checks again when the question is sent.
      .catch(() => {})
    return () => {
      live = false
    }
  }, [wantsSight, route, ws.lab?.id])
  const linkIntent =
    canSuggest && lastResult && lastResult === info.basis[0] && automatic
      ? evidenceLink(text, lastResult)
      : undefined
  const linkPreview =
    lastResult &&
    linkIntent &&
    (linkIntent.paper ? canCheckTrial(lastResult) : canFindPapers(lastResult))
      ? linkIntent
      : undefined
  const inventoryPreview =
    canSuggest && !combined && !linkPreview && !reusesEvidence(text.trim(), previousSearch)
      ? inventoryRoute(text, ws.tools, mode, sources, info.basis[0])
      : undefined
  // Dispatch the displayed route on Send. Previewing a plan is optional.
  const routeChoice =
    automatic &&
    !file &&
    !selection &&
    !memory &&
    !scatter &&
    !inventoryPreview &&
    !autoQuestion &&
    !linkPreview
      ? info.active || skipDataset === text || discussionOnly || keptTable
        ? { mode: 'chat' as const, tools: [], unavailable: undefined }
        : conversationRoute(
            text,
            ws.tools.map((tool) => tool.name),
            hint,
            previousSearch,
          )
      : undefined
  const offerTool =
    !wantsReport &&
    !inventoryPreview &&
    !linkPreview &&
    !matchedSkill &&
    !autoQuestion &&
    !pipelineHint &&
    !intent &&
    !proposal &&
    !recall &&
    !scatter &&
    !publicationScreen
  const directTableGoal = hint?.kind === 'table' && hint.id === 'plan_browser' &&
    !hint.evidence && chatCalculationGoal(text)
  const suggestion =
    statisticResult
      ? {
          label: checkOutcome ? 'Check the latest result against saved counts' : checkIntervals ? 'Check the latest result · Send interval bounds to the model' : 'Check the latest model comparison · Send aggregate scores to the model',
          table: false,
          search: false,
          action: 'View result',
          open: () => jumpToResult(statisticResult.id),
        }
      : offerTool && canSuggest && asksPlanner(text) && /\b(?:my|our|this|the|a) (?:csv|tsv|data(?:set)?|table|spreadsheet)\b/i.test(text)
      ? {
          label: 'Choose a method with a table',
          table: true,
          search: false,
          action: 'Attach table',
          open: () => {
            setError('')
            setTableDraft({ submitted: text.trim() })
          },
        }
      : offerTool && needsMethod
      ? {
          label: askForTable ? 'Start with your table' : 'Plan an analysis',
          table: true,
          search: false,
          submit: askForTable ? undefined : () => setPlanning({ submitGoal: true }),
          open: () => setPlanning({}),
        }
      : offerTool && routeChoice?.reuseFrom
        ? {
            label: 'Use previous sources · No new search' +
              (routeChoice.tools.includes(WEB) ? ' · Web snippets are unverified' : ''),
            table: false,
            search: false,
            open: () => show('sources'),
            action: 'Choose sources',
          }
      : offerTool && routeChoice && routeChoice.tools.length > 0 && !routeChoice.unavailable && (routeChoice.tools.includes(WEB) || !hint)
        ? {
            label: 'Search ' + routeChoice.tools.map((tool) => tool === WEB ? 'the web' : tool).join(' + ') +
              (routeChoice.tools.includes(WEB) ? ' · Web snippets are unverified' : '') +
              (ws.tools.some((t) => t.reviewRequired && routeChoice.tools.includes(t.name)) ? ' · Lab review required' : ''),
            table: false,
            search: true,
            open: () => show('sources'),
            action: 'Choose sources',
          }
      : offerTool && openTable
        ? {
            label: 'Research a table in several steps',
            note: 'Send to choose a table and review the work. Nothing leaves this browser until you approve.',
            table: true,
            search: false,
            action: 'Choose a table',
            open: () => {
              setError('')
              setTableDraft({ submitted: text.trim() })
            },
          }
      : offerTool && hint && (hint.kind === 'table' || (routeChoice && routeChoice.mode !== 'chat'))
        ? {
            label:
              hint.kind === 'table'
                ? hint.name + (hint.evidence ? ' → PubMed comparison' : '')
                : hint.kind === 'investigation'
                  ? 'Investigate conflicting evidence'
                  : 'Search ' + hint.sources.join(' + '),
            table: hint.kind === 'table',
            search: hint.kind === 'search',
            localTable: directTableGoal,
            submit: directTableGoal
              ? () => {
                  setError('')
                  setTableDraft({ submitted: text.trim() })
                }
              : undefined,
            open: () => {
              setError('')
              setPlanning({ initial: hint })
            },
          }
        : undefined
  const requestMode = inventoryPreview
    ? inventoryPreview.mode
    : autoQuestion
      ? 'investigation'
      : hasResult || memory || scatter
        ? 'chat'
        : selection
          ? selection.papers.length
            ? 'collection'
            : 'chat'
          : (file && automatic) || (discussionOnly && mode !== 'investigation')
            ? 'chat'
            : (routeChoice?.mode ?? mode)
  const reviewMode = requestMode === 'deep' || requestMode === 'investigation'
  useEffect(() => {
    if (!reviewMode) setReviewer(undefined)
  }, [reviewMode])
  const tools =
    requestMode === 'research' || requestMode === 'deep' ? (routeChoice?.tools ?? sources) : []
  const selected = turns.find((t) => t.id === reading?.turn)
  const openPaper = selected && reading && !reading.list && !reading.study ? readPaper(selected, reading.index + 1) : undefined
  const publicStudy = (turn: Turn, index: number) => {
    const source = turn.sources[index]
    return ws.publicDatasets?.collections.some((c) => c === source?.kind) && isStudy(source.key) ? source : undefined
  }
  const openStudy = !selected || !reading || reading.list ? undefined
    : reading.study ? { key: reading.study, title: undefined } : publicStudy(selected, reading.index)
  const openPlace = useCallback(
    ({ turn, source, note }: Pick<PaperPlace, 'turn' | 'source' | 'note'>) => setReading({ turn, index: source - 1, note }), [],
  )
  const report = (e: unknown) => setError(e instanceof Error ? e.message : String(e))
  const [signinFailed, setSigninFailed] = useState(false)
  const close = () => {
    opening.current++
    setSigninFailed(false)
    setPanel(null)
    setStartSkill(undefined)
  }
  const show = (p: Panel) => {
    setMobile(false)
    setPanel(p)
  }
  const focus = () => requestAnimationFrame(() => input.current?.focus())

  useEffect(() => {
    api<Workspace>('workspace')
      .then(async (data) => {
        setWs(data)
        if (!data.tools.length) setMode('chat')
        if (data.lab && data.models.length) setRoute(data.models[0].id)
        if (location.search === '?access=ended') {
          report('This lab is unavailable. You are in your personal workspace.')
          history.replaceState(null, '', '/')
        }
        if (location.search === '?signin=failed') {
          history.replaceState(null, '', '/')
          if (data.signInProviders.length && !data.name) {
            setSigninFailed(true)
            show('account')
          }
        }
        if (!data.guests && !data.name) show('account')
        const id = location.hash.slice(1)
        if (data.threads.some((t) => t.id === id)) await loadChat(id)
        else if (data.projects.some((p) => 'project/' + p.id === id)) openProject(id.slice(8))
        else if (id === 'files' && data.name && !data.guest) setShowFiles(true)
        else if (id === 'files') show('account')
        setStartup('ready')
      })
      .catch((error) => {
        setStartup('failed')
        report(error)
      })
  }, [])
  useEffect(() => {
    async function refresh() {
      if (document.hidden || !ws.model) return
      const serial = generation.current
      try {
        const latest = await api<Workspace>('workspace')
        if (serial !== generation.current) return
        if (ws.name !== latest.name || (ws.guest && !latest.guest)) {
          window.location.replace('/')
          return
        }
        setWs(latest)
        if (
          !busy &&
          ((projectHome && !latest.projects.some((p) => p.id === projectHome)) ||
            (thread &&
              latest.threads.find((t) => t.id === thread)?.project_id !== current?.project_id))
        ) {
          clearSelection()
          localInput.current = undefined
          setFileTask(undefined)
          setTableDraft(undefined)
          setMode('chat')
          setDataset((old) =>
            old?.reopened || old?.fromChat || old?.projectWorkflow || old?.projectSkill
              ? undefined
              : old,
          )
          setWorkflowName(undefined)
          setProjectHome('')
          setError(
            'This project changed in another tab. Review the chat and select any context again.',
          )
        }
        if (!thread || busy) return
        if (!latest.threads.some((t) => t.id === thread)) {
          newChat()
          return
        }
        const updated = await api<{ turns: Turn[] }>('conversations/' + thread)
        if (serial === generation.current) setTurns(updated.turns)
      } catch (e) {
        report(e)
      }
    }
    document.addEventListener('visibilitychange', refresh)
    return () => document.removeEventListener('visibilitychange', refresh)
  }, [thread, projectHome, current?.project_id, ws.name, ws.guest, ws.model, busy])
  useEffect(() => {
    if (error) {
      const timer = setTimeout(() => setError(''), 6500)
      return () => clearTimeout(timer)
    }
  }, [error])
  useEffect(() => {
    function keys(e: KeyboardEvent) {
      if (document.querySelector('dialog[open]')) return
      if (e.key === 'Escape') {
        setMobile(false)
        setReading(null)
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        show('search')
      }
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === 'o') {
        e.preventDefault()
        newChat()
      }
    }
    document.addEventListener('keydown', keys)
    return () => document.removeEventListener('keydown', keys)
  })
  useEffect(() => {
    const el = scroll.current
    if (jump) {
      const exchange = document.getElementById('run-' + jump)
      const review = exchange?.closest('details')
      if (review) review.open = true
      if (exchange) {
        exchange.focus({ preventScroll: true })
        exchange.scrollIntoView({ block: 'start' })
        atEnd.current = !!el && el.scrollHeight - el.scrollTop - el.clientHeight < 85
      }
      setJump('')
    } else if (el && atEnd.current) {
      // Long reports extend well past the plot. Keep the question and figure
      // in view when a new result arrives or the conversation is reopened.
      const last = turns.at(-1)
      if (last?.id && ((last.plan.savedAnalysis && last.attachment?.chart) || last.plan.comparison ||
        (last.plan.generated && last.status !== 'running'))) {
        // While other steps run, the page is refreshed often. Move to a result once.
        const table = last.plan.comparison
        // A table has its full height once its columns and papers are known.
        const key = last.id + (table ? !!table.fields.length && !!last.plan.reading?.papers.length : last.status)
        if ((several || table) && lastShown.current === key) return
        lastShown.current = key
        document.getElementById('run-' + last.id)?.scrollIntoView({ block: 'start' })
      } else el.scrollTop = el.scrollHeight
    }
  }, [turns, progress, jump])
  useEffect(() => {
    if (!active?.id) return
    const runID = active.id
    if (active.stage) setProgress(active.stage)
    const connection = new EventSource('/api/runs/' + runID + '/events' + labQuery)
    connection.onmessage = (event) => {
      const data: Snapshot = JSON.parse(event.data)
      if (data.revoked) {
        connection.close()
        window.location.replace('/')
        return
      }
      setProgress(data.stage)
      setTurns((list) =>
        list.map((t) =>
          t.id !== runID
            ? t
            : {
                ...t,
                ...data,
                answer: data.answer ?? t.answer + (data.delta || ''),
              },
        ),
      )
      if (data.status === 'awaiting' && (data.plan?.screening || data.plan?.claimRef))
        setJump(runID)
      if (data.status !== 'running') {
        connection.close()
        refreshCounts((n) => n + 1)
      }
    }
    connection.onerror = () => {
      if (connection.readyState === EventSource.CLOSED) {
        setError('Access to this run ended. Reload to check the chat.')
        setTurns((list) => list.map((t) => (t.id !== runID ? t : { ...t, status: 'stopped' })))
      } else setProgress('Reconnecting…')
    }
    return () => connection.close()
  }, [active?.id])

  const taskStep = active?.plan.task && 'root' in active.plan.task ? active.plan.task.step : undefined
  useEffect(() => {
    if (!thread || (!between && !several && !taskStep)) return
    let current = true
    let timer = 0
    async function look() {
      const serial = generation.current
      try {
        const found = await api<{ turns: Turn[] }>('conversations/' + thread)
        if (!current || serial !== generation.current) return
        setTurns((old) => refreshed(old, found.turns, active?.id))
      } catch {
        // The next look or a reload finds the step.
      }
      if (current && (between || several)) timer = window.setTimeout(look, between ? 1500 : 4000)
    }
    // A step that just began already has its new question and place in the plan.
    void look()
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [thread, between, several, active?.id, taskStep])
  async function actOnTask(id: string, action: TaskAction) {
    const serial = generation.current
    try {
      await api('code/tasks/' + id, 'POST', action)
      const found = await api<{ turns: Turn[] }>('conversations/' + thread)
      // Another chat may be open by now.
      if (serial !== generation.current) return true
      // A note leaves the current step running.
      if (action.action !== 'note') setProgress('')
      setTurns(found.turns)
      return true
    } catch (e) {
      report(e)
      return false
    }
  }

  const awaiting = !!pending
  const openCount = ws.threads.filter((t) => t.awaiting || t.running).length
  const background = ws.threads.some((t) => t.id !== thread && (t.awaiting || t.running))
  useEffect(() => {
    if (
      !thread ||
      !turns.length ||
      (!!current?.awaiting === awaiting && !!current?.running === busy)
    )
      return
    setWs((w) => ({
      ...w,
      threads: w.threads.map((t) => (t.id === thread ? { ...t, awaiting, running: busy } : t)),
    }))
  }, [thread, turns.length, current?.awaiting, current?.running, awaiting, busy])

  useEffect(() => {
    // Sync unread counts across sessions. Open background jobs need faster updates.
    if ((!ws.name && !ws.guest) || deciding || panel === 'notifications') return
    const delay = background || awaiting ? 6000 : 30000
    let disposed = false
    let timer: number
    async function monitor() {
      if (!document.hidden) {
        const serial = generation.current
        try {
          const { open, unread, reviews } = await api<{
            open: Record<string, string>
            unread: number
            reviews?: Record<string, string>
          }>('runs/open')
          if (disposed || serial !== generation.current) return
          if (
            awaiting &&
            (open[thread] !== 'awaiting' || reviews?.[thread] !== pending?.plan.reviewId)
          ) {
            const detail = await api<{ turns: Turn[] }>('conversations/' + thread)
            if (disposed || serial !== generation.current) return
            setProgress('')
            setTurns(detail.turns)
          }
          setWs((w) => ({
            ...w,
            unread,
            threads: w.threads.map((t) =>
              t.id === thread
                ? t
                : {
                    ...t,
                    awaiting: open[t.id] === 'awaiting',
                    running: open[t.id] === 'running',
                  },
            ),
          }))
        } catch {
          // Visibility refresh and explicit navigation revalidate the workspace.
        }
      }
      if (!disposed) timer = window.setTimeout(monitor, delay)
    }
    timer = window.setTimeout(monitor, 350)
    return () => {
      disposed = true
      window.clearTimeout(timer)
    }
  }, [
    thread,
    background,
    awaiting,
    pending?.plan.reviewId,
    active?.id,
    deciding,
    ws.name,
    ws.guest,
    sync,
    panel,
  ])

  async function decide(decision: ReviewChoice, terms?: string[]) {
    if (!pending || deciding) return
    const serial = ++generation.current
    setDeciding(pending.id)
    setError('')
    try {
      await api('runs/' + pending.id + '/decision', 'POST', {
        ...(typeof decision === 'string' ? { decision, terms } : decision),
        reviewId: pending.plan.reviewId,
      })
    } catch (e) {
      if (serial === generation.current) report(e)
    }
    try {
      // Another tab may have decided first. Always reload the authoritative state.
      if (serial !== generation.current) return
      const data = await api<{ turns: Turn[] }>('conversations/' + thread)
      if (serial === generation.current) {
        setProgress('')
        setTurns(data.turns)
      }
    } catch (e) {
      if (serial === generation.current) report(e)
    } finally {
      setDeciding('')
    }
  }

  async function queueRelated(path: string, payload: unknown) {
    if (busy || pending || !thread) return false
    const serial = ++generation.current
    setRechecking(true)
    setError('')
    try {
      const accepted = await api<{ id: string }>(path, 'POST', payload)
      if (serial !== generation.current) return false
      const data = await api<{ turns: Turn[] }>('conversations/' + thread)
      if (serial !== generation.current) return false
      setProgress('')
      setTurns(data.turns)
      setJump(accepted.id)
      refreshCounts((n) => n + 1)
      return true
    } catch (e) {
      if (serial === generation.current) report(e)
      return false
    } finally {
      setRechecking(false)
    }
  }

  function recheck(turn: Turn, { route, version, reasoning }: Reviewer) {
    return queueRelated('runs/' + turn.id + '/recheck', {
      latest: turns[turns.length - 1].id,
      reviewer: { route, version, reasoning },
    })
  }

  async function stop() {
    if (!active?.id) {
      if (research) await actOnTask(research.id, { action: 'stop' })
      return
    }
    try {
      await api('runs/' + active.id + '/stop', 'POST')
    } catch (e) {
      report(e)
    }
  }

  function clearSelection() {
    setLabReview(undefined)
    setResultList(undefined)
    reviewChange(undefined)
    skipChange(undefined)
    setDraft(undefined)
    changeMemory(undefined)
    selectResult(undefined)
    setFile((f) => (f?.chart || f?.recovered || f?.publishedPoint ? null : f))
  }

  function navigate(id: string, projectId = '') {
    workflowCheck?.abort()
    setExportProgress('')
    setExportNotice('')
    setColumnReview(undefined)
    offerComputation(undefined)
    offerCode(undefined)
    offerMethod(undefined)
    offerSave(undefined)
    offerRepeat(undefined)
    offerFinding(undefined)
    setPartial(undefined)
    setComputeStatus('')
    setWorkflowCheck(undefined)
    setReportDraft(undefined)
    localInput.current = undefined
    setFileTask(undefined)
    setTableDraft(undefined)
    setSheets(undefined)
    setCalculating(false)
    reviewChange(undefined)
    skipChange(undefined)
    changeMemory(undefined)
    selectResult(undefined)
    setDataset(undefined)
    setSkipDataset('')
    setChoosingData(false)
    setMeasuring(false)
    setInventoryQuery(undefined)
    setPlanning(false)
    setDragging(false)
    setJump('')
    setChartLinks({})
    setResultList(undefined)
    setRestore(undefined)
    setWorkflowName(undefined)
    setShowArtifacts(false)
    setWatchTarget(undefined)
    setContextOpen(false)
    setProjectHome(projectId)
    setShowFiles(false)
    setDraft(undefined)
    generation.current++
    setFasta(undefined)
    setProgress('')
    setFile(null)
    setText('')
    setInvestigation('compare')
    setDiscovery(undefined)
    setFixedPlan(false)
    setStartFresh(false)
    setInitialTerms(undefined)
    setPlanFrom(undefined)
    setPublicationScreen(undefined)
    setStudyTemplate('general')
    setSkipScatter(false)
    setReviewer(undefined)
    setMode(ws.tools.length ? 'research' : 'chat')
    setSources([])
    setReading(null)
    setMobile(false)
    close()
    setThread(id)
    setTurns([])
    atEnd.current = true
    history.replaceState(
      null,
      '',
      id ? '#' + id : projectId ? '#project/' + projectId : location.pathname + labQuery,
    )
  }
  function openProject(id: string) {
    navigate('', id)
  }
  function openFiles(file = '') {
    // The workspace is still loading. Its effect opens the page of this address.
    if (!ws.name && startup === 'loading') {
      setMobile(false)
      return history.replaceState(null, '', '#files')
    }
    if (!ws.name || ws.guest) return show('account')
    setShownFile(file)
    setReading(null)
    setMobile(false)
    close()
    setShowFiles(true)
    history.replaceState(null, '', '#files')
  }
  function closeFiles() {
    setShowFiles(false)
    history.replaceState(
      null,
      '',
      thread ? '#' + thread : projectHome ? '#project/' + projectHome : location.pathname + labQuery,
    )
  }
  // Start a question about these files. A question that is being written on an empty page stays.
  function askFiles(files: LibraryEntry[]) {
    const names = files.map((f) => f.mention).join(' ') + ' '
    const empty = home && !project && !blockTable && !tableDraft
    if (empty) closeFiles()
    else if (
      (text.trim() || file || draft || memory || tableDraft) &&
      !window.confirm('Start a new chat? Your unsent message and attachments will be cleared.')
    )
      return
    else navigate('')
    setText(empty && text.trim() ? text.trimEnd() + ' ' + names : names)
    // The question goes after the names. A new text box would start in front of them.
    requestAnimationFrame(() => {
      input.current?.focus()
      input.current?.setSelectionRange(names.length + text.length + 1, names.length + text.length + 1)
    })
  }
  function updateProject(p: Project) {
    setDraft(undefined)
    setWs((w) => ({
      ...w,
      guest: !w.name,
      projects: [
        { ...w.projects.find((item) => item.id === p.id), ...p },
        ...w.projects.filter((project) => project.id !== p.id),
      ],
    }))
  }
  function deleteProject(id: string) {
    setWs((w) => ({
      ...w,
      projects: w.projects.filter((p) => p.id !== id),
      threads: w.threads.map((t) => (t.project_id === id ? { ...t, project_id: null } : t)),
    }))
    newChat()
  }
  function newChat() {
    navigate('')
    focus()
  }
  function openRun(id: string, run: string) {
    return openNotification('chat', id, run)
  }
  async function openNotification(kind: 'chat' | 'watch', id: string, run: string) {
    if (kind === 'chat' && id === thread && turns.some((t) => t.id === run) && busy) {
      if (showFiles) closeFiles()
      setReading(null)
      close()
      setJump(run)
      return
    }
    if (
      (kind === 'watch' || id !== thread) &&
      (text.trim() || file || draft || memory || tableDraft) &&
      !window.confirm(
        kind === 'watch'
          ? 'Open this watch? Your unsent message and attachments will be cleared.'
          : 'Leave this draft and open another chat? Your unsent message and attachments will be cleared.',
      )
    )
      return
    const attempt = ++opening.current
    const serial = generation.current
    const canceled = () => attempt !== opening.current || serial !== generation.current
    try {
      const latest = await api<Workspace>('workspace')
      if (canceled()) return
      if (ws.name !== latest.name || ws.guest !== latest.guest) {
        window.location.replace('/')
        return
      }
      setWs(latest)
      if (kind === 'watch') {
        if (!latest.projects.some((p) => p.id === id))
          return report('This project is no longer available.')
        openProject(id)
        setWatchTarget({ id: run, key: generation.current })
        return
      }
      if (!latest.threads.some((t) => t.id === id))
        return report('This chat is no longer available.')
      if (id === thread) {
        const detail = await api<{ turns: Turn[] }>('conversations/' + id)
        if (canceled()) return
        close()
        setReading(null)
        setTurns(detail.turns)
        setJump(run)
      } else await loadChat(id, run)
    } catch (e) {
      if (!canceled()) report(e)
    }
  }
  async function loadChat(id: string, run = '') {
    navigate(id)
    const serial = generation.current
    try {
      const data = await api<{ turns: Turn[] }>('conversations/' + id)
      if (serial === generation.current) {
        setTurns(data.turns)
        const last = data.turns.at(-1)
        setJump(
          run ||
            (last?.status === 'awaiting' && (last.plan.screening || last.plan.claimRef)
              ? last.id
              : ''),
        )
        const origin = composerOrigin(data.turns)
        setMode(resumeMode(origin))
        if (origin && last) {
          setInvestigation(investigationType(origin.plan))
          setStudyTemplate(origin.plan.studyTemplate ?? 'general')
          if (requestedReview(origin)) setReviewSearch(true)
          setSources([])
          setRoute(last.route)
          setReasoning(last.reasoning)
        }
      }
    } catch (e) {
      if (serial === generation.current) {
        newChat()
        report(e)
      }
    }
  }
  // Open the chat that suggested a question and offer it with the same files.
  async function askAgain(question: string, from?: AskAgain) {
    if (!from) {
      setText(question)
      return focus()
    }
    const loading = loadChat(from.thread, from.entry)
    const serial = generation.current
    await loading
    if (serial !== generation.current) return
    setError('')
    offerCode({
      question, parts: [], language: 'auto', files: from.files, project: from.project,
      parent: { id: from.entry, question, answered: false },
    })
  }
  // Offer a finding for a repeat, in the place of the message box.
  function repeatFinding(request: RepeatRequest) {
    setError('')
    offerCode(undefined)
    offerFinding(request)
  }
  // Offer the finding that this chat is about, on a public study that is in Files.
  async function repeatOn(study: string) {
    const kept = [...turns].reverse().find((t) => t.plan.finding)?.plan.finding
    const at = kept?.project ?? project!.id
    const serial = generation.current
    const { entries } = await api<Study>('projects/' + at + '/study')
    if (serial !== generation.current) return
    const entry = entries.find((e) => e.findings?.length && (kept ? e.id === kept.entry : e.thread === thread))
    if (!entry)
      throw Error(kept ? 'This finding is no longer in the project.' : 'This chat has no clear result to repeat yet.')
    const chosen = entry.findings!.findIndex((f) => f.step === kept?.step && f.estimate === kept.name)
    repeatFinding({ ...repeatRequest(at, entry), study, chosen: Math.max(0, chosen) })
    if (innerWidth <= 1180) setReading(null)
  }
  const canRepeat = !!project && !!ws.generatedCode?.enabled && !!codeWorker &&
    turns.some((t) => t.plan.finding || t.plan.generated?.result || t.plan.task)
  function pick(p: (typeof prompts)[number]) {
    setDataset(undefined)
    close()
    setDraft(undefined)
    setText(p.question)
    setMode(p.mode)
    if (p.studyTemplate) {
      setInvestigation('screen')
      setStudyTemplate(p.studyTemplate)
    }
    focus()
  }
  async function manage(title?: string, projectId: string | null = null) {
    if (!editing) return
    try {
      await api('conversations/' + editing.id, title ? 'PATCH' : 'DELETE', {
        title,
        project: projectId,
      })
      setWs((w) => ({
        ...w,
        threads: title
          ? w.threads.map((t) => (t.id === editing.id ? { ...t, title, project_id: projectId } : t))
          : w.threads.filter((t) => t.id !== editing.id),
      }))
      if (thread === editing.id && editing.project_id !== projectId) clearSelection()
      if (thread === editing.id && !title) newChat()
      close()
    } catch (e) {
      report(e)
    }
  }
  async function toggle(source: Source) {
    const remove = ws.bookmarks.some((s) => s.key === source.key)
    try {
      await api('bookmarks', 'POST', {
        turn: selected?.id,
        key: source.key,
        remove,
      })
      setWs((w) => ({
        ...w,
        bookmarks: remove
          ? w.bookmarks.filter((s) => s.key !== source.key)
          : [source, ...w.bookmarks],
      }))
    } catch (e) {
      report(e)
    }
  }
  function askPoint(turn: Turn, point: string, label: string, detail: string) {
    if (busy || pending || !canLink(turn) || turn.plan.policy !== ws.searchPolicy)
      return report('Reopen the comparison in its original chat and check source access.')
    if ((file && !file.publishedPoint) || selection || memory)
      return report('Clear the current file or project selection before asking about this point.')
    setResultList(undefined)
    setError('')
    selectResult(turn.id)
    setFile({ publishedPoint: point, name: label, text: detail })
    focus()
  }
  function askAbout(turn: Turn, point?: Focus) {
    if (turn.status !== 'complete') return
    if ((file && !hasResult) || selection || memory)
      return report('Clear the current file or project selection before asking about this result.')
    if ((turn.project_origin ?? null) !== (project?.id ?? null))
      return report('Open this result in its original project.')
    skipChange(undefined)
    setResultList(undefined)
    selectResult(turn.id)
    if (turn.plan.recoveredRef) setFile(recoveredDraft(turn.plan.recoveredRef, point))
    else if (turn.attachment?.chart) setFile(modelSummary(turn.attachment, point))
    focus()
  }
  function openReplay(turn: Turn, source: File, run: Omit<ReopenedRun, 'source'>) {
    if (busy || pending || selection || (file && !(file.chart && resultId === turn.id)))
      return 'Finish the current request or clear your attachment and selection first.'
    if ((turn.project_origin ?? null) !== (project?.id ?? null))
      return 'Open this result in its original project.'
    if (!turns.some((t) => t.id === turn.id && t.status === 'complete'))
      return 'Reopen the saved result first.'
    const skill = {
      expression: 'differential_expression',
      forest: 'forest_plot',
      survival: 'kaplan_meier',
      mixed: undefined,
      survivalValidation: undefined,
      adjustedCohorts: undefined,
      workflowComparison: undefined,
      factors: undefined,
      exploratory: undefined,
      regression: undefined,
      table: undefined,
      workflow: undefined,
      cohort: undefined,
    } as const
    setFile(null)
    selectResult(undefined)
    setDataset({
      file: source,
      initial: text,
      sample: !!turn.attachment?.chart?.synthetic,
      tableSkill: skill[run.calculation.kind],
      fromChat: { ...run, source: turn.id },
    })
    setText('')
  }
  async function saveResult(result: ChartSnapshot) {
    if (!dataset) throw Error('Reopen the analysis before saving.')
    const serial = generation.current
    const remember = () => {
      const hash = result.run?.input ?? (result.figure?.kind === 'proteomics' ? result.figure.recheck?.input : undefined)
      if (serial === generation.current)
        localInput.current = hash ? { hash, file: dataset.file } : undefined
    }
    if (dataset.evidenceGoal && !result.chart.synthetic)
      return persistResult(result, dataset.evidenceGoal, '', undefined, undefined, true).then(
        remember,
      )
    if (dataset.investigation)
      return persistResult(
        result,
        result.chart.title,
        dataset.initial,
        undefined,
        dataset.investigation.id,
      ).then(remember)
    const prior = dataset.fromChat
    const replayOf =
      prior &&
      (result.run?.settings.kind === prior.calculation.kind ||
        (prior.calculation.kind === 'table' &&
          result.run?.settings.kind === 'workflow' &&
          result.run.settings.checks?.length === result.run.settings.plan.steps.length - 1 &&
          !changes(
            { kind: 'table', plan: prior.calculation.plan },
            { kind: 'table', plan: result.run.settings.plan.steps[0] },
          ).length)) &&
      result.run.input === prior.table.sha256
        ? prior.source
        : undefined
    const settings = result.run?.settings
    const draftText =
      (settings?.kind === 'table' && settings.method) || settings?.kind === 'regression' || settings?.kind === 'exploratory' || settings?.kind === 'mixed' ||
      (!dataset.fromChat &&
        (isAnnData(dataset.file) || dataset.tableSkill || dataset.initial.trim().startsWith('/')))
        ? ''
        : dataset.initial
    return persistResult(result, result.chart.title, draftText, replayOf).then(remember)
  }
  async function recordPlan(pipeline: PipelineRequest, prompt?: string) {
    const projectReview = [
      'propose',
      'confirm',
      'reject',
      'readiness',
      'execute',
      'reconnect',
    ].includes(pipeline.action)
    if (projectReview ? !canPropose : !canReviewPipeline) return
    const serial = generation.current
    setRecordingPlan(true)
    try {
      if (['approve', 'confirm', 'preview', 'propose'].includes(pipeline.action)) {
        const runner = await api<{ scope: string; status: string }>('pipeline-options')
        if (serial !== generation.current) return
        if (runner.status !== 'idle' || runner.scope !== (projectReview ? 'lab' : 'personal')) {
          return report(
            'Runner availability changed. No decision was recorded. Use /pipeline to refresh.',
          )
        }
      }
      await persistResult(
        { pipeline },
        prompt ?? (projectReview ? '/nfcore' : '/pipeline'),
        pipeline.action === 'preview' || (pipeline.action === 'propose' && wantsPipeline)
          ? ''
          : text,
      )
    } catch (e) {
      report(e)
    } finally {
      setRecordingPlan(false)
    }
  }
  async function persistResult(
    result:
      | ChartSnapshot
      | RecoveredRef
      | { pipeline: PipelineRequest }
      | { expressionResult: ExpressionSelection },
    question: string,
    draftText: string,
    replayOf?: string,
    investigationRef?: string,
    evidencePlan?: boolean,
    resultProject = project?.id,
    onSaved?: (turn: Accepted) => void,
  ) {
    if (!target || busy || pending)
      throw Error('Choose a model and finish active requests before saving.')
    if (!ws.name && !ws.guests) throw Error('Sign in before saving a result.')
    const serial = generation.current
    const ref = 'artifact' in result ? result : undefined
    const expressionResult = 'expressionResult' in result ? result.expressionResult : undefined
    const pipeline = 'pipeline' in result ? result.pipeline : undefined
    const saved = await api<
      Accepted & {
        pipelineReview?: PipelineReview
        question?: string
        attachment?: ChartSnapshot
      }
    >('chat', 'POST', {
      question,
      pipeline,
      expressionResult,
      recoveredRef: ref,
      attachment: 'chart' in result ? result : undefined,
      replayOf,
      investigationRef,
      evidencePlan,
      mode: 'chat',
      route,
      reasoning,
      thread: thread || null,
      project: resultProject || null,
    })
    if (serial !== generation.current) return
    const attachment = 'chart' in result ? result : saved.attachment
    if (pipeline?.action === 'reconnect') setProgress('Looking up the existing run…')
    if (pipeline?.action === 'execute') setProgress('Queued for runner checks…')
    if (
      pipeline?.action === 'measure' ||
      pipeline?.action === 'compareMeans' ||
      pipeline?.action === 'compareVisits' ||
      expressionResult ||
      ref?.kind === 'expression' ||
      pipeline?.action === 'propose' ||
      pipeline?.action === 'preview'
    ) {
      setInventoryQuery(undefined)
      setJump(saved.id)
    }
    const item = {
      id: saved.thread,
      title: saved.title,
      updated: saved.created,
      running: true,
      project_id: resultProject || null,
    }
    setWs((w) => ({
      ...w,
      guest: !w.name,
      threads: [item, ...w.threads.filter((t) => t.id !== item.id)],
    }))
    setTurns((old) => [
      ...old,
      {
        ...saved,
        question: saved.question ?? question,
        mode: 'chat',
        attachment: attachment ?? null,
        route,
        reasoning,
        contextVersion: target.version,
        project_origin: resultProject,
        tools: [],
        plan: {
          savedAnalysis: true,
          evidencePlan,
          replayOf,
          investigationRef,
          recoveredRef: ref,
          pipelineReview: saved.pipelineReview,
        },
        status: 'running',
        answer: '',
        notice: '',
        sources: [],
        searches: [],
        review: [],
      },
    ])
    setDraft(undefined)
    setDataset(undefined)
    setChoosingData(false)
    setMeasuring(false)
    setProjectHome('')
    setThread(saved.thread)
    setReading(null)
    setError('')
    if (
      pipeline?.action === 'measure' ||
      pipeline?.action === 'compareMeans' ||
      pipeline?.action === 'compareVisits' ||
      pipeline?.action === 'preview' ||
      pipeline?.action === 'propose'
    )
      clearSelection()
    if (attachment || ref) {
      setFile(ref ? recoveredDraft(ref) : modelSummary(attachment!))
      selectResult(saved.id)
    }
    reviewChange(undefined)
    skipChange(undefined)
    setText(draftText)
    atEnd.current = true
    history.replaceState(null, '', '#' + saved.thread)
    onSaved?.(saved)
    focus()
  }

  function recoverSearch(t: Turn) {
    if (
      !planReady || file || text.trim() || awaiting || !target || !thread ||
      !ws.searchPolicy || t.plan.policy !== ws.searchPolicy ||
      (t.project_origin ?? undefined) !== project?.id ||
      (t.status !== 'complete' && t.status !== 'failed') ||
      !['papers', 'trials', 'research'].includes(t.mode) ||
      !t.plan.terms?.length || (t.status === 'failed' && t.sources.length) || !t.searches.length ||
      t.plan.sources?.length !== 1 || t.attachment || t.plan.affiliationSearch ||
      t.plan.registry || t.plan.portfolio || t.plan.bibliography || t.plan.inventoryFrom ||
      t.plan.projectLink || t.plan.cohortEvidence || t.plan.steps || t.plan.paperTrial
    ) return
    const source = t.plan.sources[0]
    if (
      !['PubMed', 'ClinicalTrials.gov'].includes(source) ||
      !ws.tools.some((tool) => tool.name === source) ||
      t.searches.some((s) => s.kind !== source)
    ) return
    return {
      source,
      preview: (terms: string[]) => queueRelated('chat', {
        question: t.question,
        mode: source === 'PubMed' ? 'papers' : 'trials',
        tools: [],
        retrySearch: { turn: t.id, terms },
        reviewSearch: true,
        project: project?.id || null,
        thread, route, reasoning, searchPolicy: ws.searchPolicy,
      }),
    }
  }

  function suggestedSearch(t: Turn) {
    if (
      !ws.searchPolicy ||
      !target ||
      !planReady ||
      !thread ||
      file ||
      text.trim() ||
      awaiting ||
      t.attachment ||
      (t.project_origin ?? undefined) !== project?.id ||
      (t.mode !== 'chat' && t.status !== 'failed') ||
      t.plan.inventoryFrom ||
      t.searches.some((s) => s.registry || s.portfolio || s.bibliography)
    )
      return
    if (
      t.plan.noSearch ||
      noLookup(t.question) ||
      t.mode === 'collection' ||
      Object.keys(t.project_context ?? {}).length
    )
      return
    const inventory = inventoryRoute(t.question, ws.tools, 'chat', [])
    const lookup = conversationRoute(
      t.question,
      ws.tools.map((tool) => tool.name),
    )
    const suggestion =
      inventory ??
      (lookup.mode === 'papers' || lookup.mode === 'trials' || lookup.tools.length
        ? {
            ...lookup,
            source:
              lookup.mode === 'papers'
                ? 'PubMed'
                : lookup.mode === 'trials'
                  ? 'ClinicalTrials.gov'
                  : lookup.tools.join(' + '),
          }
        : undefined)
    if (!suggestion) return
    return {
      source: suggestion.source,
      review: () =>
        void queueRelated('chat', {
          question: t.question,
          mode: suggestion.mode,
          tools: suggestion.tools,
          inventoryFrom: inventory ? (t.mode === 'chat' ? 'chat' : 'research') : undefined,
          reviewSearch: true,
          project: project?.id || null,
          thread,
          route,
          reasoning,
          searchPolicy: ws.searchPolicy,
        }),
    }
  }

  async function followEvidence(
    parent: Turn,
    choice: PaperChoice | GrantChoice[] | PaperRequest,
    draft = '',
  ) {
    if ((!draft && text.trim()) || !planReady || file || info.active)
      return report('Finish your draft or clear the selected context before starting a lookup.')
    const grants = Array.isArray(choice) ? choice : []
    const request =
      'source' in choice
        ? {
            mode: 'investigation',
            traceTrial: true,
            paperTrial: { turn: parent.id, source: choice.source },
            question:
              draft ||
              'Compare the reported outcomes of PMID ' +
                choice.pmid +
                ' with the registration ' +
                choice.registration +
                '. Check whether the studies match.',
          }
        : {
            mode: 'research',
            tools: ['NIH RePORTER', 'PubMed'],
            projectPapers:
              'pmids' in choice
                ? choice.preview
                  ? { turn: parent.id, previewIds: choice.pmids }
                  : { turn: parent.id, pmids: choice.pmids }
                : {
                    turn: parent.id,
                    applicationIds: grants.map((p) => p.applicationId),
                  },
            question:
              'pmids' in choice
                ? choice.question
                : draft ||
                  'Find publications linked to ' +
                    grants.map((g) => g.coreProject).join(', ') +
                    '.',
          }
    const sent = await queueRelated('chat', {
      ...request,
      thread,
      project: project?.id ?? null,
      route,
      reasoning,
      searchPolicy: ws.searchPolicy,
    })
    if (sent && draft) setText((current) => (current === draft ? '' : current))
  }

  function previewReport(question: string, results: string[], figures = false, evidence = false) {
    atEnd.current = false
    setError('')
    setResultList(undefined)
    setReportDraft({
      after: turns.at(-1)!.id,
      run: evidence || !reportChoices.length ? investigations.at(-1)?.id : undefined,
      question,
      figures,
      evidence,
      results,
      revision: Date.now(),
    })
  }

  const mappingParent = resultId ? turns.find(t => t.id === resultId) : turns.at(-1)
  const cohortResult = mappingParent?.attachment?.run?.settings
  const forecastSource = latest?.plan.findingRef ? turns.find(t => t.id === latest.plan.findingRef?.turn) : mappingParent
  const compareForecast = forecastSource?.attachment?.run?.settings.kind === 'adjustedCohorts' &&
    !memory && !selection && !file && !sources.length && (automatic || mode === 'chat') && skipDataset !== text && !noLookup(text) &&
    /^(?:please )?(?:compare|check|investigate|test|validate) (?:these|our|the) (?:hypotheses|predictions|held[- ]out findings) (?:against|with|using|in) (?:the )?(?:published evidence|literature|published studies|pubmed)[.?!]?$/i.test(text.trim())
  const forecastEstimate = !compareForecast && forecastSource?.attachment?.run?.settings.kind === 'adjustedCohorts'
    ? estimateRequest(forecastSource, project?.id, text) : undefined
  const compareSpline = !forecastEstimate && !compareForecast && cohortResult?.kind==='adjustedCohorts' && !!cohortResult.plan.probes &&
    !memory && !selection && !file && !sources.length && (automatic || mode==='chat') &&
    skipDataset !== text && !noLookup(text) && replicationRequest(text)
  const methodSource = resultId
    ? mappingParent
    : latest?.plan.findingRef
      ? turns.find((t) => t.id === latest.plan.findingRef?.turn)
      : linkedResult
  const planOnly = proposeAlternative(text)
  const tryAlternative =
    !memory &&
    !selection &&
    !sources.length &&
    (!file || (file.chart && resultId)) &&
    (automatic || mode === 'chat') &&
    skipDataset !== text &&
    (planOnly ||
      alternativeRequest(text, latest?.status === 'complete' && latest.plan.alternativePlan && latest.plan.analysisRef === methodSource?.id)) &&
    methodsTerms(methodSource, project?.id)
  async function runAlternative(source: Turn | undefined, question: string, chosen?: File) {
    const saved = source?.attachment
    if (
      !source ||
      !saved?.chart ||
      !methodsTerms(source, project?.id) ||
      blockTable ||
      !editable ||
      !thread
    )
      return report('Select a completed analysis in this chat.')
    const hash = refitInput(source)
    if (!hash)
      return report(
        'This check needs a single original dataset and its saved settings. Reopen the table and save the chart with settings. No analysis ran.',
      )
    if (proposeAlternative(question)) {
      const sent = await queueRelated('chat', {
        question,
        thread,
        project: project?.id,
        route,
        reasoning,
        mode: 'chat',
        analysisRef: source.id,
        methodsReview: true,
        alternative: { kind: 'proposal', input: hash },
      })
      if (sent) {
        clearSelection()
        setText('')
      }
      return
    }
    const pin = saved.run?.files?.[0]
    const original =
      chosen ?? (localInput.current?.hash === hash ? localInput.current.file : undefined)
    const serial = generation.current
    if (!pin && !original) {
      requestedRefit.current = { id: source.id, question, serial }
      refitPicker.current?.click()
      return
    }
    setError('')
    setCalculating(true)
    try {
      const { refit } = await import('./alternativeAnalysis')
      const input = pin ? await libraryFile(pin) : await originalTable(original!, hash)
      if (serial !== generation.current) return
      const alternative = await refit(input, { ...saved, chart: saved.chart })
      if (serial !== generation.current) return
      if (!pin) localInput.current = { hash, file: input }
      const sent = await queueRelated('chat', {
        question,
        thread,
        project: project?.id,
        route,
        reasoning,
        mode: 'chat',
        analysisRef: source.id,
        methodsReview: true,
        alternative,
      })
      if (sent) {
        clearSelection()
        setText('')
      }
    } catch (e) {
      if (serial === generation.current) report(e)
    } finally {
      setCalculating(false)
    }
  }
  const localMethods = localMethodsRequest(text)
  const compareMethods = !compareForecast && !memory && !selection && !sources.length && (!file || (file.chart && resultId)) &&
    (automatic || mode === 'chat') && skipDataset !== text && (localMethods || (!noLookup(text) && methodsRequest(text)))
    ? methodsTerms(methodSource, project?.id) : undefined
  async function checkMethods(source: Turn | undefined, question: string) {
    const initialTerms = methodsTerms(source, project?.id)
    if (!source || !initialTerms || blockTable)
      return report('Select a completed analysis from this chat first.')
    if (localMethodsRequest(question)) {
      const sent = await queueRelated('chat', {
        question, thread, project: project?.id, route, reasoning,
        mode: 'chat', analysisRef: source.id, methodsReview: true,
      })
      if (sent) {
        clearSelection()
        setText('')
      }
      return
    }
    if (!target || !pubmed || !ws.searchPolicy || !thread)
      return report('Checking published methods requires PubMed access and a configured model.')
    const sent = await queueRelated('chat', {
      question, thread, project: project?.id, route, reasoning, initialTerms,
      mode: 'investigation', orchestrated: true, searchPolicy: ws.searchPolicy,
      discovery: { priority: 'conflicts', limit: 3, review: reviewSearch },
      findingRef: { turn: source.id, index: 0, version: target.version, replication: true },
    })
    if (sent) {
      clearSelection()
      setText('')
    }
  }
  const compareEstimate = !compareForecast && !compareMethods && !compareSpline && !memory && !selection && (!file || (file.chart && resultId)) &&
    (automatic || mode === 'chat') && skipDataset !== text && !noLookup(text)
    ? forecastEstimate ?? estimateRequest(resultId ? mappingParent : linkedResult, project?.id, text)
    : undefined
  const applyReview = skipDataset !== text && mappingParent?.attachment?.dictionaryReview && applyIntent(text)
  const locked = mappingParent?.attachment?.mappingTest
  const explanationPlan = locked?.followup
  const investigateChecks = compareForecast || compareSpline || !!locked?.evaluation?.exploration && (!explanationPlan || explanationPlan.result) &&
    !file && !sources.length && (mode === 'research' || mode === 'chat') &&
    skipDataset !== text && !noLookup(text) && replicationRequest(text)
  const runFollowup = skipDataset !== text && ((!!locked && runExplanations(text)) || (!!explanationPlan && testIntent(text, true)))
  const runLocked = skipDataset !== text && (runFollowup || testIntent(text, !!locked && !locked.evaluation))
  const changingLock = locked && !runLocked && skipDataset !== text &&
    /^(?:please |now |can you |could you )?(?:(?:run|start|test|execute|evaluate) (?:the |this )?locked |(?:change|update|lower|raise|adjust) (?:the |this )?(?:locked )?(?:threshold|minimum|margin))/i.test(text.trim())
  const openReleaseHistory = useRef<((section: HistorySection) => void) | null>(null)
  async function send(batch?: ReviewSelection) {
    if (!batch && studyWatch.inspect) {
      studyWatch.inspect()
      setText('')
      return
    }
    if (!batch && openReleaseHistory.current && historyRequest(text) &&
        (/\breleases?\b/i.test(text) || turns.at(-1)?.plan.studyRelease)) {
      openReleaseHistory.current(/\b(?:verify|reproduce|r)\b/i.test(text) ? 'replay'
        : alertRequest(text) ? 'alerts'
        : timingRequest(text) ? 'timing'
        : visitHistoryRequest(text) ? 'visits'
        : scaleRequest(text) ? 'scales'
        : /missing|completeness/i.test(text) ? 'completeness' : 'history')
      setText('')
      return
    }
    const retryRelease = text.trim().match(/^(?:please )?retry (?:study )?release ([a-z\d][a-z\d._-]{0,47})$/i)
    if(!batch && studyWatch.watching && retryRelease){
      await studyWatch.retry(retryRelease[1])
      setText('')
      return
    }
    if(!batch && studyWatch.watching && /^(?:please )?stop (?:background (?:monitoring|investigation|analysis|study)|monitoring (?:study )?releases|watching (?:study )?releases)[.!]?$/i.test(text.trim())){
      await studyWatch.stop()
      setText('')
      return
    }
    if(!batch && updates.watching && /^(?:please )?stop (?:automatic (?:analysis|study updates)|watching(?: these files)?)[.!]?$/i.test(text.trim())){
      updates.stop()
      setText('')
      return
    }
    if (
      !batch &&
      storedFollowup &&
      project &&
      thread &&
      editSource?.attachment?.storageRoles &&
      editSource.attachment.inspection
    ) {
      if (blockTable || !editable || !ws.labCompute)
        return report('Use an editable project with a shared runner.')
      const serial = generation.current
      setCalculating(true)
      try {
        const review = await reviewStorage(
          project.id,
          thread,
          editSource.id,
          editSource.attachment.inspection.sha256,
          editSource.attachment.storageRoles,
          storedFollowup,
        )
        if (serial === generation.current) {
          setLabReview(review)
          setText((current) => (current === text ? '' : current))
        }
      } catch (e) {
        if (serial === generation.current) report(e)
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    if (!batch && !singleFollowup && tryAlternative) return runAlternative(methodSource, text.trim())
    if (!batch && pipelineFollowup) {
      const saved = editSource?.attachment
      if (blockTable || !editable || !saved?.chart || !editRun || (!editPin && !cohortFollowup))
        return report('Select a completed library workflow in this chat.')
      const shared = ws.labCompute && ws.lab && project && thread
      if ((singleFollowup || runnerAlternatives) && !shared)
        return report('Verified alternatives require an enabled shared project runner and project library files. No files were opened.')
      if (shared && ws.lab?.role === 'reader')
        return report('Project editors can submit these models. You can inspect shared results under Project runs.')
      if (cohortFollowup && !shared)
        return report(editRun.settings.kind==='adjustedCohorts'
          ? 'Independent R verification requires two shared project files and a project runner. Use Reproduce in R on the saved result to check the original files locally.'
          : 'Both files must belong to a shared project with its runner enabled.')
      if (!shared && (!ws.bootstrapPilot || ws.lab))
        return report('R and Python follow-ups need the personal analysis runner. You can still replay this workflow and download both scripts. No files were opened.')
      const serial = generation.current
      setCalculating(true)
      setError('')
      try {
        if (cohortFollowup) {
          if (!shared || !project || !thread || !editSource || editRun.files?.length !== 2)
            throw Error('A shared project runner and both original file versions are required.')
          const [a, b] = await Promise.all(editRun.files.map(async pin => readDataset(await libraryFile(pin))))
          const pipeline = await planPipeline(a, { ...saved, chart: saved.chart, run: editRun }, b)
          if (serial !== generation.current) return
          const review = await reviewLab(project.id, thread, editSource.id, editRun.input, pipeline, b.sha256 ?? undefined, runnerAlternatives || modelTrials, modelTrials ? undefined : experimentModel(text))
          if (serial === generation.current) {
            setLabReview(review)
            setText('')
          }
          return
        }
        if (!editPin) return
        if (!shared) {
          const { options } = await api<RunnerCatalog>('analysis/bootstrap/environments')
          if (serial !== generation.current) return
          if (!options.some(item => generatedRunner(item, true)))
            throw Error('These models need a runner with R and Python. You can still export the descriptive workflow as a ZIP. No file was opened.')
        }
        const { files } = await api<{ files: LibraryEntry[] }>('files')
        if (serial !== generation.current) return
        const source = files.find(f =>
          f.project === (project?.id ?? null) && f.versions.some(v => v.id === editPin.id))
        const version = source?.versions.find(v =>
          v.id === editPin.id && v.number === editPin.number && v.sha256 === editRun.input)
        if (!source || !version) throw Error('The saved file version is unavailable. No file was substituted.')
        if (
          singleFollowup &&
          project &&
          thread &&
          editSource &&
          editRun.settings.kind === 'regression'
        ) {
          const table = await readDataset(await libraryFile(editPin, source.name), true)
          if (serial !== generation.current) return
          if (table.sha256 !== editRun.input) throw Error('The original project data changed.')
          const review = await reviewSingle(
            project.id,
            thread,
            editSource.id,
            table,
            editRun.settings.plan,
            singleFollowup,
          )
          if (serial !== generation.current) return
          setLabReview(review)
          setText((current) => (current === text ? '' : current))
          return
        }
        const table = await matchInput(await libraryFile(editPin, source.name), editRun)
        const pipeline = await planPipeline(table, { ...saved, chart: saved.chart, run: editRun })
        if (serial !== generation.current) return
        if (shared && project && thread && editSource) {
          const review = await reviewLab(project.id, thread, editSource.id, editRun.input, pipeline, undefined, runnerAlternatives, experimentModel(text))
          if (serial !== generation.current) return
          setLabReview(review)
          setText(current => current === text ? '' : current)
          return
        }
        setFileTask({
          entry: versionEntry(source, version),
          question: text.trim(),
          goal: text.trim(),
          program: { table, analysis: pipeline.stages[0].analysis, pipeline },
        })
      } catch (e) {
        if (serial === generation.current) report(e)
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    if (!batch && workflowExport) {
      const saved = editSource?.attachment
      if (blockTable || !editable || !saved?.chart || !editRun)
        return report('Select the saved library workflow in an editable chat.')
      const snapshot = { ...saved, chart: saved.chart, run: editRun }
      const serial = generation.current
      const controller = new AbortController()
      const { signal } = controller
      setError('')
      setExportNotice('')
      try {
        if (workflowExport === 'zip') {
          setCalculating(true)
          setWorkflowCheck(controller)
        }
        const file = workflowExport === 'zip'
          ? (await recheckWorkflow(snapshot, signal, true, setExportProgress)).archive
          : workflowProgram(snapshot, workflowExport)
        if (signal.aborted || serial !== generation.current || !file) return
        download(file.name, file.content)
        setText(current => current === text ? '' : current)
        setExportNotice('Download started · ' + file.name +
          (workflowExport === 'zip' ? ' · Python matched. Review labels and small groups before sharing.' : ' · Run separately with the original inputs.'))
      } catch (e) {
        if (serial !== generation.current) return
        if (signal.aborted) setExportNotice('Export stopped. No ZIP was downloaded.')
        else report(e)
      } finally {
        if (workflowExport === 'zip' && serial === generation.current) {
          setCalculating(false)
          setWorkflowCheck(undefined)
          setExportProgress('')
        }
      }
      return
    }
    if (!batch && compareRuns?.action === 'verify') {
      const saved = editSource?.attachment
      const pins = editRun?.files
      if (blockTable || !target || !editable || !editSource || !saved?.chart || !editRun || pins?.length !== 2)
        return report('Select the original two-file comparison in an editable chat.')
      const result = {...saved,chart:saved.chart,run:{...editRun}}
      await saveWorkflow(true,text.trim(),async signal=>{
        const [source,second] = await Promise.all(pins.map(pin=>libraryFile(pin,undefined,signal)))
        return {source,second,result}
      },project?.id,editSource.id)
      return
    }
    if (!batch && compareRuns?.action === 'compare') {
      const previous = turns.at(-2)
      const before = previous?.attachment
      const current = editSource?.attachment
      const a = before?.run, b = current?.run
      if (blockTable || !target || !editable || !editSource || turns.at(-1)?.id !== editSource.id ||
          previous?.status !== 'complete' || !previous.plan.savedAnalysis ||
          (previous.project_origin ?? undefined) !== project?.id || !before?.chart || !current?.chart ||
          a?.settings.kind !== 'workflow' || b?.settings.kind !== 'workflow' ||
          a.files?.length !== 1 || b.files?.length !== 1)
        return report('Compare two consecutive library workflows in this chat, or name both files in a new workflow.')
      const first = {...before, chart: before.chart}, second = {...current, chart: current.chart}
      const pins = [a.files[0], b.files[0]]
      await saveWorkflow(checkComparison,text.trim(),async signal=>{
        const [left,right] = await Promise.all(pins.map(pin => libraryFile(pin,undefined,signal)))
        const result = await compareLibraryResults(await matchInput(left,a),first,await matchInput(right,b),second)
        return {source:left,second:right,result}
      })
      return
    }
    if (!batch && workflowChange) {
      if ('error' in workflowChange) return report(workflowChange.error)
      const saved = editSource?.attachment
      const pin = editPin
      if (!editSource || !saved?.chart || !pin || !editRun || blockTable || !target || !editable)
        return report('Open an editable chat with the saved library workflow and clear other context.')
      const prior = { ...saved, chart: saved.chart }
      await saveWorkflow(verifyChange, text.trim(), async (signal) => {
        const source = await libraryFile(pin, undefined, signal)
        const table = await matchInput(source, editRun)
        const result = await reviseWorkflow(table, prior, workflowChange.change)
        return { source, result }
      }, project?.id, editSource.id)
      return
    }
    if (!batch && compareMethods) return checkMethods(methodSource, text.trim())
    if (!batch && (investigateChecks || compareEstimate)) {
      if (compareEstimate?.error) return report(compareEstimate.error)
      const source = compareEstimate ? turns.find(t => t.id === compareEstimate.id) : compareForecast ? forecastSource : mappingParent
      if (!source || source.status !== 'complete' ||
          (source.project_origin ?? undefined) !== project?.id || blockTable)
        return report('Select a completed analysis from this chat first.')
      if (!target || !pubmed || !ws.searchPolicy || !thread)
        return report('Comparing explanations requires PubMed access and a configured model.')
      const sent = await queueRelated('chat', {
        question: text.trim(), thread, project: project?.id, route, reasoning,
        mode: 'investigation', orchestrated: true, searchPolicy: ws.searchPolicy,
        discovery: {
          priority: 'conflicts', limit: 3, review: reviewSearch,
          ...(compareEstimate && pubmed === 'NCBI' && ws.tools.some(t => t.name === 'PubMed Central' && !t.reviewRequired)
            && !/\b(?:abstracts? only|only (?:use )?abstracts?|no full[ -]?text)\b/i.test(text)
            ? { estimateFullText: true } : {}),
        },
        initialTerms: compareForecast ? ['regression analysis', 'sensitivity analysis'] : compareEstimate?.terms ?? ['prediction model', 'external validation'],
        findingRef: { turn: source.id, index: compareForecast ? 1 : compareEstimate?.index ?? 0, version: target.version,
          ...(compareEstimate ? { quantitative: true } : { replication: true }) },
      })
      if (sent) {
        clearSelection()
        setText('')
      }
      return
    }
    if (!batch && changingLock)
      return report('The test file, model, mappings and minimum are fixed. Ask “Run the locked test” to use them unchanged, or register a new plan on a different cohort.')
    if (!batch && runLocked) {
      const test = mappingParent?.attachment?.mappingTest
      if (runFollowup && !explanationPlan) return report('First register the explanations from a completed replication investigation with a fresh @file.')
      if (runFollowup && explanationPlan?.result) return report('This plan has already run. Use Reproduce checks on the result.')
      if (!test || (!runFollowup && test.evaluation) || !mappingParent || mappingParent.status !== 'complete' ||
          (mappingParent.project_origin ?? undefined) !== project?.id || blockTable)
        return report('Select the saved lock in this chat first. For a completed test, use Reproduce test.')
      if (turns.some(t => runFollowup
          ? t.attachment?.mappingTest?.followup?.result?.planId === mappingParent.id
          : t.attachment?.mappingTest?.evaluation?.lockId === mappingParent.id))
        return report(runFollowup ? 'This plan has already run. Use Reproduce checks on its result.' : 'This test has already run. Use Reproduce test on its result.')
      const serial = generation.current
      setError('')
      setCalculating(true)
      try {
        const evaluate = runFollowup ? evaluateExplanations : evaluateMapping
        const { snapshot } = await evaluate(test, mappingParent.id, async pins => {
          if (generation.current !== serial) throw Error('The chat changed.')
          return readSources(pins)
        })
        if (serial === generation.current) await persistResult(snapshot, text.trim(), '')
      } catch(e) {
        if (generation.current === serial) report(e)
      } finally {
        if (generation.current === serial) setCalculating(false)
      }
      return
    }
    if (!batch && lockIntent(text) && locked?.evaluation?.exploration)
      return report('Use the original investigation and ask “Register these explanations for @me/fresh.csv” with a new independent cohort.')
    if (!batch && lockIntent(text) && mappingParent?.attachment?.mappingRun)
      return report('Include an untouched @file and a positive minimum '+mappingParent.attachment.mappingRun.metric+' improvement to lock the comparison.')

    if (!batch && applyReview && mappingParent?.attachment?.dictionaryReview) {
      const review = mappingParent.attachment.dictionaryReview
      if (mappingParent.status !== 'complete' || (mappingParent.project_origin ?? undefined) !== project?.id ||
          selection || memory || (file && !file.chart) || busy || pending)
        return report('Use a completed review in the same chat with other context cleared.')
      if (review.sources.length !== 4)
        return report('First check these mappings against both cohort files in chat, with the reference cohort first.')
      const serial = generation.current
      setError('')
      setCalculating(true)
      try {
        const inputs = await readSources(review.sources)
        if (serial !== generation.current) return
        const model = requestModel(text, review, turns, inputs[2].table)
        const result = await applyMappings(inputs, mappingParent.id, await jsonFingerprint(review), model)
        if (serial === generation.current) await persistResult(result.snapshot, text.trim(), '')
      } catch (e) {
        if (serial === generation.current) report(e)
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    if (!batch && storedEdit) {
      const {id, source, action}=storedEdit
      if (action.kind==='error') return report(action.label)
      setError('')
      if (action.kind==='studyUpdate') {
        if(!editable||!thread||(!ws.anndataPilot&&!ws.labInvestigations))return report('Open an editable investigation with a storage runner.')
        try {
          if(action.background){
            if(updates.watching) return report('Stop the open-chat watch before starting background monitoring.')
            await studyWatch.start(id,action.protocol,action.threshold,action.schedule)
          } else {
            if(action.automatic && studyWatch.watching) return report('Background monitoring is active. Add files under Background study.')
            updates.start(source,text.trim(),action.automatic,action.protocol,action.schedule)
          }
          setText('')
        } catch(e) {report(e)}
        return
      }
      if (action.kind==='show') {
        setText('')
        return jumpToResult(id)
      }
      if (action.kind === 'siteReview') {
        const sent = await queueRelated('chat', {
          question: text.trim(), thread, project: project?.id, route, reasoning,
          mode: 'chat', analysisRef: id, siteReview: true,
        })
        if (sent) {
          clearSelection()
          setText('')
        }
        return
      }
      if (action.kind === 'literature') {
        if (!target || !pubmed || !ws.searchPolicy || !thread)
          return report('This comparison needs a configured model and PubMed access in this chat.')
        const sent = await queueRelated('chat', {
          question: text.trim(), thread, project: project?.id, route, reasoning,
          mode: 'investigation', orchestrated: true, searchPolicy: ws.searchPolicy,
          discovery: { priority: 'conflicts', limit: 3, review: reviewSearch },
          initialTerms: action.terms,
          findingRef: { turn: id, index: 0, version: target.version, stored: true },
        })
        if (sent) {
          clearSelection()
          setText('')
        }
        return
      }
      if (!ws.anndataPilot && !ws.labInvestigations) return report('Enable library investigations in this workspace to refit the model.')
      const serial=generation.current
      const current=()=>serial===generation.current
      setCalculating(true)
      try {
        if(action.kind==='prepare'){
          const inventory=await api<import('./libraryInput').Inventory>('files')
          if(!current())return
          const inputs=preparationInputs(inventory,source,project?.id)
          const guideFile=action.guide && reference(inventory.files,action.guide.target)
          if(action.guide && (!guideFile || guideFile.project !== inputs[0].project))
            throw Error('Choose a dictionary or recipe from the same library folder.')
          const guide=guideFile && action.guide ? {kind:action.guide.kind,file:guideFile} : undefined
          setFileTask({entry:inputs[0],other:inputs[1],additional:inputs.slice(2),prepare:source,guide,question:text.trim(),goal:text.trim()})
          clearSelection()
          setText('')
          return
        }
        const snapshot=await refitStored(source,action.request,submitStorage,current)
        if (snapshot && current()) await persistResult(snapshot,text.trim(),'',id)
      } catch(e) {
        if(current()) report(e)
      } finally {
        if(current()) setCalculating(false)
      }
      return
    }
    if (!batch && savedTable !== undefined) {
      setError('')
      setWorkflowName({ name: savedTable, compare: compareSavedVersions(text) })
      return
    }
    if (!batch && wantsReport) {
      previewReport(
        text,
        (linkedFit ? [linkedFit] : compareCohorts ? cohortChoices : reportChoices)
          .slice(wantsReport.latest ? -1 : -4)
          .map((r) => r.turn.id),
        wantsReport.figures,
        wantsReport.evidence,
      )
      setText('')
      return
    }
    if (!batch && linkPreview && lastResult)
      return followEvidence(lastResult, linkPreview.paper ?? linkPreview.grants, text)
    if (batch && (text || file || selection || memory))
      return report(
        'Finish or clear your draft, attachment or project selection before reviewing papers.',
      )
    setResultList(undefined)
    if (!batch && /^\/investigate\b/i.test(text.trim()) && !autoQuestion)
      return report('Use /investigate with a question in Auto, without files or project context.')
    if (!batch && wantsDiscussion && discussionParent) {
      setText('')
      setError('')
      atEnd.current = false
      setDiscussion({ id: discussionParent.id, ...wantsDiscussion })
      return
    }
    if (!batch && wantsComparison) {
      setText('')
      setMeasuring({ visits: !!wantsVisits })
      return
    }
    if (!batch && wantsMeasurement) return openMeasurement()
    if (!batch && nextStep && turns.length) {
      setText('')
      setJump(turns[turns.length - 1].id)
      report(nextStep)
      return
    }
    if (!batch && wantsPipeline) {
      setError('')
      return setInventoryQuery(pipelineIntent)
    }
    if (!batch && recall) {
      setError('')
      if ('choices' in recall) {
        setResultList({ ...recall, request: text })
        return
      }
      if (recall.source.figure) {
        if (
          file?.selection &&
          recall.index !== undefined &&
          file.selection.index !== recall.index
        ) {
          // A request to view another gene shouldn't leave the old gene selected for follow-up.
          setFile(modelSummary(recall.source))
        }
        setText('')
        jumpToResult(recall.turn.id, recall.index)
      } else setRestore({ id: recall.turn.id, question: text.trim() })
      return
    }
    if (!batch && proposal && !busy && !pending) {
      if ('error' in proposal) return
      setError('')
      if (directInput && savedRun && attached?.attachment?.chart) {
        const serial = generation.current
        const goal = text.trim()
        setCalculating(true)
        let source: File | undefined
        try {
          source = directInput instanceof File ? directInput : await libraryFile(directInput)
          const table = await matchInput(source, savedRun)
          if (serial !== generation.current) return
          const result = proposal.newStudy
            ? await calculateForChat(table, goal)
            : (await previewRevision(table, {
                ...attached.attachment, chart: attached.attachment.chart,
              }, proposal)).snapshot
          if (serial !== generation.current) return
          if (!result || (!result.figure && result.run?.settings.kind !== 'factors')) {
            reviewChange(revisionKey)
            return
          }
          if (pinned && result.run) result.run.files = [pinned]
          await persistResult(result, goal, '', proposal.newStudy ? undefined : attached.id)
        } catch (e) {
          if (serial !== generation.current) return
          if (e instanceof UncoveredRequest && source)
            setPartial({ question: goal, label: e.label, parts: e.parts, input: {
              source, library: pinned && { goal, pins: [pinned], project: project?.id },
            } })
          else report(e)
        } finally {
          if (serial === generation.current) setCalculating(false)
        }
        return
      }
      reviewChange(revisionKey)
      return
    }
    const submissionMode = batch ? 'investigation' : requestMode
    const selectedReviewer = !batch && reviewMode ? reviewer : undefined
    if (
      selectedReviewer &&
      !ws.models.some(
        (m) =>
          m.id === selectedReviewer.route &&
          m.version === selectedReviewer.version &&
          (selectedReviewer.reasoning === 'default' ||
            m.levels.includes(selectedReviewer.reasoning)),
      )
    ) {
      return report('Select an available citation reviewer before sending.')
    }
    const requestedTools = batch ? [] : (inventoryPreview?.tools ?? tools)
    if (intent && !pending && !busy) return startData()
    if (!batch && routeChoice?.unavailable)
      return report(
        routeChoice.unavailable +
          ' is unavailable in this workspace. No search was sent. Check workspace access or choose an enabled source.',
      )
    if (!ws.model) return report('Workspace unavailable. Refresh and try again.')
    if (ws.lab && !ws.models.length)
      return report('No models are enabled for this lab. Contact the owner.')
    if (!target || (reasoning !== 'default' && !target.levels.includes(reasoning)))
      return show('model')
    if (
      (submissionMode === 'research' || submissionMode === 'deep') &&
      ((!pubmed && !requestedTools.length) ||
        requestedTools.some((name) => !ws.tools.some((t) => t.name === name)))
    ) {
      if (!ws.tools.length)
        return report('Public searches are disabled. Choose No search to discuss without sources.')
      return show('sources')
    }
    if (!ws.name && !ws.guests) return show('account')
    const studying =
      submissionMode === 'investigation' &&
      (activeInvestigation === 'study' || activeInvestigation === 'screen')
    if (studying && file) return report('Remove the attachment to review published abstracts.')
    if (submissionMode === 'investigation' && activeInvestigation === 'auto' && file)
      return report('Remove the attachment before planning a public investigation.')
    const question = batch?.question ?? autoQuestion ?? text.trim()
    if (!question || busy || pending) return
    if (!batch && routeChoice?.reuseFrom)
      return postTurn(question, 'research', requestedTools, false, { reuseFrom: routeChoice.reuseFrom })
    if (followup && !base)
      return report(
        'Wait for the previous 3D plot to load, or finish editing it before revising in chat.',
      )
    const fast = submissionMode === 'chat' && !scatter && !selection
    const context =
      fast && !file?.recovered ? (memory ?? (info.active ? { briefRef: info.active.id } : {})) : {}
    if (hasResult && !turns.some((t) => t.id === resultId && t.status === 'complete'))
      return report('Wait for the result to finish saving before asking a question.')
    if (fast && limit && estimate.base + reserve > limit)
      return report(
        'Estimated input and reply exceed the configured context window. Shorten the question, remove an attachment or change the model.',
      )
    if (file?.publishedPoint)
      return postTurn(question, 'chat', [], false, {
        analysisRef: resultId, publishedPoint: file.publishedPoint,
      })
    return postTurn(question, submissionMode, requestedTools, !!batch, {
      ...context,
      noSearch: mode === 'chat' && fast && !file && !memory && !info.active ? true : undefined,
      analysisRef: hasResult ? resultId : fast ? statisticResult?.id : undefined,
      analysisFocus: file?.selection?.index,
      attachment: hasResult ? undefined : file,
      reviewer: selectedReviewer && {
        route: selectedReviewer.route,
        version: selectedReviewer.version,
        reasoning: selectedReviewer.reasoning,
      },
      combinedReview: batch?.combined ? { turn: batch.turn, papers: batch.combined } : undefined,
      inventoryReview:
        batch && !batch.combined
          ? { turn: batch.turn, pmids: batch.pmids, assist: batch.assist }
          : undefined,
      scatter,
      scatterRevision:
        followup && base
          ? {
              turn: base.turn,
              code: base.code,
              action: followup.action,
              change: followup.change?.id,
            }
          : undefined,
      studyReview: !!batch || studying,
      studyTemplate: batch
        ? batch.template
        : studying && studyTemplate === 'outcomes'
          ? studyTemplate
          : undefined,
      publicationScreen: submissionMode === 'papers' && !file ? publicationScreen : undefined,
      screenStudies: batch
        ? !batch.combined
        : submissionMode === 'investigation' && activeInvestigation === 'screen',
      traceTrial:
        !batch && submissionMode === 'investigation' && trials && activeInvestigation === 'trial',
      orchestrated:
        (!batch && submissionMode === 'investigation' && activeInvestigation === 'auto') ||
        undefined,
      planFrom:
        !batch &&
        submissionMode === 'investigation' &&
        activeInvestigation === 'auto' &&
        investigationLimits
          ? (planFrom ?? parent?.id)
          : undefined,
      initialTerms:
        !batch && submissionMode === 'investigation' && activeInvestigation === 'auto' && discovery
          ? initialTerms?.map((t) => t.trim())
          : undefined,
      discovery:
        !batch && submissionMode === 'investigation' && activeInvestigation === 'auto'
          ? investigationLimits
          : undefined,
      adaptive:
        !batch &&
        submissionMode === 'investigation' &&
        (activeInvestigation === 'adaptive' || activeInvestigation === 'multi'),
      multiStep: !batch && submissionMode === 'investigation' && activeInvestigation === 'multi',
      inventoryFrom: !batch && inventoryPreview ? mode : undefined,
      reviewSearch:
        submissionMode === 'investigation' ||
        (reviewSearch && submissionMode !== 'chat' && submissionMode !== 'collection'),
      papers: selection?.papers.map((p) => p.id),
      context: Object.keys(selection?.context || {}),
      revision: selection?.revision,
    })
  }

  function reviewResearch(plan: SearchPlan) {
    if (!planReady || file || !target || !ws.searchPolicy || !text.trim()) return
    const auto = plan.kind === 'investigation'
    const single = plan.sources.length === 1 ? plan.sources[0] : undefined
    const next = auto
      ? 'investigation'
      : single === 'ClinicalTrials.gov'
        ? 'trials'
        : single === 'PubMed'
          ? 'papers'
          : 'research'
    setPlanning(false)
    return postTurn(text.trim(), next, next === 'research' ? plan.sources : [], false, {
      reviewSearch: true,
      orchestrated: auto || undefined,
    })
  }

  async function postTurn(
    question: string,
    submissionMode: Turn['mode'],
    requestedTools: string[],
    batch: boolean,
    options: Record<string, unknown>,
  ) {
    if (!target) return
    const serial = ++generation.current
    const blank: Turn = {
      contextVersion: target.version,
      project_origin: project?.id,
      id: '',
      created: '',
      provider: target.provider,
      model: target.model,
      route,
      reasoning,
      tools: requestedTools,
      plan: file?.publishedPoint
        ? { publishedPoint: file.publishedPoint, analysisRef: resultId }
        : file?.recovered
        ? {
            recoveredRef: file.recovered,
            analysisRef: resultId,
            analysisFocus: file.selection?.index,
          }
        : {},
      review: [],
      question,
      answer: '',
      status: 'running',
      attachment: file?.recovered ? null : file,
      mode: submissionMode,
      project_context: selection?.context,
      searches: [],
      sources: selection?.papers.map((p) => p.source) || [],
      notice: '',
    }
    setReading(null)
    setProgress('Starting')
    setError('')
    setText('')
    setSkipScatter(false)
    setFile(null)
    atEnd.current = true
    setTurns([...turns, blank])
    try {
      const accepted = await api<Accepted>('chat', 'POST', {
        ...options,
        question,
        thread: thread || null,
        route,
        reasoning,
        tools: requestedTools,
        mode: submissionMode,
        searchPolicy: ws.searchPolicy,
        project: project?.id || null,
      })
      const target = {
        id: accepted.thread,
        running: true,
        title: accepted.title,
        updated: accepted.created,
        project_id: project?.id || null,
      }
      setWs((w) => ({
        ...w,
        guest: !w.name,
        threads: [target, ...w.threads.filter((t) => t.id !== target.id)],
      }))
      if (serial !== generation.current) return
      changeMemory(undefined)
      if (file?.recovered) setFile(file)
      else selectResult(undefined)
      setReviewer(undefined)
      setSources(withoutWeb(chosenSources))
      setPublicationScreen(undefined)
      setDiscovery(undefined)
      setFixedPlan(false)
      setStartFresh(false)
      setInitialTerms(undefined)
      setPlanFrom(undefined)
      if (mode !== 'chat' && mode !== 'research') {
        setMode('research')
        setSources([])
      }
      setDraft(undefined)
      setProjectHome('')
      setThread(target.id)
      history.replaceState(null, '', '#' + target.id)
      setTurns([...turns, { ...blank, ...accepted }])
    } catch (e) {
      if (serial !== generation.current) return
      setTurns(turns)
      if (!batch) setText(autoQuestion ? text : question)
      setFile(file)
      report(e)
    }
  }

  function chooseContext(value?: Selection) {
    changeMemory(undefined)
    setDraft(value)
    focus()
  }
  function reviewTable(source?: File) {
    setTableDraft(undefined)
    if (!source) {
      setPlanning({ initial: hint })
      return
    }
    const task = hint?.kind === 'table' ? hint : undefined
    if (task && task.id !== 'plan_browser' && task.id !== 'plan_workflow')
      startData(source, false, undefined, undefined, task.id, { evidence: task.evidence })
    else startData(source, false, undefined, undefined, undefined, {
      columnPlan: task ? (task.id === 'plan_workflow' ? 'workflow' : 'browser') : undefined,
      evidence: task?.evidence,
    })
  }

  async function saveWorkflow(
    python: boolean,
    question: string,
    prepare: (signal?: AbortSignal) => Promise<{ source: File; second?: File; result: ChartSnapshot; investigate?: Dataset; alternatives?: boolean; execution?: Execution; unavailable?: boolean } | undefined>,
    destination?: string,
    replayOf?: string,
  ) {
    const serial = generation.current
    const controller = python ? new AbortController() : undefined
    const signal = controller?.signal
    let saving = false
    setError('')
    setCalculating(true)
    setWorkflowCheck(controller)
    try {
      const prepared = await prepare(signal)
      if (!prepared || serial !== generation.current) return
      const { source, second, result } = prepared
      if (!result.run) throw Error('The workflow could not be verified.')
      if (signal) {
        signal.throwIfAborted()
        result.run.pythonCheck = (await checkWorkflow(result, source, signal, second)).receipt
        signal.throwIfAborted()
        if (serial !== generation.current) return
        setWorkflowCheck(undefined)
      }
      saving = true
      await persistResult(result, question, '', replayOf, undefined, undefined, destination, saved => {
        if (prepared.unavailable)
          setError('Saved the browser analysis. R and Python verification needs an editable shared project file and an enabled project runner. No job started.')
        if (prepared.investigate && destination)
          pendingLabReview.current = { id: saved.id, thread: saved.thread, project: destination, table: prepared.investigate, snapshot: result, alternatives: prepared.alternatives, execution: prepared.execution, experiment: result.run?.settings.kind === 'regression' ? undefined : experimentModel(question) }
      })
    } catch (e) {
      if (serial !== generation.current) return
      if (!saving && signal?.aborted) return report('Python check stopped. No workflow was saved.')
      report(e)
    } finally {
      if (serial === generation.current) {
        setCalculating(false)
        setWorkflowCheck(undefined)
      }
    }
  }

  async function runLibrary(goal: string, inputs: LibraryEntry[], inspect?: boolean, model?: StoragePlan, aliases?: Alias[], resolved?:string) {
    if (!target) throw Error('Saving results in chat requires an enabled model route, even for a browser calculation. Check workspace model access. No model call was made.')
    if (blockTable) throw Error('Finish the active task or clear attached context first.')
    const serial = generation.current
    const destination = inputs.find(f => f.project)?.project ?? undefined
    const question = resolved ?? text.trim()
    // The personal runner already checks some analyses in Python and R.
    if (!inspect && !model && asksForCode(question) && !(ws.bootstrapPilot && generatedGoal(goal, true)) &&
      codeForLibrary(question, goal, inputs)) return
    if (!model && !ws.anndataPilot && workbookQuestion(goal, inputs)) return void openLibrary(question, goal, inputs)
    let streamLock: string|undefined
    let prior: {kind:'trajectory'|'trajectoryAuto';roles:string[]}|undefined
    if(inputs.length===1 && trajectoryFollowup(goal)){
      const parent=turns.at(-1)
      const pin=parent?.attachment
      if(!destination || destination!==project?.id || !ws.labCompute || !parent ||
        !pin?.inspection || !pin.joinedSource || pin.additionalSources?.length ||
        !pin.streamRoles || (pin.streamKind!=='trajectoryAuto' && pin.streamKind!=='trajectory'))
        throw Error('Start from a two-file trajectory investigation in this project chat and name a fresh third CSV or TSV.')
      if(!/\.(csv|tsv)$/i.test(inputs[0].name) || inputs[0].versions[0].size>256*1024**2 || previouslyAnalyzed(turns,inputs[0].versions[0].sha256))
        throw Error('Use an unused third CSV or TSV up to 256 MiB.')
      const [{runs},{files}]=await Promise.all([api<{runs:ComputeRun[]}>('compute/'+destination),api<{files:LibraryEntry[]}>('files')])
      if (serial!==generation.current) return
      const discovery=runs.find(r=>r.origin===parent.id && r.state==='complete')?.plan.stream
      if(!discovery || !('decision' in discovery) || !discovery.decision) throw Error('Complete a two-cohort trajectory analysis with a saved correction decision first.')
      streamLock=discovery.decision
      prior={kind:pin.streamKind,roles:pin.streamRoles}
      const saved=[pin.inspection,pin.joinedSource].map(p=>{
        const file=files.find(f=>f.project===destination && f.versions.some(v=>v.id===p.id))
        const v=file?.versions.find(v=>v.id===p.id && v.number===p.number && v.sha256===p.sha256)
        if(!file || !v || file.id===inputs[0].id)throw Error('Check the original file versions and choose a different third file.')
        return versionEntry(file,v)
      })
      inputs=[...saved,...inputs]
    }
    const entry = inputs[0]
    const sizes = inputs.map((f) => f.versions[0].size)
    const clinical = prior ?? clinicalStream(goal, sizes)
    const stream = async (roles: string[]) => {
      if (!destination || !ws.labCompute || !ws.lab || ws.lab.role === 'reader')
        throw Error('Streaming needs an editable project with the lab coordinator enabled.')
      const pins = inputs.map(({ name, versions }) => {
        const { id, number, sha256 } = versions[0]
        return { id, number, sha256, name }
      })
      const snapshot: ChartSnapshot = {
        ...coverageSnapshot(
          'Streaming investigation · project inputs',
          'File size in bytes',
          inputs.map((f, i) => ({ label: f.name, value: sizes[i] })),
          [
            clinical ? clinical.kind + ' · ' + roles.join(' · ') : roles[0] +
              ' by ' +
              roles[1] +
              (roles.length > 2 ? ' adjusted for ' + roles.slice(2).join(', ') : ''),
            'The project run below reports the estimates and missing records.',
          ],
          false,
        ),
        inspection: pins[0],
        joinedSource: pins[1],
        additionalSources: pins.length===3 ? pins.slice(2) : undefined,
        streamKind: clinical?.kind,
        streamLock,
        streamRoles: roles,
      }
      return persistResult(
        snapshot,
        question,
        '',
        undefined,
        undefined,
        undefined,
        destination,
        (saved) => {
          pendingStorageReview.current = {
            id: saved.id,
            thread: saved.thread,
            project: destination,
            source: pins[0].sha256,
            roles,
            execution: 'auto',
            stream: pins.map((p) => p.sha256),
          }
        },
      )
    }
    const batchRoles = entry.project && streamingRoles(goal, sizes)
    // A program reads files that this browser can’t, unless an enabled runner has a method for the question.
    const runner = inspect ? ws.anndataPilot || ws.labInvestigations : ws.labCompute &&
      !!(entry.project && (clinical || batchRoles || inputs.length === 1 && projectRegression(goal, sizes[0])))
    if (!runner && inputs.some(f => needsProgram({ name: f.name, size: f.versions[0].size })) &&
      codeForLibrary(question, goal, inputs)) return
    if (entry.project && clinical) return stream(clinical.roles)
    if (batchRoles) return stream(batchRoles)
    const adjusted = entry.project && inputs.length === 1 && projectRegression(goal, entry.versions[0].size)
    if (adjusted) {
      const unavailable = !ws.labCompute || !ws.lab || ws.lab.role === 'reader' || !destination
      const { id, number, sha256, size } = entry.versions[0]
      if ((adjusted.storage || size > 1024 ** 2) && unavailable)
        throw Error(
          'Direct storage checks need an editable project with an enabled runner. No file was downloaded.',
        )
      if (destination && !unavailable) {
        const inspection = { id, number, sha256, name: entry.name }
        const { roles, execution } = adjusted
        setCalculating(true)
        try {
          const coverage = await api<{ total: number; pairs: number; complete: number; stream?: boolean }>(
            'compute/' + destination + '/coverage',
            'POST',
            { inspection, roles, allowStream: !!streamingRoles(goal, sizes, true) },
          )
          if (serial !== generation.current) return
          if (coverage.stream) return stream(roles)
          if (adjusted.storage || coverage.total > 10000 || size > 240000) {
            const result: ChartSnapshot = {
              ...coverageSnapshot(
                'Adjusted model · row coverage',
                'Records',
                [
                  { label: 'Complete for this model', value: coverage.complete },
                  { label: 'Missing adjustments only', value: coverage.pairs - coverage.complete },
                  { label: 'Missing outcome or exposure', value: coverage.total - coverage.pairs },
                ],
                [
                  entry.name +
                    ' · v' +
                    number +
                    ' · ' +
                    coverage.total +
                    ' rows read from storage.',
                  roles[0] + ' by ' + roles[1] + ' adjusted for ' + roles.slice(2).join(', ') + '.',
                ],
                false,
              ),
              inspection,
              storageRoles: roles,
            }
            return await persistResult(
              result,
              question,
              '',
              undefined,
              undefined,
              undefined,
              destination,
              (saved) => {
                pendingStorageReview.current = {
                  id: saved.id,
                  thread: saved.thread,
                  project: destination,
                  source: sha256,
                  roles,
                  execution,
                }
              },
            )
          }
        } finally {
          if (serial === generation.current) setCalculating(false)
        }
      }
      const pin = {
        id,
        number,
        format: /\.tsv$/i.test(entry.name) ? ('tsv' as const) : ('csv' as const),
      }
      return saveWorkflow(
        false,
        question,
        async () => {
          const source = await libraryFile(pin, entry.name)
          const table = await readDataset(source, true)
          if (table.sha256 !== sha256 || table.rows.length > 10000)
            throw Error(
              'Browser checks support 10,000 rows. Larger adjusted models need an enabled project runner.',
            )
          const settings = {
            kind: 'regression' as const,
            plan: projectRoles(table, adjusted.roles),
          }
          const { snapshot, figure, report } = recalculate(table, settings, true)
          const run = await makeRecord({ input: sha256, settings, report })
          run.files = [pin]
          return {
            source,
            result: { ...snapshot, figure, run },
            unavailable,
            investigate: unavailable ? undefined : table,
            execution: adjusted.execution,
          }
        },
        destination,
      )
    }
    if (verifySurvival(goal)) {
      if (!ws.labCompute || !ws.lab || ws.lab.role === 'reader' || !destination || inputs.length !== 1 || !/\.(csv|tsv)$/i.test(entry.name))
        throw Error('Use one CSV or TSV from an editable shared project with remote computation enabled.')
      const {id, number, sha256} = entry.versions[0]
      const pin = {id, number, format: /\.tsv$/i.test(entry.name) ? 'tsv' as const : 'csv' as const}
      return saveWorkflow(false, question, async () => {
        const source = await libraryFile(pin, entry.name)
        const table = await readDataset(source, true)
        if (table.sha256 !== sha256) throw Error('The source changed. Review the project file again.')
        const result = await prepareSurvival(table, pin, goal)
        return { source, result, investigate:table }
      }, destination)
    }
    if (validationRequest(goal)) {
      const parent = turns.at(-1)
      const saved = parent?.attachment?.run
      const pins = saved?.files
      if (!destination || destination !== project?.id || !thread || !ws.labCompute ||
        !parent || saved?.settings.kind !== 'adjustedCohorts' || pins?.length !== 2)
        throw Error('Start from a completed two-cohort adjusted investigation in this project chat. Choose one fresh project table.')
      const version = entry.versions[0]
      if (previouslyAnalyzed(turns, version.sha256) || pins.some(p => entry.versions.some(v => v.id === p.id)))
        throw Error('Use a fresh cohort from a different project file.')
      const origin = parent.id
      const path = 'compute/' + destination + '/validate'
      const request = { origin, version: version.id }
      const context = { origin, project: destination, thread }
      setCalculating(true)
      try {
        const {run} = await api<{run:ComputeRun}>(path,'POST',request)
        if (serial !== generation.current) return
        if (run.state === 'registered') {
          const protocol = run.plan.validation!.protocol
          const [a,b,c] = await Promise.all([...pins.map(p => libraryFile(p).then(readDataset)),
            libraryFile(version,entry.name).then(readDataset)])
          if (serial !== generation.current) return
          if (a.sha256 !== protocol.sources[0] || b.sha256 !== protocol.sources[1] ||
              c.sha256 !== run.plan.source || c.sha256 !== version.sha256)
            throw Error('A file changed. Check the registered project versions.')
          const references = validationReferences(a,b,c,saved.settings.plan,protocol.hypotheses)
          const validationInput = {...request,references}
          const preview = await api<LabReview>(path,'POST',validationInput)
          if (serial !== generation.current) return
          setLabReview({...preview,...context,validationInput})
        } else setLabReview({run,...context})
        setText('')
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    if (inspect && templateName(entry.name) && previewGoal(goal)) {
      const { id, number, sha256 } = entry.versions[0]
      setCalculating(true)
      try {
        const spec = await readTemplate(await libraryFile(entry.versions[0], entry.name), sha256)
        if (serial !== generation.current) return
        const result = templatePreview(spec, { id, name: entry.name, number, sha256 })
        await persistResult(result, question, '', undefined, undefined, undefined, destination)
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    const followup = previewFollowup(goal)
    const template = templateName(entry.name) ? templateRequest(followup ?? goal) : undefined
    if (template) {
      const { id, number, sha256 } = entry.versions[0]
      const spec = await readTemplate(await libraryFile(entry.versions[0], entry.name), sha256)
      if (serial !== generation.current) return
      if (followup && (previewSource(latest, project?.id)?.id !== id ||
          latest?.attachment?.text !== templatePreview(spec, { id, name:entry.name, number, sha256 }).text))
        throw Error('The preview no longer matches this workflow. Preview the template again before running it.')
      return saveWorkflow(
        template.python || spec.python,
        question,
        async signal => {
          const sources = inputs.slice(1)
          const files = await Promise.all(sources.map(f => libraryFile(f.versions[0], f.name, signal)))
          if (serial !== generation.current) return
          const tables = await Promise.all(files.map(f => readDataset(f)))
          if (tables.some((t, i) => t.sha256 !== sources[i].versions[0].sha256))
            throw Error('A file fingerprint changed. No workflow was saved.')
          if (!aliases) {
            const missing = missingColumns(spec, tables)
            if (missing.length) {
              if (serial === generation.current && !signal?.aborted)
                setColumnReview({ question, goal, inputs, missing })
              return
            }
          }
          const result = await applyTemplate(
            spec,
            tables,
            sources.map(({ name, versions: [v] }) => ({
              id: v.id, number: v.number, format: /\.tsv$/i.test(name) ? 'tsv' : 'csv',
            })),
            aliases,
          )
          if (!result.run) throw Error('The workflow could not be reproduced.')
          result.run.template = { id, number, sha256 }
          return { source: files[0], second: files[1], result }
        },
        destination,
      )
    }
    if (lockIntent(goal)) {
      if (locked?.evaluation?.exploration && !registerExplanations(goal))
        throw Error('Ask “Register these explanations for @me/fresh.csv” to fix the complete set of predictions for an independent cohort.')
      if (registerExplanations(goal)) {
        if (!mappingParent || mappingParent.status !== 'complete' || !locked ||
            (mappingParent.project_origin ?? undefined) !== destination || destination !== project?.id)
          throw Error('Select the completed replication investigation in this chat first.')
        const {id,number,sha256}=entry.versions[0]
        const result=register(locked,mappingParent.id,{name:entry.name,id,number,sha256})
        await persistResult(result,question,'')
        return
      }
      const run = mappingParent?.attachment?.mappingRun
      if (!mappingParent || mappingParent.status !== 'complete' || !run ||
          (mappingParent.project_origin ?? undefined) !== destination || destination !== project?.id)
        throw Error('First apply the reviewed mappings in this chat, then lock the test from the harmonized validation result.')
      const { id, number, sha256 } = entry.versions[0]
      const result = lockMapping(mappingParent.id, run, {name:entry.name,id,number,sha256}, threshold(goal,run.metric))
      await persistResult(result,question,'')
      return
    }
    if (reviewRequest(goal, inputs)) {
      const sources = inputs.map(({ name, versions: [{ id, number, sha256 }] }) => ({
        name, id, number, sha256,
      }))
      if (checkMappings(goal) && sources.length === 2) {
        const last = turns.at(-1)
        const saved = last?.attachment?.dictionaryReview
        if (!saved || last?.status !== 'complete' || (last.project_origin ?? undefined) !== destination)
          throw Error('Compare two dictionaries in this chat first, or mention the two dictionaries and both cohort files together.')
        sources.unshift(...saved.sources.slice(0, 2))
      }
      setCalculating(true)
      try {
        const result = await loadDictionaries(sources)
        if (serial !== generation.current) return
        await persistResult(result, question, '', undefined, undefined, undefined, destination)
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    if (inspect) {
      const storage = model ?? storagePlan(entry.name, entry.versions[0].size, goal, !!(ws.anndataPilot || ws.labInvestigations))
      if (storage) {
        if (ws.lab && (!ws.labInvestigations || !(storage.discover || storage.method === 'investigation' || storage.method === 'pipeline')))
          throw Error('This requires an enabled project library investigation. Ask a question about an outcome and predictor in a project file.')
        if (!ws.lab && !ws.anndataPilot) throw Error('Enable the personal Podman file inspection runner for storage analysis. No files were downloaded.')
        if (inputs.some(f => /\.xlsx$/i.test(f.name) && f.versions[0].size > 32 * 1024 ** 2) ||
          inputs.reduce((total, f) => total + f.versions[0].size, 0) > 256 * 1024 ** 2)
          throw Error('Use at most 32 MiB per workbook and 256 MiB in total.')
        setFileTask({ entry, question, goal, storage, other: inputs[1], additional: inputs.slice(2) })
        return
      }
      const ann = /\.h5ad$/i.test(entry.name) && !/\b(?:header|signature)\b/i.test(goal)
      const wantsRunner = /\b(?:from storage|on the server|without downloading|no download|podman|anndata|matrix|layers?|observations?|cells?|variables?|annotations?|missing|dimensions?)\b/i.test(goal)
      if (ann && /\b(?:docker|slurm|nextflow|python)\b/i.test(goal))
        throw Error('AnnData inspection supports the local Podman runner. No other engine was used.')
      if (ann && !ws.anndataPilot && wantsRunner)
        throw Error('Full AnnData inspection needs the local Podman runner in a personal workspace. Ask to check the header for a browser-only check.')
      if (ann && ws.anndataPilot && entry.versions[0].size > 32 * 1024 ** 2)
        throw Error('Podman inspection supports AnnData up to 32 MiB. Ask for a header check for larger files.')
      setFileTask({ entry, question, goal, anndata: ann && !!ws.anndataPilot })
      return
    }
    const instruction = executionRequest(goal, inputs)
    const steps = instruction?.steps ?? (inputs.length === 1 && (experimentGoal(goal) !== undefined || !asksPlanner(goal)) ? librarySteps(goal) : undefined)
    const both = inputs.length === 2 ? comparisonGoal(goal) : undefined
    const pair = !both && inputs.length === 2 && cohortGoal(goal)
    if (pair) {
      if ((pair === 'verify'||pair==='adjustedVerify') && !(ws.labCompute && destination && ws.lab && ws.lab.role !== 'reader'))
        throw Error('Shared verification across files needs a shared project runner and editor access. Ask to compare in the browser to use local calculations.')
      const pins = inputs.map(({ name, versions: [v] }) => ({
        id: v.id, number: v.number, format: /\.tsv$/i.test(name) ? 'tsv' as const : 'csv' as const,
      }))
      setCalculating(true)
      try {
        const sources = await Promise.all(pins.map(pin => libraryFile(pin)))
        const [table, second] = await Promise.all(sources.map(file => readDataset(file)))
        if (generation.current !== serial) return
        if (table.sha256 !== inputs[0].versions[0].sha256 || second.sha256 !== inputs[1].versions[0].sha256)
          throw Error('A file fingerprint changed. Check both versions before planning.')
        offerComputation({goal,question,table,second,uncovered:uncoveredForPlanner(goal,table,sharedFields(table,second),true),source:sources[0],pins,project:destination,fields:sharedFields(table,second),reused:pair.startsWith("adjusted") && previouslyAnalyzed(turns,second.sha256!)})
      } finally {
        if (generation.current === serial) setCalculating(false)
      }
      return
    }
    if (!steps && !both && (requestsR(goal) || /\b(?:python|docker|podman|container)\b/i.test(goal))) {
      const analysis = generatedGoal(goal, true)
      if (!analysis) throw Error('Name the outcome and predictors for a supported Python analysis.')
      const v = entry.versions[0]
      const table = await readDataset(await libraryFile(v, entry.name))
      if (serial !== generation.current) return
      if (table.sha256 !== v.sha256) throw Error('The input fingerprint does not match the selected file version.')
      setFileTask({ entry, question, goal, program: { table, analysis } })
      return
    }
    const pins = inputs.map(({ name, versions: [v] }) => ({
      id: v.id, number: v.number, format: /\.tsv$/i.test(name) ? 'tsv' as const : 'csv' as const,
    }))
    if (both) {
      return saveWorkflow(both.python,question,async signal=>{
        const files = await Promise.all(pins.map((pin,i) => libraryFile(pin,inputs[i].name,signal)))
        if (serial !== generation.current) return
        const tables = await Promise.all(files.map(file=>readDataset(file)))
        if (tables.some((table,i)=>table.sha256 !== inputs[i].versions[0].sha256))
          throw Error('File fingerprint changed. No comparison was saved.')
        const result = await compareLibraryInputs(tables[0],tables[1],both.goal,pins)
        return {source:files[0],second:files[1],result}
      },destination)
    }
    if (steps) {
      const alternatives = 'alternatives' in steps && steps.alternatives
      if (alternatives && !(ws.labCompute && destination && ws.lab && ws.lab.role !== 'reader'))
        throw Error('Alternative checks require an editable project with an enabled R and Python runner. Ask to explore the measurement without the additional checks to use the browser.')
      const repeatCheck = steps.action === 'repeat' && !!turns.at(-1)?.attachment?.run?.pythonCheck
      return saveWorkflow(steps.python || repeatCheck, question, async (signal) => {
        let previous
        if (steps.action === 'repeat') {
          const prior = turns.at(-1)
          const saved = prior?.attachment
          const run = saved?.run
          if (!saved?.chart || !run?.files || run.settings.kind !== 'workflow' || run.files.length !== 1 ||
              prior?.status !== 'complete' || (prior.project_origin ?? undefined) !== destination)
            throw Error('First run a descriptive workflow on a library table in this chat and project.')
          const original = await matchInput(await libraryFile(run.files[0], undefined, signal),run)
          if (serial !== generation.current) return
          previous = {table:original, saved:{...saved,chart:saved.chart}}
        }
        const source = await libraryFile(pins[0], entry.name, signal)
        const table = await readDataset(source, !!instruction)
        if (serial !== generation.current) return
        if (table.sha256 !== entry.versions[0].sha256) throw Error('File fingerprint changed. No workflow was saved.')
        const result = await runLibrarySteps(table, steps.goal, previous)
        if (serial !== generation.current || !result.run) return
        result.run.files = pins
        const plan = result.run.settings.kind === 'workflow' && result.run.settings.plan
        const large = source.size > 1024 ** 2 || table.rows.length > 10000
        const propose = instruction?.verify || (steps.action === 'explore' && steps.investigate) ||
          (instruction && !instruction.browserOnly && large && plan && plan.steps[0].operation === 'summary' &&
            plan.steps.some(step => step.operation === 'groups' || step.operation === 'scatter'))
        const investigate = propose && destination && entry.project === destination && ws.labCompute && ws.lab && ws.lab.role !== 'reader' ? table : undefined
        return {
          source, result, investigate, alternatives,
          execution: instruction?.execution,
          unavailable: instruction?.verify && !investigate,
        }
      }, destination)
    }
    const correction = correctionFollowup(goal)
    if (correction || correctionFactors(goal)) {
      // Prevent a previous score in the loaded conversation from being presented
      // as a fresh test. Replaying the saved result is always available.
      const digest = inputs[inputs.length - 1].versions[0].sha256
      const reused = previouslyAnalyzed(turns,digest) || turns.some(turn => {
        const test = turn.attachment?.mappingTest
        if (test && (test.sources[4].sha256 === digest || test.evaluation?.copyHash === digest)) return true
        const mapped = turn.attachment?.mappingRun
        if (mapped && (mapped.copies.includes(digest) || mapped.sources.slice(2).some(s => s.sha256 === digest)))
          return true
        const run = turn.attachment?.run
        if (!run) return false
        const settings = run.settings
        if (settings.kind === 'factors' || settings.kind === 'regression') {
          return [run.input, settings.plan.external, settings.plan.transport].includes(digest)
        }
        return false
      })
      if (reused) throw Error('That file already contributed to a predictor analysis in this chat. Choose a fresh test cohort or reproduce the saved result.')
    }
    if (inputs.length === 1 && (validationFollowup(goal)||correction)) {
      // A methods investigation carries an explicit link to its original comparison.
      const last = turns.at(-1)
      const link = correction && last?.status==='complete' &&
        (last.project_origin??undefined)===project?.id && last.plan.findingRef?.kind==='replication'
        ? last.plan.findingRef.turn : undefined
      const parent = revisionSource(turns, project?.id,link)
      const saved = parent?.attachment
      const original = saved?.run
      const pin = original?.files?.[0]
      const previous = original?.settings
      if(previous?.kind==='adjustedCohorts' && (!correction||typeof previous.plan.repair!=='object'||previous.plan.transport))
        throw Error('Use a saved spline comparison with a proposed correction. Ask to test the correction on a fresh third file.')
      if (!parent || !saved?.chart || !pin || !original || !previous || (previous.kind !== 'factors' && previous.kind !== 'adjustedCohorts') ||
          previous.plan.transport || !!previous.plan.external!==correction || project?.id !== destination)
        throw Error(correction?'First validate predictors on a second library cohort in this workspace. Save an untouched third cohort for the test.':'Start with a predictor analysis in this workspace or name the outcome and both files, training first.')
      const priorPins = original.files!
      if (priorPins.some(p => entry.versions.some(v => v.id === p.id))) throw Error('Use an independent cohort for validation. Another version of the same file cannot serve as an independent cohort.')
      setCalculating(true)
      try {
        const table = await matchInput(await libraryFile(pin), original)
        const second = correction ? await readDataset(await libraryFile(priorPins[1])) : undefined
        await reproduce(table, {...saved,chart:saved.chart},second)
        if (serial !== generation.current) return
        const test = await readDataset(await libraryFile(pins[0]))
        if (!test.sha256 || test.sha256!==entry.versions[0].sha256) throw Error('Check the validation file fingerprint.')
        const settings = previous.kind==='adjustedCohorts'
          ? {kind:'adjustedCohorts' as const,plan:{...previous.plan,transport:test.sha256}}
          : {kind:'factors' as const,plan:{...previous.plan, ...(correction?{transport:test.sha256}:{external:test.sha256})}}
        if (settings.kind==='adjustedCohorts') checkSplineMappings(table,settings.plan)
        else checkReviewedFactors(turns.map(t => t.attachment?.dictionaryReview), table, settings.plan)
        const calculation = recalculate(table,settings,true,undefined,second??test,correction?test:undefined)
        if (calculation.kind==='adjustedCohorts' && calculation.plan.probes) {
          const checks=calculation.report.transfer
          if (!checks?.assessment) throw Error('Could not reproduce the independent checks.')
          calculation.plan.assessment=checks.assessment
        }
        const {snapshot,report}=calculation
        const run = await makeRecord({input:table.sha256,settings,report})
        if (serial !== generation.current) return
        await persistResult({...snapshot,run:{...run,files:[...priorPins,pins[0]]}},question,'',parent.id)
      } finally {
        if (serial === generation.current) setCalculating(false)
      }
      return
    }
    const files = await Promise.all(inputs.map((entry, i) => libraryFile(pins[i], entry.name)))
    if (serial !== generation.current) return
    await runTable(files[0], files[1], { goal, pins, question, project: destination, test:files[2] })
  }

  function checkSplineMappings(table:Dataset,plan:import('./adjustedCohorts').AdjustedPlan) {
    const [outcome,...predictors]=plan.first.map(k=>Number(k.slice(1))-1)
    checkReviewedFactors(turns.map(t=>t.attachment?.dictionaryReview),table,{outcome,predictors,external:plan.external,transport:plan.transport})
  }

  async function runComputation(accepted?: AcceptedGap) {
    if (!computeOffer || !target || busy || pending) return
    accepted ??= { parts: computeOffer.uncovered }
    const { table, second, goal, pins, question, source, project: destination } = computeOffer
    const serial = generation.current
    const current = () => generation.current === serial
    setCalculating(true)
    setError('')
    try {
      if (pins) {
        const checked = await Promise.all(pins.map(async pin => readDataset(await libraryFile(pin))))
        if (!current()) return
        if (checked.some((file,i) => !file.sha256 || file.sha256 !== (i ? second : table)?.sha256))
          throw Error('The library file changed. Ask again with the intended version.')
      }
      const ask = async (payload: object) => {
        if (!current()) throw new DOMException('Chat changed', 'AbortError')
        const response = await api<{plan: unknown}>('analysis/plan','POST',{
          ...payload, route, provider: target.provider, model: target.model, modelVersion: target.version, reasoning,
        })
        if (!current()) throw new DOMException('Chat changed', 'AbortError')
        return response.plan
      }
      setComputeStatus('Selecting a common analysis and checking both cohorts…')
      const {result,review} = second && pins
        ? await planCohorts(table, second, pins, goal, !!(destination && ws.labCompute && ws.lab && ws.lab.role !== 'reader'), ask, computeOffer.reused, accepted)
        : {result:await planComputation(table, goal, ask, status => { if (current()) setComputeStatus(status) }, accepted),review:false}
      if (!current() || !result.run) return
      if (result.run.settings.kind==='adjustedCohorts') checkSplineMappings(table,result.run.settings.plan)
      if (pins) result.run.files = pins
      await persistResult(result, question, '', undefined, undefined, undefined, destination, saved => {
        if (review && second && destination) {
          const adjusted = result.run?.settings.kind === 'adjustedCohorts'
          pendingLabReview.current = {
            id:saved.id, thread:saved.thread, project:destination, table, second, snapshot:result,
            alternatives: adjusted && adjustedTrialGoal(goal) !== undefined,
            experiment: !adjusted && iterativeRequest(goal) ? experimentModel(goal) : undefined,
          }
        }
      })
      if (!current()) return
      localInput.current = pins ? undefined : { hash: result.run.input, file: source, direct: true }
      setTableDraft(undefined)
      offerComputation(undefined)
      setPartial(undefined)
    } catch (e) {
      if (!current()) return
      if (e instanceof UncoveredRequest)
        setPartial({ question: text.trim(), label: e.label, parts: e.parts, selection: e.selection })
      else report(e)
    } finally {
      if (current()) {
        setComputeStatus('')
        setCalculating(false)
      }
    }
  }

  const codeHint = ws.generatedCode && !codeWorker
    ? ' To have a model write a program instead, turn on Write and run code under Tools.' : ''
  async function switchCode(enabled: boolean) {
    try {
      const saved = await api<Pick<Workspace, 'generatedCode'>>('code/settings', 'POST', { enabled })
      setWs((w) => ({ ...w, ...saved }))
    } catch (e) { report(e) }
  }
  async function switchPapers(enabled: boolean) {
    try {
      const saved = await api<Pick<Workspace, 'wholePapers'>>('whole-papers', 'POST', { enabled })
      setWs((w) => ({ ...w, ...saved }))
    } catch (e) { report(e) }
  }
  async function checkWorkers() {
    const lab = ws.lab?.id
    const { generatedCode: now } = await api<Pick<Workspace, 'generatedCode'>>('code/settings')
    setWs((w) => {
      if (w.lab?.id !== lab) return w
      // The switch may have changed while this was on its way.
      const next = now && { ...now, enabled: w.generatedCode?.enabled ?? now.enabled }
      return JSON.stringify(next) === JSON.stringify(w.generatedCode) ? w : { ...w, generatedCode: next }
    })
  }
  const savedCount = turns.filter(t => t.plan.generated?.saved).length
  useEffect(() => {
    let current = true
    if (!ws.generatedCode?.enabled) setMethods([])
    else api<{ methods: LabMethod[] }>('code/methods').then(
      found => { if (current) setMethods(found.methods) }, () => {})
    return () => { current = false }
  }, [ws.generatedCode?.enabled, ws.lab?.id, savedCount, panel === 'methods'])
  async function decideMethod(method: LabMethod, action: string, extra?: object) {
    const saved = await api<{ method?: LabMethod | null }>('code/methods/' + method.id, 'POST', { action, ...extra })
    const next = saved.method ?? null
    // Approving a new version retires the earlier one, so read the list again.
    api<{ methods: LabMethod[] }>('code/methods').then(found => setMethods(found.methods), () => {})
    return next
  }
  const showMethod = (id?: string) => { openMethod(id); show('methods') }
  const waitingMethods = methods.filter(m => m.can.includes('review'))

  const codeReady = (question: string) =>
    !!codeWorker && !!target?.version && !!question.trim() && !keepsDataLocal(question)

  function proposeCode(question: string, files: CodeRequest['files'], options: Partial<CodeRequest> = {}) {
    if (!codeReady(question) || busy || pending || files.some(f => !f.file && !f.version)) return false
    // The server leaves saved files on a worker if they are too large together.
    const sent = codeWorker?.space ? files.filter(f => f.file) : files.filter(f => !f.version || !isKept(f))
    if (bytes(sent) > MAX_BYTES) return false
    setError('')
    offerCode({
      question, files, parts: [], language: asksForCode(question) ?? 'auto', ...options,
      project: options.project ?? project?.id,
    })
    return true
  }

  const together = (goal: string, inputs: LibraryEntry[]) =>
    !hasMention(goal) && !namesRunner(goal) &&
    new Set(inputs.map(f => f.project).filter(Boolean)).size < 2 &&
    new Set(inputs.map(f => f.id)).size === inputs.length &&
    inputs.length <= MAX_TABLES && inputs.every(f => isSavedTable(f.name))

  const workbookQuestion = (goal: string, inputs: LibraryEntry[]) =>
    inputs.some(f => isWorkbook(f.name)) && inputs.every(f => isTable(f.name)) && together(goal, inputs)

  // Open a saved workbook here and show its sheets beside the question. Nothing is sent yet.
  async function openLibrary(question: string, goal: string, inputs: LibraryEntry[]) {
    const serial = generation.current
    const from = inputs.find(f => f.project)?.project ?? undefined
    const waiting: TableDraft = { opening: inputs.map(f => f.name).join(', ') }
    setError('')
    setTableDraft(waiting)
    setText(question)
    try {
      const files = await Promise.all(inputs.map(f => libraryFile(f.versions[0], f.name)))
      const next = addTables({ project: from }, await openTables(files), severalTables ? MAX_TABLES : 1)
      if (serial !== generation.current) return setTableDraft(d => d === waiting ? undefined : d)
      setTableDraft(next)
      // Keep what was typed while the files opened.
      setText(t => t !== question ? t : inputs.length === 1 ? goal : withoutMentions(question, inputs))
      focus()
    } catch (e) {
      setTableDraft(d => d === waiting ? undefined : d)
      if (serial === generation.current) report(e)
    }
  }

  function codeForLibrary(question: string, goal: string, inputs: LibraryEntry[]) {
    if (workbookQuestion(goal, inputs) && codeReady(question) && !busy && !pending) {
      void openLibrary(question, goal, inputs)
      return true
    }
    return together(goal, inputs) && !inputs.some(f => isWorkbook(f.name)) &&
      proposeCode(question, inputs.map(f => ({ name: f.name, size: f.versions[0].size, version: f.versions[0].id, study: f.versions[0].study ?? '' })),
        { project: inputs.find(f => f.project)?.project ?? undefined })
  }

  function codeForPartial() {
    if (!partial) return
    const input = partial.input
    const pins = input?.library?.pins ?? computeOffer?.pins
    const files = input
      ? [input.source, input.validation, input.library?.test].filter(f => !!f)
      : computeOffer ? [computeOffer.source] : []
    // A two-cohort plan keeps only the first file. Its pins identify both.
    const inputs = pins && pins.length > files.length
      ? pins.map((p, i) => ({ name: files[i]?.name ?? 'File ' + (i + 1), size: files[i]?.size ?? 0, version: p.id }))
      : files.map((f, i) => ({ name: f.name, size: f.size, ...(pins ? { version: pins[i]?.id } : { file: f }) }))
    proposeCode(partial.question, inputs, { parts: partial.parts, project: input?.library?.project ?? computeOffer?.project })
  }

  async function sendFiles(files: MethodFile[], current: () => boolean) {
    const ids: string[] = []
    for (const item of files) {
      setComputeStatus('Sending ' + item.name + '…')
      const form = new FormData()
      if (item.file) {
        form.append('file', item.file)
        form.append('notes', JSON.stringify(tableNotes(item.file)))
      }
      ids.push((await api<{ id: string }>('code/inputs', 'POST', item.file ? form : { version: item.version })).id)
      if (!current()) return
    }
    return ids
  }

  // Show a question that the server just accepted. It runs without this page.
  function showAccepted(accepted: AcceptedCode, destination?: string, current = () => true) {
    const item = {
      id: accepted.thread, title: accepted.title, updated: accepted.created,
      running: true, project_id: destination || null,
    }
    setWs((w) => ({ ...w, threads: [item, ...w.threads.filter((t) => t.id !== item.id)] }))
    if (!current()) return false
    // A repeat or a search for a study starts its own chat, also from inside another one.
    if (thread && accepted.thread !== thread) {
      const unsent = text
      navigate('')
      setText(unsent)
    }
    setTurns((old) => [...old, {
      attachment: null, route, reasoning, ...accepted, mode: accepted.mode ?? 'chat', tools: accepted.tools ?? [],
      contextVersion: target?.version, project_origin: destination ?? null,
      status: 'running', answer: '', notice: '', sources: accepted.sources ?? [], searches: [], review: [],
    }])
    setProgress('Waiting to start')
    setTableDraft(undefined)
    setPartial(undefined)
    offerComputation(undefined)
    offerCode(undefined)
    offerMethod(undefined)
    offerSave(undefined)
    offerRepeat(undefined)
    offerFinding(undefined)
    localInput.current = undefined
    setProjectHome('')
    setThread(accepted.thread)
    setReading(null)
    atEnd.current = true
    history.replaceState(null, '', '#' + accepted.thread)
    return true
  }

  async function askPictures(question: string, pictures: Picture[]) {
    if (!target?.version || busy || pending) throw Error('Wait for the current answer first.')
    if (seeing && !picturesBlocked && !seeing.includes(route))
      throw Error(target.model + ' can’t see pictures. Choose a model that can.')
    const serial = generation.current
    const current = () => serial === generation.current
    const destination = pictures.find((p) => p.project)?.project ?? project?.id
    const accepted = await api<AcceptedCode>('pictures/questions', 'POST', {
      question, route, reasoning, modelVersion: target.version, thread: thread || null,
      project: destination ?? null, pictures: pictures.map((p) => p.version),
    })
    if (showAccepted(accepted, destination, current)) {
      setError('')
      setText('')
    }
  }

  async function askPapers(question: string, papers: PaperFile[]) {
    if (!target?.version || busy || pending) throw Error('Wait for the current answer first.')
    const serial = generation.current
    const current = () => serial === generation.current
    const destination = papers.find((p) => p.project)?.project ?? project?.id
    const accepted = await api<AcceptedCode>('papers/questions', 'POST', {
      question, route, reasoning, modelVersion: target.version, thread: thread || null,
      project: destination ?? null, papers: papers.map((p) => p.version),
    })
    if (showAccepted(accepted, destination, current)) {
      setError('')
      setText('')
    }
  }

  // Answer a question again after the researcher added PDFs. The first answer stays in the chat.
  async function updateAnswer(turn: string, papers: { source: number; version: string }[]) {
    if (!target?.version || busy || pending) throw Error('Wait for the current answer first.')
    const serial = generation.current
    const accepted = await api<AcceptedCode>('papers/updates', 'POST', {
      turn, papers, route, reasoning, modelVersion: target.version,
    })
    showAccepted(accepted, project?.id, () => serial === generation.current)
  }

  // Go on with the next papers of a search. The answer is written again and the first one stays.
  async function readMore(turn: string) {
    if (!target?.version || busy || pending) throw Error('Wait for the current answer first.')
    const serial = generation.current
    const accepted = await api<AcceptedCode>('papers/more', 'POST', {
      turn, route, reasoning, modelVersion: target.version,
    })
    showAccepted(accepted, project?.id, () => serial === generation.current)
  }

  async function startTable({ question, papers, fields }: CompareRequest) {
    if (!target?.version || busy || pending) throw Error('Wait for the current answer first.')
    const { fresh, project: place } = comparing!
    const destination = fresh ? place : project?.id
    const request = {
      question, papers, fields, route, reasoning, modelVersion: target.version,
      thread: fresh ? null : thread || null, project: destination ?? null,
    }
    const serial = generation.current
    const accepted = await api<AcceptedCode>('papers/comparisons', 'POST', request)
    if (serial !== generation.current) return
    if (fresh) navigate('')
    const now = generation.current
    showAccepted(accepted, destination, () => now === generation.current)
  }

  async function updateTable(turn: Turn, change: TableChange) {
    const serial = generation.current
    const found = await changeTable(turn.id, change)
    if (serial !== generation.current) return
    const again = 'ask' in change || 'more' in change
    if (again) setProgress('Waiting to start')
    setTurns((list) =>
      list.map((t) =>
        t.id !== turn.id
          ? t
          : again
            ? { ...t, plan: found.plan!, status: 'running', answer: '', notice: '' }
            : { ...t, answer: found.answer!, plan: { ...t.plan, comparison: found.comparison, reading: found.reading } },
      ),
    )
  }

  // Compare PDFs that were chosen in Files.
  function compareFiles(files: LibraryEntry[]) {
    if (
      (text.trim() || file || draft || memory || tableDraft) &&
      !window.confirm('Start a new chat? Your unsent message and attachments will be cleared.')
    )
      return
    compare({
      question: '',
      fresh: true,
      project: files.find((f) => f.project)?.project ?? undefined,
      papers: files.map((f) => ({
        key: f.versions[0].id,
        pick: { version: f.versions[0].id },
        title: f.paper?.title || f.name,
        detail: f.name,
        group: 'Chosen PDFs',
      })),
    })
  }

  async function submitCode(work: (current: () => boolean) => Promise<AcceptedCode | undefined>, destination?: string, keepText = false) {
    const serial = generation.current
    const current = () => serial === generation.current
    setCalculating(true)
    setError('')
    try {
      const accepted = await work(current)
      if (accepted && showAccepted(accepted, destination, current) && !keepText) setText('')
    } catch (e) {
      if (current()) report(e)
    } finally {
      if (current()) {
        setComputeStatus('')
        setCalculating(false)
      }
    }
  }

  const readFile = (f: MethodFile) => f.file ? Promise.resolve(f.file)
    : libraryFile({ id: f.version! } as LibraryEntry['versions'][number], f.name)

  function runMethod(method: LabMethod, question: string, picks: MethodChoice[], check: boolean) {
    if (!target?.version || busy || pending || calculating) return
    const destination = methodOffer?.project
    void submitCode(async current => {
      const ids = await sendFiles(picks.map(p => p.file), current)
      return ids && api<AcceptedCode>('code/methods/' + method.id + '/run', 'POST', {
        question, route, reasoning, modelVersion: target.version, thread: thread || null,
        project: destination || null, check, files: ids.map((id, i) => ({ id, ...picks[i].match })),
      })
    }, destination)
  }

  function saveMethod(options: { name: string; note: string; replaces: boolean }) {
    if (!saveOffer || !target?.version || busy || pending || calculating) return
    void submitCode(() => api<AcceptedCode>('code/methods/prepare', 'POST', {
      ...options, turn: saveOffer.turn, thread, project: project?.id ?? null,
      route, reasoning, modelVersion: target.version,
    }), project?.id, true)
  }

  // Asks for the files only when the server no longer has them.
  function runAgain(turn: string, question: string, files: File[] = []) {
    if (!target?.version || busy || pending || calculating) return
    void submitCode(async current => {
      const ids = await sendFiles(files.map(file => ({ name: file.name, size: file.size, file })), current)
      if (!ids) return
      const found = await api<AcceptedCode | Pick<ReproduceRequest, 'missing'>>('code/reproduce', 'POST', {
        turn, thread, project: project?.id ?? null, route, reasoning, modelVersion: target.version,
        attached: !!files.length,
      })
      if (!('missing' in found)) return found
      if (current()) offerRepeat({ turn, question, missing: found.missing })
    }, project?.id, true)
  }

  // The study behind an offer, and the groups that an earlier answer used.
  function studyOf(offer: CodeRequest): StudyRequest | undefined {
    if (!offer.parent) {
      const saved = offer.files.filter(f => f.version && f.study !== '')
      return saved.length ? { files: saved.map(f => f.version!), unsure: saved.every(f => !f.study) } : undefined
    }
    const source = turns.find(t => t.id === offer.parent!.id)
    const plan = source?.plan.generated
    const files = plan?.files.filter(f => f.study && f.version).map(f => f.version!) ?? []
    return files.length
      ? { files, earlier: plan!.grouping && { question: source!.question, rules: plan!.grouping.rules } }
      : undefined
  }

  async function runCode(question: string, { language, check, second, steps, remember, groups, unconfirmed }: CodeOptions) {
    if (!codeOffer || !target || busy || pending || calculating) return
    const { files, parts, parent, project: destination } = codeOffer
    await submitCode(async current => {
      const ids = parent ? [] : await sendFiles(files, current)
      if (!ids) return
      // Give the checks the closest built-in result, calculated here from the same file.
      const only = check && !parent && files.length === 1 ? files[0] : undefined
      const reference = only && !steps && !needsProgram(only)
        ? await readFile(only).then(readDataset).then(table => builtInReference(table, question)).catch(() => undefined)
        : undefined
      if (!current()) return
      return api<AcceptedCode>(steps ? 'code/tasks' : 'code/analyses', 'POST', {
        ...steps,
        question, language, route, reasoning, modelVersion: target.version,
        thread: thread || null, project: destination || null,
        files: ids, requirements: parts, parent: parent?.id, check, reference, remember, groups, unconfirmed,
        second: second && { route: second.id, version: second.version },
      })
    }, destination, !!parent)
  }

  // Plans the repeat of a finding in a new chat. Nothing runs until its plan is fixed.
  function runFinding({ files, finding, check, remember, groups }: RepeatChoice) {
    if (!findingOffer || !target?.version || busy || pending || calculating) return
    const { project: destination, entry } = findingOffer
    void submitCode(async current => {
      const ids = await sendFiles(files, current)
      return ids && api<AcceptedCode>('code/tasks', 'POST', {
        question: finding.estimate, route, reasoning, modelVersion: target.version,
        thread: null, project: destination, files: ids, check, remember, groups,
        repeat: { entry, step: finding.step, estimate: finding.estimate },
      })
    }, destination, true)
  }

  // Looks for a public study in a new chat, whose list can be repeated on.
  function searchStudies(question: string, finding: StudyFinding) {
    if (!findingOffer || !target?.version || busy || pending || calculating) return
    const { project: destination, entry } = findingOffer
    void submitCode(async () => {
      const accepted = await api<AcceptedCode>('public-datasets/search', 'POST', {
        question, route, reasoning, modelVersion: target.version, project: destination, entry,
        step: finding.step, estimate: finding.estimate,
      })
      return { ...accepted, mode: 'research', tools: ['GEO'] }
    }, destination, true)
  }

  // Finds the one table that holds every column a built-in method needs.
  async function runOneOf(files: File[], goal: string, accepted: string[]): Promise<void> {
    const serial = generation.current
    const found: File[] = []
    const partly: File[] = []
    const reasons: string[] = []
    setCalculating(true)
    try {
      for (const file of files) {
        try {
          if (await calculateForChat(await readDataset(file), goal, undefined, undefined, [], accepted)) found.push(file)
        } catch (e) {
          if (e instanceof UncoveredRequest) partly.push(file)
          reasons.push(file.name + ': ' + (e as Error).message)
        }
        if (serial !== generation.current) return
      }
    } finally {
      if (serial === generation.current) setCalculating(false)
    }
    // A table that covers part of the question shows which part it would leave out.
    const [only, ...others] = found.length ? found : partly
    if (only && !others.length) return runTable(only, undefined, undefined, accepted)
    throw Error(only
      ? 'More than one table fits this question: ' + [only, ...others].map(f => f.name).join(', ') + '. Remove the others.'
      : 'No single table answers this question by itself. ' + reasons.join(' '))
  }

  async function runTable(source: File, validation?: File, library?: LibraryRun, accepted: string[] = [], more: File[] = []): Promise<void> {
    if (busy || pending || !text.trim()) return
    const goal = library?.goal ?? text.trim()
    const destination = library?.project ?? tableDraft?.project
    const direct = chatCalculationGoal(goal)
    const canPlan = !validation && !library?.test && planningGoal(goal)
    const names = [source, validation, library?.test, ...more].filter(f => !!f)
    const code = (parts: string[] = [], reason?: string, builtIn?: () => void) => proposeCode(library?.question ?? text.trim(),
      names.map((f, i) => ({ name: f.name, size: f.size, ...(library ? { version: library.pins[i]?.id } : { file: f }) })),
      { parts, reason, builtIn, project: destination })
    const question = library?.question ?? text.trim()
    if ((tableDraft?.steps || asksForSteps(question)) && withoutSteps.current !== question && !namesRunner(goal) && !validation && proposeCode(question, names.map((f, i) =>
      ({ name: f.name, size: f.size, ...(library ? { version: library.pins[i]?.id } : { file: f }) })),
      {
        steps: true,
        project: destination,
        // Solvio's own methods stay a click away for questions they cover.
        builtIn: direct || canPlan
          ? () => {
              withoutSteps.current = question
              offerCode(undefined)
              void runTable(source, validation, library, accepted, more).catch(report)
            }
          : undefined,
      })) return
    if (methods.length && !accepted.length && withoutMethod.current !== question && codeReady(question) && !namesRunner(goal)) {
      const serial = generation.current
      const tables = await Promise.all(names.map(readColumns)).catch(() => undefined)
      if (serial !== generation.current) return
      const found = tables && suggest(question, tables, methods)
      if (found) {
        setError('')
        offerMethod({
          method: found.id, question, suggested: true, project: destination ?? project?.id,
          files: names.map((f, i) => ({ name: f.name, size: f.size, ...(library ? { version: library.pins[i]?.id } : { file: f }) })),
          another: () => {
            withoutMethod.current = question
            offerMethod(undefined)
            void runTable(source, validation, library, accepted, more).catch(report)
          },
        })
        return
      }
    }
    if (more.length) {
      // A program can read them all. A built-in method reads one.
      const fits = direct ? () => {
        offerCode(undefined)
        void runOneOf([source, ...more], goal, accepted).catch(report)
      } : undefined
      if (code([], undefined, fits)) return
      if (bytes(names) > MAX_BYTES) throw Error('Use tables of up to 50 MB in total. Save larger ones on the Files page and type @ to use them.')
      if (fits) return runOneOf([source, ...more], goal, accepted)
      throw Error('Solvio’s built-in methods read one table at a time. Remove the tables this question doesn’t need.' + codeHint)
    }
    if (asksForCode(goal) && code()) return
    if (!direct && !canPlan && !validation) return code() ? undefined : reviewTable(source)
    const serial = generation.current
    setCalculating(true)
    try {
      const table = await readDataset(source)
      const second = validation ? await readDataset(validation) : undefined
      if (serial !== generation.current) return
      function offer() {
        if (!target?.version || !table.sha256) throw Error('Choose an available model and a secure browser to plan this analysis.')
        if (library && library.pins.length !== 1) throw Error('Select a single CSV or TSV for planning.')
        const fields = planningFields(table)
        offerComputation({ goal, question: library?.question ?? text.trim(), source, table, fields,
          uncovered: uncoveredForPlanner(goal, table, fields),
          pins: library?.pins, project: destination ?? project?.id })
      }
      // Say why the built-in methods stopped, and offer to write code instead.
      const instead = (e: unknown) => {
        if (e instanceof UncoveredRequest || serial !== generation.current) throw e
        if (!code([], e instanceof Error ? e.message : undefined))
          throw codeHint && e instanceof Error ? Error(e.message + codeHint) : e
      }
      if (canPlan && (!direct || asksPlanner(goal))) {
        try { return offer() } catch (e) { return instead(e) }
      }
      const grouped = library?.pins.length === 1 && codedGroupGoal(table, goal)
      const third = library?.test ? await readDataset(library.test) : undefined
      let result: ChartSnapshot | undefined
      try {
        result = grouped
          ? await runLibrarySteps(table, grouped)
          : await calculateForChat(
              table, goal, second, third,
              turns.map(t => t.attachment?.dictionaryReview),
              accepted,
            )
      } catch (e) { return instead(e) }
      if (serial !== generation.current) return
      if (!result) {
        if (canPlan) return offer()
        if (code()) return
        const labels = table.columns.slice(0, 12).join(', ')
        throw Error('I couldn’t safely match the full request. Name the columns or use Review settings. Available columns include ' + labels + '.' + codeHint)
      }
      if (library) {
        if (!result.run) throw Error('Use a secure browser context to verify library files.')
        result.run.files = library.pins
      }
      await persistResult(result, library?.question ?? text.trim(), '', undefined, undefined, undefined, destination)
      if (serial !== generation.current) return
      localInput.current = result.run && !library ? { hash: result.run.input, file: source, validation, direct: true } : undefined
      setTableDraft(undefined)
      setPartial(undefined)
    } catch (e) {
      if (!(e instanceof UncoveredRequest)) throw e
      if (serial === generation.current)
        setPartial({ question: text.trim(), label: e.label, parts: e.parts, input: { source, validation, library } })
    } finally {
      if (serial === generation.current) setCalculating(false)
    }
  }

  // Whether an attached table waits in the message box for a question.
  const draftsTable = (choosing = false) =>
    !matchedSkill && (choosing ? typeof choosingData !== 'object' : !choosingData) &&
    !browsing && !planning && !file && !!target && !!(ws.name || ws.guests) &&
    (!text.trim() || !!chatCalculationGoal(text) || !!planningGoal(text) ||
      (codeReady(text) && (hint?.kind !== 'table' || (asksForSteps(text) && !hint.evidence))))

  const severalTables = !!codeWorker && !!target?.version

  // One question can use several tables. Other files are read one at a time.
  function attachSeveral(files: File[]) {
    if (files.every(f => isTable(f.name)) && draftsTable()) void attachTables(files)
    else report('Choose one file, or several CSV, TSV or Excel tables for one question.')
  }

  async function attachTables(files: File[]) {
    const before = tableDraft
    const serial = generation.current
    const limit = severalTables ? MAX_TABLES : needsValidationFile(text) ? 2 : 1
    setError('')
    const waiting: TableDraft = { ...before, opening: files.map(f => f.name).join(', ') }
    setTableDraft(waiting)
    try {
      const next = addTables(before ?? {}, await openTables(files), limit)
      if (serial !== generation.current) return void setTableDraft(d => d === waiting ? before : d)
      setTableDraft(next)
      focus()
      return next
    } catch (e) {
      setTableDraft(d => d === waiting ? before : d)
      if (serial === generation.current) report(e)
    }
  }

  async function chooseSheet(file: File, use: (sheet: File) => void) {
    const serial = generation.current
    setError('')
    try {
      const { tables } = await openTables([file])
      if (serial !== generation.current) return
      if (tables.length === 1) use(tables[0])
      else setSheets({ name: file.name, tables, use })
    } catch (e) {
      if (serial === generation.current) report(e)
    }
  }

  function startData(
    source?: File,
    sample = false,
    restored?: Restored,
    publicSession?: PublicSession,
    tableSkill?: TableSkill,
    task?: { columnPlan?: 'workflow' | 'browser'; evidence?: boolean },
  ) {
    setDragging(false)
    if (tableBlocked || (browsing && !tableSkill))
      return report('Finish the current request or remove the active file before opening a table.')
    if (!source) {
      setChoosingData(true)
      return
    }
    if (isWorkbook(source.name)) {
      // A question in chat can use every sheet. Other tasks read one table.
      if (!sample && !restored && !publicSession && !tableSkill && !task && draftsTable(true)) {
        setChoosingData(false)
        void attachTables([source])
      } else void chooseSheet(source, sheet => startData(sheet, sample, restored, publicSession, tableSkill, task))
      return
    }
    if (!task && !sample && !restored && !publicSession && !tableSkill && isTable(source.name) && draftsTable()) {
      setError('')
      setTableDraft({ tables: [source] })
      focus()
      return
    }
    if (
      !task &&
      !sample &&
      !restored &&
      !publicSession &&
      !tableSkill &&
      !choosingData &&
      suggestion?.table &&
      hint?.kind === 'table' &&
      /\.(csv|tsv)(\.gz)?$/i.test(source.name)
    ) {
      setError('')
      // The researcher has already supplied the goal and table. Go straight
      // to the local method review, keeping separate plans for linked searches.
      if ((hint.id === 'plan_browser' || hint.id === 'plan_workflow') && !hint.evidence && !source.name.endsWith('.gz'))
        task = { columnPlan: hint.id === 'plan_browser' ? 'browser' : 'workflow' }
      else {
        setPlanning({ initial: hint, source })
        return
      }
    }
    if (typeof choosingData === 'object') {
      if (!/\.(csv|tsv)$/i.test(source.name))
        return report('Choose a CSV or TSV table for this investigation.')
      setDataset({
        file: source,
        initial: text,
        sample,
        investigation: choosingData,
      })
      setChoosingData(false)
      setText('')
      setError('')
      return
    }
    if (fastaFile(source.name)) {
      if (file || tableSkill)
        return report('Remove the current attachment or skill before inspecting FASTA.')
      setChoosingData(false)
      setFasta(source)
      setError('')
      return
    }
    if (isAnnData(source)) {
      const issue = fileIssue(source, ws.anndataPilot)
      if (issue) {
        setChoosingData(false)
        return report(issue)
      }
    } else if (/\.(csv|tsv)\.gz$/i.test(source.name)) {
      if ((tableSkill ?? matchedSkill) && (tableSkill ?? matchedSkill) !== 'association')
        return report('Gzip input is available for GWAS tables only.')
      tableSkill = 'association'
    } else if (!/\.(csv|tsv)$/i.test(source.name))
      return report('Choose a CSV, TSV or Excel file to analyze. Use the plus button for documents.')
    setChoosingData(false)
    setError('')
    const routed =
      tableSkill ??
      (!sample && !restored && !publicSession && matchedSkill !== 'compare_studies'
        ? matchedSkill
        : undefined)
    if (browsing) setInventoryQuery(undefined)
    const evidenceGoal = task?.evidence && !sample ? text.trim() : undefined
    setDataset({
      file: source,
      initial: evidenceGoal ? analysisGoal(evidenceGoal) : text,
      sample,
      restored,
      publicSession,
      tableSkill: task?.columnPlan ? undefined : routed,
      columnPlan: task?.columnPlan,
      evidenceGoal,
    })
    setText('')
  }
  async function useText(question: string) {
    if (!dataset) return
    const serial = generation.current
    try {
      const value = await readDocument(dataset.file)
      if (serial !== generation.current) return
      selectResult(undefined)
      setFile(value)
      setText(question)
      setDataset(undefined)
      focus()
    } catch (e) {
      report(e)
    }
  }
  const contextLabel = memory
    ? 'fresh' in memory
      ? 'Starting fresh'
      : 'Reviewed brief ready'
    : info.active && requestMode === 'chat'
      ? 'Brief active'
      : info.total > 5
        ? 'Limited history'
        : 'Context'
  const historyLabel =
    !selection && (info.total || memory || file || limit)
      ? contextLabel +
        (requestMode === 'chat' && limit
          ? ' · ~' +
            need.toLocaleString() +
            ' / ' +
            limit.toLocaleString() +
            ' tokens incl. reply' +
            (warning ? ' · Review limit' : '')
          : requestMode === 'chat'
            ? ' · ~' + (estimate.base + estimate.prior).toLocaleString() + ' input tokens'
            : '')
      : undefined
  const computeCode = computeOffer && !computeOffer.second && codeReady(computeOffer.question)
    ? () => {
        const { question, source, pins, uncovered, project: destination } = computeOffer
        proposeCode(question, [{ name: source.name, size: source.size, ...(pins ? { version: pins[0].id } : { file: source }) }],
          { parts: uncovered, project: destination })
      }
    : undefined
  // Do not route a first message with placeholder permissions or an empty transcript.
  const composer = startup === 'loading' ? (
    <p role="status">Opening workspace…</p>
  ) : startup === 'failed' ? (
    <p role="alert">
      Couldn’t open this workspace.{' '}
      <button className="link" onClick={() => location.reload()}>Retry</button>
    </p>
  ) : methodOffer && target && codeWorker ? (
    <MethodOffer
      key={methodOffer.method + methodOffer.question}
      offer={methodOffer}
      methods={methods}
      worker={codeWorker}
      refresh={checkWorkers}
      busy={calculating}
      status={computeStatus}
      read={readFile}
      run={runMethod}
      write={methodOffer.another}
      cancel={() => { offerMethod(undefined); setError(''); focus() }}
    />
  ) : saveOffer && target && codeWorker ? (
    <MethodSave
      key={saveOffer.turn}
      offer={saveOffer}
      model={target}
      lab={!!ws.lab}
      busy={calculating}
      save={saveMethod}
      cancel={() => { offerSave(undefined); setError(''); focus() }}
    />
  ) : codeOffer && target && codeWorker ? (
    <CodeOffer
      key={(codeOffer.parent?.id ?? '') + codeOffer.question}
      offer={codeOffer}
      study={studyOf(codeOffer)}
      reasoning={reasoning}
      model={target}
      models={ws.models.filter(m => m.version)}
      worker={codeWorker}
      refresh={checkWorkers}
      searches={taskSearches(ws.tools)}
      busy={calculating}
      status={computeStatus}
      run={(question, options) => void runCode(question, options)}
      renew={files => offerCode({ ...codeOffer, files })}
      cancel={() => { offerCode(undefined); setError(''); focus() }}
    />
  ) : findingOffer?.search && target ? (
    <FindStudy
      key={findingOffer.entry + 'search'}
      offer={findingOffer}
      model={target}
      busy={calculating}
      run={searchStudies}
      own={() => offerFinding({ ...findingOffer, search: false })}
      cancel={() => { offerFinding(undefined); setError('') }}
    />
  ) : findingOffer && target && codeWorker ? (
    <RepeatFinding
      key={findingOffer.entry + (findingOffer.study ?? '')}
      offer={findingOffer}
      model={target}
      reasoning={reasoning}
      publicData={!!ws.publicDatasets}
      search={ws.publicDatasets && ws.tools.some(t => t.name === 'GEO')
        ? chosen => offerFinding({ ...findingOffer, search: true, chosen }) : undefined}
      worker={codeWorker}
      refresh={checkWorkers}
      busy={calculating}
      status={computeStatus}
      run={runFinding}
      cancel={() => { offerFinding(undefined); setError('') }}
    />
  ) : repeatOffer && target && codeWorker ? (
    <ReproduceOffer
      key={repeatOffer.turn}
      offer={repeatOffer}
      worker={codeWorker}
      refresh={checkWorkers}
      busy={calculating}
      status={computeStatus}
      run={files => runAgain(repeatOffer.turn, repeatOffer.question, files)}
      cancel={() => { offerRepeat(undefined); setError(''); focus() }}
    />
  ) : partial && partial.question === text.trim() && target ? (
    <div className="task-plan" role="region" aria-label="Part of this question is not covered">
      <strong>Part of this question isn’t covered</strong>
      <p>{partial.question}</p>
      <p role="alert">Not covered: {quoted(partial.parts)}</p>
      <p>The closest analysis here is {partial.label}. It uses every row with the needed values and leaves that part of your question out. Nothing has been calculated.</p>
      {calculating ? <p role="status">{computeStatus || 'Calculating…'}</p> : <div className="task-actions">
        {codeReady(partial.question) && <button className="primary" disabled={busy || !!pending} onClick={codeForPartial}>
          Write code for the full question
        </button>}
        <button className={codeReady(partial.question) ? 'subtle' : 'primary'} disabled={busy || !!pending} onClick={() => {
          setError('')
          const { input, parts, selection } = partial
          void (input ? runTable(input.source, input.validation, input.library, parts) : runComputation({ parts, selection })).catch(report)
        }}>Run this analysis instead</button>
        {codeHint && <button className="link" onClick={() => void switchCode(true)}>Turn on generated code</button>}
        <button className="link" onClick={() => { setPartial(undefined); offerComputation(undefined); setError(''); focus() }}>Edit question</button>
      </div>}
    </div>
  ) : computeOffer && computeOffer.question === text.trim() && target ? (
    <div className="task-plan" role="region" aria-label="Plan statistical analysis">
      <strong>{computeOffer.second ? 'Compare two independent cohorts' : 'Choose and check a statistical analysis'}</strong>
      <p>{computeOffer.second ? computeOffer.question : computeOffer.goal}</p>
      {computeOffer.second ? <p>Use {target.model} to match the outcome, predictor and any named adjustments across both files. The model receives the question with file references removed and the shared column names and types below. Check that units, coding and populations are comparable. {cohortGoal(computeOffer.goal)?.startsWith('adjusted') ? 'For continuous exposures, the first file trains the curve and the second tests it. Use a fresh second population. The browser also checks interactions and missing adjustments. Check that baseline measures precede exposure. Shared R verification requires separate approval.' : 'Any shared R and Python run requires a separate review.'}</p> :
      <p>Use {target.model} to select a comparison or regression for independent observations. The model receives this question and the column names and types below. A second call may receive the question, model family and diagnostic flags to choose a follow-up.</p>}
      {computeOffer.reused && <p role="status">The second file already appears in this chat. The comparison is exploratory. Choose an unused population for independent validation.</p>}
      {computeOffer.uncovered.length > 0 && <p role="alert">Not covered: {quoted(computeOffer.uncovered)}. This plan can choose group comparisons, line and curve fits, or linear and logistic regression. The result will say what it left out.</p>}
      <details>
        <summary>{computeOffer.fields.length} eligible columns · Review names and types</summary>
        <ul>{computeOffer.fields.map(c => <li key={c.id}>{c.label} · {c.kind}</li>)}</ul>
      </details>
      <p>Calculations run here. The model receives no rows. Chat saves the question, settings, figures and results.</p>
      {calculating ? <p role="status">{computeStatus}</p> : <div className="task-actions">
        {computeCode && computeOffer.uncovered.length > 0 && <button className="primary" disabled={busy || !!pending} onClick={computeCode}>Write code for the full question</button>}
        <button className={computeCode && computeOffer.uncovered.length ? 'subtle' : 'primary'} disabled={busy || !!pending} onClick={() => runComputation()}>{computeOffer.uncovered.length ? 'Plan the closest analysis' : 'Plan and analyze in chat'}</button>
        {computeCode && !computeOffer.uncovered.length && <button className="link" disabled={busy || !!pending} onClick={computeCode}>Write code instead</button>}
        <button className="link" onClick={() => { offerComputation(undefined); setError(''); focus() }}>Edit question</button>
      </div>}
    </div>
  ) : calculating && workflowCheck ? (
    <p role="status">
      {exportProgress || 'Checking the workflow with Python in this tab before saving…'}{' '}
      <button type="button" className="link" onClick={() => workflowCheck.abort()}>Stop Python check</button>
    </p>
  ) : calculating && !tableDraft ? (
    <p role="status">Verifying the original result and calculating…</p>
  ) : columnReview && columnReview.question === text.trim() ? (
    <WorkflowColumns
      question={columnReview.question}
      missing={columnReview.missing}
      cancel={() => { setColumnReview(undefined); focus() }}
      apply={async aliases => {
        const serial = generation.current
        setColumnReview(undefined)
        setCalculating(true)
        try {
          await runLibrary(columnReview.goal, columnReview.inputs, undefined, undefined, aliases)
        } catch (e) {
          if (serial === generation.current) report(e)
        } finally {
          if (serial === generation.current) setCalculating(false)
        }
      }}
    />
  ) : tableDraft ? (
    <TableComposer
      draft={tableDraft}
      change={setTableDraft}
      text={text}
      edit={setText}
      input={input}
      attach={attachTables}
      run={(source, validation, more) => runTable(source, validation, undefined, [], more)}
      code={codeReady(text)}
      several={severalTables}
      busy={busy}
      review={() => reviewTable(tableDraft.tables?.[0])}
      close={() => {
        setTableDraft(undefined)
        setError('')
        focus()
      }}
    />
  ) : fasta ? (
    <FastaPreview
      file={fasta}
      close={() => setFasta(undefined)}
      attach={(summary) => {
        setFasta(undefined)
        setFile(fastaSummary(summary))
        if (!text.trim())
          setText('Summarize this FASTA inventory and explain any limitations of these counts.')
        requestAnimationFrame(() => input.current?.focus())
      }}
    />
  ) : (
    <>
      {project && !hasResult && !memory && (
        <ContextBar
          key={project.id}
          project={project}
          selection={selection}
          linkRecovered={
            thread && ws.name && !file && !selection && !busy && !pending
              ? async (ref, title) => {
                  await persistResult(ref, title, text)
                  setContextOpen(false)
                }
              : undefined
          }
          show={contextOpen}
          setShow={setContextOpen}
          apply={chooseContext}
          open={thread ? () => openProject(project.id) : undefined}
          busy={busy}
        />
      )}
      {!busy && reviewMode && target && (
        <ReviewerPicker models={ws.models} answer={target} choice={reviewer} change={setReviewer} />
      )}
      {studyWatch.panel}
      {updates.panel}
      <Composer
        library={ws.name && !ws.guest ? {
          session: JSON.stringify([ws.name, ws.lab?.id, project?.id, thread, turns.length]),
          project, projects: ws.projects, fresh: !project && !thread, lab: ws.lab?.name,
          storageRunner: !!ws.anndataPilot, labInvestigations: ws.labInvestigations,
          programs: !!codeWorker && !!target?.version,
          localFollowup: !!studyWatch.inspect || (storedEdit?.action.kind==='prepare' && !!storedEdit.action.guide) || storedEdit?.action.kind==='studyUpdate',
          versionSaved: updates.versionSaved,
          preview: previewSource(latest, project?.id),
          schemaRoute: target ? { route, model: target.model, provider: target.provider, modelVersion: target.version, reasoning } : undefined,
          saveStudy: async (snapshot, question, destination) => {
            if (blockTable) throw Error('Finish the active task or clear attached context first.')
            await persistResult(snapshot, question, '', undefined, undefined, undefined, destination)
          },
          run: (goal, entries, inspect, model, resolved) => runLibrary(goal, entries, inspect, model, undefined, resolved),
          code: codeForLibrary,
          pictures: (question, entries) => askPictures(question, picturesFor(question, entries, keptPictures)),
          papers: (question, entries) => askPapers(question, papersFor(question, entries, keptPapers)),
          openPage: () => openFiles(),
        } : undefined}
        papers={target && {
          kept: keptPapers,
          model: target.model,
          leave: () => {
            leavePapers(lastResult?.id ?? '')
            focus()
          },
          ask: askPapers,
        }}
        pictures={target && {
          kept: keptPictures,
          model: target,
          models: ws.models,
          seeing,
          blocked: picturesBlocked,
          choose: (id: string) => {
            changeMemory(undefined)
            setRoute(id)
            setReasoning('default')
            focus()
          },
          leave: () => {
            leavePictures(lastResult?.id ?? '')
            focus()
          },
          ask: askPictures,
        }}
        suggestion={storedEdit || pipelineFollowup || workflowExport || compareRuns || workflowChange ? undefined : suggestion}
        plan={
          canPlan
            ? () => {
                setText(text.trim().replace(/^\/plan\b\s*/i, ''))
                setError('')
                setPlanning({})
              }
            : undefined
        }
        chooseResult={
          canChooseResult
            ? () => {
                setResultList({ query: '' })
                document.querySelector<HTMLInputElement>('#thread-results input')?.select()
              }
            : undefined
        }
        localAction={
          (studyWatch.inspect ? 'Check study release files' : undefined) ??
          (pipelineFollowup ? 'Plan R and Python follow-ups on the saved file version' : undefined) ??
          (workflowExport === 'zip' ? 'Recheck and download ZIP · Includes labels and group summaries' :
            workflowExport ? 'Download ' + (workflowExport === 'r' ? 'R' : 'Python') + ' script for this workflow' : undefined) ??
          (compareRuns?.action === 'verify' ? 'Verify both files and differences with Python' :
            compareRuns ? 'Replay and compare the last two workflows' + (checkComparison ? ' · Verify with Python' : '') : undefined) ??
          (workflowChange ? 'error' in workflowChange ? 'Check workflow instructions' :
            (verifyChange ? 'Recalculate and verify with Python' : 'Recalculate workflow') +
            ' · Original library file v' + editPin?.number : undefined) ??
          (tryAlternative ? planOnly ? 'Propose checks · No file access' : 'Reproduce and compare analyses · Original data' : undefined) ??
          (compareMethods ? localMethods ? 'Check robustness · No model call' : 'Check robustness with PubMed' : undefined) ??
          compareEstimate?.label ??
          (investigateChecks ? 'Compare explanations with PubMed' : undefined) ??
          (changingLock ? 'Check locked settings' : undefined) ??
          (runFollowup ? 'Test registered explanations' : undefined) ??
          (runLocked ? 'Run locked test' : undefined) ??
          (applyReview ? 'Validate harmonized copies' : undefined) ??
          storedEdit?.action.label ??
          (wantsReport
            ? compareCohorts ? 'Compare saved cohorts' : 'Preview report from saved results'
            : undefined) ??
          pipelineHint ??
          (recall
            ? 'choices' in recall
              ? 'Choose a saved result'
              : (recall.source.figure ? 'Show ' : 'Restore ') +
                plotNames[recall.kind] +
                (recall.index !== undefined && recall.source.figure?.kind === 'volcano'
                  ? ' · ' + recall.source.figure.genes[recall.index].name
                  : recall.index !== undefined && recall.source.figure?.kind === 'association'
                    ? ' · ' + recall.source.figure.variants[recall.index].name
                    : recall.index !== undefined && recall.source.figure?.kind === 'proteomics'
                      ? ' · ' + recall.source.figure.proteins[recall.index].name
                      : '')
            : undefined)
        }
        revision={
          !pipelineHint && !recall && (savedRun || proposal) && attached?.attachment?.chart
            ? {
                title: attached.attachment.chart.title,
                example: savedRun?.settings.kind === 'workflow' && savedRun.settings.screen
                  ? (ws.bootstrapPilot || (ws.labCompute && ws.lab?.role !== 'reader')) ? 'Run follow-up models in R and Python' : 'Export this workflow as a ZIP'
                  : savedRun ? exampleRevision(savedRun.settings) : '',
                restart: missingSettings
                  ? () => {
                      clearSelection()
                      setText('/expression ')
                      focus()
                    }
                  : undefined,
                request: proposal,
                preview: directInput ? () => reviewChange(revisionKey) : undefined,
                skip: () => skipChange(revisionKey),
              }
            : undefined
        }
        browsePipelines={
          !pending && !busy
            ? (query) => {
                setText('')
                setInventoryQuery(query)
              }
            : undefined
        }
        measurement={canMeasure ? openMeasurement : undefined}
        previewPipeline={
          !busy && !pending
            ? () => {
                setText('')
                setInventoryQuery(null)
              }
            : undefined
        }
        guide={codeWorker && editable ? research
          ? planOf(research)?.repeat ? undefined : {
              label: 'Guide the next step',
              placeholder: 'Guide the next step, for example: look at women separately',
              send: note => actOnTask(research.id, { action: 'note', text: note }),
            }
          : openQuestion && !busy
            ? {
                label: 'Answer Solvio’s question',
                placeholder: 'Your answer',
                send: answer => actOnTask(openQuestion.id, { action: 'continue', text: answer }),
                skip: () => askElsewhere(openQuestion.id),
              }
            : undefined : undefined}
        openSkills={() => show('skills')}
        skill={keptPictures || pipelineFollowup || workflowExport || compareRuns || workflowChange ? undefined : matchedSkill}
        shortcuts={allowSkill}
        allowInvestigation={allowInvestigation}
        autoQuestion={!pipelineFollowup && !workflowExport && !compareRuns && !workflowChange && !!autoQuestion}
        inventoryPreview={keptPictures ? undefined : linkPreview ? { ...linkPreview, review: true } : inventoryPreview}
        chooseProject={project && !hasResult && !memory ? () => setContextOpen(true) : undefined}
        historyLabel={historyLabel}
        warning={warning && requestMode === 'chat'}
        inspect={(compact) => show(compact ? 'compact' : 'context')}
        projectSelection={!!selection}
        regular={() => setSkipDataset(text)}
        chooseStudies={() => {
          setStartSkill('compare_studies')
          show('skills')
        }}
        trySkill={(skill) => startData(skillExample(skill), true, undefined, undefined, skill)}
        anndataPilot={ws.anndataPilot}
        code={ws.generatedCode ? {
          enabled: ws.generatedCode.enabled,
          workers: ws.generatedCode.workers,
          change: on => void switchCode(on),
          refresh: checkWorkers,
        } : undefined}
        wholePapers={ws.wholePapers?.enabled === undefined ? undefined : {
          enabled: ws.wholePapers.enabled,
          limit: ws.wholePapers.limit,
          change: on => void switchPapers(on),
        }}
        manageWorkers={ws.canManageWorkers ? () => show('workers') : undefined}
        researchTable={codeWorker && target?.version ? () => {
          if (tableBlocked)
            return report('Finish the current request or remove the active file before opening a table.')
          setError('')
          setTableDraft({ steps: true, submitted: text.trim() })
          focus()
        } : undefined}
        methods={codeWorker && { count: methods.length, waiting: waitingMethods.length, open: () => showMethod() }}
        bootstrapPilot={ws.bootstrapPilot}
        startData={startData}
        attachTables={attachSeveral}
        dismissDataset={!workflowChange && intent ? () => setSkipDataset(text) : undefined}
        plotHint={
          followup
            ? !base
              ? 'Waiting for the selected plot or draft'
              : (followup.action === 'rerun'
                  ? 'Reuse the selected program'
                  : 'Send the selected program for revision') +
                (base.count ? ' · ' + base.count + ' points · Seed ' + base.seed : ' · Draft') +
                (followup.change ? ' · Include “' + followup.change.question + '”' : '')
            : undefined
        }
        dismissScatter={!workflowChange && scatter ? () => setSkipScatter(true) : undefined}
        privateMode={
          hasResult || memory || (file && automatic) || (info.active && automatic)
            ? 'No public search'
            : pipelineHint
              ? 'Workflow review'
              : matchedSkill
                ? 'Skill review'
                : intent
                  ? 'Public data'
                  : scatter
                    ? '3D Python pilot'
                    : selection
                      ? 'No public search'
                      : undefined
        }
        setText={(next) => {
          setText(next)
          skipChange(undefined)
          setSkipDataset('')
          if (!next.trim()) {
            setSkipScatter(false)
            if (planFrom && mode === 'investigation') {
              setPlanFrom(undefined)
              setDiscovery(undefined)
              setInitialTerms(undefined)
              setMode('research')
            }
          }
        }}
        setFile={(next) => {
          selectResult(undefined)
          setFile(next)
        }}
        {...{ input, text, mode, file, busy, send, report }}
        setMode={(next) => {
          setSources([])
          setMode(next)
        }}
        investigation={!trials && investigation === 'trial' ? 'compare' : investigation}
        setInvestigation={setInvestigation}
        discovery={investigationLimits}
        initialTerms={initialTerms}
        setInitialTerms={setInitialTerms}
        continuing={!!planFrom}
        startNewReport={parent ? () => setStartFresh(true) : undefined}
        setDiscovery={(value) => {
          setFixedPlan(!value)
          if (!value) {
            setPlanFrom(undefined)
            setInitialTerms(undefined)
          }
          setDiscovery(value)
        }}
        studyTemplate={studyTemplate}
        setStudyTemplate={setStudyTemplate}
        publicationScreen={publicationScreen}
        setPublicationScreen={setPublicationScreen}
        reviewSearch={reviewSearch}
        setReviewSearch={setReviewSearch}
        stoppingPipeline={
          active?.plan.pipelineReview?.action === 'runMean' ||
          active?.plan.pipelineReview?.action === 'launch' ||
          active?.plan.pipelineReview?.action === 'execute'
        }
        stop={stop}
        tools={ws.tools}
        selectedSources={sources}
        toggleWeb={() =>
          sources.includes(WEB) ? setSources(withoutWeb(chosenSources)) : addDiscovery(true)
        }
        chooseSources={() => show('sources')}
      />
    </>
  )
  const home = !thread && !turns.length
  const [resultDock, setResultDock] = useState<HTMLDivElement | null>(null)
  function closeAnalysis() {
    if (!dataset) return
    setText(dataset.evidenceGoal ?? dataset.initial)
    setDataset(undefined)
    focus()
  }
  const anndata = dataset && isAnnData(dataset.file)
  const tableView = dataset && (
    <ResultBridge.Provider value={saveResult}>
      {anndata ? (
        <AnnDataDestination.Provider
          value={
            ws.name && !ws.guest && !ws.lab && editable
              ? { ws, current: project?.id, created: updateProject }
              : undefined
          }
        >
          <AnnDataChat
            model={target}
            reasoning={reasoning}
            file={dataset.file}
            initial={dataset.initial}
            exit={closeAnalysis}
          />
        </AnnDataDestination.Provider>
      ) : (
        <DatasetChat
          key={dataset.projectWorkflow?.base.item.id}
          {...dataset}
          linkEvidence={
            target && pubmed && ws.searchPolicy && !dataset.sample && !dataset.evidenceGoal &&
            !dataset.restored && !dataset.reopened && !dataset.fromChat &&
            !dataset.publicSession && !dataset.investigation && !dataset.columnPlan &&
            !dataset.projectWorkflow && !dataset.projectSkill && !dataset.tableSkill
              ? (goal) => setDataset({ ...dataset, evidenceGoal: goal })
              : undefined
          }
          planMeasurement={
            canPlanMeasurement &&
            !dataset.fromChat &&
            !dataset.reopened &&
            !dataset.projectWorkflow &&
            !dataset.projectSkill &&
            !dataset.publicSession &&
            !dataset.restored &&
            !dataset.tableSkill
              ? (table, question) => {
                  setDataset(undefined)
                  setMeasuring({
                    analysis: measurementIntent(question) ?? 'paired',
                    table,
                    question,
                  })
                }
              : undefined
          }
          saveOptions={
            ws.name && editable
              ? {
                  ws,
                  current: project?.id,
                  created: updateProject,
                  reuseTable: (file, projectWorkflow) =>
                    setDataset({ file, projectWorkflow, initial: '', sample: false }),
                }
              : undefined
          }
          bootstrapPilot={ws.bootstrapPilot}
          visitPilot={ws.visitPilot}
          model={target}
          reasoning={reasoning}
          exit={closeAnalysis}
          attachText={
            dataset.sample || dataset.evidenceGoal || dataset.investigation ? undefined : useText
          }
        />
      )}
    </ResultBridge.Provider>
  )
  const revising =
    reviewing === revisionKey &&
    !!proposal &&
    'settings' in proposal &&
    !!attached?.attachment?.chart &&
    !busy &&
    !pending &&
    !dataset
  const browsing = inventoryQuery !== undefined
  const workingInChat =
    !!fileTask ||
    workflowName !== undefined ||
    (planning && !!target && !!ws.searchPolicy) ||
    !!measuring ||
    browsing ||
    !!dataset ||
    !!restoring ||
    !!choosingData ||
    revising
  const showResults = !!saved.length && !tableDraft && !workingInChat && !busy && !pending
  useEffect(() => {
    if (!showResults) setResultList(undefined)
  }, [showResults])
  const tableBlocked =
    !!fileTask ||
    workflowName !== undefined ||
    !!fasta ||
    !!measuring ||
    !!dataset ||
    !!restoring ||
    revising ||
    busy ||
    !!pending ||
    (!!file && !file.chart) ||
    !!selection ||
    !!memory
  const blockTable = tableBlocked || browsing || !!planning
  const cohortInvestigation: import('./expressionDiscussion').DiscussionAction | undefined =
    planReady && thread && target && pubmed && ws.searchPolicy
      ? {
          service: pubmed,
          model: target.model,
          submit: (cohort, initialTerms) =>
            queueRelated('chat', {
              thread,
              project: project?.id,
              route,
              reasoning,
              question: 'Interpret the cross-cohort expression findings in ' + initialTerms[1] +
                '. Investigate disagreements using published evidence and draft Results and Discussion with limitations.',
              mode: 'investigation',
              orchestrated: true,
              searchPolicy: ws.searchPolicy,
              discovery: {
                priority: 'conflicts',
                limit: Math.max(2, cohort.topics.length),
                ...(cohort.topics.length > 1 && !reviewSearch ? {
                  pathwayFollowup: true,
                  ...(pubmed === 'NCBI' && ws.tools.some(t => t.name === 'PubMed Central' && !t.reviewRequired)
                    ? {pathwayFullText: true} : {}),
                } : {}),
                review: reviewSearch,
              },
              initialTerms,
              findingRef: {turn: cohort.inputs[0].turn, index: 0, version: target.version, pathway: true, cohort},
            }).then(sent => {
              if (sent) clearSelection()
              return sent
            }),
        }
      : undefined
  function reportOptions(turn: Turn) {
    const origin = reportOrigins.get(turn.id)
    const ready = origin && !blockTable && !choosingData
    const regression = turn.plan.reconciliation?.length && turn.plan.findingRef?.kind === 'quantitative'
      ? reportChoices.find(r => r.turn.id === turn.plan.findingRef?.turn)?.source : undefined
    return {
      rerun: regression?.run ? {
        saved: regression, latest: latest?.id === turn.id,
        validation: localInput.current?.hash === regression.run.input ? localInput.current.validation : undefined,
        file: localInput.current?.hash === regression.run.input ? localInput.current.file : undefined,
      } : undefined,
      choices: origin ? reportChoices : [],
      investigate: cohortInvestigation,
      preview:
        !origin && !blockTable && turn.plan.savedAnalysis && reportChoices.some((r) => r.turn.id === turn.id)
          ? () => previewReport('Preview a report for this saved result', [turn.id])
          : undefined,
      analyze: ready ? () => startData() : undefined,
      plan: ready ? () => setChoosingData({ id: origin.id, question: origin.question }) : undefined,
      destination: turn.plan.savedAnalysis ? origin?.id : undefined,
    }
  }
  const draftStart = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!workingInChat) return
    atEnd.current = false
    draftStart.current?.scrollIntoView({ block: 'start' })
  }, [dataset, restore, choosingData, measuring, workingInChat, inventoryQuery, fileTask])

  return (
    <div className={'app' + (collapsed ? ' collapsed' : '') + (mobile ? ' mobile-open' : '')}>
      <input type="file" hidden ref={refitPicker} accept={tableTypes} aria-label="Original data for alternative analysis"
        onChange={e=>{
          const chosen=e.currentTarget.files?.[0], request=requestedRefit.current
          e.currentTarget.value=''
          requestedRefit.current=undefined
          if(chosen&&request&&generation.current===request.serial)
            void runAlternative(turns.find(t=>t.id===request.id),request.question,chosen)
        }}/>
      {mobile && (
        <button
          className="scrim"
          aria-label="Dismiss navigation"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className="sidebar" aria-label="Workspace navigation">
        <div className="brand-row">
          <button className="brand" onClick={newChat}>
            <Brand brand={ws.branding} night={appearance.night} />
          </button>
          <button
            className="icon desktop"
            title="Collapse sidebar"
            onClick={() => setCollapsed(true)}
          >
            <PanelLeft />
          </button>
          <button className="icon mobile" title="Close sidebar" onClick={() => setMobile(false)}>
            <X />
          </button>
        </div>
        {ws.name && <WorkspaceButton ws={ws} open={() => show('labs')} />}
        <button className="new" onClick={newChat}>
          <Plus size={20} />
          New chat<kbd>⇧ ⌘ O</kbd>
        </button>
        <nav>
          <button onClick={() => show('search')}>
            <Search />
            Search chats<kbd>⌘ K</kbd>
          </button>
          <button aria-current={showFiles ? 'page' : undefined} onClick={() => openFiles()}>
            <FolderOpen />
            Files
            <UploadBadge />
          </button>
          <button onClick={() => show('runs')}>
            <Activity />
            Research activity
            {openCount > 0 && (
              <small
                className="run-count"
                aria-label={openCount === 1 ? '1 open run' : openCount + ' open runs'}
              >
                {openCount}
              </small>
            )}
          </button>
          <button onClick={() => show('library')}>
            <Bookmark />
            Saved sources
            {ws.bookmarks.length > 0 && <small>{ws.bookmarks.length}</small>}
          </button>
          <button onClick={() => show('prompts')}>
            <BookOpenText />
            Prompt library
          </button>
        </nav>
        <div className="history">
          <div className="project-list">
            <h3>{ws.lab ? 'Lab projects' : 'Projects'}</h3>
            {editable && (
              <div className="thread">
                <button onClick={() => show(ws.guests || ws.name ? 'createProject' : 'account')}>
                  <FolderPlus size={16} />
                  New project
                </button>
              </div>
            )}
            {ws.projects.map((p) => (
              <div key={p.id} className={'thread ' + (project?.id === p.id && !showFiles ? 'current' : '')}>
                <button title={p.title} onClick={() => openProject(p.id)}>
                  <Folder size={16} />
                  <span>{p.title}</span>
                </button>
              </div>
            ))}
          </div>
          <h3>{ws.lab ? 'My lab chats' : 'Recent chats'}</h3>
          {!ws.threads.length && (
            <div className="empty">
              <History size={17} />
              <span>Your chats will appear here</span>
            </div>
          )}
          {ws.threads.map((t) => (
            <div className={'thread ' + (t.id === thread && !showFiles ? 'current' : '')} key={t.id}>
              <button
                title={t.title}
                onClick={() => (showFiles && t.id === thread ? closeFiles() : loadChat(t.id))}
              >
                {t.awaiting ? (
                  <ClipboardCheck size={16} aria-label="Awaiting review" color="var(--accent)" />
                ) : t.running ? (
                  <Activity size={15} color="var(--accent)" aria-label="Run in progress" />
                ) : (
                  <MessageSquare size={15} />
                )}
                <span>{t.title}</span>
              </button>
              <button
                className="icon"
                title="Manage chat"
                onClick={() => {
                  setEditing(t)
                  show('edit')
                }}
              >
                <Ellipsis />
              </button>
            </div>
          ))}
        </div>
        <button
          className="appearance-link"
          aria-label="Appearance"
          onClick={() => show('appearance')}
        >
          <Palette size={17} /> Appearance <small>{appearance.preference.mode}</small>
        </button>
        <button className="account" onClick={() => show('account')}>
          <span className="avatar">
            {ws.name ? ws.name.slice(0, 2).toUpperCase() : <UserRound size={19} />}
          </span>
          <span>
            <strong>{ws.name || 'Guest researcher'}</strong>
            <small>
              {ws.name
                ? ws.lab
                  ? 'Lab ' + ws.lab.role
                  : 'Personal workspace'
                : ws.signups
                  ? 'Sign in or create account'
                  : 'Sign in'}
            </small>
          </span>
          <ChevronsUpDown size={16} />
        </button>
      </aside>
      <main
        onDragOver={(e) => {
          if (!e.dataTransfer.types.includes('Files')) return
          e.preventDefault()
          e.dataTransfer.dropEffect = blockTable || showFiles ? 'none' : 'copy'
          setDragging(!blockTable && !showFiles)
        }}
        onDragLeave={(e) => {
          if (!(e.relatedTarget instanceof Node) || !e.currentTarget.contains(e.relatedTarget))
            setDragging(false)
        }}
        onDrop={(e) => {
          if (!e.dataTransfer.types.includes('Files')) return
          e.preventDefault()
          setDragging(false)
          if (blockTable || showFiles) return
          const dropped = [...e.dataTransfer.files]
          if (dropped.some((f) => isPicture(f.name)))
            return report('To ask about a picture, add it on the Files page first. Then type @ in the message box and choose it.')
          if (tableDraft) {
            if (!dropped.every(f => isTable(f.name))) return report('Drop a CSV, TSV or Excel table.')
            if (!tableDraft.opening && !calculating) void attachTables(dropped)
          } else if (dropped.length === 1) startData(dropped[0])
          else attachSeveral(dropped)
        }}
      >
        {dragging && (
          <div className="dataset-drop">
            {ws.anndataPilot
              ? 'Drop a CSV, TSV, Excel, FASTA or AnnData file to review'
              : 'Drop a CSV, TSV, Excel or FASTA file to review in this tab'}
          </div>
        )}
        <header className="toolbar">
          <button className="icon mobile" title="Open navigation" onClick={() => setMobile(true)}>
            <Menu />
          </button>
          <button className="mobile mobile-logo" title="Solvio · New chat" onClick={newChat}>
            <Brand brand={ws.branding} night={appearance.night} small />
          </button>
          {collapsed && (
            <button
              className="icon desktop"
              title="Expand sidebar"
              onClick={() => setCollapsed(false)}
            >
              <PanelLeft />
            </button>
          )}
          <button
            className="model"
            title="Model and reasoning"
            onClick={() => show(ws.lab && !ws.models.length ? 'labs' : 'model')}
          >
            {target?.cloud ? <Cloud size={18} /> : <Monitor size={18} />}
            <span>
              {target?.model ||
                (ws.lab && !ws.models.length
                  ? 'Models paused'
                  : ws.model
                    ? 'Select model'
                    : 'Connecting…')}
            </span>
            {reasoning !== 'default' && <small>{effortName(reasoning)}</small>}
            <ChevronDown size={15} />
          </button>
          <div className="spacer" />
          {!showFiles && showResults && (
            <ResultsButton
              count={saved.length}
              open={!!resultList}
              toggle={() => setResultList(resultList ? undefined : { query: '' })}
            />
          )}
          {!showFiles && current && !dataset && ws.lab && ws.lab.role !== 'reader' && project && (
            <ShareChat
              key={current.id + project.id}
              thread={current.id}
              project={project.id}
              title={project.title}
              disabled={busy}
            />
          )}
          {!showFiles && current && !dataset && (
            <button
              title="Export chat"
              className="icon"
              disabled={busy}
              onClick={() => exportChat(current.title, turns)}
            >
              <Download />
            </button>
          )}
          <NotificationBell count={ws.unread} open={() => show('notifications')} />
          <button className="privacy" title="Data privacy" onClick={() => show('privacy')}>
            <ShieldCheck size={17} />
            <span>Data privacy</span>
          </button>
          <button className="icon" title="Help" onClick={() => show('help')}>
            <CircleHelp />
          </button>
        </header>
        {!showFiles && showResults && resultList && (
          <ResultList
            switching={!!choosingPlot && !!file?.chart}
            key={choosingPlot ? resultList.request : 'browse'}
            entries={saved}
            choices={choosingPlot}
            initial={resultList.query}
            localInput={localInput.current}
            replay={
              canChooseResult && !file
                ? (entry) => (source, run) => {
                    const issue = openReplay(entry.turn, source, run)
                    if (!issue) setResultList(undefined)
                    return issue
                  }
                : undefined
            }
            close={() => {
              setResultList(undefined)
              focus()
            }}
            show={(entry, point) => {
              if (choosingPlot) {
                if (!entry.source.figure) {
                  setResultList(undefined)
                  setRestore({ id: entry.turn.id, question: text.trim() })
                  return
                }
                setText('')
                if (file?.chart) askAbout(entry.turn, point)
              }
              jumpToResult(entry.turn.id, point?.index)
            }}
            ask={
              canChooseResult && !choosingPlot
                ? (entry, point) => {
                    jumpToResult(entry.turn.id, point?.index)
                    askAbout(entry.turn, point)
                  }
                : undefined
            }
          />
        )}
        {showFiles ? (
          <FilesPage
            key={shownFile}
            ws={ws}
            start={shownFile}
            openChat={(chat, turn) => void loadChat(chat, turn)}
            ask={askFiles}
            compare={ws.comparePapers && !ws.guest && target && !busy && !awaiting ? compareFiles : undefined}
            back={thread || turns.length || text.trim() || workingInChat ? closeFiles : undefined}
          />
        ) : !workingInChat && home && project ? (
          <ResultBridge.Provider
            value={blockTable ? null : (result) => persistResult(result, result.chart.title, text)}
          >
            <ProjectPage
              showArtifacts={showArtifacts}
              linkRecovered={
                blockTable || file ? undefined : (ref, title) => persistResult(ref, title, text)
              }
              openArtifact={({ file: source, reopened, projectWorkflow, projectSkill }) => {
                if (blockTable)
                  return report(
                    'Remove the current attachment or finish the active request before opening an analysis.',
                  )
                setShowArtifacts(true)
                setDataset({
                  file: source,
                  reopened,
                  projectWorkflow,
                  projectSkill,
                  initial: text,
                  sample: true,
                })
                setText('')
              }}
              startShared={(run) => {
                const next = {
                  id: run.thread,
                  running: true,
                  title: run.title,
                  updated: run.created,
                  project_id: project.id,
                }
                setWs((w) => ({
                  ...w,
                  threads: [next, ...w.threads.filter((t) => t.id !== next.id)],
                }))
                void loadChat(next.id)
              }}
              searchRoute={target ? { project: project.id, model: target, reasoning } : undefined}
              key={project.id + (watchTarget?.key ?? '')}
              watchTarget={watchTarget?.id}
              watchSync={watchSync}
              onWatchChange={() => refreshCounts((n) => n + 1)}
              id={project.id}
              ws={ws}
              composer={<>
                {ws.labCompute && ws.lab && <LabCompute project={project.id} lab={ws.lab}
                  origins={[]} clear={() => setLabReview(undefined)} />}
                {composer}
              </>}
              open={loadChat}
              update={updateProject}
              deleted={() => deleteProject(project.id)}
              usePapers={chooseContext}
              askQuestion={askAgain}
              repeatFinding={repeatFinding}
            />
          </ResultBridge.Provider>
        ) : !workingInChat && home ? (
          <div className="home">
            <div className="welcome">
              <Helix accent={appearance.color} night={appearance.night} />
              <h1>What are you researching?</h1>
              {composer}
              {waitingMethods.length > 0 && !methodOffer && !codeOffer && (
                <p className="method-waiting">
                  {waitingMethods[0].author} shared “{waitingMethods[0].name}” for review
                  {waitingMethods.length > 1 && ' and ' + (waitingMethods.length - 1) + ' more wait'}.{' '}
                  <button className="link" onClick={() => showMethod(waitingMethods.length > 1 ? undefined : waitingMethods[0].id)}>
                    Review
                  </button>
                </p>
              )}
              {!tableDraft && <>
              <div className="suggestion-title row">
                <span>Suggested prompts</span>
                {suggestions.length > 3 && (
                  <button
                    title="Show other suggestions"
                    onClick={() => setGroup((group + 3) % suggestions.length)}
                  >
                    <RefreshCw size={14} />
                    Shuffle
                  </button>
                )}
              </div>
              <div className="suggestions">
                {shownSuggestions.map((p) => (
                  <button key={p.label} onClick={() => pick(p)}>
                    <span className="card-heading">
                      <span className={'tile ' + p.topic}>
                        <p.icon size={18} />
                      </span>
                      {p.label}
                      <ArrowUpRight size={16} />
                    </span>
                    <span>{p.question}</span>
                  </button>
                ))}
              </div>
              </>}
            </div>
          </div>
        ) : (
          <>
            <div
              className="transcript"
              ref={scroll}
              onScroll={(e) => {
                const el = e.currentTarget
                atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 85
              }}
            >
              <div className="line-length">
                <div inert={workingInChat}>
                  <OpenPlace.Provider value={openPlace}>
                  <KeepFiles.Provider value={ws.name && !ws.guest && editable ? { ws, project: project?.id ?? null, open: openFiles } : null}>
                  {turns.flatMap((t) => { const part = partOf(t, turns), exchange =
                    <Exchange
                      key={t.id}
                      turn={t}
                      reportOptions={reportOptions(t)}
                      trialSaved={(review) =>
                        setTurns((list) =>
                          list.map((item) =>
                            item.id === t.id && item.trialComparison
                              ? {
                                  ...item,
                                  trialComparison: addReview(item.trialComparison, review),
                                }
                              : item,
                          ),
                        )
                      }
                      restoreChart={
                        !busy &&
                        !pending &&
                        !selection &&
                        !memory &&
                        (!file || (file.chart && resultId === t.id)) &&
                        (t.project_origin ?? undefined) === project?.id
                          ? () => setRestore({ id: t.id })
                          : undefined
                      }
                      openRun={(source, run) => openReplay(t, source, run)}
                      compareMeasurements={
                        canMeasure && t.project_origin === project?.id
                          ? (artifact, visits) => setMeasuring({ artifact, visits })
                          : undefined
                      }
                      literature={
                        target &&
                        pubmed &&
                        ws.searchPolicy &&
                        ws.measurement &&
                        editable &&
                        project &&
                        thread &&
                        t.project_origin === project.id &&
                        t.plan.pipelineReview?.action === 'compareMeans'
                          ? {
                              destination: target.model,
                              request: discussion?.id === t.id ? discussion : undefined,
                              service: pubmed,
                              disabled: !canMeasure,
                              submit: (question, reference, terms, synthetic) =>
                                queueRelated('chat', {
                                  project: project.id,
                                  thread,
                                  question,
                                  route,
                                  reasoning,
                                  mode: 'research',
                                  tools: ['PubMed'],
                                  searchPolicy: ws.searchPolicy,
                                  cohortRef: {
                                    discussion: true,
                                    turn: t.id,
                                    digest: t.plan.pipelineReview!.digest,
                                    reference,
                                    terms,
                                    synthetic,
                                    modelVersion: target.version,
                                  },
                                }),
                            }
                          : undefined
                      }
                      draftPipeline={
                        canReviewPipeline && !text.trim()
                          ? (question) => {
                              setText(question)
                              focus()
                            }
                          : undefined
                      }
                      reviewDeadline={turns.at(-1) === t ? projectPlan?.spec.expires : undefined}
                      reviewPipeline={
                        (projectPlan
                          ? canPropose && ws.lab?.revision === projectPlan.spec.labRevision
                          : canReviewPipeline) &&
                        turns.at(-1) === t &&
                        (t.project_origin ?? undefined) === project?.id
                          ? recordPlan
                          : undefined
                      }
                      currentProject={project?.id}
                      refineInvestigation={
                        allowInvestigation &&
                        !text.trim() &&
                        t.plan.policy === ws.searchPolicy &&
                        (t.project_origin ?? undefined) === project?.id
                          ? (draft) => {
                              setMode('investigation')
                              setInvestigation('auto')
                              setInitialTerms(undefined)
                              setPlanFrom(t.id)
                              const limits = nextRoundLimits(t.plan.discovery) ?? { limit: 3, priority: 'gaps', review: false }
                              setDiscovery(draft ? {
                                ...limits,
                                priority: 'gaps',
                                review: limits.review || reviewSearch,
                              } : limits)
                              setText(draft ?? t.question + '\n')
                              focus()
                            }
                          : undefined
                      }
                      findingAction={
                        planReady &&
                        ws.searchPolicy &&
                        (!file || resultId === t.id) &&
                        target &&
                        pubmed &&
                        thread &&
                        reportChoices.some((r) => r.turn.id === t.id) &&
                        t.status === 'complete'
                          ? {
                              planned: t.plan.evidencePlan,
                              refit: !blockTable && editable && !text.trim() && !sources.length && methodsTerms(t,project?.id) && refitInput(t)
                                ? () => runAlternative(t,'Run alternative analyses on the original data and revise the conclusion.')
                                : undefined,
                              methods: !blockTable && !text.trim() && !sources.length && methodsTerms(t, project?.id)
                                ? () => checkMethods(t, 'How robust are these results? Check the literature for alternative explanations.')
                                : undefined,
                              anotherCohort: !blockTable && !text.trim() && !scatter
                                ? () => {
                                    const goal = 'Which pathways are enriched in my gene expression results and how do they compare with the literature?'
                                    clearSelection()
                                    setText(goal)
                                    setPlanning({ initial: suggestTool(goal, ['PubMed']) })
                                  }
                                : undefined,
                              goal: t.plan.evidencePlan ? t.question : undefined,
                              linked: linkedInvestigations.get(t.id),
                              jump: jumpToResult,
                              service: pubmed,
                              model: target.model,
                              databases: ws.tools.map((t) => t.name),
                              submit: (
                                index,
                                question,
                                initialTerms,
                                review,
                                limit,
                                genomic,
                                reference,
                                curated,
                                mechanism,
                                statistic,
                                pathway,
                                additional,
                              ) =>
                                queueRelated('chat', {
                                  thread,
                                  project: project?.id,
                                  route,
                                  reasoning,
                                  question,
                                  mode: 'investigation',
                                  orchestrated: true,
                                  searchPolicy: ws.searchPolicy,
                                  discovery: {
                                    priority: 'conflicts',
                                    limit,
                                    review,
                                  },
                                  initialTerms,
                                  findingRef: t.attachment?.storedPlan
                                    ? { turn: t.id, index: 0, version: target.version, stored: true }
                                    : {
                                    turn: t.id,
                                    index,
                                    statistic,
                                    ...(pathway ? { pathway, additional } : {}),
                                    version: target.version,
                                    genomic,
                                    reference,
                                    curated,
                                    mechanism,
                                  },
                                }).then((sent) => {
                                  if (sent && resultId === t.id) clearSelection()
                                  return sent
                                }),
                            }
                          : undefined
                      }
                      draftWatch={!studyWatch.watching && !updates.watching && planReady && !text && editable && (ws.anndataPilot||ws.labInvestigations) && (t.project_origin??null)===(project?.id??null) ? ()=>{
                        askAbout(t)
                        setText('Monitor study releases in the background')
                      }:undefined}
                      askAbout={(point) => askAbout(t, point)}
                      askPoint={!busy && !pending && canLink(t) && t.plan.policy === ws.searchPolicy
                        ? (point, label, detail) => askPoint(t, point, label, detail)
                        : undefined}
                      jump={jumpToResult}
                      chartLink={chartLinks[t.id]}
                      original={
                        t.plan.reviewOf || t.plan.replayOf
                          ? turns.find((x) => x.id === (t.plan.reviewOf ?? t.plan.replayOf))
                          : undefined
                      }
                      investigate={
                        t.claimAudit &&
                        pubmed &&
                        target &&
                        ws.searchPolicy &&
                        t.plan.policy === ws.searchPolicy &&
                        (t.project_origin ?? null) === (project?.id ?? null)
                          ? {
                              disabled: busy || !!pending,
                              destination: target.model,
                              reviewer: reviewer?.route !== target.id ? reviewer?.model : undefined,
                              submit: (statement, selection, question) =>
                                queueRelated('chat', {
                                  thread,
                                  project: project?.id,
                                  question,
                                  route,
                                  reasoning,
                                  mode: 'investigation',
                                  adaptive: true,
                                  multiStep: true,
                                  reviewer: reviewer && {
                                    route: reviewer.route,
                                    version: reviewer.version,
                                    reasoning: reviewer.reasoning,
                                  },
                                  searchPolicy: ws.searchPolicy,
                                  claimRef: {
                                    turn: t.id,
                                    statement,
                                    selection,
                                    latest: turns[turns.length - 1].id,
                                    modelVersion: target.version,
                                  },
                                }),
                            }
                          : undefined
                      }
                      recheck={
                        !busy &&
                        !pending &&
                        t.plan.policy === ws.searchPolicy &&
                        hasReviewableClaims(t)
                          ? {
                              models: ws.models,
                              submit: (choice) => void recheck(t, choice),
                            }
                          : undefined
                      }
                      screeningProject={
                        ws.lab && ws.lab.role !== 'reader' && project?.id === t.project_origin
                          ? project?.id
                          : undefined
                      }
                      reviewInventory={
                        pubmed === 'NCBI' &&
                        (!t.plan.fundingLinks ||
                          (ws.tools.some((x) => x.name === 'NIH RePORTER') &&
                            t.plan.policy === ws.searchPolicy)) &&
                        t.status === 'complete' &&
                        (t.project_origin ?? null) === (project?.id ?? null)
                          ? send
                          : undefined
                      }
                      inventoryTurns={t.searches[0]?.bibliography ? turns : undefined}
                      decisions={
                        t.searches[0]?.bibliography || t.plan.topicScreen ? latestDecisions(t.id, turns) : undefined
                      }
                      findPapers={
                        canFindPapers(t)
                          ? (projects) => void followEvidence(t, projects)
                          : undefined
                      }
                      reportPapers={
                        canFindPapers(t) && t.plan.policy === ws.searchPolicy
                          ? (selection) => void followEvidence(t, selection)
                          : undefined
                      }
                      checkTrial={
                        canCheckTrial(t) ? (paper) => void followEvidence(t, paper) : undefined
                      }
                      changeCode={codeWorker && editable && (t.project_origin ?? undefined) === project?.id ? (again) => {
                        const plan = t.plan.generated!
                        setError('')
                        offerCode({
                          question: again ? t.question : '', parts: [], language: plan.language,
                          files: plan.files.filter((f) => !f.groups).map((f) => ({ name: f.original, size: f.size })),
                          project: project?.id, parent: { id: t.id, question: t.question, answered: !again },
                        })
                      } : undefined}
                      saveMethod={codeWorker && target && editable && (t.project_origin ?? undefined) === project?.id
                        ? () => { setError(''); offerSave({ turn: t.id, question: t.question, base: !!t.plan.generated?.base }) }
                        : undefined}
                      openMethod={codeWorker && (id => showMethod(id))}
                      investigateFurther={codeWorker && target && editable && (t.project_origin ?? undefined) === project?.id
                        ? () => {
                            const plan = t.plan.generated!
                            setError('')
                            offerCode({
                              question: '', parts: [], language: plan.language, steps: true,
                              files: plan.files.filter((f) => !f.groups).map((f) => ({ name: f.original, size: f.size })),
                              project: project?.id, parent: { id: t.id, question: t.question, answered: false },
                            })
                          }
                        : undefined}
                      reproduceCode={codeWorker && target && editable && (t.project_origin ?? undefined) === project?.id
                        ? () => { setError(''); offerCode(undefined); offerMethod(undefined); offerSave(undefined); runAgain(t.id, t.question) }
                        : undefined}
                      repeats={t.plan.generated?.result && turns.filter(x => x.plan.generated?.of === t.id)}
                      research={t.plan.task || part ? {
                        root: part && turns.find(x => x.id === part.root),
                        stages: planOf(t) && t.id === latestTask(turns)?.id ? stages : {},
                        stage: planOf(t) && t.id === latestTask(turns)?.id ? (active && active.id !== t.id && progress) || '' : '',
                        act: codeWorker && editable && t.id === latestTask(turns)?.id ? action => actOnTask(t.id, action) : undefined,
                        answerBelow: t.id === openQuestion?.id,
                        openChat: (chat, run) => void loadChat(chat, run),
                        ask: codeWorker && target && editable && (t.project_origin ?? undefined) === project?.id
                          ? question => {
                              const plan = t.plan.generated!
                              setError('')
                              offerCode({
                                question, parts: [], language: plan.language,
                                files: plan.files.filter((f) => !f.groups).map((f) => ({ name: f.original, size: f.size })),
                                project: project?.id, parent: { id: t.id, question, answered: false },
                              })
                            }
                          : undefined,
                      } : undefined}
                      scatterPilot={ws.scatterPilot}
                      plotSource={t.id === latestPlot ? setPlotSource : undefined}
                      acknowledge={acknowledge}
                      visible={!panel && !mobile && !note && !reading}
                      evidenceProjects={ws.name && editable ? ws.projects : undefined}
                      saveNote={
                        editable && project
                          ? () => setNote({ turn: t, project: project.id })
                          : undefined
                      }
                      progress={stages[t.id] ?? progress}
                      busy={busy || awaiting}
                      decide={decide}
                      deciding={!!deciding}
                      addPapers={
                        ws.name && !ws.guest && editable && target && !busy && !awaiting &&
                        t.id === lastAnswer?.id && !t.attachment
                          ? { model: target.model, update: updateAnswer, more: readMore } : undefined
                      }
                      readLimit={
                        ws.wholePapers && ws.wholePapers.enabled !== false && !ws.wholePapers.review
                          ? ws.wholePapers.limit : 0
                      }
                      comparePapers={
                        ws.comparePapers && ws.name && !ws.guest && editable && target && !busy && !awaiting
                          ? () => compare({ question: t.question, papers: choices(turns, t.id) }) : undefined
                      }
                      changeTable={ws.comparePapers?.change && editable && !busy && !awaiting ? updateTable : undefined}
                      tableColumns={ws.comparePapers?.columns}
                      inspect={(index, at, note) => setReading({ turn: t.id, index, at, note })}
                      opened={reading?.turn === t.id ? reading : undefined}
                      searchRecovery={recoverSearch(t)}
                      suggestedSearch={suggestedSearch(t)}
                      retry={() => {
                        setPublicationScreen(t.plan.bibliography?.screen)
                        setInvestigation(investigationType(t.plan))
                        const manual = retryWithTerms(t)
                        setPlanFrom(manual ? t.plan.continuation?.turn : undefined)
                        setInitialTerms(manual ? ['', ''] : undefined)
                        setDiscovery(
                          nextRoundLimits(t.plan.discovery) ??
                            (manual ? { limit: 3, priority: 'gaps', review: true } : undefined),
                        )
                        setStudyTemplate(t.plan.studyTemplate ?? 'general')
                        if (requestedReview(t)) setReviewSearch(true)
                        setText(t.question)
                        changeMemory(undefined)
                        selectResult(t.plan.analysisRef)
                        setFile(
                          t.plan.publishedPoint && t.attachment
                            ? { ...t.attachment, publishedPoint: t.plan.publishedPoint }
                            : t.plan.recoveredRef
                            ? recoveredDraft(
                                t.plan.recoveredRef,
                                t.plan.analysisFocus === undefined
                                  ? undefined
                                  : {
                                      index: t.plan.analysisFocus,
                                      label: 'Selected gene',
                                      detail: '',
                                    },
                              )
                            : t.attachment,
                        )
                        setRoute(t.route)
                        setReasoning(t.reasoning)
                        setReviewer(t.reviewer ?? undefined)
                        setSources(t.plan.inventoryFrom ? [] : withoutWeb(t.tools))
                        setDraft(undefined)
                        setMode(
                          t.mode === 'chat'
                            ? resumeMode(t)
                            : t.mode === 'collection'
                              ? 'chat'
                              : (t.plan.inventoryFrom ?? t.mode),
                        )
                        if (t.mode === 'collection' || Object.keys(t.project_context || {}).length)
                          report('Select project context again before asking to include it.')
                        focus()
                      }}
                    />
                    return [
                    part ? (
                      <details
                        key={'part-' + t.id}
                        className="research-part"
                        // While the task goes on, finished steps fold to what they found, and steps that
                        // run together fold too, so that the checklist stays in view.
                        open={
                          part.kind === 'report' ||
                          (t.id === turns.at(-1)?.id && !several && (!research || t.status !== 'complete'))
                        }
                      >
                        <StepSummary
                          part={part}
                          turn={t}
                          early={part.root === latestTask(turns)?.id && !!research}
                        />
                        {exchange}
                      </details>
                    ) : exchange,
                    cohortChoices.length >= 2 && cohortChoices.at(-1)?.turn.id === t.id &&
                      !busy && !pending && !file && !text.trim() && !reportDraft && (
                        <button
                          key={'compare-' + t.id}
                          className="subtle"
                          onClick={() => previewReport(
                            'Compare pathways and gene effects across my saved expression results',
                            cohortChoices.slice(-4).map(r => r.turn.id),
                            true,
                          )}
                        >
                          Compare {cohortChoices.length > 4 ? 'latest 4 of ' : ''}{cohortChoices.length} expression cohorts
                        </button>
                      ),
                    reportDraft?.after === t.id && (
                      <Suspense key={reportDraft.revision} fallback={<p role="status">Preparing report…</p>}>
                        <InvestigationReport
                          run={reportDraft.run}
                          choices={reportChoices}
                          investigate={cohortInvestigation}
                          inline={{ ...reportDraft, investigations }}
                          close={() => setReportDraft(undefined)}
                        />
                      </Suspense>
                    ),
                  ]})}
                  </KeepFiles.Provider>
                  </OpenPlace.Provider>
                  {turns.some(t=>t.plan.studyRelease) && <ReleaseHistory key={thread} openHistory={openReleaseHistory} turns={turns} jump={jumpToResult} />}
                  {project && ws.labCompute && ws.lab && (
                    <LabCompute key={project.id + thread} project={project.id} lab={ws.lab}
                      review={labReview?.project === project.id && labReview.thread === thread ? labReview : undefined}
                      clear={() => setLabReview(undefined)} origins={turns.map(t => t.id)} />
                  )}
                </div>
                {workingInChat && (
                  <div ref={draftStart} className="analysis-draft">
                    {fileTask?.program?.pipeline?.previous && (busy || pending) ? (
                      <p role="status">Waiting for the verified result to finish saving…</p>
                    ) : fileTask?.program?.pipeline?.previous && (latest?.status !== 'complete' ||
                      !latest.attachment?.figure || !('pythonJob' in latest.attachment.figure) ||
                      latest.attachment.figure.pythonJob !== fileTask.program.pipeline.previous) ? (
                      <p role="alert">The previous step could not be confirmed. No next step was run.{' '}
                        <button type="button" className="link" onClick={()=>setFileTask(undefined)}>Return to chat</button></p>
                    ) : fileTask && <LibraryTask task={fileTask} enabled={!!ws.bootstrapPilot}
                      destination={target && { route, provider:target.provider, model:target.model, modelVersion:target.version, reasoning }}
                      back={() => { setFileTask(undefined); focus() }}
                      save={async (result, clarification) => {
                        const program = fileTask.program
                        const pipeline = program?.pipeline
                        const stage = pipeline && pipeline.stages[pipeline.step]
                        const previous = result.figure && 'pythonJob' in result.figure ? result.figure.pythonJob : undefined
                        if (pipeline && !previous) throw Error('A verified container result is required before continuing.')
                        const title = stage && pipeline ? fileTask.question+'\n\nStep '+(pipeline.step+1)+' of '+pipeline.stages.length+' · '+stage.label :
                          clarification ? fileTask.question+'\n\n'+clarification : fileTask.question
                        await persistResult(result, title, '', undefined, undefined, undefined, fileTask.entry.project ?? fileTask.other?.project ?? undefined)
                        const next = pipeline && pipeline.stages[pipeline.step+1]
                        const follow = program && pipeline && next ? {...fileTask,program:{...program,analysis:next.analysis,
                          pipeline:{...pipeline,step:pipeline.step+1,previous}}} : undefined
                        setFileTask(current => current === fileTask ? follow : current)
                      }} />}
                    {measuring && !('analysis' in measuring) && project && (
                      <ComparisonPicker
                        key={project.id}
                        project={project.id}
                        initial={measuring.artifact}
                        visits={!!measuring.visits}
                        workflow={() => {
                          setMeasuring({
                            analysis: measuring.visits ? 'visits' : 'mean',
                            question: '',
                          })
                        }}
                        close={() => {
                          setMeasuring(false)
                          focus()
                        }}
                        save={async (pipeline) => {
                          setRecordingPlan(true)
                          try {
                            await persistResult({ pipeline }, '/workflow', text)
                          } finally {
                            setRecordingPlan(false)
                          }
                        }}
                      />
                    )}
                    {measuring && 'analysis' in measuring && project && (
                      <MeasurementPicker
                        initialAnalysis={measuring.analysis}
                        initialTable={measuring.table}
                        question={measuring.question}
                        model={target}
                        reasoning={reasoning}
                        key={project.id}
                        project={project.id}
                        lab={!!ws.lab}
                        owner={!ws.lab || ws.lab.role === 'owner'}
                        enabled={!!ws.measurementEnabled}
                        compare={(visits) => setMeasuring({ visits })}
                        review={async (artifact) => {
                          setRecordingPlan(true)
                          try {
                            await persistResult(
                              { pipeline: { action: 'measure', artifact } },
                              '/workflow',
                              text,
                            )
                          } finally {
                            setRecordingPlan(false)
                          }
                        }}
                        close={() => {
                          setMeasuring(false)
                          focus()
                        }}
                      />
                    )}
                    {workflowName !== undefined && (
                      <ResultBridge.Provider
                        value={
                          project && ws.name && planReady && !file && !revising
                            ? async (result) => {
                                const serial = generation.current
                                await persistResult(result, result.chart.title, '')
                                if (serial === generation.current) setWorkflowName(undefined)
                              }
                            : null
                        }
                      >
                        <ChatWorkflow
                          key={project?.id}
                          name={workflowName.name}
                          compare={workflowName.compare}
                          project={project}
                          projects={ws.projects}
                          startProject={(id) => {
                            openProject(id)
                            setWorkflowName(workflowName)
                          }}
                          close={() => setWorkflowName(undefined)}
                          open={(file, projectWorkflow) => {
                            setWorkflowName(undefined)
                            setDataset({ file, projectWorkflow, initial: '', sample: false })
                            setText('')
                          }}
                        />
                      </ResultBridge.Provider>
                    )}
                    {planning && target && ws.searchPolicy && (
                      <ChatPlanner
                        key={JSON.stringify([
                          thread,
                          ws.lab?.revision,
                          target.id,
                          target.version,
                          reasoning,
                          ws.searchPolicy,
                        ])}
                        inspectTable={(picked) => {
                          if (tableBlocked) return
                          void chooseSheet(picked, (source) => {
                            setPlanning(false)
                            startData(source, false, undefined, undefined, undefined, {})
                          })
                        }}
                        submitGoal={planning.submitGoal}
                        initial={planning.initial}
                        source={planning.source}
                        pubmed={!!pubmed}
                        model={target}
                        reasoning={reasoning}
                        policy={ws.searchPolicy}
                        goal={text}
                        edit={setText}
                        close={() => {
                          setPlanning(false)
                          focus()
                        }}
                        review={reviewResearch}
                        methods={() => {
                          setPlanning(false)
                          setInventoryQuery(null)
                        }}
                        analyze={(method, picked, evidence) => {
                          if (tableBlocked) return
                          const start = (source?: File) => {
                            setPlanning(false)
                            if (method === 'plan_workflow' || method === 'plan_browser') {
                              if (!source) return
                              startData(source, false, undefined, undefined, undefined, {
                                columnPlan: method === 'plan_workflow' ? 'workflow' : 'browser',
                                evidence,
                              })
                            } else {
                              startData(
                                source ?? skillExample(method),
                                !source,
                                undefined,
                                undefined,
                                method,
                                { evidence },
                              )
                            }
                          }
                          // The plan stays open while a sheet is chosen.
                          if (picked && isWorkbook(picked.name)) void chooseSheet(picked, start)
                          else start(picked)
                        }}
                      />
                    )}
                    {browsing && (
                      <NfCoreInventory
                        key={JSON.stringify([inventoryQuery, ws.lab?.revision])}
                        open={setInventoryQuery}
                        measurement={canMeasure ? () => {
                          setInventoryQuery(undefined)
                          openMeasurement()
                        } : undefined}
                        table={
                          tableBlocked
                            ? undefined
                            : () => {
                                setInventoryQuery(undefined)
                                setText('')
                                setChoosingData(true)
                              }
                        }
                        analyze={
                          tableBlocked
                            ? undefined
                            : (skill, file) =>
                                startData(
                                  file ?? skillExample(skill),
                                  !file,
                                  undefined,
                                  undefined,
                                  skill,
                                )
                        }
                        preview={
                          canReviewPipeline && !ws.lab && !project
                            ? () => void recordPlan({ action: 'preview' })
                            : undefined
                        }
                        labRevision={ws.lab?.revision}
                        proposalHint={
                          !editable
                            ? 'A lab owner or editor can propose a run.'
                            : !project
                              ? 'Open a lab project to propose a run.'
                              : 'Finish the current request and clear other context to propose a run.'
                        }
                        propose={
                          canPropose
                            ? (fingerprint) => recordPlan({ action: 'propose', fingerprint })
                            : undefined
                        }
                        initial={inventoryQuery}
                        save={
                          !busy && !pending && (!file || hasResult) && !memory && !selection
                            ? async (expressionResult) => {
                                setRecordingPlan(true)
                                try {
                                  await persistResult(
                                    { expressionResult },
                                    '/nfcore differentialabundance',
                                    wantsPipeline ? '' : text,
                                  )
                                } finally {
                                  setRecordingPlan(false)
                                }
                              }
                            : undefined
                        }
                        close={() => {
                          if (wantsPipeline) setSkipDataset(text)
                          setInventoryQuery(undefined)
                          atEnd.current = true
                          focus()
                        }}
                      />
                    )}
                    {revising &&
                      proposal &&
                      'settings' in proposal &&
                      attached?.attachment?.chart && (
                        <RevisionDialog
                          key={revisionKey}
                          source={{
                            ...attached.attachment,
                            chart: attached.attachment.chart,
                          }}
                          localFile={
                            localInput.current?.hash === savedRun?.input
                              ? localInput.current?.file
                              : undefined
                          }
                          proposal={proposal}
                          study={(file, verifiedTable) => {
                            setDataset({
                              file,
                              verifiedTable,
                              initial: text.trim(),
                              columnPlan: 'browser',
                              sample: false,
                            })
                            reviewChange(undefined)
                            setText('')
                          }}
                          question={text.trim()}
                          close={() => {
                            reviewChange(undefined)
                            focus()
                          }}
                          save={async (result, file) => {
                            const serial = generation.current
                            await persistResult(result, text.trim(), '', attached.id)
                            if (file && result.run && serial === generation.current)
                              localInput.current = { hash: result.run.input, file }
                          }}
                        />
                      )}

                    {(choosingData || dataset) && (
                      <div className="analysis-destination">
                        <MessageSquare size={16} aria-hidden="true" />
                        <span>
                          {thread ? 'This chat' : 'New chat'}
                          {project && ' · ' + project.title}
                          {current && ' · ' + current.title}
                        </span>
                      </div>
                    )}
                    {typeof choosingData === 'object' && (
                      <section className="analysis-start data-analysis">
                        <div className="study-actions">
                          <h2>Plan an analysis</h2>
                          <button
                            className="subtle"
                            onClick={() => {
                              setChoosingData(false)
                              focus()
                            }}
                          >
                            Cancel
                          </button>
                        </div>
                        <p>{choosingData.question}</p>
                        <p>
                          Choose a table. Review the analysis question and
                          columns before sending anything to a model. Calculations run in this
                          browser.
                        </p>
                        <div className="analysis-picker">
                          <ChartNoAxesColumn size={32} />
                          <label className="primary">
                            Choose table
                            <input
                              type="file"
                              accept={tableTypes}
                              onChange={(e) => {
                                const file = e.target.files?.[0]
                                if (file) startData(file)
                              }}
                            />
                          </label>
                          <small>
                            Or drop a CSV, TSV or Excel file with a header · Up to 1 MiB and 10,000 rows
                          </small>
                        </div>
                        <div className="analysis-examples">
                          <button
                            className="sample-data"
                            onClick={() => startData(walkingFile(), true)}
                          >
                            Try walking distance
                            <small>
                              Synthetic rehabilitation cohort · 12 participants · Baseline and week
                              8
                            </small>
                          </button>
                        </div>
                      </section>
                    )}
                    {choosingData === true && (
                      <section className="analysis-start">
                        <div className="study-actions">
                          <h2>{thread ? 'Add data to this chat' : 'Start an analysis'}</h2>
                          <button
                            className="subtle"
                            onClick={() => {
                              setChoosingData(false)
                              focus()
                            }}
                          >
                            Cancel
                          </button>
                        </div>
                        <div className="data-analysis">
                          <p>
                            Drop a table here and ask a question. CSV, TSV and
                            Excel files open in your browser. Save a chart or summary to keep it in this
                            chat and ask follow-up questions.
                          </p>
                          {(ws.anndataPilot || ws.visitPilot || ws.bootstrapPilot) && (
                            <small>
                              {ws.anndataPilot &&
                                ' AnnData inspection sends the entire file to the local runner only after approval. No model is used.'}
                              {(ws.visitPilot || ws.bootstrapPilot) &&
                                ' Python pilots ask before sending selected numeric values to the local runner.'}
                            </small>
                          )}
                          {canMeasure && (
                            <button className="subtle" onClick={openMeasurement}>
                              Project workflow · Cohort mean, paired or longitudinal
                            </button>
                          )}
                          {!!ws.datasets?.length && (
                            <PublicTables
                              items={ws.datasets}
                              question={text}
                              intent={intent}
                              model={target}
                              reasoning={reasoning}
                              open={(file, session) => startData(file, true, undefined, session)}
                            />
                          )}
                          <div className="analysis-picker">
                            <ChartNoAxesColumn size={34} />
                            <label className="primary">
                              Choose file
                              <input
                                type="file"
                                accept={
                                  tableTypes + ',.csv.gz,.tsv.gz,' +
                                  fastaTypes +
                                  (ws.anndataPilot ? ',.h5ad' : '')
                                }
                                onChange={(e) => {
                                  const f = e.target.files?.[0]
                                  if (f) startData(f)
                                }}
                              />
                            </label>
                            <small>
                              CSV, TSV or Excel with a header · Up to 1 MiB and 10,000 rows
                            </small>
                            <small>
                              GWAS · Use /gwas for larger tables or drop a .csv.gz or .tsv.gz file
                            </small>
                            <small>
                              FASTA · Up to 5 MiB · Inspect record counts and lengths in this tab
                            </small>
                            {ws.anndataPilot && (
                              <small>
                                AnnData (.h5ad) · Up to 32 MiB · Local Podman inspection after
                                approval
                              </small>
                            )}
                          </div>
                          <details>
                            <summary>Example datasets</summary>
                            <div className="analysis-examples">
                              <button
                                className="sample-data"
                                onClick={() =>
                                  startData(
                                    new File([sampleTable], 'synthetic-oncology-fatigue.csv'),
                                    true,
                                  )
                                }
                              >
                                Try sample data
                                <small>Oncology · 16 synthetic participants</small>
                              </button>
                              <button
                                className="sample-data"
                                onClick={() => startData(cohortFile(), true)}
                              >
                                Try cohort review
                                <small>Table 1 · 3 synthetic follow-up visits</small>
                              </button>
                              {ws.scatterPilot &&
                                !project &&
                                !busy &&
                                !pending &&
                                !text.trim() &&
                                !file && (
                                  <button
                                    className="sample-data"
                                    onClick={() => {
                                      setChoosingData(false)
                                      setSkipScatter(false)
                                      setText(
                                        'Simulate 1,000 fluorescent bead positions in a 3D scatter plot for an imaging calibration demo. Use seed 42, independent standard normal X and Y, and Z = 0.65 X plus Gaussian noise with SD 0.7. Use arbitrary units.',
                                      )
                                      focus()
                                    }}
                                  >
                                    Try a 3D scatter plot
                                    <small>Simulated imaging beads · Python pilot</small>
                                  </button>
                                )}
                              {ws.visitPilot && (
                                <button
                                  className="sample-data"
                                  onClick={() =>
                                    startData(new File([repeatSample], 'repeated-visits.csv'), true)
                                  }
                                >
                                  Try repeated visits
                                  <small>Python pilot · Start with a scatter plot</small>
                                </button>
                              )}
                            </div>
                          </details>
                          {ws.visitPilot && <VisitHistory open={startData} />}
                        </div>
                      </section>
                    )}
                    {dataset &&
                      (anndata || dataset.tableSkill) &&
                      dataset.initial.trim() &&
                      !dataset.fromChat && <div className="question">{dataset.initial}</div>}
                    {restore?.question && <div className="question">{restore.question}</div>}
                    {dataset?.evidenceGoal && (
                      <div className="task-progress">
                        <strong>{dataset.tableSkill === 'differential_expression' && requestsPathways(dataset.evidenceGoal)
                          ? 'Expression → Reactome pathways → PubMed' : 'Table analysis → PubMed'}</strong>
                        <span>{dataset.evidenceGoal}</span>
                        <button className="link" onClick={() => setDataset({ ...dataset, evidenceGoal: undefined })}>
                          Remove evidence step
                        </button>
                        <small>
                          Save the result to keep this goal in chat. Public searches require a
                          separate review. Built-in examples are excluded.
                        </small>
                      </div>
                    )}
                    <ResultDock.Provider value={resultDock}>{tableView}</ResultDock.Provider>
                    {restore &&
                      restoring &&
                      plotKind(restoring) &&
                      !dataset &&
                      !busy &&
                      !pending && (
                        <ChartRecall
                          key={restore.id}
                          anndataPilot={ws.anndataPilot}
                          source={restoring}
                          close={() => setRestore(undefined)}
                          save={async (result) => {
                            await persistResult(
                              result,
                              restore.question ?? result.chart.title,
                              restore.question ? '' : text,
                              restoring.run ? restore.id : undefined,
                            )
                            setRestore(undefined)
                          }}
                          restart={(picked) => void chooseSheet(picked, (source) => {
                            const kind = plotKind(restoring)!
                            const tableSkill = (
                              {
                                anndata: undefined,
                                association: 'association',
                                proteomics: 'proteomics',
                                volcano: 'differential_expression',
                                survival: 'kaplan_meier',
                                forest: 'forest_plot',
                                regression: undefined,
                                trajectory: undefined,
                                mixed: undefined,
                                exploration: undefined,
                                scatter: undefined,
                                cohort: undefined,
                                coverage: undefined,
                                bootstrap: undefined,
                                grouped: undefined,
                                followup: undefined,
                              } as const
                            )[kind]
                            setRestore(undefined)
                            selectResult(undefined)
                            setFile(null)
                            setDataset({
                              file: source,
                              tableSkill,
                              sample: false,
                              initial: restore.question ? '' : text,
                            })
                            setText('')
                          })}
                        />
                      )}
                  </div>
                )}
              </div>
            </div>
            {dataset && <div className="dock line-length result-dock" ref={setResultDock} />}
            {!pending && !workingInChat && <div className="dock line-length">{composer}</div>}
          </>
        )}
        <footer>
          {ws.lab && (
            <button className="lab-indicator" onClick={() => show('labs')}>
              {ws.lab.name} · {ws.lab.role}
            </button>
          )}
          {ws.cloudOnly ? 'Cloud only · ' : target?.cloud ? 'Remote inference · ' : ''}
          Research only, not for patient care. Verify findings.
        </footer>
      </main>
      {comparing && target && ws.comparePapers && (
        <CompareDialog
          question={comparing.question}
          papers={comparing.papers}
          project={comparing.fresh ? undefined : project?.id}
          model={target.model}
          limit={ws.comparePapers.limit}
          columns={ws.comparePapers.columns}
          close={() => compare(undefined)}
          start={startTable}
        />
      )}
      {note && (
        <AnswerNote
          id={note.project}
          turn={note.turn}
          close={() => setNote(undefined)}
          updated={updateProject}
        />
      )}
      {selected && reading && openPaper && (
        <PaperReader
          turn={selected}
          source={selected.sources[reading.index]}
          number={reading.index + 1}
          paper={openPaper}
          at={reading.at}
          note={reading.note}
          moment={reading}
          go={({ at, note }) => setReading({ ...reading, at, note, top: undefined })}
          list={() => setReading({ ...reading, at: undefined, note: undefined, list: true })}
          ask={editable && !busy && !awaiting && selected.id === turns.at(-1)?.id ? () => {
            // A question that is being written stays.
            setText((old) => 'In paper ' + (reading.index + 1) + ', ' + old.replace(/^\s*(?:In paper \d+, )?/, ''))
            if (innerWidth <= 1180) setReading(null)
            focus()
          } : undefined}
          top={reading.top}
          study={ws.publicDatasets?.collections.includes('GEO') ? (study, top) => setReading({ ...reading, study, top }) : undefined}
          close={() => setReading(null)}
        />
      )}
      {selected && reading && openStudy && (
        <DatasetPanel
          accession={openStudy.key}
          title={openStudy.title}
          found={selected.plan.datasets?.studies.find((s) => s.accession === openStudy.key)}
          genes={selected.plan.datasets?.genes}
          moment={reading}
          ws={ws}
          project={project?.id ?? null}
          write={editable}
          all={reading.study ? undefined : () => setReading({ ...reading, list: true })}
          back={reading.study ? () => setReading({ ...reading, study: undefined }) : undefined}
          repeat={editable && !busy && !awaiting && canRepeat ? () => repeatOn(openStudy.key) : undefined}
          ask={editable && !busy && !awaiting && !blockTable && !file ? (files) => {
            // A question that is being written stays.
            const names = files.map((f) => f.mention).join(' ') + ' '
            setText((old) => (old.includes(names.trim()) ? old : names + old))
            if (innerWidth <= 1180) setReading(null)
            focus()
          } : undefined}
          openFile={openFiles}
          close={() => setReading(null)}
        />
      )}
      {selected && reading && !openPaper && !openStudy && (
        <Records
          list={selected.sources}
          active={reading.index}
          setActive={(index) => setReading({ ...reading, index, list: true })}
          read={(index) => readPaper(selected, index + 1)
            ? () => setReading({ turn: selected.id, index }) : undefined}
          study={(index) => publicStudy(selected, index)
            ? () => setReading({ turn: selected.id, index }) : undefined}
          bookmarks={ws.bookmarks}
          toggle={toggle}
          close={() => setReading(null)}
          busy={busy}
        />
      )}
      {sheets && (
        <Modal title="Choose a sheet" close={() => setSheets(undefined)}>
          <p>{sheets.name} holds several tables. This task reads one.</p>
          <div className="sheet-choice">
            {sheets.tables.map((sheet, i) => (
              <button
                key={i}
                className="subtle"
                onClick={() => {
                  setSheets(undefined)
                  sheets.use(sheet)
                }}
              >
                <strong>{sheetReading(sheet)?.sheet ?? sheet.name}</strong> {sheetReading(sheet)?.size}
              </button>
            ))}
          </div>
        </Modal>
      )}
      {panel && (
        <Modal title={labels[panel]} close={close}>
          {panel === 'context' || panel === 'compact' ? (
            <ContextPanel
              key={info.basis.map((t) => t.id).join(',')}
              model={target}
              history={info}
              change={memory}
              compact={panel === 'compact'}
              estimate={estimate}
              reserve={reserve}
              available={!selection && !busy && !pending && !!target}
              open={(id) => {
                close()
                setJump(id)
              }}
              apply={(change) => {
                changeMemory(change)
                close()
                focus()
              }}
            />
          ) : panel === 'skills' ? (
            <ResearchSkills
              start={startSkill}
              model={target}
              reasoning={reasoning}
              initial={text}
              projects={ws.projects}
              current={project?.id}
              editable={editable}
              createProject={
                editable
                  ? () => show(ws.guests || ws.name ? 'createProject' : 'account')
                  : undefined
              }
              openTable={(source, sample, skill) => {
                close()
                startData(source, sample, undefined, undefined, skill)
              }}
            />
          ) : panel === 'methods' ? (
            <LabMethods
              key={openedMethod}
              methods={methods}
              lab={!!ws.lab}
              initial={openedMethod}
              decide={decideMethod}
              use={(method) => {
                close()
                if (busy || pending) return report('Wait for the current answer, then run the method.')
                setError('')
                offerCode(undefined)
                offerMethod({ method: method.id, question: '', files: [], project: project?.id })
              }}
            />
          ) : panel === 'notifications' ? (
            <Notifications
              workspace={ws.lab?.name || 'Personal'}
              open={openRun}
              openWatch={(projectId, id) => openNotification('watch', projectId, id)}
              activity={() => show('runs')}
              acknowledge={acknowledge}
              onCount={changeCount}
            />
          ) : panel === 'runs' ? (
            <RunCenter ws={ws} open={openRun} />
          ) : panel === 'labs' ? (
            <Labs
              ws={ws}
              refresh={async () => {
                const latest = await api<Workspace>('workspace')
                setWs(latest)
                if (thread && !latest.threads.some((t) => t.id === thread)) {
                  generation.current++
                  setThread('')
                  setTurns([])
                  setReading(null)
                  clearSelection()
                  history.replaceState(null, '', location.pathname + labQuery)
                }
              }}
            />
          ) : panel === 'createProject' ? (
            <CreateProject
              guest={!ws.name}
              lab={ws.lab}
              created={(p) => {
                updateProject(p)
                openProject(p.id)
              }}
            />
          ) : panel === 'model' && !ws.models.length ? (
            <p>No enabled models. Contact the workspace owner.</p>
          ) : panel === 'model' && ws.models.length ? (
            <ModelPicker
              models={ws.models}
              current={target || ws.models[0]}
              reasoning={target?.levels.includes(reasoning) ? reasoning : 'default'}
              apply={(id, level) => {
                if (id !== route) changeMemory(undefined)
                setRoute(id)
                setReasoning(level)
                close()
              }}
            />
          ) : panel === 'sources' ? (
            <SourcePicker
              tools={ws.tools}
              selected={sources}
              apply={(items) => {
                setSources(items)
                close()
              }}
            />
          ) : panel === 'appearance' ? (
            <Appearance settings={appearance} canBrand={ws.canBrand} />
          ) : panel === 'account' ? (
            <Account ws={ws} failed={signinFailed} workers={() => show('workers')} />
          ) : panel === 'workers' ? (
            <Workers changed={() => void checkWorkers()} />
          ) : panel === 'edit' ? (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault()
                const name = String(new FormData(e.currentTarget).get('title')).trim()
                if (name)
                  manage(name, String(new FormData(e.currentTarget).get('project') || '') || null)
              }}
            >
              <label>
                Chat title
                <input name="title" maxLength={120} defaultValue={editing?.title} required />
              </label>
              <label>
                Project
                <select name="project" defaultValue={editing?.project_id || ''}>
                  <option value="">No project</option>
                  {ws.projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </select>
              </label>
              <button className="primary">
                <PencilLine />
                Save changes
              </button>
              {ws.lab?.chatHold ? (
                <small className="notice">A lab hold prevents chat deletion.</small>
              ) : (
                <button className="danger" type="button" onClick={() => show('delete')}>
                  <Trash2 />
                  Delete chat
                </button>
              )}
            </form>
          ) : panel === 'delete' ? (
            ws.lab?.chatHold ? (
              <p className="notice">A lab hold prevents chat deletion.</p>
            ) : (
              <>
                <p>
                  “{editing?.title}” and its attachments will be removed permanently. Saved sources
                  will remain.
                </p>
                <button className="danger" onClick={() => manage()}>
                  Delete permanently
                </button>
              </>
            )
          ) : ['prompts', 'search', 'library'].includes(panel) ? (
            <Catalog
              {...{ ws, panel, pick, toggle }}
              open={loadChat}
              visits={!!canPlanMeasurement && !workingInChat}
              pipeline={
                canPropose
                  ? 'project'
                  : canReviewPipeline && !ws.lab && !project
                    ? 'personal'
                    : undefined
              }
            />
          ) : (
            <Info panel={panel} ws={target ? { ...ws, ...target } : ws} />
          )}
          {error && <p className="notice">{error}</p>}
        </Modal>
      )}
      {exportNotice && !error && !panel && <div className="toast" role="status">{exportNotice}</div>}
      {error && !panel && (
        <div className="toast" role="alert">
          {error}
          <button onClick={() => setError('')}>
            <X size={16} />
          </button>
        </div>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
