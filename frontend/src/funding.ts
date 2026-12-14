import type { Source, Search, Portfolio } from './api'
import { csvCell } from './csv.ts'

export function awards(sources: Source[]) {
  return sources.flatMap((source, index) =>
    source.kind === 'NIH RePORTER' && source.award
      ? [{ number: index + 1, source, award: source.award }]
      : [],
  )
}

export function fundingCsv(rows: ReturnType<typeof awards>) {
  const header = [
    'Citation',
    'Application ID',
    'Project number',
    'Core project number',
    'Subproject',
    'Title',
    'Fiscal year',
    'Award amount (USD)',
    'Notice date',
    'Recipient',
    'Contact PI',
    'Administering agency',
    'Reported funders',
    'Source URL',
  ]
  const values = rows.map(({ number, source, award: a }) => [
    number,
    a.applicationId,
    a.projectNumber,
    a.coreProject ?? '',
    a.subproject ? 'Yes' : 'No',
    source.title,
    a.fiscalYear,
    a.amountUsd,
    a.noticeDate,
    a.institution,
    a.contactPi,
    a.administrator,
    a.funders.join(' | '),
    source.url,
  ])
  return [header, ...values].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export function linkedCounts(searches: Search[], retained: number) {
  const ids = searches[0]?.linkedPmids?.length
  if (ids === undefined) return 'Project lookup unavailable'
  const links = ids + (ids === 1 ? ' linked ID' : ' linked IDs')
  if (searches.length === 1) return links
  if (searches[1].error) return links + ' · Abstract lookup unavailable'
  return links + ' · ' + retained + (retained === 1 ? ' abstract' : ' abstracts')
}

export function portfolioCsv(portfolio: Portfolio) {
  const header = [
    'Recipient',
    'Application ID',
    'Core project',
    'Project number',
    'Activity',
    'Title',
    'Contact PI',
    'FY',
    'Award USD',
    'Project start',
    'Project end',
    'Source',
  ]
  const rows = portfolio.rows.map((r) => [
    portfolio.recipient,
    r.id,
    r.core,
    r.number,
    r.activity,
    r.title,
    r.pi,
    r.year,
    r.amount,
    r.start,
    r.end,
    'https://reporter.nih.gov/project-details/' + r.id,
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
