import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { proposeRevision } from '../src/chatRevisions.ts'
import { modelChange, reviseModel } from '../src/modelRevision.ts'
import { checkFit } from '../src/checkFit.ts'
import { linearModel } from '../src/linearModel.ts'
import { logisticModel } from '../src/logisticModel.ts'

const table = parseTable(
  [
    'participant_id,arm,score,age,body_mass,response,label,rate,days,site',
    ...Array.from({ length: 16 }, (_, i) =>
      [
        i + 1,
        i % 2 ? 'A' : 'B',
        i * i,
        70 - i,
        45 + (i % 9),
        i % 2 ? 'no' : 'yes',
        i % 2 ? 'X' : 'Y',
        i * 3,
        i + 10,
        i % 2 ? 'N' : 'S',
      ].join(','),
    ),
  ].join('\n'),
  ',',
)
const base = { outcome: 'c3', exposure: 'c2', adjust: [] }
const adjusted = { ...base, adjust: ['c4', 'c5'] }
const settings = { kind: 'regression', plan: adjusted }
const change = (text, plan = base, t = table) => {
  const proposal = proposeRevision(text, { ...settings, plan })
  assert.ok(proposal?.model, text)
  return reviseModel(t, plan, proposal.model)
}

test('adjustment requests preserve roles and reuse only named eligible columns', () => {
  for (const q of [
    'Can you control for age and body mass and plot the adjusted difference?',
    'Using the same data, adjust for age, body_mass.',
    'Please account for age + Body_mass and show me a plot.',
    'Add age plus body mass to the model',
    'Refit with age, and body_mass',
    'What happens if we also adjust for age and body mass?',
    'How does the difference change after controlling for both age and body mass?',
    'Now adjust for age and body mass and plot it.',
  ])
    assert.deepEqual(change(q), adjusted)
  assert.deepEqual(change('Also adjust for age and rate', adjusted).adjust, ['c4', 'c5', 'c8'])
  assert.deepEqual(
    change('Refit without age and body_mass', { ...base, adjust: ['c4', 'c5', 'c8'] }).adjust,
    ['c8'],
  )
  assert.deepEqual(change('Refit without the last covariate', adjusted).adjust, ['c4'])
  assert.deepEqual(adjusted.adjust, ['c4', 'c5'])
})

test('do not silently drop unknown terms, extra instructions or incompatible contrasts', () => {
  for (const q of [
    'adjust for age and missing_field',
    'adjust for age and participant_id',
    'adjust for age and age',
    'adjust for score and age',
    'adjust for arm and age',
    'adjust for age and rate only among cases',
    'adjust for age and show odds ratios',
    'adjust for age and change the outcome to response',
    'adjust for age, rate, days, site, body_mass',
  ])
    assert.throws(() => change(q), /column|adjustment|two-level/)
  for (const column of ['Age', 'age and rate']) {
    const t = { ...table, columns: table.columns.map((v, i) => (i === 5 ? column : v)) }
    assert.throws(() => change('adjust for age and rate', base, t), /column/)
  }
  assert.throws(() => change('Refit without age and rate', adjusted), /current/)
  assert.throws(() => change('Refit without age and body_mass', adjusted), /needs an adjustment/)
  assert.throws(() => change('Also adjust for days, rate and site', adjusted), /exceed/)
  assert.equal(modelChange('add links to the report'), undefined)
})

test('new endpoints recompute event coding and preserve the predictor and adjustments', () => {
  const logistic = change(
    'Use response as the outcome instead and show adjusted odds ratios.',
    adjusted,
  )
  assert.deepEqual(logistic, { ...adjusted, outcome: 'c6', event: 0 })
  assert.deepEqual(change('Switch the outcome to score', logistic), adjusted)
  assert.throws(() => change('Use label as outcome', adjusted), /ambiguous/)
  assert.throws(() => change('Use age as the outcome', adjusted), /already/)
  assert.throws(
    () => change('Use response as outcome and report the mean difference', adjusted),
    /logistic/,
  )
})

test('same-file questions can start a new analysis without claiming a refit', () => {
  for (const q of [
    'Is age associated with score in this dataset?',
    'Using the same file, compare score by arm.',
    'In the same table, does age predict response adjusting for body_mass?',
  ])
    assert.ok(proposeRevision(q, settings).newStudy)
  for (const q of [
    'Explain this model',
    'Find papers about age in this dataset',
    'Do not use this table',
    'Is age associated with score?',
  ])
    assert.equal(proposeRevision(q, settings), undefined)
})

test('numerical verification catches wrong coefficients, offsets and invalid intervals', () => {
  const x = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
  for (const binary of [false, true]) {
    const y = binary ? [1, 0, 0, 1, 0, 1, 0, 1, 1, 0] : [3, 2, 6, 7, 4, 9, 8, 9, 6, 4]
    const fit = binary ? logisticModel(y, [x]) : linearModel(y, [x])
    checkFit(y, [x], fit.terms, fit)
    const term = fit.terms[0]
    for (const bad of [
      { ...term, estimate: term.estimate + 0.01 },
      { ...term, lower: term.upper + 1 },
    ])
      assert.throws(() => checkFit(y, [x], [bad], fit), /numerical check/)
    const shifted = binary
      ? { prob: fit.prob.map((p) => (2 * p) / (1 + p)) }
      : { residuals: fit.residuals.map((r) => r + 0.1) }
    assert.throws(() => checkFit(y, [x], fit.terms, shifted), /numerical check/)
  }
})
