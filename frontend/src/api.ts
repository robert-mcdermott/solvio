import { cohortDraft } from './expressionDiscussion.ts'
import { projectMethods, fundingMethods, type ProjectLink } from './projectLinks.ts'
import { visitComparisonSummary } from './visitComparison.ts'
import { coverageSummary, type Coverage } from './longitudinal.ts'
import {
  comparisonSummary,
  type MeanComparison,
  type VisitComparison,
  type CompareMeans,
} from './measurementComparison.ts'
import { trialMarkdown, type TrialEvidence, type TrialEndpoint } from './trialComparison.ts'
import { flowLines, screeningFlow } from './screeningCounts.ts'
import { assessmentLines } from './cohortReviews.ts'
import { screeningScope, screeningHistory, type ScreeningOrigin } from './screeningDecisions.ts'
import type { AnalysisRecord } from './chatReplay'
import type { ChatFigure, Focus } from './chatFigures'
import {
  claimMarkdown,
  auditMarkdown,
  claimOrigin,
  type ClaimAudit,
  type RatioComparison,
  type Statement,
} from './citations.ts'
import {
  screeningMarkdown,
  type Screening,
  studyMarkdown,
  type ReviewTable,
  type StudyTemplate,
} from './reviewTable.ts'
import type { PublicTable } from './publicTables'
import { revisionLabel } from './followup.ts'
import { alertText, exclusionText, type PublicationAlert } from './publications.ts'
import { turnCallLabel, type CallUsage } from './usage.ts'
import { passageExport } from './wholePapers.ts'

export type Investigation = 'auto' | 'compare' | 'trial' | 'adaptive' | 'multi' | 'study' | 'screen'
export const databases = ['PubMed Central', 'ClinicalTrials.gov', 'NIH RePORTER', 'GEO']
export type Discovery = {
  pathwayFollowup?: boolean
  pathwayFullText?: boolean
  estimateFullText?: boolean
  databases?: string[]
  limit: 2 | 3
  priority: 'gaps' | 'conflicts'
  review: boolean
}
// The extra query belongs to one approved comparison, never to its next round.
export function nextRoundLimits(d?: Discovery): Discovery | undefined {
  if (!d) return
  const { limit, priority, review, databases } = d
  return { limit, priority, review, ...(databases ? { databases } : {}) }
}
export function discoveryLabel(d: Discovery) {
  return [
    d.priority === 'conflicts' ? 'Check conflicting findings' : 'Pursue open questions',
    d.databases?.length
      ? 'Up to ' + d.limit + ' searches · ' + ['PubMed', ...d.databases].join(', ')
      : 'Up to ' + (d.limit + (d.pathwayFollowup && !d.review ? 1 : 0)) + ' PubMed searches',
    d.review ? 'Approve each query' : 'Automatic follow-ups',
  ].join(' · ')
}
export type EvidenceDecision =
  | { action: 'finish' | 'unavailable' }
  | { action: 'trace'; basis?: number }
  | { action: 'clarify'; question: string; gap: string }
  | { action: 'search'; basis: number; gap: string; terms: string[]; tool: string; option?: never }
  | {
      action: 'search'
      option: number
      gap: string
      quantitative?: boolean
      basisKey: string | null
      concept?: string
      contrastKey?: string
      designCheck?: boolean
      emptyRetry?: boolean
      destination?: string
    }

export function decisionLabel(d?: EvidenceDecision) {
  if (!d) return ''
  switch (d.action) {
    case 'trace':
      return d.basis
        ? 'The model proposed checking the exact trial ID in record [' + d.basis + '].'
        : 'The model proposed checking the exact trial ID mentioned in the abstracts.'
    case 'finish':
      return 'The model chose to answer from the saved records.'
    case 'unavailable':
      return 'No usable follow-up proposal. Only completed searches were used.'
    case 'clarify':
      return d.question
    case 'search':
      if (d.option !== undefined && d.quantitative)
        return (d.basisKey ? 'Check the opposing interval in ' + d.basisKey : d.gap === 'conflicting' ? 'Look for contrary findings' : 'Look for comparable estimates') + ' · ' + d.concept
      if (d.option !== undefined && d.gap === 'pathway') return 'Continue with the next selected pathway.'
      if (d.option !== undefined && d.emptyRetry)
        return 'The first search had no matches. Retry with the shorter phrase in the plan.'
      if (d.option !== undefined && d.designCheck)
        return 'Screening found one result pattern. Check both original terms with “' +
          d.concept + '” from ' + d.basisKey + '.'
      if (d.option !== undefined && d.concept)
        return (
          (d.destination ? 'Search ' + d.destination + ' for “' : 'Follow “') +
          d.concept +
          '” from ' +
          d.basisKey +
          (d.gap === 'conflicting'
            ? ' to look for counterevidence'
            : ' to check ' + d.gap.replaceAll('_', '-')) +
          (d.contrastKey ? '. Compare with ' + d.contrastKey : '') +
          '.'
        )
      if (d.option !== undefined)
        return (
          'Selected option ' +
          d.option +
          ' to check ' +
          (d.gap === 'conflicting' ? 'conflicting evidence' : d.gap.replaceAll('_', '-')) +
          (d.basisKey ? ' after reading ' + d.basisKey + '.' : ' after finding no usable records.')
        )
      return (
        'The model proposed checking ' +
        d.gap.replaceAll('_', '-') +
        ' after reading record [' +
        d.basis +
        '].'
      )
  }
}

const stopLabels = {
  budget: 'Your search limit was reached.',
  noLead: 'No new eligible record to guide another search.',
  exhausted: 'All approved options were searched.',
  limit: 'Three searches completed. The search limit was reached.',
  noGain: 'The follow-up added no new records. No further search was proposed.',
  matched: 'The registry returned the exact ID. Check whether the studies match.',
  unmatched: 'No exact registry record was available for comparison.',
} as const

const questionFields = {
  population: 'study population',
  intervention: 'intervention or exposure',
  comparison: 'comparator',
  outcome: 'outcome',
  follow_up: 'follow-up time',
  precision: 'uncertainty',
}
type QuestionField = keyof typeof questionFields

export function openQuestions(check: Turn['plan']['coverage']) {
  if (!check) return ''
  if (check.status === 'unavailable') return 'Solvio could not finish checking the answer for omissions.'
  if (check.status === 'noPapers') return 'No eligible publication excerpts were available for a coverage check.'
  return check.missing.length
    ? 'Details to verify · ' + check.missing.map((field) => questionFields[field]).join(', ')
    : ''
}

export function investigationLog(plan?: Turn['plan']) {
  if (!plan?.multiStep) return [decisionLabel(plan?.decision)].filter(Boolean)
  const log: string[] = []
  if (plan.continuation)
    log.push(
      'Round ' +
        plan.continuation.round +
        ' · Continuing from ' +
        plan.continuation.searches.length +
        (plan.continuation.searches.length === 1 ? ' earlier search' : ' earlier searches'),
    )
  if (plan.discovery) log.push(discoveryLabel(plan.discovery))
  for (const title of plan.comparisonScope?.withheldTitles ?? [])
    log.push('Earlier paper withheld for a publication alert · ' + title)
  if (plan.savedComparators?.length)
    log.push(
      'Earlier PubMed excerpts reused without a fresh lookup · ' +
        plan.savedComparators.map((n) => '[' + n + ']').join(' '),
    )
  const repeats = plan.repeated?.filter((n) => !plan.savedComparators?.includes(n))
  if (repeats?.length)
    log.push(
      'Also retrieved in earlier rounds · ' + repeats.map((n) => '[' + n + ']').join(' '),
    )
  for (const [index, d] of [plan.decision, plan.nextDecision].entries()) {
    if (d) log.push('After search ' + (index + 1) + ' · ' + decisionLabel(d))
  }
  if (plan.gapCheck?.status === 'search')
    log.push('Gap check proposed search ' + plan.gapCheck.option + ' for ' +
      plan.gapCheck.gap.replaceAll('_', '-') + '.')
  if (plan.gapCheck?.status === 'unavailable') log.push('Follow-up gap check unavailable.')
  if (plan.gapCheck?.status === 'noLead') log.push('Gap check found no further lead.')
  const check = plan.coverage
  if (check?.status === 'checked') {
    for (const item of check.added)
      log.push('Added ' + questionFields[item.field] + ' from [' + item.source + '].')
    if (!check.added.length && !check.missing.length) log.push('No omissions flagged by the model.')
  }
  if (openQuestions(check)) log.push(openQuestions(check))
  if (plan.stopReason && plan.stopReason in stopLabels) {
    log.push(stopLabels[plan.stopReason as keyof typeof stopLabels])
  }
  return log
}

