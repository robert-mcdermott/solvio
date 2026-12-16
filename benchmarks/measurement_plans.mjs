// Run the actual browser checks on synthetic rows. Only the schema goes to the planner.
import { readFileSync } from 'node:fs'
import { parseTable } from '../frontend/src/dataset.ts'
import { schema } from '../frontend/src/dataPlans.ts'
import { measurementPlan } from '../frontend/src/measurementPlan.ts'

const cases = JSON.parse(readFileSync(new URL('./measurement_plans.json', import.meta.url)))
const plans = JSON.parse(readFileSync(0, 'utf8'))
const tables = cases.map((c) => parseTable(c.csv, ','))
const fields = tables.map(schema)
function check({ index, plan }) {
  try {
    const mapping = measurementPlan(plan, fields[index], tables[index], cases[index].question)
    return mapping.coverage?.included ?? null
  } catch {
    return null
  }
}
process.stdout.write(JSON.stringify(plans ? plans.map(check) : fields))
