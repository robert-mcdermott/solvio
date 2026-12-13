import { readDataset } from './dataset.ts'

export type PublicTable = {
  id: string
  title: string
  url: string
  reference: string
  license: string
  attribution: string
  rows: number
  columns: number
  size: number
  sha256: string
  header: string
  version: string
  mode: 'restricted' | 'review'
}
export type Snapshot = { source: PublicTable; retrieved: string; sha256: string; csv: string }
export function matches(source: PublicTable, expected: PublicTable) {
  return (Object.keys(expected) as (keyof PublicTable)[]).every(
    (key) => source[key] === expected[key],
  )
}
export async function checkSnapshot(snapshot: Snapshot, expected: PublicTable) {
  if (
    !matches(snapshot.source, expected) ||
    typeof snapshot.csv !== 'string' ||
    !Number.isFinite(Date.parse(snapshot.retrieved))
  )
    throw Error('The dataset source changed. Review it again.')
  const file = new File([snapshot.csv], expected.id + '.csv', { type: 'text/csv' })
  const table = await readDataset(file)
  if (
    !table.sha256 ||
    table.sha256 !== snapshot.sha256 ||
    (!expected.header && expected.sha256 !== table.sha256) ||
    table.rows.length !== expected.rows ||
    table.columns.length !== expected.columns ||
    (expected.header && table.columns.join(',') !== expected.header)
  )
    throw Error(
      'Could not verify the table fingerprint or dimensions. Use a secure browser context and try again.',
    )
  return file
}
