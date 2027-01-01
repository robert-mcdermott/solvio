import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  chatMenu,
  automaticFollowup,
  comparisonParent,
  investigationRequest,
  chatSkill,
  commands,
  suggestion,
  checkParticipants,
  publication,
} from '../src/skillCatalog.ts'
import { parseTable, sampleTable } from '../src/dataset.ts'

test('only registered suggestions are accepted and abstentions survive', () => {
  const plan = { toolId: 'suggest_skill', toolVersion: 1 }
  for (const skill of [
    null,
    'compare_studies',
    'paired_outcomes',
    'forest_plot',
    'kaplan_meier',
    'differential_expression',
  ])
    assert.equal(suggestion({ ...plan, plan: { skill } }), skill)
  for (const skill of ['constructor', 'unexpected', {}, ''])
    assert.throws(() => suggestion({ ...plan, plan: { skill } }))
  assert.throws(() => suggestion({ ...plan, toolVersion: 2, plan: { skill: 'compare_studies' } }))
  assert.equal(publication({ source: { kind: 'Project file' } }), false)
  assert.equal(publication({ source: { kind: 'PubMed' } }), true)
})
test('pairing checks all participant IDs, including rows missing an outcome', () => {
  const table = parseTable(sampleTable, ',')
  const plan = { x: 'c2', y: 'c3' }
  assert.equal(checkParticipants(table, 'c1', plan), '')
  assert.match(checkParticipants(table, '', plan), /Select/)
  assert.match(checkParticipants(table, 'c2', plan), /distinct/)
  table.rows[3][0] = ' 1 '
  assert.match(checkParticipants(table, 'c1', plan), /rows 1 and 4/)
  for (const marker of ['', 'NA', 'n\/a', 'Null']) {
    table.rows[3][0] = marker
    assert.match(checkParticipants(table, 'c1', plan), /Missing participant ID in data row 4/)
  }
})

test('ordinary chat offers a single clear local analysis or an explicit shortcut', () => {
  for (const [cmd, id] of Object.entries(commands))
    assert.equal(chatSkill(cmd + ' check this', true), id)
  for (const [question, skill] of [
    ['Create a volcano plot', 'differential_expression'],
    ['Which genes are differentially expressed between my groups?', 'differential_expression'],
    ['Plot survival by cohort with numbers at risk', 'kaplan_meier'],
    ['Plot survival by cohort with competing risks', 'kaplan_meier'],
    ['Fit a Cox model', 'kaplan_meier'],
    ['Fit Fine-Gray regression by arm', 'kaplan_meier'],
    ['Compare cause-specific hazards', 'kaplan_meier'],
    ['Draw a forest plot', 'forest_plot'],
    ['Compare my saved publications', 'compare_studies'],
    ['Check paired outcomes', 'paired_outcomes'],
  ]) {
    assert.equal(chatSkill(question), skill)
    assert.equal(chatSkill(question, true), undefined)
  }
  for (const q of [
    'Plot survival with delayed entry',
    'Explain how to make a volcano plot',
    'What does a volcano plot show?',
    'Find papers about survival analysis',
    'Create a forest plot and a volcano plot',
    '/forestx',
    'constructor',
  ])
    assert.equal(chatSkill(q), undefined)
})
test('shortcuts are scoped to available actions and standalone triggers', () => {
  const menu = (s, project = false, file = false, enabled = true) =>
    chatMenu(s, project, file, enabled).map((x) => x[0])
  assert.deepEqual(menu('/'), [...Object.keys(commands), '/context', '/compact'])
  assert.deepEqual(menu('/su'), ['/survival'])
  assert.deepEqual(menu('Read @'), ['@file', '@data'])
  assert.deepEqual(menu('Read @', false, 'result'), ['@data'])
  assert.deepEqual(menu('Read @data', false, true), [])
  assert.deepEqual(menu('Read @p', true), ['@project'])
  assert.deepEqual(menu('@', true, true), ['@project'])
  assert.deepEqual(menu('/', false, true, false), ['/context', '/compact'])
  for (const s of ['foo@', 'email@data', 'ng/ml', '/usr/lib', '/paired samples', 'Read @data now'])
    assert.deepEqual(menu(s), [])
})

