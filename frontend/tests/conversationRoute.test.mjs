import { test } from 'node:test'
import assert from 'node:assert/strict'
import { conversationRoute, resumeMode } from '../src/conversationRoute.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { fullPubMedSearch } from '../src/publications.ts'

const sources = ['PubMed', 'ClinicalTrials.gov', 'NIH RePORTER', 'Web search']
const route = (question, prior) =>
  conversationRoute(question, sources, suggestTool(question, sources), prior)

test('lookup requests work without a slash command or planner click', () => {
  for (const question of [
    'what papers have been published on the use of AI with medical imaging in the past year?',
    'what research articles have been published by researchers from Stanford University in the past year?',
    'Use only the PubMed database for papers on imaging',
    'Any recent systematic reviews on continuity of care?',
    'Recent journal articles on adherence?',
  ])
    assert.equal(route(question).mode, 'papers', question)
  assert.equal(route('Which studies are enrolling in Seattle?').mode, 'trials')
  assert.equal(
    route(
      'Which breast cancer trials are open at Example Hospital? Give me a list with registry links.',
    ).mode,
    'trials',
  )
  assert.deepEqual(route('Show me NIH grants for imaging').tools, ['NIH RePORTER'])
  assert.deepEqual(route('Find papers and clinical trials on melanoma').tools, [
    'PubMed',
    'ClinicalTrials.gov',
  ])
  assert.equal(conversationRoute('Find papers on sleep', ['Web search']).unavailable, 'PubMed')
})

test('source changes follow the new question and model-only requests stay private', () => {
  const trial = {
    status: 'complete',
    searches: [{ kind: 'ClinicalTrials.gov' }],
  }
  assert.equal(route('Only phase 3?', trial).mode, 'trials')
  assert.equal(route('What publications cover this?', trial).mode, 'papers')
  for (const question of [
    'Thank you!',
    'Rewrite my abstract',
    'Do not search for clinical trials',
    'Explain this without searching PubMed',
    'No external search, what is AI?',
  ]) {
    assert.deepEqual(route(question, trial), { mode: 'chat', tools: [] })
  }
  assert.equal(resumeMode({ mode: 'chat', plan: {} }), 'research')
  assert.equal(resumeMode({ mode: 'papers', plan: {} }), 'research')
  assert.equal(resumeMode({ mode: 'chat', plan: { noSearch: true } }), 'chat')
  assert.equal(resumeMode({ mode: 'collection', plan: {} }), 'chat')
})

test('open results uses the same PubMed query and ignores linked ID and failed lookups', () => {
  const search = {
    kind: 'PubMed',
    service: 'NCBI',
    query: '"A & B"[Affiliation] AND hasabstract AND 2025/01/01:2026/01/01[dp]',
    count: 1234,
    kept: 6,
  }
  const result = fullPubMedSearch([{ kind: 'PubMed Central', count: null }, search])
  const url = new URL(result.href)
  assert.equal(url.hostname, 'pubmed.ncbi.nlm.nih.gov')
  assert.equal(url.searchParams.get('term'), search.query)
  assert.equal(result.count, 1234)
  for (const patch of [
    { service: 'Europe PMC' },
    { count: null },
    { query: '123,456' },
    { focus: 'Paper #1' },
  ])
    assert.equal(fullPubMedSearch([{ ...search, ...patch }]), undefined)
})

test('distinguish award inventories, open calls, web discovery and publications', () => {
  for (const q of [
    'who many research grants does the Sample Research have?',
    'List grants for imaging',
    'How many grants does Example University have?',
  ])
    assert.deepEqual(route(q).tools, ['NIH RePORTER'])
  for (const q of [
    'Search the web for NIH grants',
    'Find funding opportunities for stroke research',
    'Check the latest guidelines',
    'Look up online conference dates',
  ])
    assert.deepEqual(route(q).tools, ['Web search'], q)
  assert.deepEqual(route('Search for public health informatics').tools, ['PubMed', 'Web search'])
  assert.equal(route('Search for published articles about grant funding').mode, 'papers')
  assert.equal(
    conversationRoute('Browse the internet for conference deadlines', ['PubMed']).unavailable,
    'Web search',
  )
  for (const q of [
    'Search for my patient records',
    'Search for the attached data',
    'Search for imaging using PubMed only',
    'No web search for vitamins',
  ])
    assert.ok(!route(q).tools.includes('Web search'), q)
})

test('a funding deadline follows the public schedule, not the award database', () => {
  const previous = {
    status: 'complete',
    mode: 'research',
    id: 'current',
    sources: [{ kind: 'Web search' }],
    searches: [{ kind: 'Web search' }],
  }
  for (const question of [
    "I'm putting together an R01. When is the next due date for a new application? Please link the official schedule.",
    'When can we submit an NIH fellowship application?',
    'And for a resubmission?',
  ])
    assert.deepEqual(route(question, previous).tools, ['Web search'], question)
  assert.equal(route('What papers compare funding rates?', previous).mode, 'papers')
  assert.equal(route('And for my confidential proposal?', previous).mode, 'chat')
  assert.deepEqual(route('Put those in a table with links.', previous), {
    mode: 'research',
    tools: ['Web search'],
    reuseFrom: 'current',
  })
  assert.equal(route('Find new articles on those grants', previous).reuseFrom, undefined)
})

