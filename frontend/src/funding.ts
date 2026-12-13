import type { Source } from './api'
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