test('offer @result only in eligible conversations, even when switching saved charts', () => {
  assert.deepEqual(
    chatMenu('What changed? @res', false, true, false, true).map(([key]) => key),
    ['@result'],
  )
  assert.deepEqual(chatMenu('@result', false, false, true), [])
  assert.deepEqual(chatMenu('team@result', false, false, true, true), [])
})

test('the pipeline shortcut requires a workspace with review access', () => {
  assert.deepEqual(chatMenu('/pi', true, false, true), [])
  assert.deepEqual(
    chatMenu('/pi', true, false, true, false, true).map(([cmd]) => cmd),
    ['/pipeline'],
  )
  assert.deepEqual(chatMenu('Discuss /pipeline', true, false, true, false, true), [])
})

test('Auto investigation requires explicit intent and respects Fast chat', () => {
  assert.equal(
    investigationRequest('/investigate How are endpoints reported?', false),
    'How are endpoints reported?',
  )
  assert.equal(investigationRequest('Investigate trial endpoints', false), undefined)
  assert.equal(
    investigationRequest('Please investigate rehabilitation', true),
    'Please investigate rehabilitation',
  )
  assert.equal(investigationRequest('Explain how to investigate a trial', true), undefined)
  assert.equal(investigationRequest('Do not investigate this', true), undefined)
  assert.equal(chatMenu('/inv', false, false, true).length, 0)
  assert.equal(
    chatMenu('/inv', false, false, true, false, false, false, false, true)[0][0],
    '/investigate',
  )
})

test('standalone review requests can be planned without silently changing Fast chat', () => {
  for (const question of [
    'Could you do a literature review on survivorship?',
    'Conduct deep research into outcome measures',
  ]) {
    assert.equal(investigationRequest(question, true), question)
    assert.equal(investigationRequest(question, false), undefined)
  }
  assert.equal(
    investigationRequest('Explain how to do a literature review on asthma', true),
    undefined,
  )
})

test('plan is offered only when a standalone goal can be reviewed', () => {
  const menu = (enabled) =>
    chatMenu('/pl', false, false, true, false, true, true, true, true, enabled)
  assert.deepEqual(
    menu(true).map(([id]) => id),
    ['/plan'],
  )
  assert.deepEqual(menu(false), [])
})

test('a comparison can follow the evidence directly from the composer', () => {
  for (const text of [
    'How consistent is the evidence that exercise improves sleep in adults with cancer?',
    'Synthesize the literature on shift work and metabolic risk.',
    'Are there null findings for air pollution and asthma?',
    'Do studies agree on the duration of benefit?',
    'Compare the primary outcome hazard ratios and 95% confidence intervals from the 2018 SAMPLE trial of stroke rehabilitation and its replication.',
    'Do the effect estimates differ across trials?',
  ]) {
    assert.equal(investigationRequest(text, true), text)
    assert.equal(investigationRequest(text, false), undefined)
    assert.equal(automaticFollowup(text), true)
  }
  for (const text of [
    'How do I compare studies on movement?',
    'Rewrite this review of the literature',
    'Compare studies using my data',
    'Compare these papers and summarize the evidence',
    'Review studies published in the past year',
    'Do not search. Compare published findings.',
    'Find papers on lung cancer',
    'Compare hazard ratios across our private cohorts.',
    'How can I compare confidence intervals between trials?',
    'Review studies on ClinicalTrials.gov',
  ])
    assert.equal(automaticFollowup(text), false)
})