export function retryWithTerms(t: Turn) {
  return (
    !!t.plan.orchestrated &&
    ((t.status === 'failed' && !t.searches.length && !t.plan.steps?.length) ||
      (t.status === 'complete' && t.searches.length > 0 && !t.sources.length))
  )
}

export function investigationType(plan: Turn['plan']): Investigation {
  if (plan.orchestrated) return 'auto'
  if (plan.studyReview) return plan.screenStudies ? 'screen' : 'study'
  if (plan.adaptive && plan.multiStep) return 'multi'
  return plan.adaptive ? 'adaptive' : plan.traceTrial ? 'trial' : 'compare'
}

export type Mode = 'research' | 'deep' | 'investigation' | 'papers' | 'trials' | 'chat'
export type ChartSummary = {
  bounds?: number[][]
  training?: number[]
  title: string
  axis: string
  synthetic: boolean
  rows: { label: string; value: number }[]
}
export type PipelineDecision = {
  action: 'approve' | 'decline' | 'confirm' | 'reject'
  proposal: string
  digest: string
}
type PipelineAvailability =
  | 'personal-only'
  | 'disabled'
  | 'offline'
  | 'changed'
  | 'ready'
  | 'busy'
  | 'exhausted'
  | 'paused'
  | 'limited'
type PipelineRunner = {
  attempt?: number
  capacity?: number
  image: string
  workflow: string
  reference: string
  architecture: string
  limits: string[]
}
export type PipelineLaunch = { action: 'launch'; digest: string; profile: string; approval: string }
export type PipelineResult = {
  estimate: number
  interval95: [number, number]
  included: number
  excluded: number
  histogram: string
  sha256: string
  session: string
  jobs: string[]
}
export function pipelineSummary(result: PipelineResult) {
  return `Synthetic Week 8 fatigue scores (one per participant). ${result.included} observed, ${result.excluded} missing. Mean ${result.estimate.toFixed(3)} points, 95% percentile bootstrap interval ${result.interval95.map((v) => v.toFixed(3)).join(' to ')} (2,000 resamples, seed 42). The histogram of observed scores has four equal-width bins with counts 3, 6, 4 and 1.`
}

export type ExecuteProject = { action: 'execute'; after: string; digest: string }
export type CheckRunner = { action: 'readiness'; after: string; digest: string }
export type Readiness = {
  checked: string
} & (
  | { status: 'unavailable' | 'invalid' | 'busy' }
  | {
      status: 'passed' | 'blocked' | 'review'
      checks: Record<
        | 'java'
        | 'nextflow'
        | 'plugin'
        | 'workflow'
        | 'configuration'
        | 'isolation'
        | 'images'
        | 'cpu'
        | 'memory',
        boolean
      >
      profile: string
      nextflow: string
      schema: string
      requiredImages: number
      matched: number
      requiredCpus: number
      requiredMiB: number
      host: { architecture: string; cpus: number; freeMiB: number; totalMiB: number } | null
    }
)
export type PairCoverage = { missingBaseline: number; missingFollowup: number; missingBoth: number }
export function exclusions(p: PairCoverage) {
  return (
    p.missingBaseline +
    ' missing baseline only, ' +
    p.missingFollowup +
    ' missing follow-up only, ' +
    p.missingBoth +
    ' missing both'
  )
}
export type MeasurementSpec = {
  project: string
  paired?: PairCoverage & {
    longitudinal?: Coverage
    baseline: string
    followup: string
    baselineMean: number
    followupMean: number
    digest: string
  }
  title: string
  column: string
  unit: string
  artifact: string
  version: number
  input: string
  method: string
  included: number
  excluded: number
}
export type MeasurementResult = Omit<PipelineResult, 'jobs' | 'interval95'> & {
  interval95: [number, number] | null
  tasks: number
}
export type MeasurementReview = ({ action: 'measure' } | { action: 'runMean' }) & {
  spec: MeasurementSpec
  digest: string
  expires: string
  availability: PipelineAvailability
  runner?: { image: string; attempt: number; capacity: number } | null
  result?: MeasurementResult
}
export function measurementSummary(
  spec: MeasurementSpec,
  result: Pick<MeasurementResult, 'included' | 'excluded' | 'estimate' | 'interval95'>,
  includeVisits = true,
) {
  const format = (value: number) => String(Number(value.toPrecision(6)))
  const limits = result.interval95?.map(format)
  const interval =
    result.interval95 && limits
      ? '95% percentile bootstrap interval ' +
        (limits[0] === limits[1] ? result.interval95 : limits).join(' to ')
      : 'Interval unavailable because the bootstrap limits coincide'
  const p = spec.paired
  if (p)
    return [
      spec.title + ' v' + spec.version + ' · ' + spec.column + '.',
      ...(p.longitudinal && includeVisits ? [coverageSummary(p.longitudinal, spec.unit)] : []),
      result.included +
        ' complete pairs, ' +
        result.excluded +
        ' excluded (' +
        exclusions(p) +
        ').',
      'Complete-pair means went from ' +
        format(p.baselineMean) +
        ' to ' +
        format(p.followupMean) +
        ' ' +
        spec.unit +
        '.',
      'Mean within-participant change ' + format(result.estimate) + ' ' + spec.unit + '.',
      interval + ' (2,000 participant resamples, seed 42).',
      'Assumes independent participants. Missing visits can bias the estimate.',
    ].join(' ')
  return (
    spec.title +
    ' v' +
    spec.version +
    ' · ' +
    spec.column +
    '. ' +
    result.included +
    ' observed, ' +
    result.excluded +
    ' missing. Mean ' +
    format(result.estimate) +
    ' ' +
    spec.unit +
    '. ' +
    interval +
    ' (2,000 resamples, seed 42). Assumes independent rows.'
  )
}
export type PipelineChoice =
  | CompareMeans
  | (Omit<CompareMeans, 'action'> & { action: 'compareVisits' })
  | { action: 'measure'; artifact: string }
  | { action: 'runMean'; after: string; digest: string }
  | { action: 'preview' }
  | PipelineDecision
  | PipelineLaunch
  | CheckRunner
  | ExecuteProject
  | { action: 'reconnect'; after: string; digest: string }
export type PipelineRequest = PipelineChoice | { action: 'propose'; fingerprint: string }
export type ProjectProposal = {
  action: 'propose'
  requested?: boolean
  launchEnabled?: boolean
  launchPaused?: boolean
  digest: string
  spec: {
    labRevision: number
    project: string
    expires: string
    fingerprint: string
    configuration: {
      pipeline: string
      version: string
      revision: string
      profile: string
      nextflow: string
      features: number
      samples: number
      thresholds: { maxBH: number; minAbsLogFC: number }
      adaptations: string[]
    }
    comparisons: string[]
    outputs: string[]
    resources: {
      tasks: number
      referenceSeconds: number
      stages: { name: string; tasks: number; seconds: number }[]
      cpusPerTask: number
      memoryGiBPerTask: number
      timeoutMinutesPerTask: number
      parallelTasks: number
      traceSHA256: string
    }
  }
}
export type PipelineReview =
  | MeanComparison
  | VisitComparison
  | MeasurementReview
  | (CheckRunner & {
      confirmation: string
      proposal: string
      readiness?: Readiness
      launchUntil?: string
      launchPaused?: boolean
    })
  | (ExecuteProject & {
      proposal: string
      confirmation: string
      deadline: number
      run?: string
      verified?: string
      tasks?: number
      recordDigest?: string
      observed?: Readiness
      reconnect?: string
      reconnected?: boolean
    })
  | ProjectProposal
  | (PipelineDecision & {
      availability?: PipelineAvailability
      limit?: number
      runner?: PipelineRunner
      profile?: string
      expires?: string
    })
  | (PipelineLaunch & {
      limit?: number
      runner: PipelineRunner
      proposal: string
      result?: PipelineResult
    })
  | {
      action: 'preview'
      requested?: boolean
      availability?: PipelineAvailability
      attempt?: number
      limit?: number
      digest: string
      expires: string
      spec: {
        title: string
        target: string
        verification: string
        input: { file: string; sha256: string; column: string; included: number; missing: number }
        method: {
          statistic: string
          interval: string
          resamples: number
          seed: number
          unit: string
        }
        steps: { name: string; output: string }[]
        software: Record<string, string>
      }
    }
