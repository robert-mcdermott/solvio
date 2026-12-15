// Read one public example from the R benchmark. Return the chart totals and
// the same CSV a researcher downloads, without any subject-level records.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { readDataset } from '../src/dataset.ts'
import { cohortCsv, cohortReview, visitCounts } from '../src/cohort.ts'
import { makeRecord, recalculate, reproduce } from '../src/chatReplay.ts'

const data = await readDataset(new File([readFileSync(0)], 'reference.csv'))
const columns = (prefix) => data.columns.flatMap((name, i) => (name.startsWith(prefix) ? [i] : []))
const plan = {
  id: data.columns.indexOf('ID'),
  by: data.columns.includes('Arm')
    ? data.columns.indexOf('Arm')
    : data.columns.includes('Day21')
      ? data.columns.indexOf('Day21')
      : null,
  split: data.columns.includes('Arm') ? 'levels' : 'availability',
  numeric: columns('Baseline'),
  categories: columns('Diet'),
  visits: [...columns('Day'), ...columns('Hour')],
  missing: 'common',
}
const settings = { kind: 'cohort', plan }
const { figure, report, snapshot } = recalculate(data, settings, true)
const run = await makeRecord({ input: data.sha256, settings, report })
const replay = await reproduce(data, { ...snapshot, figure, run })
assert.deepEqual(replay.report, report)
assert.throws(
  () => cohortReview({ ...data, rows: [...data.rows, data.rows[0]] }, plan),
  /repeated participant ID/,
)
const { complete, trailing, afterGap, none, measurements } = visitCounts(report)
console.log(
  [complete, trailing, afterGap, none, measurements.recorded, measurements.total].join(','),
)
process.stdout.write(cohortCsv(report))
