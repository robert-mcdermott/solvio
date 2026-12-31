import { QuestionPictures } from './PictureNote'
import { QuestionPapers } from './PaperNote'
import { CodeResult } from './CodeResult'
import { NextPapers, PaperProgress, PapersBehind } from './PapersBehind'
import { StudiesFound } from './PublicDatasets'
import { PaperTable, type ChangeTable } from './PaperTable'
import { noteAt, passageLines, readPaper, shortLabel } from './wholePapers'
import { MethodSaved } from './MethodSaved'
import { Reproduced } from './Reproduced'
import { NextStep, ReportView, ResearchTaskCard } from './ResearchTask'
import { planOf, type TaskAction } from './taskSteps'
import { StudyCheckReport } from './StudyCheckReport'
import { planNotes } from './computationalPlan'
import { requestedStoredReport } from './storedRevision'
import { cohortDraft } from './expressionDiscussion'
import { SearchRecovery, type Recovery } from './SearchRecovery'
import { ProjectPublications } from './ProjectPublications'
import type { FindPapers } from './GrantPicker'
import { fundedCitations, type PaperRequest } from './projectLinks'
import { paperChoices, type PaperChoice } from './evidenceLinks'
import { TrialComparison } from './TrialOutcomeCard'
import type { TrialReview } from './trialComparison'
import { ScreeningFlow } from './ScreeningFlow'
import { assessmentLines } from './cohortReviews.ts'
import { screeningScope, screeningHistory } from './screeningDecisions'
import { SharedOrigin } from './SharedChats'
import { PathwayFigures } from './PathwayFigures'
import { ReconciliationPanel, type AnalysisInput } from './ReconciliationPanel'
import { EstimatePlot } from './EstimatePlot'
import { linkCitations, repeatedSources, statementLabels } from './citations'
import { RevisionLink, type OpenRun } from './RunReplay'
import { CohortSource, Discussion, type LiteratureAction } from './CohortLiterature'
import { PipelineCard } from './PipelineCard'
import { download, checkedAnswer, interpretationText, coverageLabel, retryWithTerms, type PipelineChoice } from './api'
import { RecoveredResult } from './RecoveredResult'
import { ProjectComparison, ShareComparison } from './ProjectComparison'
import { ResultCard } from './ChatResult'
import { CitationReview, type RecheckOptions, type InvestigateOptions } from './CitationReview'
import { reviewFields } from './reviewTable'
import { StudyScreen, ScreeningLog } from './StudyScreen'
import { StudyReview } from './StudyReview'
import { ReviewActions } from './ReviewActions'
import { gapDraft, revisionLabel, type ReviewChoice } from './followup'
import { exclusionText, sourceLabel, referenceLine, searchCoverage, fullPubMedSearch } from './publications'
import { StudyMap } from './StudyMap'
import { TopicScreen } from './TopicScreen'
import { PublicationAlerts } from './PublicationAlerts'
import { createContext, lazy, Suspense, useContext, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ArrowUpRight,
  Bookmark,
  BookMarked,
  Check,
  CircleCheck,
  Clock3,
  Database,
  History,
  ChevronDown,
  Copy,
  FileText,
  Library,
  NotebookPen,
  RotateCcw,
  X,
} from 'lucide-react'
import { GenomicEvidence } from './GenomicEvidence'
import type { Source, Turn, EvidenceDecision } from './api'
import { providerNames, effortName } from './ResearchOptions'
import { Mark } from './Art'
import { turnCallLabel } from './usage'
import {
  decisionLabel,
  openQuestions,
  discoveryLabel,
  investigationLog,
  recoveryLabel,
  searchLabel,
  searchPolicyLabel,
  requestLabel,
  screenLabel,
} from './api'
import { useVisibleRead, type Receipt } from './Notifications'
import { Funding } from './FundingTable'
import { PublicationInventory } from './PublicationInventory'
import { TrialInventory } from './TrialInventory'
import { RecipientFunding } from './RecipientFunding'
import { linkedCounts } from './funding'
import { Timeline } from './PublicationTimeline'
import { modes, trialMention } from './prompts'

const InvestigationReport = lazy(() => import('./InvestigationReport'))

function LeadPapers({
  decision,
  sources,
  inspect,
}: {
  decision?: EvidenceDecision
  sources: Source[]
  inspect: (index: number) => void
}) {
  if (decision?.action !== 'search' || decision.option === undefined || !decision.concept)
    return null
  return (
    <span className="lead-papers">
      {[decision.basisKey, decision.contrastKey].map((key, index) => {
        if (!key) return null
        const n = sources.findIndex((s) => s.key === key)
        if (n < 0) return <small key={key}>{key} is no longer in the retained records.</small>
        return (
          <button key={key} className="link" type="button" onClick={() => inspect(n)}>
            {index ? 'Compare with' : 'View term source'} [{n + 1}]
          </button>
        )
      })}
    </span>
  )
}

export type Inspect = (index: number, at?: number, note?: number) => void
type Opened = { index: number; at?: number; note?: number }

const AnswerContext = createContext<{ turn: Turn; inspect: Inspect; opened?: Opened } | null>(null)

