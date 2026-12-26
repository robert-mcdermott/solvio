import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { cohortGoal, planCohorts } from '../src/cohortPlanning.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { modelEvidence, revisedModelConclusion } from '../src/modelTrials.ts'
import { adjustedTrialGoal, experimentGoal } from '../src/experiment.ts'
import { planPipeline, runnerAlternativeRequest } from '../src/workflowPipeline.ts'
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
  delete plan.probes
  delete plan.repair
  delete plan.spline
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

function curveData(sign, displace = 0) {
  const rows = []
  for (let i = 0; i < 240; i++) {
    const dose = ((i * 71) % 41) - 20
    const age = 30 + ((i * 31) % 37)
    const score = 100 + 0.2 * dose + sign * dose ** 2 + age + (i % 7)
    rows.push([score, dose + displace, age])
  }
  return rows[0].map((_, j) => rows.map((r) => r[j]))
}
test('a spline gain can persist or reverse on unseen rows without changing any training predictions', async () => {
  const { investigateSpline } = await import('../src/cohortSpline.ts')
  const train = curveData(1)
  const validate = (b) => investigateSpline(train, b, false, ['score', 'dose'])
  const positive = validate(curveData(0.8)),
    opposite = validate(curveData(-1))
  assert.ok(positive.cv < 0 && positive.all.high < 0)
  assert.match(positive.notes[1], /reduced prediction error in both/)
  assert.ok(opposite.all.low > 0)
  assert.match(opposite.notes[1], /reversed/)
  assert.equal(opposite.cv, positive.cv)
  assert.deepEqual(positive.curve, opposite.curve)
  assert.equal(positive.curve.points.length, 41)
  for (const [x, line, mean, lo, hi] of positive.curve.points) {
    assert.ok(lo <= mean && mean <= hi)
    assert.ok(Number.isFinite(line + x))
  }
  const outside = validate(curveData(1, 100))
  assert.equal(outside.count, 240)
  assert.match(outside.notes[1], /Too little shared/)
  const tiny = validate(curveData(1).map((c) => c.slice(0, 20)))
  assert.equal(tiny.all, null)
  const sparse = investigateSpline(
    train.map((c) => c.slice(0, 15)),
    train,
    false,
    ['score', 'dose'],
  )
  assert.equal(sparse.curve, 'unavailable')
})
test('spline requests preserve two-file roles, distinguish reuse and guard saved predictions', async () => {
  const { previouslyAnalyzed } = await import('../src/cohortPlanning.ts')
  const q =
    'In this table, does score vary with dose after adjusting for age and sex? Use a natural cubic spline, show the adjusted prediction curve and validate it on this table.'
  assert.equal(cohortGoal(q), 'adjusted')
  for (const unsupported of [
    'Use four knots.',
    'Use repeated visits.',
    'Train in the second cohort.',
    'Only include men.',
    'Use a smoothing spline.',
  ])
    assert.equal(cohortGoal(q + ' ' + unsupported), undefined)
  const { result } = await planCohorts(a, b, pins, q, false, ask)
  assert.equal(result.run.settings.plan.spline.x, 'dose')
  const auto = await planCohorts(
    a,
    b,
    pins,
    'Show adjusted prediction curves for score by dose across this table and this table.',
    false,
    async () => ({ method: 'curve', outcome: 'c1', exposure: 'c2', adjust: [] }),
  )
  assert.ok(auto.result.run.settings.plan.automatic)
  assert.deepEqual(auto.result.run.settings.plan.spline, result.run.settings.plan.spline)
  const turns = [{ attachment: result }]
  assert.ok(previouslyAnalyzed(turns, a.sha256))
  assert.ok(previouslyAnalyzed(turns, b.sha256))
  assert.ok(!previouslyAnalyzed(turns, 'c'.repeat(64)))
  const again = await planCohorts(a, b, pins, q, false, ask, true)
  assert.match(again.result.text, /Exploratory only. B already appears/)
  assert.deepEqual(again.result.run.settings.plan.spline, result.run.settings.plan.spline)
  result.run.settings.plan.spline.points[10][2] += 1
  await assert.rejects(reproduce(a, result, b), /prediction curve does not reproduce/)
})

