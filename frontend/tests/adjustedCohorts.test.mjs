import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { cohortGoal, planCohorts } from '../src/cohortPlanning.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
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
  assert.equal(review, true)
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
    'Across this table and this table does score track dose? Investigate potential confounders, interactions and nonlinear effects.'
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
test('centered interaction and curvature differences retain the original primary models', async () => {
  const cohort = (sign) => {
    const rows = []
    for (const x of [-3, -2, -1, 0, 1, 2, 3])
      for (const z of [-1, 0, 1])
        for (const noise of [-1, 1]) {
          rows.push([100 + 2 * x + sign * (3 * x * x + 5 * x * z) + z + noise, x, z])
        }
    return {
      ...parseTable(['score,dose,age', ...rows.map((r) => r.join(','))].join('\n'), ','),
      delimiter: ',',
      sha256: (sign > 0 ? 'a' : 'b').repeat(64),
      name: 'input.csv',
    }
  }
  const x = cohort(1),
    y = cohort(-1)
  const q =
    'Across this table and this table, does score track dose after adjusting for age? Check interactions and nonlinear effects. Verify with R.'
  assert.equal(cohortGoal(q), 'adjustedVerify')
  const model = async () => ({ ...(await ask()), adjust: ['c3'] })
  await assert.rejects(planCohorts(x, y, pins, q, false, model), /runner/)
  const { result, review } = await planCohorts(x, y, pins, q, true, model)
  assert.equal(review, true)
  const checks = result.run.settings.plan.checks
  assert.deepEqual(
    checks.map((s) => s.map((r) => Math.round(r[2]))),
    [
      [2, 3, 5],
      [2, -3, -5],
    ],
  )
  assert.match(
    result.text,
    /Exploratory population differences to follow up · Exposure², Exposure × age/,
  )
  assert.match(result.text, /Bonferroni correction for 2/)
  checks[0][2][2] += 0.1
  await assert.rejects(reproduce(x, result, y), /do not reproduce/)
})

test('pooled additive fits retain observed pairs, withhold binary gaps and preserve legacy replay', async () => {
  const { result } = await planCohorts(a, b, pins, prompt, false, ask)
  const { checks } = result.run.settings.plan
  for (const set of checks) {
    assert.deepEqual(
      set.map((r) => r[0]),
      [0, 1, 2, 3, 6],
    )
    assert.equal(set.at(-1)[1], 240)
  }
  assert.match(result.text, /Rubin pooling/)
  const bad = sample()
  bad.rows[1][3] = 'NA'
  const blocked = await planCohorts(bad, b, pins, prompt, false, ask)
  assert.match(blocked.result.text, /Missing binary predictors/)
  assert.match(blocked.result.text, /No pooled cross-cohort/)
  assert.ok(blocked.result.run.settings.plan.checks[0].every((r) => r[0] !== 6))
  const { adjustedCohorts } = await import('../src/adjustedCohorts.ts')
  const plan = { ...result.run.settings.plan }
  delete plan.checks
  const legacy = adjustedCohorts(a, plan, b)
  const run = await makeRecord({
    input: a.sha256,
    settings: { kind: 'adjustedCohorts', plan },
    report: legacy.report,
  })
  const saved = JSON.parse(JSON.stringify({ ...legacy.snapshot, run: { ...run, files: pins } }))
  assert.deepEqual((await reproduce(a, saved, b)).report, legacy.report)
  assert.equal(legacy.report.checks, undefined)
  assert.ok(!legacy.snapshot.text.includes('Bonferroni'))
})