function Citation({ href, children }: { href?: string; children?: ReactNode }) {
  const { turn, inspect, opened } = useContext(AnswerContext)!
  const reading = turn.plan.reading
  const [, n, at] = href?.match(/^#record-(\d+)(?:-(\d+))?$/) ?? []
  const index = Number(n) - 1
  const record = turn.sources[index]
  if (!record)
    return href?.startsWith('#record-') ? (
      <span className="invalid" title="Unmatched citation">
        [?]
      </span>
    ) : (
      <>{children}</>
    )
  const note = at ? noteAt(reading, index + 1, Number(at)) : undefined
  if (note)
    return (
      <button
        className="cite"
        aria-current={(opened?.index === index && opened.at === Number(at)) || undefined}
        title={(note.says || note.quote) + '\n' + record.title}
        aria-label={'Open paper ' + (index + 1) + ', ' + note.where}
        onClick={() => inspect(index, Number(at))}
      >
        {index + 1} · {shortLabel(note.label)}
      </button>
    )
  const anyRead = reading?.papers.some((p) => readPaper(turn, p.source))
  return (
    <button
      className="cite"
      data-web={record.kind === 'Web search'}
      data-abstract={anyRead && !readPaper(turn, index + 1)}
      title={record.title}
      aria-label={'Open ' + sourceLabel(record) + ' source ' + (index + 1)}
      onClick={() => inspect(index)}
    >
      {sourceLabel(record)} {index + 1}
    </button>
  )
}

// New functions on each render would replace every citation, and the keyboard would lose its place.
const answerPlugins = [remarkGfm]
const answerParts = {
  img: () => null,
  a: Citation,
  table: ({ children }: { children?: ReactNode }) => (
    <div className="table-wrap">
      <table>{children}</table>
    </div>
  ),
}

function Answer({ turn, inspect, opened }: { turn: Turn; inspect: Inspect; opened?: Opened }) {
  const text = linkCitations(turn.answer, !!turn.plan.reading)
  return (
    <div className="markdown">
      <AnswerContext value={{ turn, inspect, opened }}>
        <Markdown remarkPlugins={answerPlugins} skipHtml components={answerParts}>
          {text}
        </Markdown>
      </AnswerContext>
    </div>
  )
}

function stepStatus(turn: Turn, focus: string, active: boolean) {
  if (turn.plan.finished?.includes(focus)) return 'Saved'
  if (turn.status !== 'running' || turn.plan.stopReason) return 'Not run'
  if (active && turn.plan.resumeAt === 'search') return 'Queued'
  return active ? 'Searching…' : 'Pending'
}

function waitingForFollowUp(turn: Turn) {
  if (turn.plan.orchestrated) return !turn.plan.stopReason
  const last = turn.plan.queries?.at(-1)
  return (
    (turn.plan.registration || turn.plan.decision?.action === 'search') &&
    !turn.searches.some((s) => s.focus === last?.focus)
  )
}

function InvestigationStages({ turn, progress }: { turn: Turn; progress: string }) {
  const { resumeAt, synthesisSaved } = turn.plan
  let synthesis =
    turn.sources.length && !waitingForFollowUp(turn) && (!turn.plan.adaptive || turn.plan.decision)
      ? 'Writing…'
      : 'Pending'
  if (synthesisSaved) synthesis = 'Saved'
  else if (resumeAt === 'synthesis') synthesis = 'Queued'
  if (turn.plan.studyReview && !turn.plan.studyTable) synthesis = 'Pending'
  if (progress === 'Checking study findings against publication excerpts') synthesis = 'Selecting results…'
  if (turn.plan.orchestrated && !turn.plan.stopReason) synthesis = 'Pending'
  let review = synthesisSaved ? 'Checking…' : 'Pending'
  if (resumeAt === 'review') review = 'Queued'
  return (
    <>
      {turn.plan.studyReview && (
        <li>
          <span>Extract study passages</span>
          {turn.plan.studyTable
            ? 'Saved'
            : resumeAt === 'extraction'
              ? 'Queued'
              : turn.sources.length
                ? 'Selecting…'
                : 'Pending'}
        </li>
      )}
      <li>
        <span>Compare findings</span>
        {synthesis}
      </li>
      <li>
        <span>{turn.plan.queries?.[0]?.secondReading ? 'Check findings and citations' : 'Review citations'}</span>
        {review}
      </li>
    </>
  )
}

const ScatterLab = lazy(() => import('./ScatterLab'))

export function Exchange({
  reportOptions,
  trialSaved,
  draftWatch,
  askAbout,
  askPoint,
  findingAction,
  reviewPipeline,
  reviewDeadline,
  draftPipeline,
  refineInvestigation,
  literature,
  compareMeasurements,
  currentProject,
  restoreChart,
  openRun,
  chartLink,
  findPapers,
  reportPapers,
  checkTrial,
  changeCode,
  saveMethod,
  openMethod,
  investigateFurther,
  reproduceCode,
  repeats,
  research,
  decisions,
  inventoryTurns,
  reviewInventory,
  screeningProject,
  scatterPilot,
  plotSource,
  turn,
  acknowledge,
  visible,
  progress,
  inspect,
  opened,
  retry,
  suggestedSearch,
  searchRecovery,
  recheck,
  investigate,
  original,
  jump,
  saveNote,
  evidenceProjects,
  busy,
  decide,
  deciding,
  addPapers,
  readLimit = 0,
  comparePapers,
  changeTable,
  tableColumns = 0,
}: {
  addPapers?: import('./AddPaper').AddPapers
  // How many papers one question reads.
  readLimit?: number
  comparePapers?: () => void
  changeTable?: ChangeTable
  tableColumns?: number
  reportOptions: {
    preview?: () => void
    rerun?: AnalysisInput
    choices: import('./chartRecall').SavedResult[]
    investigate?: import('./expressionDiscussion').DiscussionAction
    analyze?: () => void
    plan?: () => void
    destination?: string
  }
  trialSaved: (review: TrialReview) => void
  openRun?: OpenRun
  restoreChart?: () => void
  reviewDeadline?: string
  reviewPipeline?: (action: PipelineChoice) => void
  compareMeasurements?: (artifact: string, visits?: boolean) => void
  literature?: LiteratureAction
  draftPipeline?: (question: string) => void
  refineInvestigation?: (draft?: string) => void
  currentProject?: string
  findingAction?: import('./FindingInvestigation').FindingAction
  askPoint?: import('./PathwayFigures').AskPoint
  draftWatch?: () => void
  askAbout?: (point?: import('./chatFigures').Focus) => void
  inventoryTurns?: Turn[]
  decisions?: import('./publicationInventoryData').Decisions
  screeningProject?: string
  reviewInventory?: (request: import('./publicationInventoryData').ReviewSelection) => void
  findPapers?: FindPapers
  reportPapers?: (request: PaperRequest) => void
  checkTrial?: (paper: PaperChoice) => void
  changeCode?: (again: boolean) => void
  saveMethod?: () => void
  openMethod?: (id: string) => void
  investigateFurther?: () => void
  reproduceCode?: () => void
  repeats?: Turn[]
  // For the questions of a research task.
  research?: {
    root?: Turn
    stage: string
    // What each running step does, by its question.
    stages: Record<string, string>
    act?: (action: TaskAction) => Promise<boolean>
    answerBelow?: boolean
    ask?: (question: string) => void
    openChat?: (chat: string, run: string) => void
  }
  scatterPilot?: boolean
  plotSource?: (source?: import('./xyz').PlotSource) => void
  acknowledge: (items: Receipt[]) => Promise<void>
  visible: boolean
  decide: (action: ReviewChoice, terms?: string[]) => void
  deciding: boolean
  turn: Turn
  progress: string
  inspect: Inspect
  // The source and citation that are open beside the chat.
  opened?: Opened
  retry: () => void
  searchRecovery?: Recovery
  suggestedSearch?: { source: string; review: () => void }
  recheck?: RecheckOptions
  investigate?: InvestigateOptions
  original?: Turn
  jump: (id: string, index?: number, point?: string) => void
  chartLink?: { index: number; revision: number }
  evidenceProjects?: import('./api').Project[]
  saveNote?: () => void
  busy: boolean
}) {
  const publicationLabel = (n: number) =>
    (turn.sources[n - 1]?.kind === 'PubMed Central' ? 'PMC ' : 'PubMed ') + n
  useVisibleRead(turn, visible && !!turn.unread, acknowledge)
  const [copied, setCopied] = useState(false)
  const expanded = turn.searches.find((s) => s.expandedWithout)
  const pubmedResults = !turn.plan.reviewOf && fullPubMedSearch(
    expanded ? turn.searches.filter((s) => s !== expanded) : turn.searches,
  )
  const broaderResults = !turn.plan.reviewOf && expanded && fullPubMedSearch([expanded])
  const [reportOpen, setReportOpen] = useState<boolean | 'combined'>(false)
  const interpretation = turn.checkedConclusion?.interpretation
  const draft = cohortDraft(turn)
  const linkedAnalysis = turn.plan.findingRef && reportOptions.choices.find(
    ({turn: source}) => source.id === turn.plan.findingRef?.turn && (source.plan.evidencePlan || turn.plan.findingRef?.clinical || turn.plan.findingRef?.kind === 'pathway'),
  )
  const priorStatus = useRef(turn.status)
  useEffect(() => {
    const finished = priorStatus.current !== 'complete' && turn.status === 'complete'
    priorStatus.current = turn.status
    if (finished && turn.plan.findingRef?.kind === 'stored' && !turn.plan.reviewOf &&
        turn.plan.checkpoint === 'approved' && requestedStoredReport(turn.question)) {
      setReportOpen('combined')
    }
  }, [turn.status, turn.question, turn.plan])
  const storedReport = reportOpen === 'combined' && turn.plan.findingRef?.kind === 'stored' && linkedAnalysis
  const investigationReport = reportOpen && (
    <Suspense fallback={<span role="status">Opening report…</span>}>
      <InvestigationReport
        key={(reportOptions.destination ?? turn.id) + String(reportOpen)}
        inline={storedReport ? {
          question: turn.question, figures: true, evidence: true,
          results: [storedReport.turn.id], investigations: [],
        } : undefined}
        run={reportOptions.destination ?? turn.id}
        choices={storedReport ? [storedReport] : reportOptions.choices}
        investigate={reportOptions.investigate}
        cohortIds={reportOpen === 'combined' ? (turn.plan.findingRef?.clinical && (linkedAnalysis?.source.figure || linkedAnalysis?.source.storedPlan) ? [linkedAnalysis.turn.id]: turn.plan.findingRef?.cohort?.inputs.map(s => s.turn)) : undefined}
        analyze={reportOptions.analyze}
        plan={reportOptions.plan}
        initial={storedReport ? undefined : reportOptions.destination ? turn.id : reportOpen === 'combined' ? linkedAnalysis?.turn.id : undefined}
        close={() => setReportOpen(false)}
      />
    </Suspense>
  )
  const running = turn.status === 'running'
  const claim = turn.plan.claimRef
  const repeated = repeatedSources(turn)
  const projectLink = turn.plan.projectLink
  const savedPaper = turn.plan.paperTrial
  const links = projectLink && turn.searches[0]
  const sample =
    links && links.count != null && links.count > links.limit
      ? 'Solvio checked up to ' +
        links.limit +
        ' of ' +
        links.count.toLocaleString() +
        ' publication links reported by RePORTER.'
      : ''
  const candidates = checkTrial ? paperChoices(turn) : []
  const portfolio = turn.searches[0]?.portfolio
  const registry = turn.searches[0]?.registry
  const bibliography = turn.searches[0]?.bibliography
  const registration = turn.plan.registration
  const decision = turn.plan.nextDecision ?? turn.plan.decision
  const revisedComparison = turn.plan.revision?.status === 'applied' ? turn.plan.revision.comparison : undefined
  const discovery = turn.plan.discovery
  const otherEstimates = turn.claimAudit?.recoveredEstimates?.filter(estimate =>
    !turn.checkedConclusion?.items.some(item =>
      item.statement === estimate.statement && item.source === estimate.source))
  const estimateArchive = turn.plan.queries?.[0]?.estimateArchive
  const wholePapers = turn.plan.queries?.find((q) => q.readPapers)?.readPapers
  const studyPlan = turn.plan.queries?.find((q) => q.readDatasets)?.readDatasets
  const findingCalls = turn.plan.queries?.[0]?.extractFindings ? 1 : 0
  const secondReadCalls = turn.plan.queries?.[0]?.secondReading ? 1 : 0
  const screeningCalls = discovery
    ? discovery.limit * (turn.plan.queries?.[0]?.screeningBatches ?? 0)
    : (turn.plan.queries?.reduce((n, q) => n + (q.screeningBatches ?? 0), 0) ?? 0)
  const retryCalls = turn.plan.queries?.[0]?.retryResponse ? 1 : 0
  const investigationCalls = turn.plan.queries?.[0]?.estimateExtraction ? screeningCalls + 1 : (discovery ? discovery.limit + 2 : 5) + screeningCalls + findingCalls + secondReadCalls + retryCalls
    + (turn.plan.queries?.[0]?.reviseConclusion ? 3 : 0)
    + Number(!!turn.plan.queries?.[0]?.conclusionAudit) + Number(!!turn.plan.queries?.[0]?.recoverPrimary) + (turn.plan.queries?.[0]?.checkCoverage ? 2 : 0)
  const proposal =
    decision?.action === 'search' && decision.option === undefined ? decision : undefined
  const basis = proposal && turn.sources[proposal.basis - 1]
  const searching =
    running && turn.plan.finished && (!turn.searches.length || waitingForFollowUp(turn))
  const recovery = recoveryLabel(turn.plan)
  async function copy() {
    await navigator.clipboard.writeText(
      checkedAnswer(turn) +
        (turn.plan.scatterCode ? '\n\n' + turn.plan.scatterCode : '') +
        '\n\n' +
        turn.sources.map(referenceLine).join('\n') +
        passageLines(turn).map((line, i) => (i ? '\n' : '\n\nCited passages\n') + line).join(''),
    )
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }
  const execution =
    turn.plan.pipelineReview?.action === 'execute' ? turn.plan.pipelineReview : undefined
  if (
    turn.plan.pipelineReview &&
    !(execution && turn.status === 'complete' && turn.attachment?.chart)
  ) {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        {(turn.plan.pipelineReview.action === 'preview' ||
          turn.plan.pipelineReview.action === 'propose') &&
          turn.plan.pipelineReview.requested && <div className="question">{turn.question}</div>}
        <PipelineCard
          turn={turn}
          review={turn.plan.pipelineReview}
          decide={reviewPipeline}
          deadline={reviewDeadline}
          literature={literature}
          draft={draftPipeline}
          compare={compareMeasurements}
          progress={progress}
          jump={jump}
        />
      </article>
    )
  }
  if (turn.plan.generated?.kind === 'method') {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        <MethodSaved turn={turn} plan={turn.plan.generated} progress={progress} open={openMethod} />
      </article>
    )
  }
  if (turn.plan.generated?.kind === 'reproduce') {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        <Reproduced turn={turn} plan={turn.plan.generated} progress={progress} jump={jump} />
      </article>
    )
  }
  if (turn.plan.comparison) {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        <div className="question">{turn.question}</div>
        <PaperTable
          turn={turn}
          progress={progress}
          busy={busy}
          open={(source, note) => inspect(source - 1, undefined, note)}
          opened={opened && { source: opened.index + 1, note: opened.note }}
          change={changeTable}
          most={tableColumns}
        />
        {turn.notice && <p className="notice">{turn.notice}</p>}
        <div className="tools">
          <button className="subtle" onClick={() => inspect(-1)}>
            <Library />
            {turn.sources.length} sources
          </button>
          {!running && turn.answer && (
            <button className="icon" title={copied ? 'Copied' : 'Copy with references'} onClick={copy}>
              {copied ? <Check /> : <Copy />}
            </button>
          )}
          {saveNote && turn.status === 'complete' && (
            <button className="icon" title="Add answer to project notes" onClick={saveNote}>
              <NotebookPen />
            </button>
          )}
        </div>
      </article>
    )
  }
  const task = planOf(turn)
  if (task) {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        <ResearchTaskCard
          turn={turn}
          task={task}
          progress={progress}
          stage={research?.stage ?? ''}
          stages={research?.stages ?? {}}
          act={research?.act}
          answerBelow={research?.answerBelow}
          jump={jump}
          openChat={research?.openChat}
        />
      </article>
    )
  }
  if (turn.plan.generated?.kind === 'next' || turn.plan.generated?.kind === 'report') {
    const { kind, report } = turn.plan.generated
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        {kind === 'next' ? (
          <NextStep turn={turn} progress={progress} />
        ) : (
          <ReportView
            turn={turn}
            report={report}
            task={research?.root && planOf(research.root)}
            root={research?.root?.id}
            planner={research?.root?.model}
            progress={progress}
            jump={jump}
            ask={busy ? undefined : research?.ask}
            openChat={research?.openChat}
          />
        )}
      </article>
    )
  }
  if (turn.plan.generated) {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        <CodeResult
          turn={turn}
          plan={turn.plan.generated}
          progress={progress}
          change={busy ? undefined : changeCode}
          saveMethod={busy ? undefined : saveMethod}
          investigate={busy ? undefined : investigateFurther}
          reproduce={busy ? undefined : reproduceCode}
          repeats={repeats}
          jump={jump}
          openMethod={openMethod}
          saveNote={turn.status === 'complete' ? saveNote : undefined}
        />
      </article>
    )
  }
  if (turn.plan.savedAnalysis && turn.plan.recoveredRef) {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        {(!turn.plan.recoveredRef.kind || running) && <h3>{turn.question}</h3>}
        {running ? (
          <p role="status">Checking project figure…</p>
        ) : turn.status !== 'complete' ? (
          <p>{turn.notice || 'Could not link this result.'}</p>
        ) : !currentProject || currentProject !== turn.project_origin ? (
          <p>Figure unavailable outside the original project.</p>
        ) : turn.plan.recoveredRef.kind === 'expression' ? (
          <ProjectComparison
            key={chartLink?.revision}
            project={currentProject}
            {...turn.plan.recoveredRef}
            initial={chartLink?.index}
            ask={busy ? undefined : askAbout}
          />
        ) : (
          <>
            <RecoveredResult
              project={currentProject}
              {...turn.plan.recoveredRef}
              ask={busy ? undefined : askAbout}
            />
            <small>
              Linked from project Artifacts · No model call. Questions send the summary and bin
              counts to your selected model.
            </small>
          </>
        )}
      </article>
    )
  }
  const release=turn.plan.studyRelease
  const releaseDetails=release && <>
    <button className="link" onClick={()=>jump(release.baseline)}>View original analysis</button>
    {release.reuse && <p>Reused by request · {release.reuse.originals.map(f=>f.name+' v'+f.number).join(', ')} from the original analysis.</p>}
    {release.validation && <details open={turn.status==='failed'}>
      <summary>Study checks · {release.label}</summary>
      <StudyCheckReport report={release.validation} />
    </details>}
  </>
  if(release && turn.status==='failed')return <article className="exchange" id={'run-'+turn.id} tabIndex={-1}>
    <div className="question">{turn.question}</div>
    <p className="notice">{turn.notice}</p>
    {releaseDetails}
  </article>
  if (turn.plan.savedAnalysis && turn.attachment?.chart) {
    return (
      <article className="exchange" id={'run-' + turn.id} tabIndex={-1}>
        {turn.question !== turn.attachment.chart.title && (
          <div className="question">{turn.question}</div>
        )}
        {releaseDetails}
        {turn.attachment.run?.planning && <p className="task-plan">
          <strong>Analysis plan · </strong>{planNotes(turn.attachment.run.planning)}
        </p>}
        {turn.plan.replayOf && original?.attachment && (
          <RevisionLink
            previous={original.attachment}
            current={turn.attachment}
            jump={() => jump(original.id)}
          />
        )}
        {execution && (
          <div className="pipeline-decision">
            <div>
              <strong>
                {execution.reconnected ? 'Recovered run verified' : 'Synthetic run verified'} ·{' '}
                {execution.tasks} tasks completed
              </strong>
              <p>
                nf-core/differentialabundance 2.0.0 ·{' '}
                {execution.verified && new Date(execution.verified).toLocaleString()}
              </p>
              <button className="link" onClick={() => jump(execution.proposal)}>
                View original plan
              </button>{' '}
              ·{' '}
              <button className="link" onClick={() => jump(execution.after)}>
                View runner check
              </button>
              <details>
                <summary>Execution details</summary>
                <p>
                  Run ID <code>{execution.run}</code>
                </p>
                <p>
                  Proposal SHA-256 <code>{execution.digest}</code>
                </p>
                {execution.observed && 'host' in execution.observed && execution.observed.host && (
                  <p>
                    At launch · {execution.observed.host.cpus} CPUs ·{' '}
                    {execution.observed.host.freeMiB} MiB free · {execution.observed.matched} images
                    verified
                  </p>
                )}
                <p>
                  Both comparison tables matched the reviewed synthetic example. The plot uses the
                  verified Basal vs Luminal table.
                </p>
              </details>
            </div>
          </div>
        )}
        {turn.plan.evidencePlan && !findingAction && turn.status === 'complete' && !busy && (
          <p className="fine">Analysis saved. To continue with PubMed, finish any pending review, clear other context and check that PubMed is enabled.</p>
        )}
        <ResultCard
          sensitivity={release?.sensitivity ?? undefined}
          siteFindings={turn.plan.siteFindings}
          investigate={findingAction}
          restore={turn.status === 'complete' ? restoreChart : undefined}
          open={turn.status === 'complete' && !busy ? openRun : undefined}
          key={chartLink?.revision}
          initial={chartLink?.index}
          result={{ ...turn.attachment, chart: turn.attachment.chart }}
          ask={turn.status === 'complete' && !busy ? askAbout : undefined}
        >
          {turn.status === 'complete' &&
            turn.attachment.pipelineResult &&
            evidenceProjects &&
            (turn.project_origin ?? undefined) === currentProject && (
              <ShareComparison
                turn={turn.id}
                projects={evidenceProjects.filter(
                  (p) => !currentProject || p.id === currentProject,
                )}
              />
            )}
        </ResultCard>
        {reportOptions.preview && (
          <button className="subtle" onClick={reportOptions.preview}>
            <FileText size={16} /> Create report
          </button>
        )}
        {reportOptions.destination && (
          <>
            <button className="subtle" onClick={() => setReportOpen(true)}>
              <FileText size={16} />{' '}
              {turn.plan.investigationRef
                ? 'Include summary in original investigation report'
                : 'Include summary in latest investigation report'}
            </button>
            {turn.plan.investigationRef && (
              <button className="link" onClick={() => jump(turn.plan.investigationRef!)}>
                View investigation
              </button>
            )}
            {investigationReport}
          </>
        )}
        {draftWatch && turn.status==='complete' && turn.attachment.joinedSource && turn.attachment.storedPlan?.method==='investigation' && turn.attachment.storedPlan.unit!=='updated' && (
          <button className="link" type="button" onClick={draftWatch}>Draft a background study request</button>
        )}
        <small className="analysis-save-status">
          {running
            ? 'Saving…'
            : turn.status === 'complete'
              ? turn.attachment.objectivePlanner && turn.attachment.storedPlan ? 'Saved in chat · Model-assisted plan · Storage runner'
                : turn.attachment.run?.settings.kind === 'adjustedCohorts' || turn.attachment.run?.planning || (turn.attachment.run?.settings.kind === 'workflowComparison' && turn.attachment.run.settings.plan.investigation) ? 'Saved in chat · Model-assisted plan · Local calculation' : 'Saved in chat · No model call'
              : turn.notice || 'Save interrupted'}
        </small>
      </article>
    )
  }
  return (
    <article className="exchange" id={turn.id ? `run-${turn.id}` : undefined} tabIndex={-1}>
      <div className="question">
        {!!turn.id && turn.plan.pictures && <QuestionPictures turn={turn.id} pictures={turn.plan.pictures} />}
        {turn.plan.pdfs && !turn.plan.updateOf && <QuestionPapers papers={turn.plan.pdfs} />}
        {turn.plan.analysisRef ? (
          <button
            type="button"
            className="link"
            onClick={() =>
              jump(
                turn.plan.analysisRef!,
                turn.plan.analysisFocus ?? turn.attachment?.selection?.index,
                turn.plan.publishedPoint,
              )
            }
          >
            ↗{' '}
            {turn.plan.publishedPoint
              ? 'Published comparison · ' + turn.attachment?.name.replace(/\.txt$/, '')
              : turn.plan.recoveredRef?.kind === 'expression'
              ? 'Project comparison'
              : turn.plan.recoveredRef
                ? 'Week 8 fatigue · Project figure'
                : turn.attachment?.chart?.title || 'Saved analysis'}
            {turn.attachment?.selection ? ' · ' + turn.attachment.selection.label : ''}
          </button>
        ) : (
          turn.attachment && (
            <div className="file">
              <FileText />
              {turn.attachment.name}
            </div>
          )
        )}
        {turn.plan.publishedPoint && turn.attachment && (
          <details>
            <summary>Selected observation</summary>
            <p>{turn.attachment.text}</p>
          </details>
        )}
        {turn.plan.findingRef?.cohortReport ? (
          <div>
            {turn.plan.findingRef.cohort?.inputs.map((s,i) => (
              <button key={s.turn} type="button" className="link" onClick={()=>jump(s.turn)}>
                ↗ C{i+1} · {turn.plan.findingRef?.cohortReport?.inputs[i]}
              </button>
            ))}
            {!draft && <p>{turn.plan.findingRef.cohortReport.results}</p>}
          </div>
        ) : turn.plan.findingRef && (
          <div>
            <button
              className="link"
              onClick={() => jump(turn.plan.findingRef!.turn, ['statistic', 'pathway', 'stored', 'replication', 'quantitative'].includes(turn.plan.findingRef!.kind) ? undefined : turn.plan.findingRef!.index)}
            >
              ↗ {turn.plan.findingRef.observation.analysis} ·{' '}
              {turn.plan.findingRef.observation.label}
            </button>
            <p>{turn.plan.findingRef.observation.detail}</p>
            {turn.plan.findingRef.pathwaySet?.slice(1).map((r) => (
              <p key={r.index}><strong>{r.label}</strong> · {r.detail}</p>
            ))}
            <small>
              {turn.plan.findingRef.kind === 'quantitative'
                ? 'PubMed receives the two search concepts and follow-up terms. The model reviews public evidence. Solvio checks numbers against the source before comparing with your saved estimate.'
                : turn.plan.findingRef.kind === 'replication'
                ? 'PubMed receives general methods terms. The comparison uses the saved cohort checks and retained abstracts.'
                : turn.plan.findingRef.kind === 'stored'
                ? 'Review the public search terms. The model receives your question and this aggregate result at synthesis. File contents stay out of the search.'
                : 'Researcher-supplied results · Used for comparison only. The model receives the selection at synthesis.'}
            </small>
          </div>
        )}
        {turn.plan.findingRef?.genomic && turn.status !== 'complete' && (
          <GenomicEvidence
            context={turn.plan.findingRef.genomic}
            validation={turn.plan.findingRef.validation}
            result={turn.plan.referenceReview}
          />
        )}
        {turn.question}
        {turn.attachment?.selection && (
          <details>
            <summary>Selected values</summary>
            <p>{turn.attachment.selection.detail}</p>
          </details>
        )}
      </div>
      <div className="byline">
        <Mark size={23} />
        Solvio{' '}
        <span>
          {turn.plan.alternativePlan ? 'Analysis proposal · No model call' : turn.plan.alternative ? 'Alternative analysis · Browser calculation' : turn.plan.methodsReview ? 'Robustness checks · No model call' : turn.plan.siteReview ? 'Saved site estimates · No model call' : <>
          {turn.plan.reviewOf
            ? 'Citation recheck'
            : turn.mode === 'collection'
              ? 'Project library'
              : turn.mode === 'research' ? 'Research' : turn.mode === 'chat' ? 'Chat' : modes[turn.mode].label}{' '}
          · {providerNames[turn.provider]} / {turn.model}{' '}
          {turn.reasoning !== 'default' && ' · Reasoning ' + effortName(turn.reasoning)}
          </>}
        </span>
      </div>
      {turn.plan.alternative && turn.plan.analysisRef && (
        <div className="plan">
          <button className="link" onClick={() => jump(turn.plan.analysisRef!)}>View original analysis</button>
          <button className="link" onClick={() => download('alternative-analysis.md',
            turn.answer + '\n\nInput SHA-256 · ' + turn.plan.alternative!.input, 'text/markdown')}>Download comparison</button>
        </div>
      )}
      {turn.plan.cohortEvidence && (
        <CohortSource evidence={turn.plan.cohortEvidence} jump={jump} inspect={inspect} />
      )}
      {turn.plan.brief && (
        <details className="trace context-used">
          <summary>
            Reviewed brief · {turn.plan.brief.basis.length}{' '}
            {turn.plan.brief.basis.length === 1 ? 'turn' : 'turns'}
          </summary>
          <p style={{ whiteSpace: 'pre-wrap' }}>{turn.plan.brief.text}</p>
          {[...turn.plan.brief.basis].reverse().map((id, i) => (
            <button className="link" key={id} onClick={() => jump(id)}>
              View T{i + 1}{' '}
            </button>
          ))}
        </details>
      )}
      {claim && (
        <div className="plan">
          <b>Claim follow-up</b>{' '}
          <button
            className="link"
            onClick={() => {
              const id = claim.turn + '-claim-' + claim.statement
              jump(document.getElementById('run-' + id) ? id : claim.turn)
            }}
          >
            View original statement {claim.statement}
          </button>
          {' · '}
          {statementLabels[claim.status]}
          {!!repeated.length && (
            <p>
              Also retrieved in the original search{' '}
              {repeated.map((n) => (
                <button className="link" key={n} onClick={() => inspect(n - 1)}>
                  [{n}]
                </button>
              ))}
            </p>
          )}
        </div>
      )}
      {turn.plan.briefRef && (
        <button className="link" onClick={() => jump(turn.plan.briefRef!)}>
          View brief used
        </button>
      )}
      {turn.plan.fresh && <small>Earlier context cleared</small>}
      {turn.plan.window && (turn.plan.window.kept > 0 || !turn.plan.updateOf) && (
        <details className="trace">
          <summary>
            Chat context · {turn.plan.window.kept} prior{' '}
            {turn.plan.window.kept === 1 ? 'turn' : 'turns'}
            {turn.plan.window.dropped ? ' · ' + turn.plan.window.dropped + ' removed to fit' : ''}
          </summary>
          <p>
            Estimated input {turn.plan.window.estimate.toLocaleString()} tokens ·{' '}
            {turn.plan.window.reserve.toLocaleString()} reserved for reply ·{' '}
            {turn.plan.window.window?.toLocaleString() || 'Unknown'} context limit
          </p>
        </details>
      )}
      {original && (
        <p className="reviewer-detail">
          Saved evidence ·{' '}
          <button className="link" onClick={() => jump(original.id)}>
            View original answer
          </button>{' '}
          · {new Date(original.created).toLocaleString()}
        </p>
      )}
      {turn.reviewer && !turn.plan.reviewOf && (
        <p className="reviewer-detail">
          Citation reviewer · {providerNames[turn.reviewer.provider]} / {turn.reviewer.model} ·{' '}
          {turn.reviewer.route} · Reasoning {effortName(turn.reviewer.reasoning)}
          {turn.reviewer.route !== turn.route && turn.status === 'awaiting' && (
            <strong>
              {' '}
              {turn.plan.queries?.[0]?.claimChecks
                ? '· Approval sends the question, draft, any revision and public study excerpts to this reviewer for claim and conclusion checks.'
                : turn.plan.queries?.[0]?.reviseConclusion
                ? '· Approval lets this reviewer check cited claims and, for a revision, the question, revised answer and public study excerpts.'
                : '· Approval includes sending cited claims and source excerpts to this reviewer.'}
            </strong>
          )}
        </p>
      )}
      {turn.plan.sharedContext && <SharedOrigin origin={turn.plan.sharedContext} />}
      {turn.project_context && Object.keys(turn.project_context).length > 0 && (
        <details className="trace context-used">
          <summary>
            <ChevronDown size={15} />
            Project context used
          </summary>
          {Object.entries(turn.project_context).map(([key, text]) => (
            <p key={key}>
              <b>
                {key === 'sharedExcerpt'
                  ? 'Shared excerpt'
                  : key === 'notes'
                    ? 'Notes'
                    : 'Instructions'}
              </b>
              <br />
              {text}
            </p>
          ))}
        </details>
      )}
      {turn.status === 'awaiting' && turn.plan.screening ? (
        <StudyScreen
          key={turn.plan.reviewId}
          screen={turn.plan.screening}
          suggestions={turn.plan.suggestions}
          sources={turn.sources}
          expires={turn.plan.expires}
          decide={decide}
          deciding={deciding}
        />
      ) : turn.status === 'awaiting' ? (
        <section className="search-review" aria-label="Review search plan">
          <h3>
            {turn.plan.orchestrated
              ? 'Review Auto investigation'
              : turn.plan.inventoryReview
                ? 'Review selected abstracts'
                : projectLink
                  ? projectLink.pmids
                    ? 'Review linked PubMed IDs'
                    : 'Find project publications'
                  : proposal
                    ? 'Review follow-up search'
                    : registration
                      ? 'Review registry lookup'
                      : turn.plan.traceTrial || turn.plan.adaptive
                        ? 'Review PubMed search'
                        : turn.mode === 'investigation'
                          ? 'Review investigation'
                          : 'Review search plan'}
          </h3>
          {turn.plan.multiStep && !turn.plan.orchestrated && (
            <div className="plan">
              <b>Multi-step research · Search {turn.plan.queries?.length} of up to 3</b>
              {turn.plan.nextDecision && <p>{decisionLabel(turn.plan.decision)}</p>}
            </div>
          )}
          {turn.plan.cohortEvidence ? (
            <p>
              Check your search terms before sending them. Approval also sends your question, the
              numbered aggregates above and eligible PubMed abstract passages to {turn.model} for
              interpretation.
              {turn.plan.cohortEvidence.discussionVersion === 1 &&
                ' If the draft cites publications, the same model will check those findings and search the retrieved abstracts for contrary evidence in a second call.'}
            </p>
          ) : turn.plan.inventoryReview ? (
            <p>
              Retrieve only the {turn.plan.inventoryReview.pmids.length} selected PubMed IDs below.{' '}
              {turn.plan.inventoryReview.assist
                ? 'The selected model will receive the review question and eligible abstract excerpts to suggest decisions.'
                : 'You will screen the abstracts manually before any model call.'}{' '}
              You decide which papers advance to extraction, synthesis and citation review.
              {turn.plan.fundingLinks &&
                ' The synthesis model also receives core project numbers and citation associations for the selected evidence.'}
            </p>
          ) : projectLink?.projects ? (
            <>
              <p>{projectLink.projects.map((p) => p.coreProject).join(' · ')}</p>
              <p>
                {projectLink.pmids
                  ? 'Only the selected PubMed IDs go to NCBI. The model receives your question, core project numbers, link counts and eligible excerpts for a cited report.'
                  : 'Only core project numbers go to NIH RePORTER. Solvio checks up to 2,000 links per project in descending PMID order and groups shared PubMed IDs. You choose which abstracts to retrieve afterward.'}
              </p>
              <p>Links can span award years. They cannot establish which award funded a finding.</p>
            </>
          ) : projectLink ? (
            <>
              <p>
                Application {projectLink.applicationId} · Core project{' '}
                <strong>{projectLink.coreProject}</strong>
              </p>
              <p>
                {projectLink.pmids
                  ? 'Approval sends the listed IDs to PubMed. The selected model receives the question, project number and eligible abstracts.'
                  : 'Approval sends the core project number to NIH RePORTER. Review any linked PubMed IDs before fetching abstracts. This step uses no model.'}
              </p>
              <p>
                {sample && sample + ' '}Links may span multiple years and awards. They cannot
                establish which award funded a finding.
              </p>
            </>
          ) : proposal && basis ? (
            <>
              <p>
                {decisionLabel(proposal)} Inspect the paper and check the proposed terms before
                sending them to the public service.
              </p>
              <button className="trial-mention" onClick={() => inspect(proposal.basis - 1)}>
                <strong>
                  [{proposal.basis}] {basis.title}
                </strong>
                <span>
                  {basis.excerpt.slice(0, 220)}
                  {basis.excerpt.length > 220 && '…'}
                </span>
              </button>
              <p>Stopping keeps the papers and ends the investigation without writing a summary.</p>
            </>
          ) : registration ? (
            <>
              <p>
                {registration.paperKey
                  ? 'The model selected ' + registration.paperKey + ' for this check.'
                  : 'Solvio found one distinct trial ID in the retrieved abstracts.'}{' '}
                Check the mention before looking up <strong>{registration.id}</strong> on
                ClinicalTrials.gov. A mention alone cannot confirm a study match.
              </p>
              {registration.otherIds && (
                <p className="notice">
                  Other trial IDs appear in the search results. Verify this paper and ID before
                  approving.
                </p>
              )}
              {registration.citations.map((n) => {
                const source = turn.sources[n - 1]
                if (!source) return null
                const mention = trialMention(source.excerpt, registration.id)
                return (
                  <button key={n} className="trial-mention" onClick={() => inspect(n - 1)}>
                    <strong>
                      [{n}] {source.title}
                    </strong>
                    <span>
                      {mention ? (
                        <>
                          {mention.before}
                          <mark>{mention.id}</mark>
                          {mention.after}
                        </>
                      ) : (
                        source.excerpt
                      )}
                    </span>
                  </button>
                )
              })}
              {savedPaper && (
                <p>
                  Reusing the saved abstract for PMID {savedPaper.pmid}. Publication status has not
                  been refreshed. If a record matches, {turn.model} will receive the question, both
                  excerpts
                  {savedPaper.projects || savedPaper.coreProject
                    ? ' and linked core project numbers'
                    : ''}{' '}
                  for comparison. Solvio will check the citations.
                </p>
              )}
              <p>Only the ID will be searched. Your papers stay available if you stop here.</p>
            </>
          ) : turn.plan.studyReview ? (
            <p>
              <strong>
                {turn.plan.studyTemplate === 'outcomes'
                  ? 'Outcomes & follow-up'
                  : 'General study review'}
              </strong>
              <br />
              {reviewFields(turn.plan.studyTemplate)
                .map(([, name]) => name)
                .join(' · ')}
              <br />
              Approval sends the queries below to the listed services.{' '}
              {turn.plan.screenStudies &&
                'Solvio pauses for you to screen the results before sending any abstracts to the model. '}
              The answer model selects passages from up to five abstracts and compares them. The
              reviewer checks up to eight citations against the original excerpts. These three
              additional calls may incur charges. Results stay in this chat.
              {turn.plan.studyTemplate === 'outcomes' &&
                ' Solvio adds rule-based methods questions to the comparison without an extra model call.'}
            </p>
          ) : discovery ? (
            <>
              <p>
                <strong>{discoveryLabel(discovery)}</strong>
              </p>
              {turn.plan.findingRef?.kind === 'quantitative' ? (
                <>
                <p>Check the public terms for the exposure and outcome before sending them to PubMed. Both stay in each search. Solvio can add a method or study design to investigate missing or conflicting results. {discovery.review ? 'Review each search separately.' : 'Approval covers the follow-up searches.'}</p>
                {estimateArchive && (
                  <p>Solvio can send up to {estimateArchive.limit} linked article IDs to {estimateArchive.destination} in one PubMed Central request. The model can review public Results passages and up to {estimateArchive.tableRowLimit} table rows per paper.</p>
                )}
                </>
              ) : turn.plan.findingRef?.kind === 'replication' ? (
                <p>Search external validation studies and explore gaps in the evidence on population mix, missing measurements, calibration and sites.</p>
              ) : turn.plan.findingRef?.pathwaySet ? (
                <div>
                  <p>
                    One PubMed search per pathway. {discovery.review
                      ? 'Approve each search separately.'
                      : 'Approval covers all searches below, even if an earlier search returns no papers.'}
                  </p>
                  <ol>
                    {turn.plan.findingRef.pathwaySet.map((r) => (
                      <li key={r.index}>{r.label.split(' · ')[1]} AND {turn.plan.steps?.[0].terms[1]}</li>
                    ))}
                  </ol>
                  {turn.plan.queries?.[0]?.pathwayFollowup && <>
                    <p>Approval includes one extra PubMed search if a comparison remains unclear.
                      Solvio ranks up to 48 abstracts locally and can include six more excerpts
                      in the same synthesis and citation review. One extra model call can retry an interrupted draft or an incomplete citation review using the same evidence.</p>
                    {turn.plan.queries[0].pathwayArchive && (
                      <p>Solvio can send up to {turn.plan.queries[0].pathwayArchive.limit} linked article IDs in one
                        PubMed Central request to {turn.plan.queries[0].pathwayArchive.destination}. The model receives
                        selected Methods and Results passages alongside the abstracts.
                        {turn.plan.queries[0].pathwayArchive.tableRowLimit && ' Up to ' + turn.plan.queries[0].pathwayArchive.tableRowLimit + ' matching enrichment table rows per article can also be included.'}</p>
                    )}
                    <details>
                      <summary>Possible follow-up queries</summary>
                      <ul>{turn.plan.queries[0].pathwayFollowup.map(q => <li key={q}>{q}</li>)}</ul>
                    </details>
                  </>}
                </div>
              ) : decision ? (
                <p>
                  {decisionLabel(decision)} Review the next query before sending it.{' '}
                  <LeadPapers decision={decision} sources={turn.sources} inspect={inspect} />
                </p>
              ) : (
                <p>
                  Check the query for anything that shouldn’t leave your organization. Each follow-up keeps the topic{' '}
                  <strong>
                    {turn.plan.findingRef?.clinical || ['statistic', 'pathway'].includes(turn.plan.findingRef?.kind ?? '')
                      ? turn.plan.steps?.[0].terms.join(' AND ')
                      : turn.plan.steps?.[0].terms[0]}
                  </strong>{' '}
                  and uses a phrase from a newly retrieved title or excerpt when available.{' '}
                  {turn.plan.queries?.[0]?.emptyRetry && (
                    <>If the first search has zero matches, one search within this limit can use{' '}
                    <strong>{turn.plan.queries[0].emptyRetry}</strong>.{' '}</>
                  )}
                  {turn.plan.queries?.[0]?.allowDesignCheck && (
                    <>If the evidence looks one-sided, Solvio may keep both original terms and add a
                    study design from a paper for one check within this limit. </>
                  )}
                  {discovery.review
                    ? 'You approve each query separately.'
                    : 'Approval allows Solvio to send those new queries automatically to the selected databases.'}
                </p>
              )}
              <p>
                {turn.plan.continuation && (
                  <>Round {turn.plan.continuation.round} · New approval required. </>
                )}
                {['quantitative', 'replication'].includes(turn.plan.findingRef?.kind ?? '')
                  ? 'The model screens public evidence. Solvio checks quotations against the retained text.'
                  : 'The model reads retrieved excerpts and checks citations.'} Up to{' '}
                {investigationCalls} model
                calls, including planning. {!turn.plan.queries?.[0]?.pathwayFollowup &&
                  <>Search {turn.plan.queries?.length} of {discovery.limit}.</>}
              </p>
              {!!turn.plan.comparisonScope?.papers.length && (
                <div>
                  <strong>Compare with earlier results</strong>
                  <p>
                    Approval also lets the model read these saved PubMed excerpts for comparison
                    if the new search returns evidence. Publication status may have changed.
                  </p>
                  <ul>
                    {turn.plan.comparisonScope.papers.map((paper) => (
                      <li key={paper.key}>{paper.key} · {paper.title}</li>
                    ))}
                  </ul>
                </div>
              )}
              {!!turn.plan.comparisonScope?.withheldTitles.length && (
                <div>
                  <strong>Publication alert · Check the original notice</strong>
                  <p>Approval shares {turn.plan.comparisonScope.priorEditions?.length ? 'titles and the PubMed update links below' : 'only the title of each flagged paper'} so the model can identify the comparison.</p>
                  <ul>
                    {turn.plan.comparisonScope.withheldTitles.map((title, i) => <li key={i}>{title}</li>)}
                    {turn.plan.comparisonScope.priorEditions?.map(pair =>
                      <li key={pair.earlier}>PMID {pair.earlier} updated by PMID {pair.current}</li>)}
                  </ul>
                </div>
              )}
            </>
          ) : turn.plan.orchestrated ? (
            <>
              <p>
                Solvio starts with option 1 and uses the results to choose what to check next. Each
                query can run once. Approval covers only the options below.
              </p>
              <p>
                Check each query for anything that shouldn’t leave your organization. The model reads retrieved records, compares
                findings and checks citations. Up to{' '}
                {investigationCalls}{' '}
                model calls including planning. No general web search.
              </p>
            </>
          ) : turn.plan.adaptive ? (
            <p>
              Review the first search. The model will receive your question and up to six abstract
              excerpts to assess gaps.{' '}
              {turn.plan.multiStep
                ? 'If a follow-up adds records, the model can reassess the combined results once. Each additional search requires approval.'
                : 'Any follow-up search requires a second approval.'}
            </p>
          ) : turn.plan.traceTrial ? (
            <p>
              Review the terms before sending them. A registry lookup needs separate approval after
              the papers are retrieved.
            </p>
          ) : turn.plan.portfolio ? (
            <p>
              {turn.plan.portfolio.resolve
                ? 'The short name must match a single recipient in NIH RePORTER.'
                : 'Check the exact recipient and period before searching NIH RePORTER.'} Solvio counts
              distinct core projects and separates award records. This covers RePORTER funding only.
              {turn.plan.portfolio.years.length > 0 &&
                ' This is a new search for all matching awards in those fiscal years, including projects that may have ended.'}
            </p>
          ) : turn.plan.bibliography?.linkedIds ? (
            <>
              <p>
                Only the listed PubMed IDs go to NCBI, in groups of up to 50. Solvio reads titles,
                dates and publication status, checks for abstracts and saves the metadata. This step
                uses no model.
              </p>
              <details>
                <summary>
                  Review {turn.plan.bibliography.linkedIds.length.toLocaleString()} PubMed IDs
                </summary>
                <p className="preview-ids">{turn.plan.bibliography.linkedIds.join(', ')}</p>
              </details>
            </>
          ) : turn.plan.bibliography ? (
            <p>
              Check the affiliation, title or abstract phrases and publication dates before
              searching PubMed. Solvio can retrieve up to 2,000 records. Larger searches return a
              count only.
            </p>
          ) : turn.plan.registry ? (
            <p>
              Check the filters below before sending them to ClinicalTrials.gov. Solvio will count
              distinct studies and show a searchable list with registry links.
              {turn.plan.registry.role === 'site' &&
                turn.plan.registry.status === 'RECRUITING' &&
                (turn.plan.registry.overallRecruiting
                  ? ' Both the matching site and the study must be marked recruiting.'
                  : ' The matching site must be marked recruiting. Overall study status can differ.')}
            </p>
          ) : turn.plan.reviewTools?.length ? (
            <p>
              Review required for <strong>{turn.plan.reviewTools.join(', ')}</strong>. Approval
              covers all searches below. Check each query for anything that shouldn’t leave your organization.
            </p>
          ) : (
            <p>
              The model proposed these queries. Check them for anything that shouldn’t leave your organization
              before sending them to public services.
            </p>
          )}
          {discovery &&
            !decision &&
            turn.plan.destinations?.map((d) => (
              <p key={d.kind} className="search-destination">
                <strong>{d.kind} · Optional follow-up</strong>
                <br />
                {searchPolicyLabel(d)}
              </p>
            ))}
          {turn.plan.queries?.[0]?.secondReading && (
            <p>
              {retryCalls > 0 && 'Solvio can retry writing or citation review once per investigation if interrupted. '}
              {turn.plan.queries[0].extractFindings && 'Solvio selects result passages before writing. '}
              {turn.plan.queries[0].checkCoverage && 'Solvio can recheck an early stop within your search limit, then check the draft for missing details and add cited passages. '}
              {turn.plan.queries[0].recoverComparisons
              ? 'One retry can check up to two studies or reviews for missed findings. '
              : turn.plan.queries[0].recoverPrimary && 'One retry can check up to two missed primary papers. '}
              {turn.plan.queries[0].correctionLimit && 'One extra PubMed request may check up to three linked correction notices by ID. '}
              {turn.plan.queries[0].correctionArchive && 'One extra request to NCBI may retrieve open correction text for up to three PubMed Central IDs. '}
              {turn.plan.queries[0].correctionLimit && 'Any notice text retrieved goes to the answer model for checking limitations. '}
              Your model may read the publication excerpts again without seeing its draft to check the conclusion.
              {turn.plan.queries[0].claimChecks
                ? ' The citation reviewer also checks individual claims against supporting and opposing passages in one call.'
                : turn.plan.queries[0].conclusionAudit && ' One more call checks the complete answer for omissions and overstatements.'}
              {turn.plan.queries[0].reviseConclusion && ' If needed, Solvio can revise once and check the new citations and conclusion before showing the answer. This uses up to three more calls.'}
            </p>
          )}
          {wholePapers && (
            <p>
              After the search, Solvio asks {wholePapers.services.join(' or ')} for the text of up to{' '}
              {wholePapers.limit} open papers by PubMed Central ID. {turn.model} reads them in one model call each,
              with up to two more if a call fails.
            </p>
          )}
          {studyPlan && (
            <p>
              Solvio asks {studyPlan.service} for the sample descriptions of up to {studyPlan.limit} studies by their
              GEO number. {turn.model} reads them with your question in one model call, with one more if that fails.
              {studyPlan.wider && (
                <>
                  {' '}
                  If the searches find few studies, Solvio also asks for <code>{studyPlan.wider}</code>.
                </>
              )}
            </p>
          )}
          {turn.plan.orchestrated && turn.plan.queries?.some((q) => q.candidateLimit) && (
            <p>
              Each PubMed topic search ranks up to 48 candidates and retains up to six excerpts for
              citation.
              {turn.plan.queries.some((q) => q.screeningLimit) && (
                <>
                  {' '}
                  Your model screens up to 24 abstracts per {turn.plan.queries[0].pathwayFollowup ? 'initial pathway' : 'PubMed search'}. If findings are sparse
                  or similar, it may screen up to 48 per search in batches of eight. One additional
                  model call per search can retry up to eight missing assessments. Assessments
                  are provisional.
                </>
              )}
            </p>
          )}
          {turn.plan.bibliography?.screen && (
            <p>
              Local title and abstract screen · {screenLabel(turn.plan.bibliography.screen)}. These
              filters stay in Solvio.
            </p>
          )}
          {turn.plan.modelTerms && !turn.plan.nextDecision && (
            <p className="revision-summary" role="status">
              {revisionLabel(turn.plan)}
            </p>
          )}
          {turn.plan.queries
            ?.slice(
              discovery || registration || proposal || (projectLink?.pmids && !projectLink.projects)
                ? -1
                : 0,
            )
            .map((q, i) => (
              <div className="proposal" key={q.focus ?? q.kind + i}>
                <strong>
                  {turn.plan.orchestrated &&
                    !discovery &&
                    (i === 0 ? '1 · Start · ' : i + 1 + ' · Optional · ')}
                  {q.focus && !turn.plan.traceTrial && !turn.plan.adaptive && i + 1 + '. '}
                  {searchLabel(q)}
                </strong>
                {q.destination && (
                  <small className="search-destination">{searchPolicyLabel(q)}</small>
                )}
                {projectLink?.pmids ? (
                  <ul className="project-pmids" aria-label="PubMed IDs to retrieve">
                    {q.query.split(',').map((id) => (
                      <li key={id}>PMID {id}</li>
                    ))}
                  </ul>
                ) : (
                  <code>{q.query}</code>
                )}
                {q.toolId === 'search_web' && (
                  <small>
                    Up to five snippets. Solvio does not open the linked pages.
                    {q.service === 'Serper' && ' This search can use Serper credits.'}
                  </small>
                )}
                {q.retry && (
                  <>
                    <small>
                      {q.retryAtMost
                        ? 'If there are ' + q.retryAtMost + ' or fewer matches, also search with the same request limits'
                        : 'If there are no matches, retry with'}
                    </small>
                    <code>{q.retry}</code>
                  </>
                )}
              </div>
            ))}
          <ReviewActions
            key={turn.plan.reviewId}
            plan={turn.plan}
            decide={decide}
            deciding={deciding}
          />
        </section>
      ) : turn.plan.screeningReview ? (
        <div className="plan">
          <strong>
            {turn.plan.screeningReview.rounds
              ? 'Combined project screenings'
              : 'Project screening · Finalized ' +
                new Date(turn.plan.screeningReview.finalized).toLocaleString()}
          </strong>
          <p>{screeningScope(turn.plan.screeningReview, turn.plan.studyTable)}</p>
          <ScreeningFlow
            trace={{ pmids: turn.plan.screeningReview.pmids, sources: turn.sources, inspect }}
            input={turn.plan.screeningReview}
            selected={turn.plan.screeningReview.pmids.length}
            table={turn.plan.studyTable}
          />
          {!!turn.plan.screeningReview.cohortReviews?.length && (
            <details>
              <summary>
                Participant overlap · {turn.plan.screeningReview.cohortReviews.length} assessed{' '}
                {turn.plan.screeningReview.cohortReviews.length === 1 ? 'pair' : 'pairs'}
              </summary>
              <p>
                Project reviewer judgments at the start of this run. Passage numbers refer to the
                saved excerpts.
              </p>
              {assessmentLines(turn.plan.screeningReview.cohortReviews).map((line) => (
                <p key={line}>{line}</p>
              ))}
              {Object.entries(turn.plan.screeningReview.cohortEvidence ?? {}).map(([key, text]) => (
                <p key={key}>
                  <strong>{key}</strong> · {text}
                </p>
              ))}
            </details>
          )}
          {turn.plan.screeningReview.rounds && (
            <details>
              <summary>Screening history</summary>
              {screeningHistory(turn.plan.screeningReview).map((line) => (
                <p key={line}>{line}</p>
              ))}
            </details>
          )}
          <div className="sample-head">
            {turn.plan.screeningReview.pmids.map((id, i) => (
              <button key={id} className="link" onClick={() => inspect(i)}>
                [{i + 1}] PMID {id}
              </button>
            ))}
          </div>
        </div>
      ) : turn.plan.combinedReview ? (
        <div className="plan">
          <strong>Cross-batch synthesis · {turn.plan.combinedReview.papers.length} papers</strong>
          <p>
            Uses saved abstract excerpts and previously selected passages. Publication status has
            not been refreshed.
          </p>
          <div className="sample-head">
            <button className="link" onClick={() => jump(turn.plan.combinedReview!.turn)}>
              Back to inventory
            </button>
            {[...new Set(turn.plan.combinedReview.papers.map((p) => p.review))].map((id, i) => (
              <button className="link" key={id} onClick={() => jump(id)}>
                Review {i + 1}
              </button>
            ))}
          </div>
        </div>
      ) : turn.plan.terms || turn.plan.queries?.length ? (
        <div className="plan">
          <b>
            {turn.plan.reuseFrom
              ? 'Previous sources'
              : turn.plan.orchestrated
              ? 'Auto investigation'
              : turn.plan.multiStep
                ? 'Multi-step research'
                : turn.plan.checkpoint === 'approved'
                  ? 'Approved search plan'
                  : 'Search plan'}
          </b>{' '}
          {turn.plan.multiStep ? (
            <>
              {registration?.otherIds && (
                <div>Other trial IDs appeared in the results. Verify the study match.</div>
              )}
              {investigationLog(turn.plan).map((entry) => (
                <div key={entry}>{entry}</div>
              ))}
              {turn.plan.evidenceChecks?.map((check, index) => (
                <details key={index} className="trial-mention">
                  <summary>
                    Compare reported changes · [{check.left}] and [{check.right}]
                  </summary>
                  <p>{check.reason}</p>
                  {[check.left, check.right].map((n, i) => (
                    <p key={n}>
                      <button className="cite" onClick={() => inspect(n - 1)}>
                        {n}
                      </button>{' '}
                      {check.passages[i]}
                    </p>
                  ))}
                </details>
              ))}
              {turn.plan.continuation && (
                <button className="link" onClick={() => jump(turn.plan.continuation!.turn)}>
                  Previous round
                </button>
              )}
              {turn.status === 'complete' && turn.plan.orchestrated && refineInvestigation && (
                <button className="subtle" onClick={() => refineInvestigation()}>
                  {decision?.action === 'clarify'
                    ? 'Refine question and plan again'
                    : 'Continue plan'}
                </button>
              )}
            </>
          ) : (
            decision && decision.action !== 'unavailable' && <p>{decisionLabel(decision)}</p>
          )}
          {turn.plan.modelTerms && <p className="revision-summary">{revisionLabel(turn.plan)}</p>}
          {projectLink?.projects ? (
            <button className="link" onClick={() => jump(projectLink.turn)}>
              {projectLink.pmids ? 'Back to linked publications' : 'Back to awards'}
            </button>
          ) : (
            projectLink && (
              <p>
                NIH RePORTER · Application {projectLink.applicationId} · Core project{' '}
                {projectLink.coreProject}. {sample && sample + ' '}Links can span awards and fiscal
                years.{' '}
                <button className="link" onClick={() => jump(projectLink.turn)}>
                  Back to awards
                </button>
              </p>
            )
          )}
          {savedPaper && (
            <p>
              Saved PMID {savedPaper.pmid}
              {savedPaper.projects && (
                <>
                  {' '}
                  · {savedPaper.projects.map((p) => p.coreProject).join(' · ')}. The links do not
                  establish trial funding.
                </>
              )}
              {savedPaper.coreProject && (
                <>
                  {' '}
                  · Core project {savedPaper.coreProject}. The link does not establish trial
                  funding.
                </>
              )}{' '}
              <button className="link" onClick={() => jump(savedPaper.turn)}>
                Back to publication [{savedPaper.source}]
              </button>
            </p>
          )}
          {turn.plan.inventoryReview && (
            <button className="link" onClick={() => jump(turn.plan.inventoryReview!.turn)}>
              Back to paper list
            </button>
          )}
          {turn.plan.affiliationSearch && 'Author affiliation · '}
          {turn.plan.terms?.join(' · ')}
          {turn.plan.publicationDates && (
            <div>Publication dates · {turn.plan.publicationDates.join(' to ')}</div>
          )}
          {turn.mode === 'investigation' ? (
            <ol className="investigation-steps" aria-label="Investigation progress">
              {turn.plan.queries?.map((q, i) => {
                const result = turn.searches.find((s) => s.focus === q.focus && s.citations)
                const order = turn.plan.searchOrder
                const active =
                  !!searching &&
                  (order
                    ? order[turn.plan.finished?.length ?? 0] === i + 1
                    : turn.plan.finished?.length === i)
                const position = order?.indexOf(i + 1)
                const lead =
                  i === 1 ? turn.plan.decision : i === 2 ? turn.plan.nextDecision : undefined
                return (
                  <li key={q.focus}>
                    <span>
                      {q.focus}
                      {discovery && i > 0 && (
                        <>
                          {' '}
                          <LeadPapers decision={lead} sources={turn.sources} inspect={inspect} />
                        </>
                      )}
                      {!discovery &&
                        position !== undefined &&
                        position >= 0 &&
                        turn.plan.finished?.includes(q.focus ?? '') &&
                        ' · Step ' + (position + 1)}
                      {!discovery &&
                        (order || i > 0) &&
                        (turn.plan.multiStep || proposal) &&
                        ' · ' + q.kind}
                      {registration &&
                        i === turn.plan.queries!.length - 1 &&
                        ' · ' + registration.id}
                    </span>
                    {discovery && (
                      <div>
                        {q.kind} · {q.query}
                      </div>
                    )}
                    {result?.citations?.length ? (
                      <span className="step-records">
                        {result.citations.map((n) => (
                          <button
                            className="cite"
                            key={n}
                            title={turn.sources[n - 1]?.title}
                            aria-label={'Open record ' + n}
                            onClick={() => inspect(n - 1)}
                          >
                            {n}
                          </button>
                        ))}
                      </span>
                    ) : (
                      <span className={active ? 'active-step' : ''}>
                        {result
                          ? result.error || 'No usable records'
                          : stepStatus(turn, q.focus ?? '', active)}
                      </span>
                    )}
                  </li>
                )
              })}
              {running && <InvestigationStages turn={turn} progress={progress} />}
            </ol>
          ) : searching ? (
            <ul className="source-progress" aria-label="Search progress">
              {turn.plan.sources?.map((kind) => {
                const done = turn.plan.finished?.includes(kind)
                return (
                  <li key={kind} className={done ? 'finished' : ''}>
                    {done ? (
                      <CircleCheck size={14} aria-label="Finished" />
                    ) : (
                      <Clock3 size={14} aria-label="Pending" />
                    )}
                    {kind}
                  </li>
                )
              })}
            </ul>
          ) : (
            <small>{turn.plan.sources?.join(' · ')}</small>
          )}
          {recovery && (
            <div className="recovery-note">
              <History size={14} aria-hidden="true" />
              {recovery}
            </div>
          )}
        </div>
      ) : null}
      {!turn.plan.reviewOf && turn.searches.length > 0 && (
        <details className="trace">
          <summary>
            <ChevronDown size={15} /> Search history ·{' '}
            {savedPaper
              ? '1 saved abstract · ' +
                (turn.searches[0]?.citations?.includes(2)
                  ? '1 exact trial registration'
                  : 'No verified registration')
              : projectLink?.projects
                ? projectLink.pmids
                  ? turn.sources.length + ' abstracts retained'
                  : turn.searches.length + ' project lookups'
                : projectLink
                  ? linkedCounts(turn.searches, turn.sources.length)
                  : (searchCoverage(turn.searches, turn.sources.length) ??
                    turn.sources.length + (turn.sources.length === 1 ? ' record' : ' records'))}
          </summary>
          {turn.searches.map((s, i) => (
            <p key={i}>
              <b>{searchLabel(s)}</b> · {new Date(s.time).toLocaleString()}
              <br />
              {requestLabel(s) && (
                <>
                  {requestLabel(s)}
                  <br />
                </>
              )}
              {s.expandedWithout && <>Broader query · </>}
              {s.query}
              <br />
              {!!s.topicScreen?.length && s.topicScreen.length + ' abstracts ranked · '}
              {s.count === null
                ? s.error || 'Unavailable'
                : s.bibliography?.countOnly
                  ? s.count.toLocaleString() + ' matches · no records screened'
                  : s.kept +
                    ' retained from ' +
                    s.count.toLocaleString() +
                    (s.kind === 'Web search' ? ' listings · limit ' : ' matches · limit ') +
                    s.limit}
              {!!s.bibliography &&
                !!s.pages &&
                ' · ' + s.pages + (s.pages === 1 ? ' batch' : ' batches')}
              {s.linkedPmids?.length ? <> · Linked PMIDs {s.linkedPmids.join(', ')}</> : null}
              {exclusionText(s)}
              {!!s.additionalRecords?.length && (
                <>
                  <br />
                  Added {s.additionalRecords.map((n) => '[' + n + ']').join(' ')}. Papers with all
                  topic words in the title and excerpt came first.
                  {!!s.partialTextMatches?.length && (
                    <> Check {s.partialTextMatches.map((n) => '[' + n + ']').join(' ')} for relevance.
                      Some topic words are missing.</>
                  )}
                </>
              )}
              {!!s.duplicates && ' · ' + s.duplicates + ' duplicate(s) removed'}
            </p>
          ))}
          {searchRecovery && turn.status === 'complete' && expanded?.count !== null && (
            <SearchRecovery recovery={searchRecovery} turn={turn} />
          )}
        </details>
      )}
      {!running && (expanded || pubmedResults) && (
        <p className="pubmed-results">
          {expanded && (
            <span>
              {turn.searches[0].kept} retained initially.{' '}
              {expanded.count === null
                ? 'Tried a broader search'
                : 'Added ' + expanded.kept + (expanded.kept === 1 ? ' abstract' : ' abstracts')}
              {' without the suggested term “'}{expanded.expandedWithout}”.
            </span>
          )}
          {pubmedResults && (
            <a href={pubmedResults.href} target="_blank" rel="noopener noreferrer">
              {expanded ? 'Original search · ' : 'View all '}
              {pubmedResults.count.toLocaleString()} PubMed {pubmedResults.count === 1 ? 'match' : 'matches'}
              <ArrowUpRight size={15} />
            </a>
          )}
          {pubmedResults && !expanded && <span>{pubmedResults.kept.toLocaleString()} retained in chat</span>}
          {broaderResults && (
            <a href={broaderResults.href} target="_blank" rel="noopener noreferrer">
              Broader search · {broaderResults.count.toLocaleString()} {broaderResults.count === 1 ? 'match' : 'matches'}
              <ArrowUpRight size={15} />
            </a>
          )}
        </p>
      )}
      {searchRecovery && turn.status === 'complete' && expanded?.count === null && (
        <SearchRecovery recovery={searchRecovery} turn={turn} />
      )}
      {!!turn.usage?.length && (
        <details className="trace">
          <summary>
            <ChevronDown size={15} /> Model usage · {turn.usage.length}{' '}
            {turn.usage.length === 1 ? 'call' : 'calls'}
          </summary>
          {turn.usage.map((call) => (
            <p key={call.stage}>{turnCallLabel(call, !!turn.plan.inventoryReview)}</p>
          ))}
          <p>
            Token counts come from the provider. Estimates use configured USD rates. Interrupted
            calls may be missing.
          </p>
        </details>
      )}
      {turn.plan.screening?.choices && (
        <ScreeningLog
          share={
            screeningProject && turn.plan.inventoryReview && !running
              ? { project: screeningProject, run: turn.id }
              : undefined
          }
          screen={turn.plan.screening}
          sources={turn.sources}
          suggestions={turn.plan.suggestions}
        />
      )}
      {turn.trialComparison && (
        <TrialComparison
          turn={turn}
          data={turn.trialComparison}
          inspect={inspect}
          saved={trialSaved}
        />
      )}
      {turn.plan.studyTable && (
        <StudyReview
          cohortReviews={turn.plan.screeningReview?.cohortReviews}
          run={turn.id}
          reportReady={
            turn.status === 'complete' &&
            !!turn.answer.trim() &&
            turn.plan.checkpoint === 'approved'
          }
          projects={
            running || turn.plan.combinedReview || turn.plan.studyTable.rows.length > 5
              ? undefined
              : evidenceProjects
          }
          screened={
            !!turn.plan.screening || !!turn.plan.combinedReview || !!turn.plan.screeningReview
          }
          table={turn.plan.studyTable}
          sources={turn.sources}
          inspect={inspect}
        />
      )}
      {turn.status === 'complete' && turn.plan.findingRef?.genomic && (
        <GenomicEvidence
          context={turn.plan.findingRef.genomic}
          validation={turn.plan.findingRef.validation}
          result={turn.plan.referenceReview}
          complete
          links={turn.genomicLinks ?? []}
          inspect={inspect}
        />
      )}
      {turn.status === 'complete' &&
        turn.plan.findingRef &&
        (turn.exactVariantMentions || !!turn.findingChecks?.length) &&
        turn.sources.length > 0 && (
          <div className="gene-overlap finding-checks">
            <strong>{turn.plan.findingRef.observation.label}</strong> appears in{' '}
            {turn.findingChecks?.length ?? turn.exactVariantMentions?.length} of{' '}
            {turn.sources.length} retained titles or excerpts.{' '}
            <p className="fine">
              Exact ID matches only. Check the outcome, population and study independence before
              comparing findings.
            </p>
            {turn.findingChecks?.length ? (
              <details>
                <summary>Compare passages with the saved result</summary>
                <p>{turn.plan.findingRef.observation.detail}</p>
                {turn.plan.findingRef.kind === 'association' && (
                  <p className="fine">
                    A direction check compares point estimates only. It cannot establish replication
                    or conflict. Verify allele coding, strand, phenotype and uncertainty.
                  </p>
                )}
                {turn.findingChecks.map(({ source, reason, passage }) => (
                  <div key={source}>
                    <button className="cite" onClick={() => inspect(source - 1)}>
                      PubMed {source}
                    </button>{' '}
                    {reason}
                    {passage && <blockquote>{passage}</blockquote>}
                  </div>
                ))}
              </details>
            ) : (
              turn.exactVariantMentions?.map((n) => (
                <button className="cite" key={n} onClick={() => inspect(n - 1)}>
                  PubMed {n}
                </button>
              ))
            )}
          </div>
        )}
      {turn.notice &&
        !(
          turn.notice ===
            'Some citation numbers have no matching record. Check the original sources.' &&
          !linkCitations(turn.answer).includes('](#record-')
        ) && <p className="notice">{turn.notice}</p>}
      {running && (
        <div role="status" className="loading">
          {progress || 'Response in progress'}
        </div>
      )}
      {running && !!turn.plan.reading?.papers.length && !turn.answer && <PaperProgress turn={turn} />}
      {turn.plan.datasets && (
        <StudiesFound turn={turn} open={(index) => inspect(index)} opened={opened?.index} />
      )}
      {turn.editionStatus?.map(pair => (
        <section key={pair.updatePmid} className="study-findings" aria-label="Review editions">
          <strong>Two editions of the same review</strong>
          <p>The previous round retrieved PMID {pair.heldEarlierPmid}. Solvio withheld that edition’s findings.
            {' '}The update is available as{' '}
            <button className="link" type="button" onClick={() => inspect(pair.updateSource - 1)}>
              [{pair.updateSource}] PMID {pair.updatePmid}
            </button>. Count this review once.</p>
        </section>
      ))}
      {turn.status === 'complete' && turn.plan.scatterCode && scatterPilot ? (
        <Suspense fallback={<p role="status">Loading 3D workspace…</p>}>
          <ScatterLab
            id={turn.id}
            initial={turn.plan.scatterCode}
            onSource={plotSource}
            suggestion={turn.plan.scatterRepair}
          />
        </Suspense>
      ) : (
        <>
          {turn.status === 'complete' && turn.plan.revision && turn.plan.revision.status !== 'applied' && (
            <p className="notice" role="status">This answer needs review. Solvio could not verify a revision, so the original answer and its checks are shown below.
              {!!turn.plan.revision.issues?.length && <span> Review needed on {turn.plan.revision.issues.join(', ').toLowerCase()}.</span>}
              {turn.plan.revision.reason === 'passages' && ' The reviewer could not match every required finding to its original passage.'}
              {turn.plan.revision.reason === 'estimates' && ' A requested estimate or interval was still missing.'}</p>
          )}
          {turn.status === 'complete' && !!turn.plan.contrastHolds?.length && (
            <section className="study-findings" aria-label="Comparison under review">
              <strong>Comparison under review</strong>
              <p>Both numbers appear in a review with a correction alert. Solvio excluded its
                estimates. Check the notice before using the result.</p>
              {turn.plan.contrastHolds.map(n => {
                const notice = turn.plan.corrections?.find(c => c.source === n && c.notice)
                return <p key={n}>
                  <button className="link" type="button" onClick={() => inspect(n - 1)}>
                    [{n}] {turn.sources[n - 1]?.title}
                  </button>{' '}
                  {notice && <a href={'https://pubmed.ncbi.nlm.nih.gov/' + notice.notice + '/'}
                    target="_blank" rel="noreferrer">View correction</a>}
                </p>
              })}
            </section>
          )}
          {draft ? (
            <section className="study-findings" aria-label="Cross-cohort results and discussion">
              <h3>Results</h3>
              {draft.results.map(line => <p key={line}>{line}</p>)}
              <h3>Discussion</h3>
              <p>{draft.discussion}</p>
              {draft.pathways.map((topic) => (
                <div key={topic.name}>
                  <p>
                    <strong>{topic.name}</strong> · {topic.text}{' '}
                    {topic.refs.map(n => (
                      <button className="cite" key={n} onClick={() => inspect(n - 1)}>{publicationLabel(n)}</button>
                    ))}
                    {!!topic.geneRefs?.length && (
                      <span>
                        {' '}Gene or marker context{' '}
                        {topic.geneRefs.map(n => (
                          <button className="cite" key={n} onClick={() => inspect(n - 1)}>{publicationLabel(n)}</button>
                        ))}
                      </span>
                    )}
                  </p>
                  {topic.revision && <p><strong>Targeted follow-up</strong> · {topic.revision}</p>}
                  {topic.comparison && <p>{topic.comparison}</p>}
                  {topic.contrasts?.map(pair => (
                    <details key={pair.ref}>
                      <summary>Check reference groups · Opposing wording in {publicationLabel(pair.ref)}</summary>
                      <p>These passages come from one article and are for inspection only. Check the comparators before inferring a conflict.</p>
                      {pair.quotes.map(q => <blockquote key={q}>{q}</blockquote>)}
                      <button className="cite" onClick={() => inspect(pair.ref - 1)}>Inspect {publicationLabel(pair.ref)}</button>
                    </details>
                  ))}
                  <PathwayFigures ask={askPoint} topic={topic} sources={turn.sources} inspect={inspect} />
                  {!!topic.estimates?.length && (
                    <div>
                      <strong>Reported estimates</strong>
                      {topic.estimates.map(e => (
                        <details key={e.ref + e.quote}>
                          <summary>{e.label} · {publicationLabel(e.ref)}</summary>
                          <blockquote>{e.quote}</blockquote>
                          <button className="cite" onClick={() => inspect(e.ref - 1)}>Inspect {publicationLabel(e.ref)}</button>
                        </details>
                      ))}
                      <p>{topic.interpretation}</p>
                    </div>
                  )}
                  {!!topic.methods?.length && (
                    <details>
                      <summary>Compare populations and designs · {topic.methods.length}</summary>
                      <p>Wording from the cited excerpts. Check the passages before comparing studies.</p>
                      {topic.methods.map(row => (
                        <div key={row.ref}>
                          <button className="cite" onClick={() => inspect(row.ref - 1)}>{publicationLabel(row.ref)}</button>{' '}
                          {row.population.join(', ') || 'Population unclear'} · {row.design.join(', ') || 'Design unclear'}
                          {row.quotes.map(q => <blockquote key={q}>{q}</blockquote>)}
                        </div>
                      ))}
                    </details>
                  )}
                </div>
              ))}
              {draft.findings.map((row,i) => (
                <p key={i}>{row.claim}{' '}
                  {row.refs.map(n => (
                    <button className="cite" key={n} onClick={() => inspect(n-1)}>{publicationLabel(n)}</button>
                  ))}
                </p>
              ))}
              <p>{draft.limits}</p>
              <details>
                <summary>Full response for review</summary>
                <Answer turn={turn} inspect={inspect} />
              </details>
            </section>
          ) : !turn.plan.reviewOf && (turn.status === 'complete' && turn.plan.conclusionVersion ? (
            <section className="study-findings" aria-label="Conclusions from checked findings">
              {interpretation && <>
                <strong>Statistical interpretation</strong>
                <p>{interpretationText(interpretation)}{' '}
                  <button className="link" type="button"
                    onClick={() => inspect(interpretation.source - 1)}
                    title="Inspect the supporting study">[{interpretation.source}]</button>
                </p>
                {!!interpretation.context?.length && <blockquote className="fine">
                  <strong>Study context</strong>
                  {interpretation.context.map((item, i) => <p key={i}>{item}</p>)}
                </blockquote>}
              </>}
              <strong>{turn.checkedConclusion?.partial ? 'Partial findings' : turn.checkedConclusion
                ? 'Checked findings' : 'Conclusion pending review'}</strong>
              {turn.checkedConclusion?.items.map(item => (
                <p key={item.statement}>
                  {item.text}{' '}
                  <button className="link" type="button" onClick={() => inspect(item.source - 1)}
                    title={turn.sources[item.source - 1]?.title}>[{item.source}]</button>{' '}
                  {item.note}
                </p>
              )) ?? <p>No conclusion passed the direct evidence checks.</p>}
              {turn.checkedConclusion?.limitation && <p>{turn.checkedConclusion.limitation}</p>}
              {turn.checkedConclusion?.partial && <p>These findings alone leave the full answer unresolved.</p>}
              {!!turn.checkedConclusion?.gaps.length && (
                <details>
                  <summary>Questions still open in this summary ({turn.checkedConclusion.gaps.length})</summary>
                  <ul>{turn.checkedConclusion.gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul>
                </details>
              )}
              <details>
                <summary>Full answer for review</summary>
                <Answer turn={turn} inspect={inspect} />
              </details>
            </section>
          ) : <Answer turn={turn} inspect={inspect} opened={opened} />)}
          {turn.status === 'complete' && <PapersBehind turn={turn} model={turn.model} inspect={inspect} add={addPapers} />}
          {turn.status === 'complete' && !turn.plan.tableOf && (
            <NextPapers
              turn={turn}
              limit={readLimit}
              more={addPapers && (() => addPapers.more(turn.id))}
              compare={busy ? undefined : comparePapers}
            />
          )}
          {turn.status === 'complete' && turn.plan.scatterCode && (
            <>
              <p className="fine">Enable the local 3D Python pilot to run this draft.</p>
              <pre style={{ overflow: 'auto' }}>{turn.plan.scatterCode}</pre>
            </>
          )}
        </>
      )}
      {turn.status === 'complete' && !!turn.plan.reconciliation?.length && reportOptions.rerun && (
        <ReconciliationPanel key={turn.id + reportOptions.rerun.saved.run?.output} turn={turn}
          input={reportOptions.rerun} inspect={inspect} />
      )}
      {revisedComparison && (
        <EstimatePlot group={revisedComparison} sources={turn.sources} inspect={inspect} />
      )}
      {turn.claimAudit?.ratioComparisons?.filter(group =>
        group.measure !== revisedComparison?.measure || group.endpoint !== revisedComparison.endpoint
      ).map((group) => (
        <EstimatePlot key={group.measure + group.endpoint} group={group} sources={turn.sources} inspect={inspect} />
      ))}
      {!!otherEstimates?.length && (
        <section className="study-findings" aria-label="Recovered study estimates">
          <strong>Recovered study estimates</strong>
          <p className="fine">The estimate and confidence interval match the original passage in three checks. The broader statement still needs review.</p>
          {otherEstimates.map(({ statement, source, text }) => (
            <blockquote key={statement + '-' + source}>
              <button type="button" className="link" onClick={() => inspect(source - 1)}>
                Statement {statement} · [{source}] {turn.sources[source - 1]?.title}
              </button>
              <div>{text}</div>
            </blockquote>
          ))}
        </section>
      )}
      {openQuestions(turn.plan.coverage) && (
        <p className="notice">{openQuestions(turn.plan.coverage)}</p>
      )}
      {!!turn.plan.corrections?.length && (
        <details className="study-findings" open={!!turn.plan.contrastHolds?.length}>
          <summary>PubMed corrections · Impact unresolved</summary>
          <p>Check the publisher’s notice before relying on these findings.</p>
          {turn.plan.corrections.map((c) => (
            <blockquote key={c.source + '-' + c.notice}>
              <button type="button" className="link" onClick={() => inspect(c.source - 1)}>
                [{c.source}] {turn.sources[c.source - 1]?.title || 'View publication'}
              </button>
              <p>{c.notice && <a href={'https://pubmed.ncbi.nlm.nih.gov/' + c.notice + '/'}
                target="_blank" rel="noreferrer">PMID {c.notice} · </a>}
                {{
                  unlinked: 'No notice ID supplied.',
                  unavailable: 'Notice lookup failed.',
                  unverified: 'The notice could not be linked back to this article.',
                  metadata: 'Link verified. PubMed has no abstract for this notice.',
                  excerpt: 'Link verified. Notice excerpt below.',
                }[c.status]}
              </p>
              {c.doi && <p><a href={'https://doi.org/' + c.doi} target="_blank" rel="noreferrer">Open publisher notice</a> · {c.doi}</p>}
              {c.archive && <p>PubMed Central · {c.archive} · {c.excerpt ? 'Open correction text' : 'No verified text available'}</p>}
              {c.title && <strong>{c.title}</strong>}
              {c.excerpt && <p>{c.excerpt}</p>}
            </blockquote>
          ))}
        </details>
      )}
      {turn.plan.editionHistory?.map(pair => (
        <details className="study-findings" key={pair.sources.join('-')}>
          <summary>Review history · Earlier and updated results</summary>
          <p>These editions belong to the same review. Count them once. Check the analysis populations and timing before comparing estimates. Solvio excluded the historical excerpt from synthesis.</p>
          {pair.sources.map((n, i) => (
            <blockquote key={n}>
              <button type="button" className="link" onClick={() => inspect(n - 1)}>
                {i ? 'Update' : 'Historical'} · [{n}] {turn.sources[n - 1]?.detail}
              </button>
              <p>{pair.excerpts[i]}</p>
            </blockquote>
          ))}
        </details>
      ))}
      {turn.plan.studyFindings && (
        <StudyFindings findings={turn.plan.studyFindings} sources={turn.sources} inspect={inspect} />
      )}
      {turn.status === 'complete' && turn.plan.conclusionAudit && (
        <ConclusionAudit audit={turn.plan.conclusionAudit} revision={turn.plan.revision}
          plan={turn.plan} refine={refineInvestigation}
          sameModel={turn.reviewer?.model === turn.model && turn.reviewer?.provider === turn.provider}
          inspect={inspect} />
      )}
      {turn.status === 'complete' && turn.plan.secondReading && (
        <SecondReading check={turn.plan.secondReading} inspect={inspect} />
      )}
      {turn.status === 'complete' && turn.plan.findingRef?.kind === 'stored' && !turn.plan.reviewOf && turn.plan.storedChecks && (
        <section className="result-card">
          <h4>Published estimates to review</h4>
          {turn.plan.storedComparison && <>
            {turn.plan.storedComparison.possibleOverlap?.map(n => (
              <p className="notice" key={n}>
                <strong>Possible cohort overlap</strong>{' '}
                <button type="button" className="cite" onClick={() => inspect(n - 1)}>[{n}]</button>{' '}
                The reported participant count matches the analyzed sample. Check trial identifiers, recruitment dates and study arms before treating this as independent evidence. The count alone cannot establish identity.
              </p>
            ))}
            <p>{turn.plan.storedComparison.scope}</p>
            {turn.plan.storedComparison.checks.length > 0 && (
              <details>
                <summary>Check study designs and measurements</summary>
                <p>These are reading prompts based on titles and abstracts. Open a source to check the study details.</p>
                {turn.plan.storedComparison.checks.map(row => (
                  <p key={row.source}>
                    <button type="button" className="cite" onClick={() => inspect(row.source - 1)}>[{row.source}]</button>{' '}
                    {row.notes.join(' ')}
                  </p>
                ))}
              </details>
            )}
          </>}
          {turn.plan.storedChecks.length ? <>
            <p>These passages report the same measure. Check units, reference groups, population, follow-up and adjustments before inferring agreement or disagreement.</p>
            {turn.plan.storedChecks.map(row => (
              <div key={row.source}>
                <strong>{row.relation}</strong>{' '}
                <button type="button" className="cite" onClick={() => inspect(row.source - 1)}>[{row.source}]</button>
                <blockquote>{row.passage}</blockquote>
              </div>
            ))}
          </> : <p>No unambiguous estimate with both search terms, the same measure and a 95% interval was identified in the screened passages. Agreement remains unresolved.</p>}
        </section>
      )}
      {turn.status === 'complete' && turn.plan.cohortEvidence?.discussion && (
        <Discussion evidence={turn.plan.cohortEvidence} inspect={inspect} />
      )}
      {turn.plan.fundingLinks && turn.plan.studyTable && !turn.plan.reviewOf && (
        <section className="project-publications" aria-label="Project citations">
          <strong>Evidence by core project</strong>
          {fundedCitations(turn).map((p) => (
            <div key={p.coreProject} className="project-row">
              <strong>{p.coreProject}</strong>
              {p.citations.length ? (
                p.citations.map((n) => (
                  <button className="link" key={n} onClick={() => inspect(n - 1)}>
                    [{n}] {turn.sources[n - 1].key}
                  </button>
                ))
              ) : (
                <small>No contributing passage</small>
              )}
            </div>
          ))}
          <p>
            A shared paper has one citation number across projects. A link alone cannot establish
            which award funded a finding.
          </p>
          <button className="link" onClick={() => jump(turn.plan.fundingLinks!.turn)}>
            Back to linked publications
          </button>
        </section>
      )}
      {turn.plan.studyMap && turn.status === 'complete' && !turn.plan.reviewOf && (
        <StudyMap turn={turn} inspect={inspect} />
      )}
      {(turn.plan.topicScreen || turn.plan.orchestrated) && !running && !turn.plan.reviewOf && (
        <TopicScreen
          key={turn.id}
          turn={turn}
          decisions={decisions}
          review={turn.plan.topicScreen ? reviewInventory : undefined}
          busy={busy}
          jump={jump}
        />
      )}
      {bibliography && !running && !turn.plan.reviewOf && (
        <PublicationInventory
          key={turn.id}
          turn={turn}
          bibliography={bibliography}
          inventoryTurns={inventoryTurns}
          review={reviewInventory}
          decisions={decisions}
          jump={jump}
          busy={busy}
        />
      )}
      {projectLink?.projects && turn.status === 'complete' && !turn.plan.reviewOf && (
        <ProjectPublications
          key={turn.id}
          turn={turn}
          report={reportPapers}
          inspect={inspect}
          busy={busy}
        />
      )}
      {checkTrial && candidates.length > 0 && (
        <section
          className="paper-registrations"
          aria-label="Trial registrations in saved abstracts"
        >
          <strong>Check a trial registration</strong>
          <p>Review the ID before comparing the saved abstract with ClinicalTrials.gov.</p>
          {candidates.map((c) => (
            <div key={c.source}>
              <button className="link" onClick={() => inspect(c.source - 1)}>
                [{c.source}] PMID {c.pmid}
              </button>
              <button className="subtle" disabled={busy} onClick={() => checkTrial(c)}>
                Review {c.registration} <ArrowUpRight size={15} aria-hidden="true" />
              </button>
            </div>
          ))}
        </section>
      )}
      {checkTrial && projectLink && turn.sources.length > 0 && !candidates.length && (
        <p className="muted">
          No eligible trial ID found. Solvio checks excerpts with one distinct registration ID and
          no publication alerts. No registry search was sent.
        </p>
      )}
      {searchRecovery && turn.status === 'failed' && (
        <SearchRecovery recovery={searchRecovery} turn={turn} />
      )}
      {!searchRecovery && suggestedSearch && !running && (
        <button type="button" className="subtle" onClick={suggestedSearch.review}>
          Review {suggestedSearch.source} search
        </button>
      )}
      {registry && !running && !turn.plan.reviewOf && registry.rows.length > 0 && (
        <TrialInventory key={turn.id} turn={turn} registry={registry} />
      )}
      {portfolio && !running && !turn.plan.reviewOf && portfolio.rows.length > 0 && (
        <RecipientFunding
          key={turn.id}
          turn={turn}
          portfolio={portfolio}
          findPapers={findPapers}
          busy={busy}
        />
      )}
      {(turn.review.length > 0 || turn.claimAudit) && (
        <CitationReview
          investigate={investigate}
          turn={turn}
          inspect={inspect}
          recheck={recheck}
          original={original}
        />
      )}
      {!turn.plan.reviewOf &&
        !running &&
        turn.searches.length > 0 &&
        turn.sources.some((s) => s.award) && (
          <Funding turn={turn} inspect={inspect} findPapers={findPapers} busy={busy} />
        )}
      {!turn.plan.reviewOf && !running && turn.searches.length > 0 && (
        <Timeline turn={turn} inspect={inspect} />
      )}
      <div className="tools">
        {turn.status === 'complete' &&
          turn.plan.orchestrated &&
          turn.plan.checkpoint === 'approved' && (
            <>
              <button className="subtle" onClick={() => setReportOpen(true)}>
                <FileText />
                {['replication', 'quantitative'].includes(turn.plan.findingRef?.kind ?? '') ? 'Integrated research report' : turn.plan.findingRef?.genomic ? 'Genomic evidence report' : 'Investigation report'}
                {turn.plan.continuation && ' · ' + turn.plan.continuation.round + ' rounds'}
              </button>
              {linkedAnalysis && (
                <button className="subtle" onClick={() => setReportOpen('combined')}>
                  <FileText /> {turn.plan.findingRef?.kind === 'stored' ? 'Integrated research report' : turn.plan.findingRef?.clinical ? 'Manuscript draft with figures and evidence' : turn.plan.findingRef?.kind === 'pathway' ? 'Report with pathways and published evidence' : 'Report with goal and analysis summary'}
                </button>
              )}
              {reportOptions.plan && (
                <button className="subtle" onClick={reportOptions.plan}>
                  <ArrowUpRight /> Plan analysis with my data
                </button>
              )}
              {!storedReport && investigationReport}
            </>
          )}
        {turn.sources.length > 0 && (
          <button className="subtle" onClick={() => inspect(-1)}>
            <Library />
            {turn.sources.length} {turn.sources.length === 1 ? 'source' : 'sources'}
          </button>
        )}
        {!running && turn.answer && (
          <button
            className="icon"
            title={copied ? 'Copied' : 'Copy with references'}
            onClick={copy}
          >
            {copied ? <Check /> : <Copy />}
          </button>
        )}
        {!turn.plan.reviewOf && saveNote && turn.status === 'complete' && (
          <button className="icon" title="Add answer to project notes" onClick={saveNote}>
            <NotebookPen />
          </button>
        )}
        {!busy &&
          !running &&
          !projectLink &&
          !savedPaper &&
          !turn.plan.cohortEvidence &&
          !turn.plan.inventoryReview &&
          !turn.plan.combinedReview &&
          !turn.plan.screeningReview &&
          !claim &&
          !turn.plan.reviewOf &&
          (retryWithTerms(turn) ? (
            <button className="link" onClick={retry}>
              Set PubMed terms and retry
            </button>
          ) : (
            <button className="icon" title="Edit and ask again" onClick={retry}>
              <RotateCcw />
            </button>
          ))}
      </div>
      {storedReport && investigationReport}
    </article>
  )
}