export type RecoveredRef = { artifact: string; manifest: string; kind?: 'expression' }
export type Attachment = {
  streamKind?: 'binary' | 'survival' | 'longitudinal' | 'cox' | 'mixed' | 'outcomes' | 'trajectory' | 'trajectoryAuto'
  streamRoles?: string[]
  streamLock?: string
  storageRoles?: string[]
  mappingTest?: import('./mappingTest').MappingTest
  mappingRun?: import('./mappingRun').MappingRun
  dictionaryReview?: import('./dictionaryReview').DictionaryReview
  objectivePlanner?: boolean
  joinedSource?: Attachment['inspection']
  additionalSources?: NonNullable<Attachment['inspection']>[]
  storedPipeline?: import('./storedPipeline').StoredPipeline
  storedFit?: import('./storageSummary').Fit
  storedPlan?: import('./storageSummary').StorageReport['result']['plan']
  librarySource?: Attachment['inspection']
  inspection?: { id: string; number: number; sha256: string; name: string }
  publishedPoint?: string // Composer only. Resolve observations from the saved turn.
  pipelineResult?: import('./nfcore').ExpressionSelection & { record: string }
  recovered?: RecoveredRef // Composer only. Follow-ups send the saved turn ID.
  name: string
  text: string
  chart?: ChartSummary
  run?: AnalysisRecord
  figure?: ChatFigure
  selection?: Focus
}
export type Brief = { version: string; basis: string[]; text: string }
export type WindowReport = {
  window: number | null
  estimate: number
  reserve: number
  kept: number
  dropped: number
}
export type Award = {
  coreProject?: string
  applicationId: number
  projectNumber: string
  fiscalYear: number
  amountUsd: number | null
  noticeDate: string | null
  institution: string
  contactPi: string
  administrator: string
  funders: string[]
  subproject: boolean
}
export type Source = {
  primaryOutcomes?: TrialEndpoint[]
  primaryOutcomeCount?: number
  award?: Award
  publicationAlerts?: PublicationAlert[]
  publicationYear?: number | null
  pmid?: string
  service?: string
  key: string
  kind: string
  title: string
  url: string
  detail: string
  excerpt: string
  authors: string
  type: string
  doi: string
}
export type Reviewer = {
  route: string
  version: string
  reasoning: string
  provider: string
  model: string
}
export type ResearchModel = {
  defaultReserve?: number
  contextWindow?: number | null
  version: string
  id: string
  model: string
  provider: string
  levels: string[]
  cloud: boolean
}
export type ToolVersion = { toolId?: string; toolVersion?: number }
type SearchPolicy = ToolVersion & {
  candidateLimit?: number
  screeningLimit?: number
  screeningBatches?: number
  extractFindings?: boolean
  recoverPrimary?: boolean
  recoverComparisons?: boolean
  checkCoverage?: boolean
  correctionLimit?: number
  correctionArchive?: number
  conclusionAudit?: boolean
  claimChecks?: boolean
  reviseConclusion?: boolean
  secondReading?: boolean
  retryResponse?: boolean
  allowDesignCheck?: boolean
  emptyRetry?: string
  pathwayFollowup?: string[]
  estimateExtraction?: boolean
  estimateArchive?: {limit: number; destination: string; tableRowLimit: number}
  pathwayArchive?: {limit: number; destination: string; tableRowLimit?: number}
  transfer?: 'first term' | 'search terms' | 'core project number' | 'PubMed IDs'
  timeoutSeconds?: number
  destination?: string
  limit?: number
  requestLimit?: number
  transientRetries?: number
  identifiers?: string
}
export type Tool = SearchPolicy & {
  recipientSearch?: SearchPolicy
  registrySearch?: SearchPolicy
  publicationSearch?: SearchPolicy
  name: string
  description: string
  service: string
  reviewRequired?: boolean
  health?: {
    status: string
    checkedAt: string
    lastSuccess: string | null
    elapsedMs: number
  } | null
}
export type Claim = {
  source: number
  claim: string
  verdict: 'support' | 'conflict' | 'unclear'
  quote: string
  passages?: string[]
  candidateQuote?: string
  relatedPassages?: string[]
  siteContext?: string
  quantityChecks?: string[]
  interpretationChecks?: string[]
}
export type Portfolio = {
  recipient: string
  projects: number
  excluded: number
  years: {
    year: number
    applications: number
    projects: number
    amount: number | null
    missing: number
  }[]
  rows: {
    id: number
    core: string
    number: string
    title: string
    pi: string
    year: number
    activity: string
    amount: number | null
    start: string | null
    end: string | null
  }[]
}
export type Registry = {
  role: 'lead' | 'site' | 'collaborator' | 'none'
  statuses: Record<string, number>
  rows: {
    id: string
    title: string
    lead: string
    match: string
    type: string
    phase: string
    status: string
    start: string
  }[]
}
export type PublicationScreen = { priority: string; flag: string }
export type PublicationGroup = 'priority' | 'flag' | 'review' | 'unmatched'
export type Bibliography = {
  groups?: Partial<Record<PublicationGroup, number>>
  countOnly?: boolean
  years?: Record<string, number>
  flagged?: number
  withoutAbstract?: number
  rows: {
    pmid: string
    title: string
    year: number | null
    journal: string
    doi: string
    abstract: boolean
    excluded: boolean
    triage?: { group: PublicationGroup; priority: string[]; flag: string[] }
    exclusion?: string
    alerts: PublicationAlert[]
  }[]
}
export type TopicCandidate = {
  matchedVariants?: string[]
  sectionResult?: string
  screen?: {
    batch: number
    recovered?: boolean
    fit: 'direct' | 'context' | 'unrelated' | 'uncertain'
    signal: 'higher' | 'lower' | 'difference' | 'null' | 'mixed' | 'unclear'
    method?: string
    result?: string
    limit?: string
  }
  pmid: string
  title: string
  type: string
  year: number | null
  citation: number | null
  rank: number
  repeat: boolean
  flagged: boolean
  match: 'title' | 'sentence' | 'distributed' | 'partial'
  missing: string[]
}
export type Search = ToolVersion & {
  topicScreen?: TopicCandidate[]
  abstractScreen?: {
    recovery?: { requested: number; recovered: number }
    expansion?: 'sparse' | 'limited'
    attempted: number
    screened: number
    labelledFallback?: number
    batches: number
    incomplete: number
    direct: number
    promoted: number
  }
  expandedWithout?: string
  additionalRecords?: number[]
  partialTextMatches?: number[]
  review?: string
  resumedRecords?: number
  bibliography?: Bibliography
  checked?: number
  pages?: number
  registry?: Registry
  portfolio?: Portfolio
  destination?: string
  requests?: number
  elapsedMs?: number
  retries?: number
  focus?: string
  citations?: number[]
  service?: string
  sort?: string
  error?: string
  duplicates?: number
  linkedPmids?: string[]
  alertPmids?: string[]
  excludedPmids?: string[]
  excludedPublications?: number
  excludedMatches?: number
  kind: string
  query: string
  time: string
  count: number | null
  kept: number
  limit: number
}
export type Project = { id: string; title: string; restricted?: boolean }
export type Paper = { id: string; source: Source; evidence_version?: number }
export type ProjectNotes = { instructions: string; notes: string }
export type ProjectDetail = Project &
  ProjectNotes & { revision: number; papers: Paper[]; watchUnread?: number }
