import { readDataset } from './dataset.ts'
import type { Plan } from './dataPlans.ts'
import {
  replayTable,
  analysisJson,
  readReplay,
  type FigureSettings,
  type Result,
} from './replay.ts'

export type Artifact = {
  id: string
  series: string
  version: number
  title: string
  operation: Plan['operation']
  rows: number
  created: string
}
export type Saved = { item: Artifact; project: string }
export type Reopened = Saved & { replay: ReturnType<typeof replayTable> }

export function snapshot(
  file: File,
  result: Result,
  figure: FigureSettings,
  choice: { title: string } | { parent: string },
) {
  if (!result.report.input.sha256)
    throw Error('Saving needs HTTPS or localhost to verify the table.')
  const form = new FormData()
  if ('parent' in choice) form.append('parent', choice.parent)
  else {
    form.append('title', choice.title.trim())
    form.append('table', file, 'table' + (result.report.input.delimiter === ',' ? '.csv' : '.tsv'))
  }
  form.append(
    'report',
    new Blob([analysisJson(result, figure)], { type: 'application/json' }),
    'report.json',
  )
  return form
}

export async function reopen(data: { report: string; table: string }, saved: Saved) {
  const settings = await readReplay(new File([data.report], 'analysis.json'))
  const file = new File([data.table], settings.input.delimiter === ',' ? 'table.csv' : 'table.tsv')
  const table = await readDataset(file)
  const replay = replayTable(table, settings)
  return { file, reopened: { ...saved, replay } }
}
