// Run the actual browser checks locally. Only the schema goes to the planner.
import { readFileSync } from 'node:fs'
import { parseTable } from '../frontend/src/dataset.ts'
import { schema } from '../frontend/src/dataPlans.ts'
import { measurementPlan } from '../frontend/src/measurementPlan.ts'
import { selectedPairs } from '../frontend/src/measurementData.ts'
import { visitGrid, contrast } from '../frontend/src/longitudinal.ts'

const { cases, plans } = JSON.parse(readFileSync(0, 'utf8'))
const tables = cases.map((c) => parseTable(c.csv, ','))
const fields = tables.map(schema)
function check({ index, plan }) {
  const table = tables[index]
  const question = cases[index].question
  let mapping
  try {
    mapping = measurementPlan(plan, fields[index], table, question)
  } catch {
    return null
  }
  if (!mapping.coverage) return null
  const { participant, first, second, schedule, coverage } = mapping
  const pairs = schedule
    ? contrast(visitGrid(table, participant, first, { ...schedule, endpoint: second }))
    : selectedPairs(table, participant, first, second)
  return { ...coverage, pairs: pairs.map((pair) => (Array.isArray(pair) ? pair : [null, null])) }
}
process.stdout.write(JSON.stringify(plans ? plans.map(check) : fields))
