export type CallUsage = {
  stage:
    | 'planning'
    | 'followup'
    | 'followup2'
    | 'answer'
    | 'review'
    | 'terms'
    | 'analysis'
    | 'extraction'
    | 'extraction2'
    | 'extraction3'
    | `screen${1 | 2 | 3}_${1 | 2 | 3}`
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
  review: 'Citation review',
  terms: 'Related terms',
  extraction: 'Evidence extraction',
  extraction2: 'Evidence extraction · batch 2',
  extraction3: 'Evidence extraction · batch 3',
  analysis: 'Analysis planning',
  screen1_1: 'Search 1 · Abstract screening batch 1',
  screen1_2: 'Search 1 · Abstract screening batch 2',
  screen1_3: 'Search 1 · Abstract screening batch 3',
  screen2_1: 'Search 2 · Abstract screening batch 1',
  screen2_2: 'Search 2 · Abstract screening batch 2',
  screen2_3: 'Search 2 · Abstract screening batch 3',
  screen3_1: 'Search 3 · Abstract screening batch 1',
  screen3_2: 'Search 3 · Abstract screening batch 2',
  screen3_3: 'Search 3 · Abstract screening batch 3',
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
  return [
    inventory && call.stage === 'planning' ? 'Abstract screening' : labels[call.stage],
    tokenCounts(call),
    estimatedCost(call.usd),
  ].join(' · ')
}
