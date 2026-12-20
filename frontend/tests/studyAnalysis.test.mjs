import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { profile } from '../src/descriptive.ts'
import { studyColumns, studyIntent, prepareStudy, runStudy } from '../src/studyAnalysis.ts'
import { studyScript } from '../src/studyScript.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { makeRecord, replayCalculation } from '../src/chatReplay.ts'
import { tableFigure } from '../src/chatFigures.ts'

const data =
  'participant_id,arm,CRP,age\n1,A,2,7\n2,A,4,4\n3,A,5,4\n4,B,6,1\n5,B,9,9\n6,B,11,6\n7,B,17,10\n8,B,NA,8\n9,,12,NA'
const table = (input = data) => ({
  ...parseTable(input, ','),
  sha256: 'f'.repeat(64),
  name: 'private.csv',
  delimiter: ',',
})
const goal = 'Does CRP differ by arm in my CSV? Include a plot and report.'
const columns = (q, input = table()) => studyColumns(profile(input, 'common'), q)
const { plan } = columns(goal)
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-11, String(a) + ' vs ' + b)

test('select a mean contrast by name and validate unequal sample sizes against stats::t.test', () => {
  assert.equal(suggestTool(goal, [])?.id, 'plan_browser')
  assert.equal(plan.x, 'c3')
  assert.equal(plan.y, 'c2')
  const prepared = prepareStudy(table(), plan)
  assert.equal(prepared.included, 7)
  assert.equal(prepared.method, 'welch')
  const { report, snapshot } = runStudy(table(), plan, 'welch')
  const { effect } = report
  close(effect.difference, 10.75 - 11 / 3)
  close(effect.df, 3.8085005903188)
  close(effect.t, 2.8508085013485)
  close(effect.p, 0.04910642107909)
  close(effect.lower, 0.04579140901313751)
  close(effect.upper, 14.12087525765353)
  assert.match(snapshot.text, /B minus A/)
  assert.match(snapshot.text, /7 of 9 rows analyzed/)
  assert.equal(snapshot.chart.rows.length, 2)
  assert.equal(runStudy(table(), plan, 'distributions').report.effect, null)
})

test('correlation uses complete pairs and midranks, with exact missing counts', () => {
  const { plan } = columns('How strongly is age associated with CRP in our data?')
  const { report } = runStudy(table(), plan, 'correlation')
  assert.equal(report.column.name, 'age')
  assert.equal(report.observed, 7)
  assert.equal(report.missingXOnly, 1)
  assert.equal(report.missingYOnly, 1)
  close(report.pearson, 0.5929628036339482)
  close(report.spearman, 0.4504687313477794)
  assert.throws(() => runStudy(table(), plan, 'welch'))
})

test('independence warnings and unsupported groups cannot be bypassed on replay', () => {
  for (const csv of [
    data.replace('2,A', '1,A'),
    data.replace('3,A', ',A'),
    data.replace('4,B', '4,C'),
    data.replace('participant_id', 'family_id'),
    data.replace('A,4', 'A,2').replace('A,5', 'A,2'),
  ]) {
    const t = table(csv)
    assert.equal(prepareStudy(t, plan).method, 'distributions')
    assert.match(runStudy(t, plan, 'distributions').snapshot.text, /No hypothesis test/)
    assert.throws(() => runStudy(t, plan, 'welch'))
  }
  assert.throws(() => runStudy(table(), { ...plan, x: 'c1' }, 'welch'))
})

test('avoid guessing ambiguous measures, out-of-scope analyses and restricted cohorts', () => {
  const { plan: p } = columns('Do the groups differ in my data?')
  assert.equal(p.x, '')
  for (const q of [
    'Do CRP and age differ by arm after adjusting for age?',
    'Compare paired groups and report',
    'Is CRP associated with age only in group A?',
    'Is CRP higher where age > 50?',
    'Compare group medians with a Wilcoxon test',
    'Plot survival differences',
    'Do not test for differences',
  ])
    assert.equal(studyIntent(q), undefined, q)
  assert.throws(() => studyScript({ ...plan, x: 'c1);stop()' }, 'welch'))
})

test('verify the complete calculation, text and figure and detect method changes', async () => {
  const { report, result, snapshot } = runStudy(table(), plan, 'welch')
  const settings = { kind: 'table', plan, method: 'welch' }
  const run = await makeRecord({ input: table().sha256, settings, report })
  const saved = { ...snapshot, run, figure: tableFigure(result) }
  assert.equal((await replayCalculation(table(), saved)).rebuilt.method, 'welch')
  await assert.rejects(replayCalculation(table(), { ...saved, text: 'different' }))
  await assert.rejects(
    replayCalculation(table(), {
      ...saved,
      run: { ...run, settings: { ...settings, method: 'distributions' } },
    }),
  )
})

test('schema distinguishes an association with a named category from a numeric correlation', () => {
  assert.equal(columns('Is CRP associated with arm in my CSV?').plan.operation, 'groups')
  assert.equal(columns('Compare CRP by arm').plan.y, 'c2')
  assert.equal(columns('Does CRP differ by arm?', table(data.replace('CRP', 'CRP (mg/L)'))).plan.x, 'c3')
  assert.equal(
    columns('Analyze my data and prepare a report', table('arm,response\nA,1\nA,2\nB,4\nB,7')).plan
      .operation,
    'groups',
  )
  assert.equal(
    columns('Analyze my data and prepare a report', table('height,weight\n1,4\n2,5\n3,6')).plan
      .operation,
    'scatter',
  )
})

test('a symmetric comparison keeps uncertainty visible', () => {
  const input = table('arm,score\nA,10\nA,20\nA,30\nB,30\nB,10\nB,20')
  const { plan } = columns('Does score differ by arm?', input)
  const result = runStudy(input, plan, 'welch')
  assert.equal(result.report.effect.p, 1)
  assert.match(result.snapshot.text, /does not establish equivalence/)
})