export function Records({
  list,
  active,
  setActive,
  bookmarks,
  toggle,
  close,
  read,
  study,
  busy,
}: {
  list: Source[]
  active: number
  setActive: (i: number) => void
  bookmarks: Source[]
  toggle: (record: Source) => void
  close: () => void
  // Opens a paper that was read whole. Undefined for other sources.
  read: (index: number) => (() => void) | undefined
  // Shows the samples of a public study. Undefined for other sources.
  study: (index: number) => (() => void) | undefined
  busy: boolean
}) {
  const panel = useRef<HTMLElement>(null)
  useEffect(() => {
    const trigger = document.activeElement
    const target =
      panel.current?.querySelector<HTMLButtonElement>('.selected .record-title') ??
      panel.current?.querySelector<HTMLButtonElement>('.close-records')
    target?.focus({ preventScroll: true })
    return () => {
      if (trigger instanceof HTMLElement && trigger.isConnected)
        trigger.focus({ preventScroll: true })
    }
  }, [])
  return (
    <aside ref={panel} className="records" aria-label="Retrieved records">
      <div className="row">
        <h2>
          Sources <small>{list.length}</small>
        </h2>
        <button title="Close sources" className="icon close-records" onClick={close}>
          <X />
        </button>
      </div>
      <p className="fine">Check claims against the original records. Excerpts may be truncated.</p>
      {list.map((s, i) => {
        const saved = bookmarks.some((item) => item.key === s.key)
        return (
          <section
            key={i + s.key}
            className={active === i ? 'record selected' : 'record'}
            ref={(el) => {
              if (el && active === i) el.scrollIntoView({ block: 'nearest' })
            }}
          >
            <div className="row">
              <span className="record-key" data-web={s.kind === 'Web search'}>
                {i + 1} ·{' '}
                {s.kind === 'Web search'
                  ? 'Unverified web snippet'
                  : sourceLabel(s) + ' · ' + s.key}
              </span>
              {/* A PDF without a public record is already in Files. */}
              {s.kind !== 'File' && (
                <button
                  title={
                    busy ? 'Save when generation finishes' : saved ? 'Unsave source' : 'Save source'
                  }
                  className={'icon ' + (saved ? 'teal' : '')}
                  disabled={busy}
                  onClick={() => toggle(s)}
                >
                  {saved ? <BookMarked /> : <Bookmark />}
                </button>
              )}
            </div>
            <button
              className="record-title"
              aria-expanded={active === i}
              onClick={() => setActive(active === i ? -1 : i)}
            >
              {s.title}
            </button>
            <p className="fine">{s.detail}</p>
            <PublicationAlerts source={s} />
            {active === i && (
              <>
                <p className="fine">{s.authors}</p>
                <p className="fine">
                  {s.type}
                  {s.service && ' · Retrieved via ' + s.service}
                  {s.doi && ' · DOI ' + s.doi}
                </p>
                {read(i) && (
                  <button type="button" className="subtle" onClick={read(i)}>
                    <FileText />
                    Read the paper
                  </button>
                )}
                {study(i) && (
                  <button type="button" className="subtle" onClick={study(i)}>
                    <Database />
                    See its samples
                  </button>
                )}
                <p className="excerpt">{s.excerpt || 'Metadata only. No abstract supplied.'}</p>
                {s.url && (
                  <a target="_blank" rel="noreferrer" href={s.url}>
                    {s.kind === 'Web search'
                      ? 'Open original page'
                      : s.kind === 'Zotero'
                        ? 'Open DOI'
                        : 'Open in ' + s.kind}
                    <ArrowUpRight size={15} />
                  </a>
                )}
              </>
            )}
          </section>
        )
      })}
    </aside>
  )
}

