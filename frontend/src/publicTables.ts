import {
  calculate,
  checkPlan,
  id,
  localPlan,
  modelPlan,
  type Field,
  type Plan,
} from './dataPlans.ts'
import {
  analysisJson,
  checkInput,
  checkReport,
  readReplay,
  type FigureSettings,
  type Result,
} from './replay.ts'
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
  fields: Field[]
  csvSha256: string
  version: string
  mode: 'restricted' | 'review'
}
export type Snapshot = { source: PublicTable; retrieved: string; sha256: string; csv: string }
export function matches(source: PublicTable, expected: PublicTable) {
  return (Object.keys(expected) as (keyof PublicTable)[]).every(
    (key) => JSON.stringify(source[key]) === JSON.stringify(expected[key]),
  )
}
export async function checkSnapshot(snapshot: Snapshot, expected: PublicTable) {
  if (
    !matches(snapshot.source, expected) ||
    typeof snapshot.csv !== 'string' ||
    typeof snapshot.retrieved !== 'string' ||
    snapshot.retrieved.length > 48 ||
    !Number.isFinite(Date.parse(snapshot.retrieved))
  )
    throw Error('The dataset source changed. Review it again.')
  const file = new File([snapshot.csv], expected.id + '.csv', { type: 'text/csv' })
  const table = await readDataset(file)
  if (
    !table.sha256 ||
    table.sha256 !== snapshot.sha256 ||
    table.sha256 !== expected.csvSha256 ||
    table.columns.some((name, i) => name !== expected.fields[i]?.label) ||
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

export function datasetIntent(text: string, items: PublicTable[]) {
  if (
    !items.length ||
    /https?:|www\.|\b(not|never|don't|avoid|papers?|pubmed|trials?|literature|citations?)\b/i.test(
      text,
    )
  )
    return
  const named = items.filter((item) =>
    item.id === 'penguins'
      ? /\bpenguins?\b/i.test(text)
      : item.id === 'iris' && /\biris\b/i.test(text),
  )
  const table = /\b(data ?sets?|data tables?|csv|public data|public table)\b/i.test(text)
  const load = /\b(import|fetch|load|open|download|retrieve)\b/i.test(text)
  const analyze =
    /\b(plot|summari[sz]e|compare|graph|analy[sz]e|count|correlate|histogram)\b/i.test(text)
  if (!(load || analyze || (table && /\b(use|find|show)\b/i.test(text)))) return
  if (
    named.length === 1 &&
    (table ||
      load ||
      /\b(palmer|sepal|petal|bill|flipper|mass|species)\b/i.test(text.replaceAll('_', ' ')))
  )
    return { id: named[0].id }
  if (
    named.length > 1 ||
    /\b(public|approved|registered|sample) (data ?sets?|tables?|data)\b/i.test(text)
  )
    return { id: '' }
}

export type Suggestion = { question: string; plan: Plan; source: string }
export type PublicSession = {
  snapshot: Snapshot
  question?: string
  suggestion?: Suggestion
  replay?: {
    plan: Plan
    figure?: FigureSettings
    result: Result
    verification: ReturnType<typeof checkReport>
  }
}

export function proposedTable(raw: unknown, items: PublicTable[]) {
  const invalid = () => Error('The proposed table is unavailable. Review the approved sources.')
  if (!raw || typeof raw !== 'object') throw invalid()
  const { dataset, version, analysis } = raw as Record<string, unknown>
  const item = items.find((s) => s.id === dataset && s.version === version)
  if (!item || Object.keys(raw).some((k) => !['dataset', 'version', 'analysis'].includes(k)))
    throw invalid()
  return { item, plan: analysis === null ? undefined : modelPlan(analysis, item.fields) }
}

export function localSuggestion(question: string, item: PublicTable) {
  if (!question || /\bbootstrap/i.test(question)) return
  const { plan, notice } = localPlan(question, item.fields)
  if (!notice) return { question, plan, source: 'Browser suggestion' }
}

// Keep the exact public CSV and calculation together. No prompt, chat history or approval.
export function publicBundle(data: Snapshot, result: Result, figure: FigureSettings) {
  if (data.sha256 !== result.report.input.sha256) throw Error('Table and analysis differ.')
  const { source, csv, sha256, retrieved } = data
  return JSON.stringify(
    {
      format: 'solvio.public-analysis.v1',
      id: source.id,
      version: source.version,
      citation: {
        title: source.title,
        attribution: source.attribution,
        reference: source.reference,
        license: source.license,
        sourceSha256: source.sha256,
        changes: source.header
          ? 'Added column names and removed trailing blank lines.'
          : 'Unmodified CSV',
      },
      retrieved,
      sha256,
      csv,
      analysis: JSON.parse(analysisJson(result, figure)),
    },
    null,
    2,
  )
}

export async function replayPublic(
  input: File,
  items: PublicTable[],
): Promise<{ file: File; session: PublicSession }> {
  if (!/\.json$/i.test(input.name) || input.size > 2 * 1024 * 1024)
    throw Error('Choose a public analysis JSON up to 2 MiB.')
  let data
  try {
    data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(await input.arrayBuffer()))
  } catch {
    throw Error('Could not read this public analysis JSON.')
  }
  if (data?.format !== 'solvio.public-analysis.v1')
    throw Error('Choose a Public analysis JSON export.')
  const source = items.find((s) => s.id === data.id && s.version === data.version)
  if (!source) throw Error('This dataset version is unavailable in the current workspace.')
  // Never use a URL, attribution or column description from an uploaded file.
  const snapshot = { source, csv: data.csv, retrieved: data.retrieved, sha256: data.sha256 }
  const file = await checkSnapshot(snapshot, source)
  const table = await readDataset(file)
  const replay = await readReplay(new File([JSON.stringify(data.analysis)], 'analysis.json'))
  checkInput(table, replay)
  const other = replay.yColumn ?? replay.groupBy
  const plan: Plan = {
    operation: replay.yColumn
      ? 'scatter'
      : replay.groupBy
        ? 'groups'
        : replay.method === 'numeric'
          ? 'summary'
          : 'counts',
    x: id(replay.column.position - 1),
    y: other ? id(other.position - 1) : null,
    unit: replay.unit,
    yUnit: replay.yColumn?.unit ?? '',
    missing: replay.rule,
  }
  const problem = checkPlan(table, plan)
  if (problem) throw Error(problem)
  const result = calculate(table, plan)
  return {
    file,
    session: {
      snapshot,
      replay: { plan, figure: replay.figure, result, verification: checkReport(result, replay) },
    },
  }
}
