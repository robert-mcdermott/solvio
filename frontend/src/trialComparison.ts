import type { Source, Turn } from './api'

export type TrialEndpoint = { measure: string; timeFrame: string }
export type TrialPaper = {
  number: number
  passages: string[]
  primary: number | null
  window: number | null
}
export const studyLabels = {
  uncertain: 'Study match uncertain',
  same: 'Same study',
  different: 'Different study',
}
export const verdictLabels = {
  unclear: 'Unclear',
  consistent: 'Consistent',
  different: 'Different',
}
export type Verdict = keyof typeof verdictLabels
export type TrialReview = {
  paper: number
  endpoint: number
  revision: number
  created: string
  study: keyof typeof studyLabels
  measure: Verdict
  timing: Verdict
  primary: number | null
  window: number | null
  rationale: string
}
export type TrialEvidence = {
  version: string
  registry: number
  papers: TrialPaper[]
  reviews: TrialReview[]
}

export function forPair(data: TrialEvidence, paper: number, endpoint: number) {
  return data.reviews.filter((r) => r.paper === paper && r.endpoint === endpoint)
}

export function addReview(data: TrialEvidence, review: TrialReview): TrialEvidence {
  const rest = data.reviews.filter(
    (r) => r.paper !== review.paper || r.endpoint !== review.endpoint,
  )
  const past = forPair(data, review.paper, review.endpoint).filter(
    (r) => r.revision < review.revision,
  )
  return { ...data, reviews: [review, ...past.slice(0, 4), ...rest] }
}

export function passage(paper: TrialPaper, index: number | null) {
  return index ? paper.passages[index - 1] : ''
}

export function summary(review: TrialReview) {
  return [
    studyLabels[review.study],
    'Outcome · ' + verdictLabels[review.measure],
    'Timing · ' + verdictLabels[review.timing],
  ].join(' / ')
}

// Only shorten a repeated quote when one explicit assessment visit is visible.
export function singleVisit(text: string) {
  if (
    /\b(?:median|follow[ -]?up|followed|observation period|through|until|between|within|up to)\b|\b(?:week|month|day)s?\s+\d+\s*(?:[-–—/.,]|and|or|to)\s*\d/i.test(
      text,
    )
  )
    return null
  const labels = [
    ...text.matchAll(
      /\b(week|month|day)s?\s+([1-9]\d{0,2})\b|\b\d+(?:\.\d+)?[ -](?:hours?|days?|weeks?|months?|years?)\b/gi,
    ),
  ]
  if (labels.length !== 1 || !labels[0][1]) return null
  const [label, unit, number] = labels[0]
  if (!new RegExp('\\bat\\s+' + label + '\\b', 'i').test(text)) return null
  return { label, unit: unit.toLowerCase(), number }
}

export function timingPrompt(text: string, registered: string) {
  if (!text || !registered) return ''
  if (/\b(?:median|follow[ -]?up|followed|observation period)\b/i.test(text))
    return 'Check whether the reported follow-up and the registered assessment window describe the same interval.'
  const visit = singleVisit(text)
  const target = registered.trim().match(/^(?:at )?(week|month|day)\s+([1-9]\d{0,2})\.?$/i)
  if (
    !/\bprimary\b/i.test(text) ||
    !visit ||
    !target ||
    visit.unit !== target[1].toLowerCase() ||
    visit.number === target[2]
  )
    return ''
  return 'Visit labels differ. Check the outcome and the starting point for each time frame.'
}

function quote(label: string, value: string, source: number) {
  return value
    ? label + ' [' + source + ']\n\n    ' + value.replace(/\s+/g, ' ').trim()
    : label + ' · Not selected or unavailable'
}

export function trialMarkdown(turn: Pick<Turn, 'trialComparison' | 'sources'>) {
  const data = turn.trialComparison
  if (!data) return ''
  const registry: Source = turn.sources[data.registry - 1]
  const lines = [
    '### Registered and published outcomes',
    registry.key +
      ' [' +
      data.registry +
      '] · Saved registry record. Verify the study match and registration history.',
  ]
  if (!registry.primaryOutcomes?.length)
    lines.push(quote('Registry excerpt', registry.excerpt, data.registry))
  else
    registry.primaryOutcomes.forEach((row, i) => {
      lines.push(
        quote('Registered primary outcome ' + (i + 1), row.measure, data.registry),
        quote('Registered time frame', row.timeFrame, data.registry),
      )
    })
  if ((registry.primaryOutcomeCount ?? 0) > 4)
    lines.push('Only the first four registered primary outcomes were retained.')
  for (const paper of data.papers) {
    lines.push('#### ' + turn.sources[paper.number - 1].key + ' [' + paper.number + ']')
    const latest = data.reviews.filter(
      (r) => r.paper === paper.number && forPair(data, r.paper, r.endpoint)[0] === r,
    )
    if (!latest.length)
      lines.push(
        'Suggested passages · Study match unreviewed',
        quote('Outcome', passage(paper, paper.primary), paper.number),
        quote('Timing', passage(paper, paper.window), paper.number),
      )
    for (const review of latest) {
      lines.push(
        'Researcher assessment · ' +
          (registry.primaryOutcomes?.length ? 'Primary outcome ' + review.endpoint + ' · ' : '') +
          'Revision ' +
          review.revision +
          ' · ' +
          review.created,
        summary(review),
        quote('Selected outcome', passage(paper, review.primary), paper.number),
        quote('Selected timing', passage(paper, review.window), paper.number),
      )
    }
  }
  return lines.join('\n\n')
}