test('a locked correction can help or harm in C without changing the spline or challenger', async () => {
  const { adjustedCohorts } = await import('../src/adjustedCohorts.ts')
  const data = (key, bias) => {
    const [scores, doses, ages] = curveData(1)
    const rows = scores.map((score, i) =>
      [(score + bias).toFixed(1), doses[i], ages[i], key + i].join(','),
    )
    return {
      ...parseTable(['score,dose,age,participant_id', ...rows].join('\n'), ','),
      delimiter: ',',
      sha256: key.repeat(64),
    }
  }
  const first = data('a', 0),
    second = data('b', 100)
  const { result } = await planCohorts(
    first,
    second,
    pins,
    'In this table, does score vary with dose after adjusting for age? Use a natural cubic spline and validate it on this table.',
    false,
    async () => ({ ...(await ask()), adjust: ['c3'] }),
  )
  const plan = result.run.settings.plan
  assert.ok(plan.repair.stable)
  assert.ok(['scaled', 'offset'].includes(plan.repair.method))
  assert.match(result.text, /exposure quartile mix/)
  assert.match(result.text, /squared mean error/)
  const shifted = data('b', 0)
  shifted.rows.forEach((row, i) => {
    row[1] = String(25 * Number(row[1]) + 0.1)
    if (i % 10 === 0) row[2] = 'NA'
  })
  const { repair: _repair, probes: _probes, checks: _checks, ...base } = plan
  const screen = adjustedCohorts(first, { ...base, checks: [] }, shifted, undefined, true)
  assert.match(screen.snapshot.text, /dose SD ratio B\/A/)
  assert.match(screen.snapshot.text, /dose whole values/)
  assert.match(screen.snapshot.text, /Largest missingness gap · age/)
  assert.match(screen.snapshot.text, /Too few observations in shared exposure bands/)
  assert.equal(
    adjustedScript({
      ...result.run,
      settings: {
        kind: 'adjustedCohorts',
        plan: { ...plan, repair: { ...plan.repair, intercept: 'malformed' } },
      },
    }),
    undefined,
  )
  const evaluate = (test, repair = plan.repair) =>
    adjustedCohorts(first, { ...plan, repair, transport: test.sha256 }, second, test)
  const gain = evaluate(data('c', 99)),
    harm = evaluate(data('d', -100))
  assert.ok(gain.report.transfer.evaluation.paired.high < 0)
  assert.match(gain.snapshot.text, /beat the training mean/)
  assert.ok(harm.report.transfer.evaluation.paired.low > 0)
  assert.match(harm.snapshot.text, /Reject the change/)
  assert.deepEqual(gain.report.transfer.candidates, harm.report.transfer.candidates)
  assert.deepEqual(gain.report.prediction, harm.report.prediction)
  assert.throws(
    () => evaluate(data('c', 99), { ...plan.repair, intercept: 0 }),
    /correction changed/,
  )
  assert.throws(() => evaluate(data('b', 99)), /independent third/)
  assert.throws(() => evaluate({ ...second, sha256: 'c'.repeat(64) }), /Overlapping identifiers/)
  assert.throws(() => evaluate(data('c', 100)), /All complete validation rows/)
  const sparse = data('c', 99)
  sparse.rows.length = 25
  assert.throws(() => evaluate(sparse), /30 complete/)
  const renamed = data('c', 99)
  renamed.columns[1] = 'dose_mg'
  assert.throws(() => evaluate(renamed), /units and definitions/)
  const prior = { ...plan }
  const { assessment } = gain.report.transfer
  assert.equal(plan.probes.length, 3)
  assert.ok(plan.probes[0] < 0)
  assert.match(gain.snapshot.text, /Recurred · C/)
  assert.match(harm.snapshot.text, /Reversed · C/)
  assert.deepEqual(gain.report.transfer.probes, harm.report.transfer.probes)
  assert.throws(
    () => adjustedCohorts(first, { ...plan, probes: [1, 2, 3] }, second),
    /predictions for the independent checks changed/,
  )
  assert.throws(
    () =>
      adjustedCohorts(
        first,
        {
          ...plan,
          transport: 'c'.repeat(64),
          assessment: { ...assessment, checks: [null, null, null] },
        },
        second,
        data('c', 99),
      ),
    /independent checks did not reproduce/,
  )
  delete prior.probes
  const previous = adjustedCohorts(first, prior, second)
  assert.ok(!previous.snapshot.text.includes('Competing explanations'))
  delete prior.repair
  const original = adjustedCohorts(first, prior, second)
  assert.equal(original.report.transfer, undefined)
  assert.deepEqual(original.report.prediction.curve, plan.spline)
})

