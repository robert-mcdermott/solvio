import { csvCell } from './csv.ts'

export type WatchCheck = {
  status: 'checked' | 'partial' | 'empty' | 'failed' | 'paused' | 'unknown'
  time: string
  from?: string
  through?: string
  query?: string
  count?: number | null
  kept?: number
  checked?: number
  pages?: number
  limit?: number
  catchingUp?: boolean
  requests?: number
  retries?: number
  error?: string
  failure?: string
  added?: number
  excludedPublications?: number
}

export function watchCsv(checks: WatchCheck[]) {
  const columns: [Exclude<keyof WatchCheck, 'catchingUp'>, string][] = [
    ['time', 'Check time UTC'],
    ['from', 'Record creation from UTC'],
    ['through', 'Record creation through UTC'],
    ['status', 'Outcome'],
    ['count', 'Matches'],
    ['checked', 'Checked'],
    ['kept', 'Retained'],
    ['added', 'New to digest'],
    ['excludedPublications', 'Publication exclusions'],
    ['limit', 'Result limit'],
    ['pages', 'Batches'],
    ['requests', 'HTTP requests'],
    ['retries', 'Retries'],
    ['failure', 'Failure code'],
    ['error', 'Error'],
    ['query', 'PubMed query'],
  ]
  const header = columns.map(([, name]) => name)
  const values = checks.map((check) => columns.map(([key]) => check[key] ?? null))
  return [header, ...values].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