export type Selection = {
  project: string
  revision: number
  context: Partial<ProjectNotes>
  papers: Paper[]
}
export type Thread = {
  awaiting?: boolean
  running?: boolean
  id: string
  title: string
  updated: string
  project_id: string | null
}
export type PublishedRow = {
  point?: string
  ref: number; pmcid: string; pmid: string; geneSet: string; group: string
  table: string; row: number; caption: string; score: string; fdr: string
}
export type PathwayEstimate = {
  point?: string
  ref: number; label: string; quote: string; measure: string; value: string; contrast: string
  endpoint?: string; low?: string; high?: string; level?: string; adjusted?: boolean
}
export type Turn = {
  checkedConclusion?: {
    interpretation?: { source: number; text: string; context?: string[] }
    limitation: string
    items: { statement: number; source: number; text: string; note: string; claims: number[] }[]
    gaps: string[]
    partial: boolean
  }
  editionStatus?: { heldEarlierPmid: string; updatePmid: string; updateSource: number }[]
  claimAudit?: ClaimAudit
  cohortDiscussion?: {
    findings: { claim: string; refs: number[] }[]
    pathways?: {
      name: string; text: string; refs: number[]; geneRefs?: number[]
      revision?: string
      comparison?: string
      interpretation?: string
      contrasts?: {ref: number; quotes: string[]}[]
      tableRows?: PublishedRow[]
      estimates?: PathwayEstimate[]
      methods?: { ref: number; population: string[]; design: string[]; quotes: string[] }[]
    }[]
    limits: string
  }
  trialComparison?: TrialEvidence
  project_origin?: string | null
  contextVersion?: string
  reviewer?: Reviewer | null
  unread?: boolean
  id: string
  // What the server does for it now. Only the followed run sends this as it changes.
  stage?: string
  question: string
  mode: Mode | 'collection'
  project_context?: Partial<ProjectNotes> & { sharedExcerpt?: string }
  route: string
  reasoning: string
  tools: string[]
  findingChecks?: { source: number; reason: string; passage: string }[]
  genomicLinks?: { source: number; variant: boolean; genes: string[]; pathways: string[] }[]
  exactVariantMentions?: number[] | null
  plan: {
    generated?: import('./generatedCode').GeneratedPlan
    // The open papers that were read whole for this answer.
    reading?: import('./wholePapers').PaperReading
    // The public studies that were read for this answer.
    datasets?: import('./geoStudies').FoundStudies
    // The finding that these studies should check.
    finding?: { project: string; entry: string; turn: string; step: number; name: string; asked: string; studies: string[] }
    // The pictures from the library that this question is about.
    pictures?: import('./pictures').ShownPicture[]
    // The researcher's own PDFs that this question names, or that were added to an answer.
    pdfs?: (import('./paperFiles').PaperFile & { source: number })[]
    // The answer that this one updates with added papers.
    updateOf?: string
    // The next papers of the same search, which this answer adds to an earlier one.
    more?: { sources: number[]; pmids: string[] }
    readSaved?: number[]
    // A table that asks the same questions of many papers, and the table that a follow-up is about.
    comparison?: import('./comparePapers').Comparison
    tableOf?: string
    // The plan of a research task, or a link to it from one of its steps.
    task?: import('./taskSteps').ResearchTask | { root: string; step?: string }
    sharedContext?: {
      id: string
      project: string
      name: string
      created: string
      entry: number
      source: number | null
    }
    reconciliation?: import("./reconciliation").SensitivityRequest[]
    siteFindings?: { influence: string; missing: string; model: string; population: string }
    alternativePlan?: boolean
    alternative?: Awaited<ReturnType<typeof import('./alternativeAnalysis').refit>>
    methodsReview?: boolean
    siteReview?: boolean
    studyRelease?: import('./releaseHistory').ReleaseRecord
    savedAnalysis?: boolean
    reuseFrom?: string
    evidencePlan?: boolean
    cohortEvidence?: import('./CohortLiterature').CohortEvidence
    pipelineReview?: PipelineReview
    recoveredRef?: RecoveredRef
    analysisFocus?: number
    analysisRef?: string
    publishedPoint?: string
    investigationRef?: string
    referenceReview?: {
      mechanism?: {
        trait: string
        grades: { link: string; level: string; basis: string }[]
        hypotheses: {
          title: string
          basis: string
          test: string
          leads?: { pmid: string; passage: string; traitMention: boolean }[]
        }[]
        associations?: {
          error?: string
          total?: number
          rows?: {
            trait: string
            pmid: string
            p: string
            match: string
            alert?: boolean
            mentioned?: boolean
          }[]
        }
        expression?: { gene?: string; rows?: { name: string; ntpm: number }[] }
      }
      usable: boolean
      reason: string
      url: string
      time: string
      chrom?: string
      position?: number
      alleles?: string[]
      decision?: string
      lookups: {
        kind: string
        key?: string
        title?: string
        url?: string
        interactions?: {
          total: number
          rows: { symbol: string; accession: string; experiments: number; pmids: string[] }[]
        }
        citations?: { pmids: string[]; matched: string[]; variant: string[] }
        excerpt?: string
        error?: string
        time: string
      }[]
    }
    findingRef?: {
      clinical?:boolean
      cohortReport?: import('./expressionDiscussion').CohortBrief
      cohort?: { inputs: {turn: string; output: string}[] }
      pathwaySet?: {index: number; label: string; detail: string}[]
      validation?: {
        trait?: string
        atlas?: { source: string }
        id: string
        chrom: string
        position: number
        symbol: string
        databases: string[]
        routes: {
          kind: string
          destination: string
          query: string
          requestLimit: number
          identifiers: string
        }[]
      }
      genomic?: {
        build: string
        map: { source: string }
        library: { source: string }
        genes: string[]
        total: number
        pathways: { id: string; name: string; genes: string[] }[]
      }
      turn: string
      index: number
      kind: string
      observation: { analysis: string; label: string; detail: string }
    }
    replayOf?: string
    brief?: Brief
    briefRef?: string
    fresh?: boolean
    window?: WindowReport
    claimRef?: { turn: string; statement: number; status: Statement['status']; priorKeys: string[] }
    reviewOf?: string
    policy?: string
    scatter?: boolean
    scatterCode?: string
    scatterRepair?: import('./xyz').Repair
    studyReview?: boolean
    studyTemplate?: StudyTemplate
    registry?: { role: string; status: string; overallRecruiting?: boolean }
    noSearch?: boolean
    affiliationSearch?: { affiliation: string }
    publicationDates?: [string, string]
    topicScreen?: boolean
    inventoryFrom?: 'research' | 'deep' | 'chat'
    portfolio?: { recipient: string; years: number[]; resolve?: boolean }
    bibliography?: { screen?: PublicationScreen; linkedIds?: string[] }
    fundingLinks?: import('./projectLinks').FundingLinks
    screenStudies?: boolean
    screening?: Screening
    screeningReview?: ScreeningOrigin
    combinedReview?: { turn: string; papers: { review: string; pmid: string }[] }
    inventoryReview?: { turn: string; pmids: string[]; assist: boolean }
    suggestions?: import('./reviewTable').Suggestions
    studyTable?: ReviewTable
    paperTrial?: {
      turn: string
      source: number
      pmid: string
      projects?: import('./evidenceLinks').GrantChoice[]
      coreProject?: string
      applicationId?: number
    }
    projectLink?: ProjectLink
    traceTrial?: boolean
    orchestrated?: boolean
    discovery?: Discovery
    destinations?: (SearchPolicy & { kind: string; service: string })[]
    continuation?: { turn: string; round: number; searches: { kind: string; terms: string[] }[] }
    comparisonScope?: {
      papers: { key: string; title: string }[]
      withheldTitles: string[]
      priorEditions?: { earlier: string; current: string; title: string }[]
    }
    editionHistory?: { sources: [number, number]; excerpts: [string, string] }[]
    savedComparators?: number[]
    repeated?: number[]
    steps?: { focus: string; terms: string[] }[]
    gapCheck?: { status: 'unavailable' | 'noLead' } | { status: 'search'; option: number; gap: string }
    coverage?:
      | { status: 'unavailable' }
      | { status: 'noPapers' }
      | {
          status: 'checked'
          missing: QuestionField[]
          added: { field: QuestionField; source: number; text: string }[]
        }
    revision?: { status: 'withheld' | 'unavailable'; targets: number; reason?: 'passages' | 'estimates'; issues?: string[] } | {
      status: 'applied'
      comparison?: RatioComparison
      targets: number
      preserved?: boolean
      priorIssues: string[]
      recovered: { source: number; text: string }[]
    }
    conclusionVersion?: number
    conclusionAudit?: { status: 'unavailable' } | {
      status: 'checked'
      checks: Record<'coverage' | 'attribution' | 'estimates' | 'comparison' | 'interpretation', 'pass' | 'issue' | 'uncertain'>
      issues: string[]
      requests?: { text: string; status: 'answered' | 'partial' | 'open'; claims: number[] }[]
      claims?: {
        statement: string
        text: string
        citations: number[]
        focus?: string
        supporting: {source: number; passage: number; text: string}[]
        opposing: {source: number; passage: number; text: string}[]
      }[]
      recovered: { source: number; text: string }[]
    }
    contrastHolds?: number[]
    corrections?: {
      doi?: string
      archive?: string
      source: number
      pmid: string
      notice: string
      status: 'unlinked' | 'unavailable' | 'unverified' | 'metadata' | 'excerpt'
      title?: string
      excerpt?: string
    }[]
    studyFindings?: {
      reportLinks?: ({ kind: 'update'; sources: [number, number] } | { kind: 'correction'; sources: [number, number] } | { kind: 'registration'; sources: number[]; registration: string })[]
      recovery?: { attempted: number[]; recovered: number[]; comparison?: boolean }
      sectionCandidates?: { source: number; text: string }[]
      omitted?: boolean
      skipped: number[]
      papers: {
        source: number
        context?: string
        results: string[]
        recoveredFrom?: number
        scopeLabels?: string[]
        limitation?: string
        interpretationChecks?: { text: string; prompt: string }[]
      }[]
    }
    secondReading?: {
      holdLead?: boolean
      summary: string
      status: 'agree' | 'disagree' | 'unresolved' | 'insufficient' | 'inspect' | 'unavailable'
      concern?: string
      omitted?: number[]
      passages?: { source: number; text: string; result: boolean; basis: boolean; additional?: boolean; uncovered?: boolean; outsideQuestion?: boolean }[]
    }
    studyMap?: {
      terms: string[]
      acronym?: string
      missingAcronym?: number[]
      possibleOverlap: number[][]
      papers: { number: number; missing: string[]; sections: Record<string, string> }[]
    }
    storedComparison?: { scope: string; possibleOverlap?: number[]; checks: { source: number; notes: string[] }[] }
    storedChecks?: { source: number; passage: string; relation: string }[]
    evidenceChecks?: { left: number; right: number; reason: string; passages: string[] }[]
    searchOrder?: number[]
    adaptive?: boolean
    multiStep?: boolean
    nextDecision?: EvidenceDecision
    stopReason?: keyof typeof stopLabels | 'finish' | 'clarify' | 'unavailable'
    decision?: EvidenceDecision
    modelTerms?: string[]
    registration?: { id: string; citations: number[]; otherIds?: boolean; paperKey?: string }
    reviewId?: string
    reviewTools?: string[]
    reviewRequested?: boolean
    synthesisSaved?: boolean
    resumeAt?: 'search' | 'extraction' | 'synthesis' | 'review'
    terms?: string[]
    sources?: string[]
    finished?: string[]
    recovered?: boolean
    retained?: string[]
    checkpoint?: 'requested' | 'ready' | 'approved'
    queries?: (SearchPolicy & {
      focus?: string
      kind: string
      service: string
      query: string
      retry?: string
      retryAtMost?: number
      readPapers?: { limit: number; services: string[] }
      readDatasets?: { limit: number; service: string; wider?: string }
    })[]
    expires?: string
  }
  usage?: CallUsage[]
  review: Claim[]
  answer: string
  created: string
  status: string
  notice: string
  model: string
  provider: string
  sources: Source[]
  searches: Search[]
  attachment: Attachment | null
}
export const labId = new URLSearchParams(window.location.search).get('lab')
export const labQuery = labId === null ? '' : '?lab=' + encodeURIComponent(labId)
export type Lab = {
  id: string
  name: string
  role: 'reader' | 'editor' | 'owner'
  retentionDays: number | null
  retentionScheduled: boolean
  chatHold: boolean
  retentionLastRun?: string | null
  revision: number
}
export type Workspace = {
  systemEstimate?: number
  branding?: import('./Appearance').Branding
  staff?: boolean
  canBrand?: boolean
  canManageRunners?: boolean
  canManageWorkers?: boolean
  unread: number
  lab: Lab | null
  labs: Pick<Lab, 'id' | 'name'>[]
  cloudOnly?: boolean
  datasets?: PublicTable[]
  bootstrapPilot?: boolean
  labCompute?: boolean
  // Present where open papers can be read whole. Without `enabled` there is no personal switch.
  wholePapers?: {
    limit: number
    services: string[]
    enabled?: boolean
    // The workspace reviews searches of PubMed Central first.
    review?: boolean
  } | null
  // Present where a public collection is available. Without `save` its studies can only be looked at.
  publicDatasets?: { save: boolean; collections: import('./geoStudies').Collection[]; mostGenes: number } | null
  // Present where papers can be compared in a table. Without `change` a table stays as it is.
  comparePapers?: { limit: number; columns: number; change: boolean } | null
  // Present wherever a worker can run generated code. The person can switch it off.
  generatedCode?: {
    online: boolean
    workers: import('./generatedCode').CodeWorker[]
    seconds: number
    // The bytes of files that a worker can keep. Zero if none can.
    space: number
    // The same for single-cell files, which older workers can’t open.
    cells: number
    enabled: boolean
  } | null
  scatterPilot?: boolean
  pipelineReview?: boolean
  measurement?: boolean
  measurementEnabled?: boolean
  labInvestigations?: boolean
  anndataPilot?: boolean
  visitPilot?: boolean
  models: ResearchModel[]
  searchPolicy?: string
  tools: Tool[]
  name: string
  guest: boolean
  guests: boolean
  signups: boolean
  signInProviders: { id: string; label: string }[]
  signInProvider: string | null
  model: string
  provider: string
  cloud: boolean
  bookmarks: Source[]
  threads: Thread[]
  projects: Project[]
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

const csrf = () =>
  document.cookie
    .split('; ')
    .find((c) => c.startsWith('solvio_csrf='))
    ?.split('=')[1] || ''

export async function request(path: string, method = 'GET', data?: unknown, signal?: AbortSignal) {
  const response = await fetch('/api/' + path, {
    method,
    signal,
    headers: {
      ...(labId !== null ? { 'X-Solvio-Lab': labId } : {}),
      ...(data instanceof FormData
        ? {}
        : {
            'Content-Type':
              data instanceof ArrayBuffer ? 'application/octet-stream' : 'application/json',
          }),
      'X-CSRFToken': csrf(),
    },
    body: data instanceof FormData || data instanceof ArrayBuffer ? data : JSON.stringify(data),
  })
  if (!response.ok && response.status === 404 && labId !== null && path === 'workspace') {
    window.location.replace('/?access=ended')
    throw Error('Lab access ended.')
  }
  if (!response.ok) {
    const failure = await response.json().catch(() => null)
    throw new ApiError(
      failure?.error ||
        (response.status === 403
          ? 'Session changed. Refresh this page.'
          : path === 'nfcore' && response.status === 404
            ? 'This server has no pipeline catalog endpoint. Ask the operator to restart the Solvio server and worker with the updated version.'
            : 'Request failed. Refresh the workspace and try again.'),
      response.status,
    )
  }
  return response
}
export async function api<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  return (await request(path, method, data)).json()
}