function StudyFindings({ findings, sources, inspect }: {
  sources: Turn['sources']
  findings: NonNullable<Turn['plan']['studyFindings']>
  inspect: (index: number) => void
}) {
  const matched = findings.papers.filter((paper) => paper.results.length).length
  const total = findings.papers.length + findings.skipped.length
  return (
    <details className="study-findings">
      <summary>
        Study findings · {matched} of {total} {total === 1 ? 'paper' : 'papers'} with selected results
        {findings.skipped.length > 0 && ' · Incomplete extraction'}
        {!!findings.reportLinks?.length && ' · Related reports'}
      </summary>
      <p className="fine">
        Solvio matched these selections to source text before writing. Check the population, comparison and outcome.
        A missing passage does not mean the study found no effect.
      </p>
      {findings.reportLinks?.map(pair => (
        <blockquote key={pair.kind + pair.sources.join('-')}>
          <strong>{pair.kind === 'registration' ? 'Shared registration · ' + pair.registration : pair.kind === 'update' ? 'PubMed update' : 'Matching trial label'}</strong>
          <p>{pair.kind === 'correction'
            ? 'The earlier report has a correction notice. Check it before comparing these results.'
            : pair.kind === 'update'
            ? 'PubMed links these editions. Earlier findings are withheld from the answer.'
            : 'These reports mention the same trial. Check whether the participants overlap before counting separate studies.'}</p>
          {pair.sources.map((n, i) => (
            <p key={n}>
              <button type="button" className="link" onClick={() => inspect(n - 1)}>
                {pair.kind !== 'registration' && (i ? (pair.kind === 'update' ? 'Update · ' : 'Follow-up · ') : 'Earlier · ')}[{n}] {sources[n - 1]?.title}
              </button>
            </p>
          ))}
        </blockquote>
      ))}
      {findings.recovery && (
        <p>{findings.recovery.comparison ? 'Comparison retry' : 'Primary paper retry'} · {findings.recovery.recovered.length} of {findings.recovery.attempted.length} papers yielded result passages.</p>
      )}
      {findings.omitted && <p>Only the original excerpts fit in the synthesis context.</p>}
      {findings.papers.map((paper) => (
        <blockquote key={paper.source}>
          <button type="button" className="link" onClick={() => inspect(paper.source - 1)}>
            [{paper.source}] {sources[paper.source - 1]?.title || 'View publication'}
          </button>
          {paper.context && <p><strong>Study context</strong> · {paper.context}</p>}
          {paper.results.map((text, i) => (
            <p key={text}>
              <strong>{i >= (paper.recoveredFrom ?? paper.results.length) ? 'Result from rereading' : 'Result'}</strong> · {paper.scopeLabels?.[i] && <em>{paper.scopeLabels[i]} · </em>}{text}
            </p>
          ))}
          {!paper.results.length && <p>No result passage selected.</p>}
          {paper.limitation && <p><strong>Limitation</strong> · {paper.limitation}</p>}
          {paper.interpretationChecks?.map(({ text, prompt }) => (
            <div className="interpretation-check" key={text}>
              <strong>Interpretation check</strong> · {prompt}
              {![paper.context, paper.limitation, ...paper.results].includes(text) && (
                <p>“{text}”</p>
              )}
            </div>
          ))}
        </blockquote>
      ))}
      {!!findings.sectionCandidates?.length && (
        <>
          <strong>Results sections to check</strong>
          <p>Extraction was incomplete. These automatic text matches may describe other outcomes.</p>
          {findings.sectionCandidates.map(({ source, text }, index) => (
            <blockquote key={index}>
              <button className="link" onClick={() => inspect(source - 1)}>
                [{source}] {sources[source - 1]?.title}
              </button>
              <p>{text}</p>
            </blockquote>
          ))}
        </>
      )}
      {!!findings.skipped.length && (
        <p>Extraction unavailable for {findings.skipped.map((n) => (
          <button key={n} type="button" className="link" onClick={() => inspect(n - 1)}>
            [{n}]
          </button>
        ))}. Check the original excerpts.</p>
      )}
    </details>
  )
}