test('dataset discovery, publication retrieval and follow-up tables are distinct intents', () => {
  const enabled = [...sources, 'GEO', 'UniProt', 'Ensembl']
  const ask = (q, last) => conversationRoute(q, enabled, suggestTool(q, enabled), last)
  const previous = {
    status: 'complete',
    mode: 'research',
    id: 'results',
    sources: [{ kind: 'GEO' }, { kind: 'GEO' }],
    searches: [{ kind: 'GEO' }],
  }
  assert.deepEqual(
    ask('I need public gene expression datasets for human skin. Which include controls?').tools,
    ['GEO'],
  )
  assert.equal(ask('Papers about public gene expression datasets').mode, 'papers')
  assert.equal(ask('Analyze my gene expression dataset').mode, 'chat')
  assert.deepEqual(ask('Find the UniProt entry for human albumin.').tools, ['UniProt'])
  assert.deepEqual(ask('What about liver?', previous).tools, ['GEO'])
  assert.deepEqual(ask('Which of those include healthy controls?', previous), {
    mode: 'research',
    tools: ['GEO'],
    reuseFrom: 'results',
  })
  assert.equal(
    ask('Which of those include healthy controls?', { ...previous, attachment: {} }).reuseFrom,
    undefined,
  )
  assert.equal(ask('Compare those with my data', previous).mode, 'chat')
  assert.equal(ask('Now find published papers on this.', previous).mode, 'papers')
  assert.equal(route('Find GEO datasets on lung function').unavailable, 'GEO')
})

test('an ordinary use of private does not stop a literature search', () => {
  for (const question of [
    'What papers link private insurance to cancer survival?',
    'What papers compare public and private hospitals?',
  ])
    assert.equal(route(question).mode, 'papers', question)
  for (const question of ['What papers explain our private data?', 'Find papers for my confidential proposal'])
    assert.equal(route(question).mode, 'chat', question)
})

test('a finding in one’s own data can be checked in a public study', () => {
  for (const question of [
    'NQO1 is higher in our smokers. Does that hold in another study?',
    'Our data show less CXCL9 after treatment. Is there a public dataset where I can check that?',
    'Do my results replicate in independent cohorts?',
    'Does our finding hold up in another public dataset?',
    'Check our result against another cohort',
    'Find another dataset where our result can be checked',
  ])
    assert.equal(route(question).mode, 'research', question)
  for (const question of [
    'Is this confidential result seen in other studies?',
    'Compare the attached table with other cohorts',
    'Compare another dataset with our samples',
    // Data that the researcher already has, or only talks about.
    'Our results differ between the discovery cohort and the independent cohort. What could explain that?',
    'Why does our data not match the external cohort we collected in 2024?',
    'Does our result hold in our independent cohort?',
    'Our cohort and another cohort from our clinic show different survival. Which test should we use?',
    'How do I merge our samples and another dataset in R?',
    'Should my data be analyzed together with other cohorts?',
    'How should we validate our model in an external cohort?',
    'Write a methods paragraph: our patients were compared to an external cohort.',
    'Summarize our data',
  ])
    assert.equal(route(question).mode, 'chat', question)
})

test('tumors with survival and single cells have collections of their own', () => {
  const enabled = [...sources, 'GEO', 'cBioPortal', 'CELLxGENE']
  const ask = (q, on = enabled) => conversationRoute(q, on, suggestTool(q, on)).tools
  assert.deepEqual(ask('Is there a public dataset of bladder tumors with FGFR3 mutations and survival?'), ['cBioPortal'])
  assert.deepEqual(ask('Which public breast cancer datasets have gene expression and overall survival?'), ['cBioPortal', 'GEO'])
  assert.deepEqual(ask('Is there a public single-cell dataset of the kidney?'), ['CELLxGENE'])
  assert.deepEqual(ask('Find single-nucleus RNA-seq datasets of human heart failure'), ['CELLxGENE'])
  assert.deepEqual(ask('Which public single-cell datasets and tumor studies are there of acute myeloid leukemia?'), ['CELLxGENE', 'cBioPortal'])
  assert.deepEqual(ask('Is there a public single-cell dataset of melanoma?'), ['CELLxGENE'])
  assert.deepEqual(ask('Look in cBioPortal for prostate cancer studies'), ['cBioPortal'])
  assert.deepEqual(ask('What does CELLxGENE have on the lung?'), ['CELLxGENE'])
  // Without the collection, expression data are looked for where they can be.
  assert.deepEqual(ask('Is there a public single-cell expression dataset of the kidney?', [...sources, 'GEO']), ['GEO'])
  assert.deepEqual(ask('I need public gene expression datasets for human skin. Which include controls?'), ['GEO'])
  assert.deepEqual(ask('Papers about survival of patients with bladder tumors'), conversationRoute('Papers about survival of patients with bladder tumors', sources).tools)
})
