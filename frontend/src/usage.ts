export type CallUsage = {
  stage:
    | 'planning'
    | 'followup'
    | 'followup2'
    | 'answer'
    | 'answerRetry'
    | 'review'
    | 'reviewRetry'
    | 'findings'
    | 'primary'
    | 'coverage'
    | 'gapSearch'
    | 'conclusion'
    | 'answerCheck'
    | 'revision'
    | 'revisionReview'
    | 'revisionCheck'
    | 'terms'
    | 'analysis'
    | 'extraction'
    | 'extraction2'
    | 'extraction3'
    | 'screenEstimates'
    | `screen${1 | 2 | 3}_${1 | 2 | 3 | 4 | 5 | 6 | 7}`
    | `code${number}`
    | `codeCheck${number}`
  input: number | null
  output: number | null
  usd: string | null
}

export type ModelUsage = {
  route: string
  provider: string
  model: string
  calls: number
  measured: number
  priced: number
  input: number | null
  output: number | null
  estimatedUsd: string | null
}

const labels = {
  planning: 'Search planning',
  followup: 'Follow-up planning',
  followup2: 'Evidence reassessment',
  answer: 'Answer',
  answerRetry: 'Answer retry',
  review: 'Citation review',
  reviewRetry: 'Citation review retry',
  findings: 'Study findings',
  primary: 'Study findings retry',
  coverage: 'Answer coverage',
  gapSearch: 'Evidence gap check',
  conclusion: 'Second reading',
  answerCheck: 'Whole-answer check',
  revision: 'Evidence revision',
  revisionReview: 'Revised citations',
  revisionCheck: 'Revised conclusion',
  terms: 'Related terms',
  extraction: 'Evidence extraction',
  extraction2: 'Evidence extraction · batch 2',
  extraction3: 'Evidence extraction · batch 3',
  screenEstimates: 'Statistical evidence extraction',
  analysis: 'Analysis planning',
  datasets: 'Checking which studies fit',
  datasetsAgain: 'Checking which studies fit · Second try',
  datasetGroups: 'Choosing the samples of a study',
  datasetGroupsCheck: 'Choosing the samples of a study · Second look',
  datasetGroupsAgain: 'Choosing the samples of a study · Third look',
}

export function estimatedCost(usdAmount: string | null) {
  if (usdAmount === null) return 'Cost unavailable'
  const amount = Number(usdAmount)
  if (amount > 0 && amount < 0.000001) return 'Est. < $0.000001'
  return 'Est. ' + usd(usdAmount)
}

export function usd(value: string) {
  return Number(value).toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 6,
  })
}

export function tokenCounts(row: Pick<CallUsage, 'input' | 'output'>) {
  if (row.input === null && row.output === null) return 'Tokens unavailable'
  return (
    (row.input?.toLocaleString() ?? '—') +
    ' input · ' +
    (row.output?.toLocaleString() ?? '—') +
    ' output tokens'
  )
}

export function callLabel(call: CallUsage) {
  return turnCallLabel(call, false)
}

export function turnCallLabel(call: CallUsage, inventory: boolean) {
  const stage = call.stage
  const label = stage in labels
    ? labels[stage as keyof typeof labels]
    : stage
        .replace(/^screen([1-3])_([1-6])$/, 'Search $1 · Abstract screening batch $2')
        .replace(/^screen([1-3])_7$/, 'Search $1 · Recover missing assessments')
        .replace(/^code\d+$/, 'Writing and checking code')
        .replace(/^codeCheck\d+$/, 'Writing a second program')
        .replace(/^read(\d+)$/, 'Reading paper $1')
        .replace(/^read(\d+)again$/, 'Reading paper $1 · Second try')
        .replace(/^read(\d+)more$/, 'Reading paper $1 · More sections')
        .replace(/^table(\d+)$/, 'Comparing paper $1')
        .replace(/^table(\d+)n(\d+)$/, 'Comparing paper $1 · Call $2')
        .replace(/^tableColumns$/, 'Choosing the columns')
  return [
    inventory && stage === 'planning' ? 'Abstract screening' : label,
    tokenCounts(call),
    estimatedCost(call.usd),
  ].join(' · ')
}
