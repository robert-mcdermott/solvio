import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  asksAboutData,
  analysisGoal,
  needsAnalysisPlan,
  suggestTool,
} from '../src/toolSuggestions.ts'

const sources = ['PubMed', 'NIH RePORTER', 'ClinicalTrials.gov', 'Web']

test('only explicit table and literature goals offer the linked comparison', () => {
  const plot = 'Plot the correlation between exercise and sleep in my CSV'
  const goal = plot + ', then compare with published studies.'
  assert.equal(analysisGoal(goal), plot)
  assert.equal(suggestTool(goal, sources).id, 'plan_browser')
  assert.equal(suggestTool(goal, sources).evidence, true)
  assert.equal(suggestTool(goal, []), undefined)
  assert.equal(suggestTool(plot, []).evidence, false)
  const many = 'Summarize baseline and plot a scatter graph with follow-up in my TSV'
  assert.equal(
    suggestTool(many + '. Search PubMed for related findings.', sources).id,
    'plan_workflow',
  )
  assert.equal(analysisGoal(many), many)
})

test('method suggestions keep the data method separate from study comparison', () => {
  for (const [task, id] of [
    ['Plot a Kaplan–Meier curve', 'kaplan_meier'],
    ['Generate a volcano plot', 'differential_expression'],
    ['Check protein intensities', 'proteomics'],
    ['Plot GWAS results', 'association'],
  ]) {
    const plan = suggestTool(task + ' from my CSV and compare with papers.', sources)
    assert.equal(plan?.id, id)
    assert.ok(plan.evidence)
  }
})

test('a focused lookup keeps the requested sources and never substitutes web', () => {
  assert.deepEqual(suggestTool('Find papers and clinical trials on sleep', sources), {
    kind: 'search',
    sources: ['PubMed', 'ClinicalTrials.gov'],
  })
  assert.equal(suggestTool('Find papers and clinical trials on sleep', ['PubMed']), undefined)
  assert.deepEqual(suggestTool('Show NIH grants for sleep research', sources).sources, [
    'NIH RePORTER',
  ])
  assert.deepEqual(
    suggestTool('Review conflicting published studies on sleep', ['PubMed', 'Web']),
    { kind: 'investigation', sources: ['PubMed'] },
  )
})

test('avoid taking over explanatory questions, opted-out lookups and commands', () => {
  for (const text of [
    '/plan plot a scatter plot in my CSV',
    'How do I plot the correlation in my CSV?',
    'Explain how to find papers on sleep.',
    'Plot the correlation in my CSV but do not search PubMed',
    'Plot the correlation in my CSV. No PubMed.',
    'Find papers without a public search',
    'Summarize my spreadsheet of papers',
    'Plot a volcano plot from my raw counts CSV and compare with the literature',
    'Find papers on a Nextflow pipeline',
    'Thanks, that was helpful',
    'Find papers ' + 'a'.repeat(2001),
  ])
    assert.equal(suggestTool(text, sources), undefined, text)
})

test('recognizes a described table without requiring a file extension', () => {
  const goal =
    'Make a volcano plot from my normalized log2 gene expression table with two independent groups and compare a finding with the literature.'
  const plan = suggestTool(goal, sources)
  assert.equal(plan?.id, 'differential_expression')
  assert.equal(plan.evidence, true)
})

test('analysis questions about owned data stay out of literature retrieval', () => {
  for (const q of [
    'Can you analyze my cohort data and help me choose an appropriate comparison?',
    'What statistical test should we use for our clinical outcomes table?',
    'Can you graph the values in this CSV?',
  ])
    assert.ok(needsAnalysisPlan(q), q)
  for (const q of [
    'How do I analyze my CSV?',
    'Explain this data',
    'Find papers that compare cohort studies',
    'Do not analyze my data',
    '/plan analyze my data',
  ])
    assert.ok(!needsAnalysisPlan(q), q)
})

test('non-command questions about an owned table invite local review', () => {
  for (const q of [
    'Do resting pulse and activity track together in our cohort?',
    'Is retention lower at rural sites in this spreadsheet?',
    'What stands out in my longitudinal measurements?',
    'Which visits are missing in our follow-up data?',
    'How strongly is waist circumference associated with age in my CSV?',
    'Can you make sense of our results?',
  ])
    assert.equal(asksAboutData(q), true, q)
  for (const q of [
    'Which publications cite our cohort?',
    'What is a cohort study?',
    'Do not analyze my dataset.',
    'Write a data dictionary for my table.',
    'How do I prepare my measurements?',
    '/plan Explore my data',
    'Are rural patients underrepresented in asthma studies?',
  ])
    assert.equal(asksAboutData(q), false, q)
})

test('two-column chart requests open the table picker directly', () => {
  for (const text of [
    'Make a box plot of cholesterol by arm from my CSV',
    'Plot cholesterol against age in my table',
  ]) assert.equal(suggestTool(text, [])?.id, 'plan_browser')
})

test('one-sample interval requests stay with local analysis and preserve the requested statistic', () => {
  for (const goal of [
    'Bootstrap the median of systolic pressure in my table',
    'Estimate the median cholesterol with a 95% bootstrap confidence interval',
    'Calculate a 95% bootstrap CI for median pressure from my CSV',
    'Estimate median pressure with a 95% confidence interval using our data',
  ]) {
    const plan = suggestTool(goal, sources)
    assert.equal(plan?.id, 'plan_browser', goal)
    assert.match(plan.name, /Bootstrap interval for the median/)
  }
})