// Send one part of a file. Unlike fetch, this reports how much has left the browser.
export function sendPart<T>(
  path: string,
  part: Blob,
  sent: (bytes: number) => void,
  signal: AbortSignal,
) {
  return new Promise<T>((resolve, reject) => {
    const call = new XMLHttpRequest()
    // A connection can go silent without an error.
    let silent = 0
    const watch = () => {
      clearTimeout(silent)
      silent = window.setTimeout(() => call.abort(), 120_000)
    }
    const stop = () => call.abort()
    call.open('PUT', '/api/' + path)
    if (labId !== null) call.setRequestHeader('X-Solvio-Lab', labId)
    call.setRequestHeader('Content-Type', 'application/octet-stream')
    call.setRequestHeader('X-CSRFToken', csrf())
    call.upload.onprogress = (e) => {
      watch()
      sent(e.loaded)
    }
    call.onloadend = () => {
      clearTimeout(silent)
      signal.removeEventListener('abort', stop)
      let answer
      try {
        answer = JSON.parse(call.responseText)
      } catch {
        // A server in front of Solvio, or no answer at all.
      }
      if (call.status === 200 && answer) return resolve(answer)
      reject(
        new ApiError(
          answer?.error ??
            (call.status === 413
              ? 'A server in front of Solvio refuses large requests. Ask your administrator to allow 32 MB.'
              : call.status === 403
                ? 'Your session changed. Refresh this page, then choose the same file to continue.'
                : 'The server did not accept a part of the file.'),
          call.status,
        ),
      )
    }
    signal.addEventListener('abort', stop, { once: true })
    if (signal.aborted) return stop()
    watch()
    call.send(part)
  })
}