test('public review questions and explicit comparisons use linked investigations', () => {
  const cases = ['public_investigation', 'open_investigation', 'update'].flatMap((suite) =>
    JSON.parse(
      readFileSync(new URL('../../benchmarks/' + suite + '_questions.json', import.meta.url)),
    ),
  )
  const prior = {
    status: 'complete',
    mode: 'investigation',
    id: 'prior',
    project_origin: 'project',
    sources: [{}],
    searches: [{ kind: 'PubMed' }],
    plan: {
      orchestrated: true,
      checkpoint: 'approved',
      finished: ['initial'],
      policy: 'current',
      discovery: { limit: 2, review: true, priority: 'gaps' },
    },
  }
  for (const q of [
    'What was the overall estimate in that updated meta-analysis of exercise and sleep?',
    'What did the update to that review find?',
    'Did the results change in that trial’s five-year follow-up?',
  ]) {
    assert.equal(investigationRequest(q, true), q)
    assert.equal(comparisonParent(q, prior, 'current', 'project'), prior)
    assert.equal(comparisonParent(q, prior, 'current', 'other'), undefined)
    assert.equal(comparisonParent(q + ' Without searching.', prior, 'current', 'project'), undefined)
  }
  for (const { questions } of cases) {
    for (const q of questions) {
      assert.equal(investigationRequest(q, true), q)
      assert.equal(automaticFollowup(q), true)
    }
    const parent = (q, change = {}) =>
      comparisonParent(q, { ...prior, ...change }, 'current', 'project')
    const [first, next] = questions
    assert.equal(parent(first), undefined)
    assert.equal(parent(next).id, prior.id)
    assert.equal(parent(next.replace(/^Compare (that(?: trial)?) /, 'How does $1 compare ')).id, prior.id)
    assert.equal(parent(next, { plan: { ...prior.plan, findingRef: {} } }), undefined)
    for (const change of [
      { mode: 'chat' },
      { project_origin: null },
      { sources: [] },
      { status: 'failed' },
      { searches: [{ kind: 'ClinicalTrials.gov' }] },
      ...[
        { policy: 'previous' },
        { finished: [] },
        { checkpoint: 'ready' },
        { evidencePlan: true },
        { discovery: { databases: ['ClinicalTrials.gov'] } },
      ].map((fields) => ({ plan: { ...prior.plan, ...fields } })),
    ])
      assert.equal(parent(next, change), undefined)
  }
  for (const q of [
    'Explain how to report a systematic review.',
    'What is a meta-analysis of sensitivity and specificity?',
    'Compare that with our private systematic review.',
    'Compare that with a systematic review using my data.',
    'Do not search. Compare that with a pooled analysis.',
  ])
    assert.equal(investigationRequest(q, true), undefined)
})

test('a question that looks for public data does not start a table tool', () => {
  for (const q of [
    'Which public datasets in cBioPortal could show whether PTEN loss goes with shorter time to recurrence?',
    'Is there a public dataset of bladder tumors to compare survival by FGFR3 mutation?',
    'Find a dataset that can show survival by stage',
    'Compare survival by TP53 mutation in cBioPortal',
    'In our data, survival differs by stage. Is there a public dataset to check that?',
  ])
    assert.equal(chatSkill(q), undefined, q)
  // One’s own table still opens the tool.
  for (const q of [
    'Plot survival by arm for any patient cohort in this table',
    'Show a Kaplan-Meier curve for the public data in my table',
    'Run a survival analysis by treatment, are there differences between the cohorts?',
  ])
    assert.equal(chatSkill(q), 'kaplan_meier', q)
  assert.equal(
    chatSkill('Make a volcano plot of differentially expressed genes, which dataset column is used?'), 'differential_expression',
  )
  assert.equal(chatSkill('Compare survival by treatment in my dataset'), 'kaplan_meier')
  // The samples of a saved public study are confirmed first.
  const asked = ' Show the Kaplan-Meier curves for both groups'
  for (const name of ['luad_tcga/luad_tcga_samples.csv', 'Cells/kidney_cells.h5ad'])
    assert.equal(chatSkill('@me/Public%20data/' + name + asked), undefined, name)
  assert.equal(chatSkill('@me/trial.csv' + asked), 'kaplan_meier')
  assert.equal(chatSkill('Plot a Kaplan-Meier curve'), 'kaplan_meier')
})
