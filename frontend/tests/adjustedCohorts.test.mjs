import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { cohortGoal, planCohorts } from '../src/cohortPlanning.ts'
import { reproduce } from '../src/chatReplay.ts'
import { adjustedScript } from '../src/adjustedScript.ts'

const pins = ['a', 'b'].map((id) => ({ id, number: 1, format: 'csv' }))
const ask = async () => ({
  method: 'linear',
  outcome: 'c1',
  exposure: 'c2',
  adjust: ['c3', 'c4'],
})
const prompt =
  'Does score track dose after adjusting for age and sex across this table and this table? Check missing data.'
function sample(reverse = false, binary = false) {
  const names = ['score', 'dose', 'age', 'sex', 'post_treatment', 'participant_id']
  const rows = Array.from({ length: 240 }, (_, i) => {
    const age = 20 + ((i * 11) % 41) + Number(reverse) * 8
    const sex = i % 2 === Number(reverse)
    const dose = 10 + ((i * 17) % 31) + (reverse ? -1 : 1) * Math.floor(age / 2)
    const score = 3 * dose + 4 * age + Number(sex) * 5 + ((i * 37) % 13)
    const event = (i * 83) % 239 < 70 + age + Number(sex) * 22 + dose / 3
    return [
      binary ? (event ? 'yes' : 'no') : score,
      dose,
      i % 13 === 0 ? 'NA' : age,
      sex ? 'F' : 'M',
      score % 7,
      1000 * Number(reverse) + i,
    ]
  })
  const text = [names, ...rows].map((row) => (reverse ? row.reverse() : row).join(',')).join('\n')
  return {
    ...parseTable(text, ','),
    delimiter: ',',
    sha256: (reverse ? 'b' : 'a').repeat(64),
    name: 'clinical.csv',
  }
}
const a = sample(),
  b = sample(true)
test('same-row estimates isolate adjustment from row selection and replay both pins', async () => {
  assert.equal(cohortGoal(prompt), 'adjusted')
  const { result, review } = await planCohorts(a, b, pins, prompt, true, ask)
  assert.equal(review, false)
  assert.deepEqual(result.run.settings.plan.second, ['c6', 'c5', 'c4', 'c3'])
  assert.match(result.text, /age moved the contrast most/)
  assert.match(result.text, /After adjustment it narrowed/)
  assert.match(result.text, /Median\/mode fill/)
  const {
    report: { A, B, contrast },
  } = await reproduce(a, result, b)
  assert.equal(A.adjusted.n, 221)
  assert.equal(A.crude.n, A.adjusted.n)
  assert.equal(B.available.n, 240)
  assert.equal(A.sensitivity.n, 240)
  assert.ok(Math.abs(contrast[0]) < 0.1 && contrast[1] < 0 && contrast[2] > 0)
  assert.equal(A.omitted[0].missing, 19)
  assert.equal(result.chart.bounds.length, 6)
  assert.ok(adjustedScript(result.run).includes('hatvalues'))
  result.chart.bounds[0][0] -= 0.5
  await assert.rejects(reproduce(a, result, b), /differs/)
})
test('candidate screening uses shared baseline fields without outcome selection', async () => {
  const question =
    'Across this table and this table does score track dose? Investigate potential confounders.'
  const { result } = await planCohorts(a, b, pins, question, false, async (request) => {
    assert.ok(!JSON.stringify(request).includes('participant_id'))
    return { method: 'curve', outcome: 'c1', exposure: 'c2', adjust: [] }
  })
  assert.equal(result.run.settings.plan.automatic, true)
  assert.deepEqual(result.run.settings.plan.first, ['c1', 'c2', 'c3', 'c4'])
  assert.match(result.text, /Exploratory baseline/)
})
test('logistic outcome uses the same event and predictor coding after reordering', async () => {
  const x = sample(false, true),
    y = sample(true, true)
  const { result } = await planCohorts(x, y, pins, prompt, false, async () => ({
    ...(await ask()),
    method: 'logistic',
  }))
  const {
    report: { contrast, A, B, names },
  } = await reproduce(x, result, y)
  assert.match(names[0], /yes vs no/)
  assert.ok(Math.abs(contrast[0] - B.adjusted.estimate / A.adjusted.estimate) < 1e-10)
  assert.match(result.text, /Ratio of odds ratios/)
  assert.ok(result.chart.bounds.flat().every((x) => x > 0))
})
test('overlapping IDs, incompatible levels, ignored adjustments and injected script terms stop', async () => {
  const bad = sample(true)
  bad.rows[0][0] = a.rows[0][5]
  await assert.rejects(planCohorts(a, bad, pins, prompt, false, ask), /Overlapping/)
  const levels = sample(true)
  for (const row of levels.rows) if (row[2] === 'F') row[2] = 'female'
  await assert.rejects(planCohorts(a, levels, pins, prompt, false, ask), /Binary labels/)
  await assert.rejects(
    planCohorts(a, b, pins, prompt.replace('age', 'age and BMI'), false, ask),
    /full objective/,
  )
  const { result } = await planCohorts(a, b, pins, prompt, false, ask)
  result.run.settings.plan.first[0] = 'c1);quit()'
  assert.equal(adjustedScript(result.run), undefined)
})