export type Accepted = Pick<Turn, 'id' | 'created' | 'provider' | 'model'> & {
  thread: string
  title: string
}
export type Snapshot = Partial<Turn> & { stage: string; delta?: string; revoked?: boolean }

export function download(name: string, content: string | Blob, mime = 'text/plain') {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(
    content instanceof Blob ? content : new Blob([content], { type: mime + ';charset=utf-8' }),
  )
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export function searchLabel(s: Pick<Search, 'kind' | 'service' | 'sort' | 'focus'>) {
  return (
    (s.focus ? s.focus + ' · ' : '') +
    s.kind +
    (s.service && s.service !== s.kind ? ' via ' + s.service : '') +
    (s.sort ? ' · sorted by ' + s.sort : '')
  )
}

export function versionLabel(tool: ToolVersion) {
  return tool.toolId && tool.toolVersion ? ' · ' + tool.toolId + ' v' + tool.toolVersion : ''
}

export function healthLabel(health: Tool['health']) {
  if (!health) return ''
  const when = (text: string) => new Date(text).toLocaleString()
  const status = health.status === 'ok' ? 'passed' : health.status.replaceAll('_', ' ')
  return (
    'Service check ' +
    status +
    ' · ' +
    when(health.checkedAt) +
    ' · ' +
    health.elapsedMs +
    ' ms' +
    (health.status !== 'ok' && health.lastSuccess
      ? ' · Last passed ' + when(health.lastSuccess)
      : '')
  )
}

export function transferLabel(p: SearchPolicy) {
  if (!p.destination || !p.requestLimit || !p.limit) return ''
  const records = p.limit === 1 ? '1 record' : p.limit + ' records'
  const requests = p.requestLimit === 1 ? '1 request' : p.requestLimit + ' requests'
  const sent =
    p.transfer === 'first term'
      ? 'First term'
      : p.transfer === 'core project number'
        ? 'Core project number'
        : p.transfer === 'PubMed IDs'
          ? 'PubMed IDs'
          : 'Query'
  return (
    sent +
    (p.identifiers ? ' and ' + p.identifiers : '') +
    ' to ' +
    p.destination +
    ' · Up to ' +
    (p.candidateLimit ? p.candidateLimit + ' candidates for topic searches, ' + records + ' retained' : records) +
    ' and ' +
    requests +
    ' per attempt' +
    (p.transientRetries ? ' (includes one retry on the same service)' : '')
  )
}

export function searchPolicyLabel(p: SearchPolicy) {
  const transfer = transferLabel(p)
  if (!transfer) return ''
  return (
    transfer + (p.timeoutSeconds ? ' · ' + p.timeoutSeconds + ' s timeout' : '') + versionLabel(p)
  )
}

export function screenLabel(screen: PublicationScreen) {
  return [
    screen.priority && 'Prioritize “' + screen.priority + '”',
    screen.flag && 'Flag “' + screen.flag + '”',
  ]
    .filter(Boolean)
    .join(' · ')
}

export function requestLabel(
  s: Pick<Search, 'destination' | 'requests' | 'elapsedMs' | 'retries' | 'resumedRecords'> &
    ToolVersion,
) {
  if (!s.destination || s.requests === undefined) return ''
  if (!s.requests) return 'No request sent' + versionLabel(s)
  return (
    s.requests +
    (s.requests === 1 ? ' request to ' : ' requests to ') +
    s.destination +
    (s.retries ? ' · Retried once' : '') +
    (s.resumedRecords !== undefined
      ? ' · Resumed from ' +
        (s.resumedRecords ? s.resumedRecords.toLocaleString() + ' saved records' : 'saved PMIDs') +
        ' · In-flight requests may be unrecorded'
      : '') +
    (s.elapsedMs !== undefined ? ' · ' + (s.elapsedMs / 1000).toFixed(2) + ' s' : '') +
    versionLabel(s)
  )
}

export function recoveryLabel(plan: Turn['plan']) {
  if (!plan?.recovered || !plan.retained) return ''
  if (!plan.retained.length) return 'Resumed from the saved search plan after an interruption.'
  return (
    'Resumed after an interruption. Reused saved responses from ' + plan.retained.join(', ') + '.'
  )
}

export function exportChat(title: string, turns: Turn[]) {
  download('solvio-research.md', chatMarkdown(title, turns))
}

export const coverageLabel = { answered: 'Addressed', partial: 'Partial', open: 'Open' }

// The original interpretation may already carry the citation that chat links below.
export function interpretationText({ text, source }: { text: string; source: number }) {
  return text.replace(/\s*\[(\d+)\]/g, (marker, id) => Number(id) === source ? '' : marker).trim()
}

export function checkedAnswer(t: Turn) {
  const draft = cohortDraft(t)
  if (draft) return [
    'Results', ...draft.results, 'Discussion', draft.discussion,
    ...draft.pathways.map(p => [
      p.name + ' · ' + p.text,
      ...p.refs.map(n => '[' + n + ']'),
      ...(p.geneRefs?.length ? ['Gene or marker context', ...p.geneRefs.map(n => '[' + n + ']')] : []),
      ...(p.revision ? ['\nTargeted follow-up · ' + p.revision] : []),
      ...(p.comparison ? ['\n' + p.comparison] : []),
      ...(p.contrasts ?? []).map(c => '\n[' + c.ref + '] Check reference groups · Opposing wording in one article. For inspection only.' +
        c.quotes.map(q => '\n“' + q + '”').join('')),
      ...(p.tableRows?.length ? ['\nPublished table rows · Machine transcriptions for inspection. Values are unpooled.'] : []),
      ...(p.tableRows ?? []).map(r => '\n[' + r.ref + '] ' + [r.pmcid, r.table + ' row ' + r.row, r.caption, r.group, r.geneSet, 'NES ' + r.score, 'FDR ' + r.fdr].filter(Boolean).join(' · ')),
      ...(p.interpretation ? ['\nReported estimates · ' + p.interpretation] : []),
      ...(p.estimates ?? []).map(e => '\n[' + e.ref + '] ' + e.label + '\n“' + e.quote + '”'),
      ...(p.methods ?? []).map(r => '\n[' + r.ref + '] Population and design wording · ' +
        (r.population.join(', ') || 'Population unclear') + ' · ' + (r.design.join(', ') || 'Design unclear') +
        r.quotes.map(q => '\n“' + q + '”').join('')),
    ].join(' ')),
    ...draft.findings.map(f => f.claim+' '+f.refs.map(n=>'['+n+']').join(' ')),
    draft.limits,
  ].join('\n\n')
  if (!t.plan.conclusionVersion) return t.answer
  const lead = t.checkedConclusion
  return [
    'Conclusions from checked findings',
    ...(lead?.interpretation ? [
      'Statistical interpretation', `${interpretationText(lead.interpretation)} [${lead.interpretation.source}]`,
      ...(lead.interpretation.context?.length ? ['Study context', ...lead.interpretation.context] : []),
      'Reported findings',
    ] : []),
    ...(lead?.items.map(item => `- ${item.text} [${item.source}] ${item.note}`.trim()) ??
      ['No conclusion passed the direct evidence checks.']),
    ...(lead?.limitation ? [lead.limitation] : []),
    ...(lead?.partial ? ['These findings alone leave the full answer unresolved.'] : []),
    '', 'Full answer for review', t.answer,
  ].join('\n')
}

export function chatMarkdown(title: string, turns: Turn[]) {
  const content = turns
    .map((t) =>
      [
        '## ' + t.question,
        ...(t.plan.pictures ?? []).map((p) => `Picture · ${p.name} v${p.number} · SHA-256 ${p.sha256}`),
        claimOrigin(t, turns),
        t.plan.cohortEvidence
          ? [
              'Verified comparison SHA-256 ' + t.plan.cohortEvidence.digest,
              (t.plan.cohortEvidence.data.synthetic ? 'Synthetic example · ' : '') +
                'Reference group ' +
                t.plan.cohortEvidence.data.reference +
                ' in comparison order',
              ...(t.plan.cohortEvidence.passages ?? []).map(
                (p) => 'PubMed [' + p.record + '] · abstract passage ' + p.passage,
              ),
            ].join('\n\n')
          : '',
        t.plan.bibliography?.screen
          ? 'Title and abstract screening · ' + screenLabel(t.plan.bibliography.screen)
          : '',
        t.plan.screeningReview
          ? [
              ...screeningHistory(t.plan.screeningReview),
              ...assessmentLines(t.plan.screeningReview.cohortReviews).map(
                (line) => 'Project assessment · ' + line,
              ),
              screeningScope(t.plan.screeningReview, t.plan.studyTable),
              ...flowLines(
                screeningFlow(
                  t.plan.screeningReview,
                  t.plan.screeningReview.pmids.length,
                  t.plan.studyTable,
                ),
              ).map((line) => '- ' + line),
            ].join('\n\n')
          : '',
        t.plan.pipelineReview
          ? t.plan.pipelineReview.action === 'compareVisits'
            ? visitComparisonSummary(t.plan.pipelineReview.rows) +
              '\n\nComparison SHA-256 ' +
              t.plan.pipelineReview.digest
            : t.plan.pipelineReview.action === 'compareMeans'
              ? comparisonSummary(t.plan.pipelineReview.rows) +
                '\n\nComparison SHA-256 ' +
                t.plan.pipelineReview.digest
              : t.plan.pipelineReview.action === 'measure' &&
                  t.plan.pipelineReview.spec.paired?.longitudinal
                ? coverageSummary(
                    t.plan.pipelineReview.spec.paired.longitudinal,
                    t.plan.pipelineReview.spec.unit,
                  )
                : t.plan.pipelineReview.action === 'runMean'
                  ? 'Project measurement · ' +
                    t.status +
                    ' · ' +
                    t.plan.pipelineReview.digest +
                    (t.plan.pipelineReview.result
                      ? '\n\n' +
                        measurementSummary(t.plan.pipelineReview.spec, t.plan.pipelineReview.result)
                      : '')
                  : t.plan.pipelineReview.action === 'launch'
                    ? 'Synthetic Nextflow run · ' +
                      t.status +
                      ' · SHA-256 ' +
                      t.plan.pipelineReview.digest +
                      (t.plan.pipelineReview.result
                        ? '\n\n' + pipelineSummary(t.plan.pipelineReview.result)
                        : '')
                    : t.plan.pipelineReview.action === 'execute'
                      ? 'Synthetic differentialabundance run · ' +
                        t.status +
                        ' · Proposal SHA-256 ' +
                        t.plan.pipelineReview.digest +
                        (t.plan.pipelineReview.recordDigest
                          ? ' · Run record SHA-256 ' + t.plan.pipelineReview.recordDigest
                          : '')
                      : t.plan.pipelineReview.action === 'readiness'
                        ? 'Runner readiness · ' +
                          (t.plan.pipelineReview.readiness?.status ?? t.status) +
                          ' · No job submitted · Proposal SHA-256 ' +
                          t.plan.pipelineReview.digest
                        : 'Workflow plan · ' +
                          t.plan.pipelineReview.action +
                          ' · Review only · No job submitted · SHA-256 ' +
                          t.plan.pipelineReview.digest
          : t.plan.savedAnalysis
            ? t.plan.recoveredRef
              ? 'Project figure linked · No model call'
              : t.attachment?.run?.settings.kind === 'adjustedCohorts' || t.attachment?.run?.planning || t.attachment?.objectivePlanner || (t.attachment?.run?.settings.kind === 'workflowComparison' && t.attachment.run.settings.plan.investigation)
                ? 'Model-assisted plan · Local calculation'
                : 'Saved analysis snapshot · No model call'
            : '',
        t.plan.replayOf ? 'Revision of saved result ' + t.plan.replayOf : '',
        t.attachment?.pipelineResult
          ? 'Synthetic nf-core/differentialabundance · ' +
            t.attachment.pipelineResult.comparison +
            ' · Verification record SHA-256 ' +
            t.attachment.pipelineResult.digest
          : '',
        t.plan.analysisRef ? 'Follow-up on saved result ' + t.plan.analysisRef : '',
        t.plan.brief
          ? 'Reviewed brief · ' + t.plan.brief.basis.length + ' turns (contents omitted)'
          : '',
        t.plan.fresh ? 'Earlier context cleared' : '',
        t.plan.reviewOf
          ? 'Saved evidence from answer ' +
            (turns.findIndex((x) => x.id === t.plan.reviewOf) + 1) +
            ' · No new search or synthesis'
          : '',
        t.created +
          ' · ' +
          t.provider +
          ' / ' +
          t.model +
          ' · ' +
          (t.plan.reviewOf ? 'Citation recheck' : t.mode) +
          ' · ' +
          t.status,
        'Model route ' + t.route + ' · Reasoning ' + t.reasoning,
        t.reviewer
          ? 'Citation reviewer · ' +
            t.reviewer.provider +
            ' / ' +
            t.reviewer.model +
            ' · ' +
            t.reviewer.route +
            ' · Reasoning ' +
            t.reviewer.reasoning
          : '',
        t.attachment ? 'Attached context: ' + t.attachment.name + ' (contents omitted)' : '',
        ...Object.keys(t.project_context || {}).map(
          (key) => 'Included project ' + key + ' (contents omitted)',
        ),
        checkedAnswer(t),
        ...passageExport(t),
        t.notice,
        ...(t.plan.corrections ?? []).map((c) =>
          ['Correction check [' + c.source + '] · Impact unresolved', c.notice && 'PMID ' + c.notice,
            c.status, c.doi && 'DOI ' + c.doi, c.archive, c.title, c.excerpt].filter(Boolean).join(' · ')),
        t.plan.studyFindings?.recovery
          ? (t.plan.studyFindings.recovery.comparison ? 'Comparison retry' : 'Primary paper retry') + ' · ' + t.plan.studyFindings.recovery.recovered.length + ' of ' +
            t.plan.studyFindings.recovery.attempted.length + ' papers yielded result passages.'
          : '',
        ...(t.plan.comparisonScope?.priorEditions ?? []).map(pair =>
          'Previous round · PMID ' + pair.earlier + ' updated by PMID ' + pair.current + ' · Same review series.'),
        ...(t.plan.editionHistory ?? []).flatMap(pair => [
          '### Review history',
          'These editions belong to the same review. The historical excerpt is excluded from synthesis.',
          ...pair.sources.map((n, i) =>
            '> ' + (i ? 'Update' : 'Historical') + ' [' + n + '] · ' + pair.excerpts[i]),
        ]),
        t.plan.studyFindings ? '### Study findings before synthesis' : '',
        t.plan.studyFindings?.omitted ? 'Only the original excerpts fit in the synthesis context.' : '',
        ...(t.plan.studyFindings?.reportLinks ?? []).map(pair =>
          pair.kind === 'correction'
            ? 'Matching trial label · [' + pair.sources[0] + '] and [' + pair.sources[1] + '] · Earlier report held for correction review.'
            : pair.kind === 'update'
            ? 'PubMed update · [' + pair.sources[0] + '] → [' + pair.sources[1] + '] · Earlier findings withheld.'
            : 'Shared registration ' + pair.registration + ' · ' + pair.sources.map(n => '[' + n + ']').join(', ') + ' · Check for overlap.'),
        ...(t.plan.studyFindings?.papers ?? []).flatMap((paper) => [
          'Publication [' + paper.source + ']',
          paper.context ? '> Study context · ' + paper.context : '',
          ...paper.results.map((text, i) =>
            (i >= (paper.recoveredFrom ?? paper.results.length) ? '> Result from rereading · ' : '> Result · ') +
            (paper.scopeLabels?.[i] ? paper.scopeLabels[i] + ' · ' : '') + text),
          paper.results.length ? '' : 'No result passage selected.',
          paper.limitation ? '> Limitation · ' + paper.limitation : '',
          ...(paper.interpretationChecks ?? []).flatMap((check) => [
            'Interpretation check · ' + check.prompt,
            '> ' + check.text,
          ]),
        ]),
        ...(t.plan.studyFindings?.skipped ?? []).map((n) => 'Extraction unavailable [' + n + ']'),
        ...(t.plan.studyFindings?.sectionCandidates ?? []).map(({ source, text }) =>
          '> Automatic Results section match for review [' + source + '] · ' + text,
        ),
        ...(t.plan.revision?.status === 'applied' ? [
          t.plan.revision.preserved ? '### Interpretation confirmed' : '### Revised after verification',
          'Citations and conclusion checked by ' + t.reviewer?.model + '.',
          ...(t.plan.revision.comparison ? [
            'Checked ' + t.plan.revision.comparison.measure + ' estimates', t.plan.revision.comparison.summary, t.plan.revision.comparison.limits,
            ...t.plan.revision.comparison.items.flatMap(item => [
              '- [' + item.source + '] ' + item.point + ' (' + (item.level ?? '95') + '% CI ' + item.low + ' to ' + item.high + ')',
              ...(item.range ? ['  The reported interval covers ratios ' + item.range + '.'] : []),
              '  > ' + item.text, ...(item.context ? ['  > ' + item.context] : []),
            ]),
          ] : []),
          ...t.plan.revision.recovered.map((p) => 'Recovered passage [' + p.source + '] · ' + p.text),
        ] : t.plan.revision ? ['The proposed revision could not be verified. Review the original answer.'] : []),
        ...(t.plan.conclusionAudit?.status === 'checked' ? [
          t.plan.revision?.status === 'applied' || t.plan.conclusionAudit.claims ? '### Whole-answer check by the citation reviewer' : '### Whole-answer check by the answer model',
          ...(t.plan.conclusionAudit.requests ?? []).map(item =>
            '- ' + coverageLabel[item.status] + ' · ' + item.text.replace(/\s+/g, ' ') +
            (item.claims.length ? ' · ' + item.claims.map(n => n ? 'Claim ' + n : 'Checked comparison').join(', ') : '')),
          ...(t.plan.conclusionAudit.claims ?? []).flatMap((item, index) => [
            '- Claim ' + (index + 1) + ' · ' + item.text,
            ...(item.focus ? ['  ' + item.focus] : !item.supporting.length ? ['  No direct support selected.'] : []),
            ...item.supporting.map(p => '  > Supporting [' + p.source + '] · ' + p.text),
            ...item.opposing.map(p => '  > Potential contradiction [' + p.source + '] · ' + p.text),
          ]),
          t.plan.conclusionAudit.issues.join(' · ') || 'No additional gaps flagged.',
          ...Object.entries(t.plan.conclusionAudit.checks).map(([key, verdict]) => '- ' + key + ' · ' + verdict),
          ...t.plan.conclusionAudit.recovered.map((item) =>
            '> Additional result to review [' + item.source + '] · ' + item.text),
        ] : t.plan.conclusionAudit ? ['Whole-answer check unavailable.'] : []),
        t.plan.secondReading ? '### Second reading' : '',
        t.plan.secondReading?.summary ?? '',
        t.plan.secondReading?.concern ?? '',
        ...(t.plan.secondReading?.passages ?? []).map((item) =>
          '> [' + item.source + '] ' + (item.additional ? 'Additional result · ' : '') + item.text.replace(/[\r\n]+/g, ' ')),
        t.plan.scatterCode
          ? '### Original Python draft\n\n```python\n' + t.plan.scatterCode + '\n```'
          : '',
        screeningMarkdown(t.plan.screening, t.plan.suggestions),
        studyMarkdown(t.plan.studyTable),
        recoveryLabel(t.plan),
        t.usage?.length ? '### Model usage (estimated USD)' : '',
        ...(t.usage || []).map((call) => '- ' + turnCallLabel(call, !!t.plan.inventoryReview)),
        t.claimAudit ? auditMarkdown(t.claimAudit) : '',
        t.review.length ? '### Model-assisted citation review' : '',
        ...t.review.map(claimMarkdown),
        ...(t.plan.orchestrated && !t.plan.discovery
          ? [
              'Auto investigation · Completed options in order · ' +
                (t.plan.searchOrder?.slice(0, t.plan.finished?.length ?? 0).join(' → ') || 'None'),
            ]
          : []),
        ...investigationLog(t.plan),
        ...(t.plan.evidenceChecks ?? []).map(
          (c) =>
            'Comparison to check · ' +
            c.reason +
            '\n\n' +
            c.passages.map((s, i) => '> [' + (i ? c.right : c.left) + '] ' + s).join('\n\n'),
        ),
        trialMarkdown(t),
        fundingMethods(t),
        t.plan && revisionLabel(t.plan),
        t.plan.projectLink?.projects
          ? projectMethods(t)
          : t.plan.projectLink
            ? 'NIH RePORTER application ' +
              t.plan.projectLink.applicationId +
              ' · Core project ' +
              t.plan.projectLink.coreProject +
              '. Publication links can span multiple awards and years.'
            : '',
        t.plan.paperTrial
          ? 'Saved PMID ' +
            t.plan.paperTrial.pmid +
            ' · original source ' +
            t.plan.paperTrial.source +
            (t.plan.paperTrial.projects
              ? ' · Linked projects ' +
                t.plan.paperTrial.projects.map((p) => p.coreProject).join(', ') +
                '. This does not establish trial funding.'
              : '') +
            (t.plan.paperTrial.coreProject
              ? ' · NIH RePORTER application ' +
                t.plan.paperTrial.applicationId +
                ' · Core project ' +
                t.plan.paperTrial.coreProject +
                '. The publication link and trial mention do not establish trial funding.'
              : '') +
            ' Publication metadata was not refreshed.'
          : '',
        t.plan?.registration
          ? 'Trial ID ' +
            t.plan.registration.id +
            ' mentioned in ' +
            t.plan.registration.citations.map((n) => '[' + n + ']').join(' ') +
            (t.plan.registration.otherIds ? '. Other trial IDs appeared in the results.' : '.') +
            ' Verify the study match independently.'
          : '',
        t.plan?.queries?.length
          ? '### Proposed searches · ' +
            (t.plan.checkpoint === 'approved'
              ? 'approved'
              : t.plan.projectLink?.pmids
                ? 'project lookup approved, abstract lookup unapproved'
                : t.plan.registration
                  ? 'papers approved, registry lookup unapproved'
                  : t.plan.decision?.action === 'search'
                    ? 'papers approved, follow-up unapproved'
                    : 'unapproved')
          : '',
        t.plan?.reviewTools?.length ? 'Review required for ' + t.plan.reviewTools.join(', ') : '',
        ...(t.plan?.queries || []).map(
          (q) =>
            '- ' +
            searchLabel(q) +
            (searchPolicyLabel(q) ? ' · ' + searchPolicyLabel(q) : '') +
            ' — ' +
            q.query +
            (q.retry
              ? ' (if ' + (q.retryAtMost ? q.retryAtMost + ' or fewer' : 'no') + ' matches, ' + q.retry + ')'
              : ''),
        ),
        t.searches.length ? (t.plan.reviewOf ? '### Original searches' : '### Searches') : '',
        ...t.searches.map(
          (s) =>
            '- ' +
            s.time +
            ' · ' +
            searchLabel(s) +
            (s.topicScreen ? ' · ' + s.topicScreen.length + ' abstracts ranked by topic word overlap' : '') +
            (s.expandedWithout ? ' · Broader search without “' + s.expandedWithout + '”' : '') +
            (s.partialTextMatches?.length
              ? ' · Partial word overlap in ' + s.partialTextMatches.map((n) => '[' + n + ']').join(' ')
              : '') +
            (requestLabel(s) ? ' · ' + requestLabel(s) : '') +
            ' · ' +
            s.query +
            ' · ' +
            (s.count === null
              ? s.error || 'unavailable'
              : s.bibliography?.countOnly
                ? s.count + ' matches (count only)'
                : s.kept +
                  ' retained from ' +
                  s.count +
                  (s.kind === 'Web search' ? ' listings (limit ' : ' hits (limit ') +
                  s.limit +
                  ')') +
            exclusionText(s) +
            (s.linkedPmids?.length ? ' · Linked PMIDs ' + s.linkedPmids.join(', ') : '') +
            (s.citations?.length ? ' · records ' + s.citations.map((n) => `[${n}]`).join(' ') : ''),
        ),
        t.sources.length
          ? t.plan.screeningReview
            ? '### Saved screening records'
            : '### Retrieved records'
          : '',
        ...t.sources.map(
          (s, i) =>
            '[' +
            (i + 1) +
            '] ' +
            (s.kind === 'Web search' ? 'Unverified web snippet' : s.kind) +
            ' · ' +
            s.title +
            ' · ' +
            s.authors +
            ' · ' +
            s.detail +
            ' · ' +
            s.key +
            (s.service ? ' · Retrieved via ' + s.service : '') +
            ' · ' +
            s.url +
            (alertText(s) ? '\n\nPublication alert · ' + alertText(s) : '') +
            '\n\n' +
            s.excerpt,
        ),
      ]
        .filter(Boolean)
        .join('\n\n'),
    )
    .join('\n\n---\n\n')
  return '# ' + title + '\n\n' + content
}
