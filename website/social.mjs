// Plot the same synthetic contrast and default thresholds as the research tutorial.
import { parseTable } from '../frontend/src/dataset.ts'
import {
  analyzeExpression,
  direction,
  expressionExample,
  initialExpression,
} from '../frontend/src/expression.ts'

const input = parseTable(expressionExample, ',')
const { genes, plan, synthetic } = analyzeExpression(input, initialExpression(input))
if (!synthetic || plan.correction !== 'BH') throw Error('Check the social card example')
const filters = { alpha: 0.05, minimum: 1 }
const x = (effect) => (effect + 5) * 46
const y = (p) => 270 + Math.log10(Math.max(p, 1e-300)) * 30
const points = genes.map((gene) => {
  const u = x(gene.effect)
  const v = y(gene.adjusted)
  if (!(u >= 0 && u <= 460 && v >= 0 && v <= 270)) throw Error('Check social plot axes')
  return {
    x: u.toFixed(2),
    y: v.toFixed(2),
    name: gene.name,
    group: direction(gene, filters),
  }
})
console.log(
  JSON.stringify({
    points,
    contrast: plan.contrast + ' vs ' + plan.baseline,
    cutoffs: [x(-filters.minimum), x(filters.minimum)],
    threshold: y(filters.alpha),
  }),
)
