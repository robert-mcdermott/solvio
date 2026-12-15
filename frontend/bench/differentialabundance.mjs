// Independent browser calculation for the fixed example. No user input or files.
import { parseTable } from '../src/dataset.ts'
import { expressionExample, analyzeExpression, initialExpression } from '../src/expression.ts'

const table = parseTable(expressionExample, ',')
const result = analyzeExpression(table, initialExpression(table))
if (
  !result.synthetic ||
  result.skipped.length ||
  result.plan.method !== 'moderated' ||
  result.plan.correction !== 'BH'
)
  throw Error('Unexpected reference analysis')
console.log(
  JSON.stringify({
    columns: table.columns.slice(1),
    rows: table.rows,
    expected: result.genes.map(({ name, effect, p, adjusted }) => [name, effect, p, adjusted]),
  }),
)