test('plain-language conclusions separate observed direction from uncertainty and sparse checks', async () => {
  const { explanationSummary, diagnosticChecks } = await import('../src/splineExplanations.ts')
  const expected = [-1, 1, -1]
  const lines = explanationSummary(expected, {
    checks: [{ mean: 1, low: 0.5, high: 1.5 }, { mean: 1, low: 0, high: 2 }, null],
  })
  assert.match(lines[0], /Reversed.*overpredicts/)
  assert.match(lines[1], /uncertain/)
  assert.match(lines[2], /Too little information/)
  const x = Array.from({ length: 80 }, (_, i) => i)
  const shifted = x.map((v) => v + 1000)
  assert.equal(diagnosticChecks(x, [x, shifted], { spline: x, line: shifted })[1], null)
})

test('a direct request registers comparable fits without sending rows or estimates to the planner', async () => {
  const goal = prompt + ' Test competing hypotheses and update the report.'
  assert.equal(cohortGoal(goal), 'adjustedVerify')
  await assert.rejects(planCohorts(a, b, pins, goal, false, ask), /shared R/)
  const { result } = await planCohorts(a, b, pins, goal, true, async (payload) => {
    assert.equal(payload.question, prompt.slice(0, -1))
    return ask()
  })
  const pipeline = await planPipeline(a, result, b)
  const models = pipeline.models()
  for (const m of models) {
    assert.equal(m.crude[0][1], 221)
    assert.equal(m.available[0][1], 240)
    assert.deepEqual(
      m.omissions.map((r) => r[0][1]),
      [221, 221],
    )
    assert.deepEqual(
      m.joint.map((r) => r[0]),
      [0, 2, 3],
    )
  }
})

test('a disappearing interaction and a reversed logistic estimate revise different claims', () => {
  const primary = {
    labels: ['event', 'dose', 'age'],
    selection: { transforms: ['category'], included: 80 },
  }
  const base = [0, 80, 1.3, 1.1, 1.6]
  const output = (...series) => ({ output: { series } })
  const run = {
    state: 'complete',
    plan: {
      steps: [
        primary,
        primary,
        { test: 'interaction', parent: 0 },
        { test: 'joint', parent: 0 },
        { test: 'omit2', parent: 1 },
      ],
    },
    results: [
      output(base),
      output(base),
      output(base, [2, 80, 0.97, 0.94, 0.99]),
      output(base, [2, 80, 0.99, 0.96, 1.03]),
      output([0, 80, 0.8, 0.6, 1.1]),
    ],
  }
  assert.match(revisedModelConclusion(run), /Adjusted odds ratios were 1.3 .* in A and 1.3/)
  assert.match(revisedModelConclusion(run), /In A, the apparent interaction with age is unresolved/)
  assert.match(revisedModelConclusion(run), /In B, removing age reversed/)
  assert.equal(modelEvidence(run, 0).rows.filter((r) => r.exposure).length, 1)
  run.results.splice(3)
  assert.doesNotMatch(revisedModelConclusion(run), /removing age|accounting for curvature/)
})

test('explicit adjustment requests stay separate from generic tail checks', async () => {
  const checks = 'Check missing values, interactions and potential confounding.'
  assert.equal(adjustedTrialGoal(checks), '')
  assert.equal(adjustedTrialGoal('Could missing data or confounding explain this?'), '')
  assert.equal(
    adjustedTrialGoal('Explain how to check for confounding and interactions.'),
    undefined,
  )
  assert.equal(
    runnerAlternativeRequest(
      'Investigate confounding, interactions, missing data and alternative models.',
    ),
    false,
  )
  assert.equal(adjustedTrialGoal('Please do not ' + checks), undefined)
  assert.equal(experimentGoal(checks), undefined)
  assert.equal(runnerAlternativeRequest(checks), false)
  const question = 'Across this table and this table does score track dose? ' + checks
  const { result, review } = await planCohorts(a, b, pins, question, true, async (req) => {
    assert.match(req.question, /Check confounders/)
    return { method: 'curve', outcome: 'c1', exposure: 'c2', adjust: [] }
  })
  assert.equal(review, true)
  assert.equal(result.run.settings.plan.automatic, true)
  assert.deepEqual(result.run.settings.plan.first, ['c1', 'c2', 'c3', 'c4'])
})

test('a question about competing explanations can request baseline screening for odds', async () => {
  const { result } = await planCohorts(
    sample(false, true),
    sample(true, true),
    pins,
    'Do the odds of score vary with dose across this table and this table? Could missing data or confounding explain this?',
    true,
    async (req) => {
      assert.match(req.question, /Check confounders/)
      return { method: 'logistic', outcome: 'c1', exposure: 'c2', adjust: [] }
    },
  )
  assert.equal(result.run.settings.plan.binary, true)
  assert.equal(result.run.settings.plan.automatic, true)
})
