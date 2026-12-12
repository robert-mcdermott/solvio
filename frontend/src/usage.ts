export type CallUsage = {
  stage: 'planning' | 'answer' | 'review' | 'terms'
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
  answer: 'Answer',
  review: 'Citation review',
  terms: 'Related terms',
}

export function estimatedCost(usd: string | null) {
  if (usd === null) return 'Cost unavailable'
  const amount = Number(usd)
  if (amount > 0 && amount < 0.000001) return 'Est. < $0.000001'
  return (
    'Est. ' +
    amount.toLocaleString('en-US', {
      style: 'currency',
      currency: 'USD',
      maximumFractionDigits: 6,
    })
  )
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
  return [labels[call.stage], tokenCounts(call), estimatedCost(call.usd)].join(' · ')
}