function ConclusionAudit({ audit, revision, sameModel, inspect, plan, refine }: {
  plan: Turn['plan']
  refine?: (draft: string) => void
  revision?: Turn['plan']['revision']
  sameModel: boolean
  audit: NonNullable<Turn['plan']['conclusionAudit']>
  inspect: (index: number) => void
}) {
  if (audit.status === 'unavailable') return <p className="fine">Whole-answer check unavailable. Verify the conclusion against the original studies.</p>
  const dimensions = {
    coverage: 'Requested studies and outcomes',
    attribution: 'Attribution to original studies',
    estimates: 'Estimates and uncertainty',
    comparison: 'Comparability and conflicting evidence',
    interpretation: 'Strength of the conclusion',
  }
  const labels = { pass: 'No gap flagged', issue: 'Review needed', uncertain: 'Uncertain' }
  const revised = revision?.status === 'applied'
  const results = revised ? revision.recovered : audit.recovered
  const disputed = audit.claims?.some(part => part.opposing.length > 0 || !part.supporting.length)
  const parts = audit.requests ?? []
  const addressed = parts.filter(part => part.status === 'answered').length
  const comparison = revised ? revision.comparison : undefined
  const points = audit.issues.length === 1 ? audit.issues[0] : audit.issues.length + ' points to review'
  return (
    <details className="study-findings" open={addressed < parts.length || (!revised && (results.length > 0 || disputed))}>
      <summary>{revised && revision.preserved ? 'Interpretation confirmed' : revised ? 'Revised after checking the evidence' : 'Whole-answer check'}
        {parts.length > 0 && ' · ' + addressed + ' of ' + parts.length + ' parts addressed'}
        {audit.issues.length ? ' · ' + points : !parts.length && ' · No additional gaps flagged'}
      </summary>
      {parts.map((part, i) => {
        const papers = new Set(part.claims.flatMap(n => n
          ? audit.claims?.[n - 1]?.citations ?? []
          : comparison?.items.map(item => item.source) ?? []))
        const draft = refine && gapDraft(plan, i)
        return (
          <div key={i} className="question-review">
            <div>
              <strong>{coverageLabel[part.status]}</strong> · {part.text}
              {[...papers].map(n => <button key={n} className="link" type="button"
                aria-label={'Inspect paper ' + n} onClick={() => inspect(n - 1)}> [{n}]</button>)}
            </div>
            {draft && <button className="subtle" type="button"
              aria-label={'Investigate further · ' + part.text} onClick={() => refine(draft)}>
              Investigate further
            </button>}
          </div>
        )
      })}
      {audit.issues.length > 1 && <p>{audit.issues.join(' · ')}</p>}
      {revised ? (
        <p className="fine">
          {revision.preserved ? 'The original interpretation and findings passed a fresh review.'
            : revision.preserved === false ? 'Solvio corrected the interpretation and kept the reported findings unchanged.'
            : 'Solvio revised the answer once.'}{' '}
          {sameModel ? 'The same model checked the citations and conclusion in fresh calls.'
            : 'The selected reviewer checked the citations and conclusion in fresh calls.'}{' '}
          Check the interpretation against the original studies.
        </p>
      ) : audit.claims ? (
        <p className="fine">{sameModel ? 'The same model reviewed the draft in a separate call.' : 'The selected citation reviewer checked the draft.'} Compare the populations, endpoints and timing. Differences in significance alone do not establish a contradiction.</p>
      ) : (
        <p className="fine">The answer model checked the full response in a fresh pass. Verify the interpretation before relying on it.</p>
      )}
      {audit.claims?.map((part, index) => (
        <div className="claim-part" key={index}>
          <strong>Claim {index + 1}</strong> · {part.text}
          {part.statement !== part.text && <details><summary>Original statement</summary>{part.statement}</details>}
          {part.focus ? <p>{part.focus}</p> : !part.supporting.length && !part.opposing.length && <p>No direct support or contradiction selected.</p>}
          {(part.supporting.length > 0 || part.opposing.length > 0) && <div className="claim-passages">
            {(['supporting', 'opposing'] as const).map(side => (
              <div key={side}>
                <strong>{side === 'supporting' ? 'Supporting evidence' : 'Potential contradiction'}</strong>
                {part[side].map(p => (
                  <blockquote key={p.passage}>
                    {p.text}{' '}
                    <button type="button" className="link" onClick={() => inspect(p.source - 1)}>
                      Inspect paper [{p.source}]
                    </button>
                  </blockquote>
                ))}
                {!part[side].length && <p className="fine">None selected from these excerpts.</p>}
              </div>
            ))}
          </div>}
        </div>
      ))}
      {results.length > 0 && <strong>{revised ? 'Evidence recovered in this revision' : 'Additional results to review'}</strong>}
      {results.map(({ source, text }) => (
        <blockquote key={source + text}>
          <button type="button" className="link" onClick={() => inspect(source - 1)}>Inspect paper [{source}]</button>
          <p>{text}</p>
        </blockquote>
      ))}
      <ul>{(Object.keys(dimensions) as (keyof typeof dimensions)[]).map(key =>
        <li key={key}>{dimensions[key]} · {labels[audit.checks[key]]}</li>)}</ul>
    </details>
  )
}

