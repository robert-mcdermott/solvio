import assert from 'node:assert/strict'
import test from 'node:test'
import { explainPipeline, pipelineRequest } from '../src/storedPipeline.ts'

test('directed curve questions use a single table and keep the requested direction', () => {
  const want = { format: 'csv', field: 'Marker', predictors: ['Age'], method: 'pipeline' }
  const big = 16 * 1024 ** 2 + 1
  for (const goal of [
    'How does Marker vary with Age in this table?',
    'Does Age predict Marker in this table?',
    'From storage, model Marker as a function of Age in this table.',
    'Use R and Python to model Marker against Age in this table',
    'Run an R and Python pipeline on this table: model Marker as a function of Age',
    'How does Marker vary with Age in this table? Check for curvature.',
    'In this table, plot Marker vs Age and check for curvature',
    'Model Marker against Age in this table from storage and write a report.',
  ])
    assert.deepEqual(
      pipelineRequest('panel.csv', /predict|table\?$/.test(goal) ? big : 300, goal),
      want,
      goal,
    )
  assert.deepEqual(
    pipelineRequest('panel.h5', 300, 'How does /obs/Marker vary with /obs/Age in this table?'),
    { ...want, format: 'hdf5', field: '/obs/Marker', predictors: ['/obs/Age'] },
  )
  assert.deepEqual(pipelineRequest('panel.parquet', 300, 'Fit Marker on Age in this table'), {
    ...want,
    format: 'parquet',
  })
})

test('do not substitute unadjusted adaptive analysis or override execution choices', () => {
  for (const goal of [
    'What is the association between Age and Marker in this table?',
    'Plot Marker vs Age in this table adjusting for sex',
    'Does Age predict Marker among smokers in this table?',
    'Plot Marker vs Age by visit in this table',
    'Plot Marker vs Age in this table using a remote worker',
    'How does Marker vary with Age in this table in browser only?',
    'Plot Marker versus Age and Weight in this table',
    'Please do not run a model on this table',
    'Model Age from Age in this table',
    'Plot Marker vs Age in this table without saving results',
    'Plot Marker vs Age in this table. Verify in R and Python.',
  ])
    assert.equal(
      pipelineRequest('panel.csv', goal.includes('Verify') ? 500 : 32 * 1024 ** 2, goal),
      undefined,
      goal,
    )
  assert.equal(pipelineRequest('panel.csv', 500, 'Plot Marker vs Age in this table'), undefined)
  assert.equal(
    pipelineRequest('panel.xlsx', 500, 'Plot Marker vs Age in this table from storage'),
    undefined,
  )
})

test('distinguish a reversal from a small contrast and a failed second model', () => {
  const base = {
    outcome: 'Marker',
    predictor: 'Age',
    used: 100,
    missing: 2,
    change: 0,
    se: 1,
    lower_x: 20,
    upper_x: 60,
    center: 40,
    scale: 10,
    minimum: 10,
    maximum: 70,
    signal: 0.3,
    fits: [
      { degree: 1, coefficients: [3, 0], rmse: 5 },
      { degree: 2, coefficients: [0, 0, 1], rmse: 3 },
    ],
    selected: 2,
  }
  const lines = explainPipeline(base)
  assert.match(lines[1], /includes zero.*minimum.*Age = 40/)
  const other = explainPipeline({
    ...base,
    selected: 1,
    fits: [base.fits[0], { ...base.fits[1], rmse: 4.95 }],
  })
  assert.doesNotMatch(other[1], /minimum/)
  assert.match(other[3], /linear model was retained/)
})