function SecondReading({ check, inspect }: {
  check: NonNullable<Turn['plan']['secondReading']>
  inspect: (index: number) => void
}) {
  const flag = ['disagree', 'unresolved', 'insufficient'].includes(check.status) || !!check.omitted?.length || check.passages?.some(p => p.uncovered && !p.outsideQuestion)
  if (check.status === 'unavailable') return <p className="fine">{check.summary}</p>
  return (
    <details className="second-reading" open={flag}>
      <summary>{flag ? 'Review the conclusion' : 'Second reading'} · {check.summary}</summary>
      <p className="fine">The same model read the publication excerpts without seeing its draft. Agreement can still be wrong.</p>
      {check.concern && <p>{check.concern}</p>}
      {check.passages?.map((item, i) => (
        <blockquote key={i}>
          <button type="button" className="link" onClick={() => inspect(item.source - 1)}>
            {item.result ? (item.basis ? 'Result and limitation' : 'Result') : 'Limitation'} [{item.source}]
            {item.outsideQuestion ? ' · Outside this question' : item.uncovered && ' · Check against citation evidence'}
            {item.additional && ' · Additional result'}
            {check.omitted?.includes(item.source) ? ' · Uncited in answer' : ''}
          </button>
          <div>{item.text}</div>
        </blockquote>
      ))}
    </details>
  )
}
