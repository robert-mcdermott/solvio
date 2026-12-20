import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  searchInventory,
  shortlist,
  pipelineExampleIntent,
  pipelineDestination,
  repeatWorkflowRequest,
  workflowFollowup,
} from '../src/nfcore.ts'
import { chatMenu } from '../src/skillCatalog.ts'

const rows = [
  {
    name: 'example',
    version: '2.0.0',
    summary: 'Contrast gene expression',
    topics: ['single-cell', 'rna-seq'],
    published: '2025-01-02',
    inputs: ['Matrix'],
  },
  {
    name: 'rnaseq',
    version: '3.0.0',
    summary: 'Bulk RNA measurements',
    topics: ['rna-seq'],
    published: '2025-01-01',
    inputs: [],
  },
]
test('inventory is independent of developer review access', () => {
  const menu = (q) => chatMenu(q, false, false, true, false, false, true).map(([cmd]) => cmd)
  assert.deepEqual(menu('/nf'), ['/nfcore'])
  assert.deepEqual(menu('/pi'), [])
  assert.deepEqual(menu('see /nfcore'), [])
})

test('filter by task, normalized topic or reviewed input without changing snapshot order', () => {
  const matches = (query, format = '', sort = 'recent') =>
    searchInventory(rows, query, format, sort).map((p) => p.name)
  assert.deepEqual(matches('single cell expression'), ['example'])
  assert.deepEqual(matches('NF-CORE/rnaseq'), ['rnaseq', 'example'])
  assert.deepEqual(matches('rna', 'Matrix'), ['example'])
  assert.deepEqual(matches('rna', 'FASTQ'), [])
  assert.deepEqual(matches('', '', 'name'), ['example', 'rnaseq'])
  assert.deepEqual(matches(''), ['example', 'rnaseq'])
  assert.deepEqual(matches('???'), [])
  assert.equal(rows[0].name, 'example')
})
test('save only the shortlist and its provenance, without enabling execution', () => {
  const result = shortlist(
    { pipelines: rows, source: 'bundled', sha256: 'a'.repeat(64), recorded: '2025-04-05' },
    [rows[1]],
  )
  assert.equal(result.pipelines.length, 1)
  assert.equal(result.pipelines[0].name, 'rnaseq')
  assert.equal(result.pipelines[0].execution, 'disabled')
  assert.equal(result.pipelines[0].validation, 'untested')
  assert.equal(result.sha256, 'a'.repeat(64))
  assert.equal(rows[1].execution, undefined)
})

test('a module comparison preserves untested pipeline status on export', () => {
  const item = { ...rows[0], moduleCheck: 'Tested on synthetic data' }
  const [saved] = shortlist({ pipelines: [item] }, [item]).pipelines
  assert.equal(saved.moduleCheck, item.moduleCheck)
  assert.equal(saved.validation, 'untested')
  assert.equal(saved.execution, 'disabled')
})

test('a synthetic workflow check never enables the release', () => {
  const item = { ...rows[0], workflowCheck: 'Synthetic log₂ matrix' }
  const [saved] = shortlist({ pipelines: [item] }, [item]).pipelines
  assert.equal(saved.workflowCheck, item.workflowCheck)
  assert.equal(saved.validation, 'adapted-synthetic-example')
  assert.equal(saved.execution, 'disabled')
})

test('lab decisions stay out of the portable release shortlist', () => {
  const item = { ...rows[0], labReview: { approved: true, profile: 'example', fingerprint: 'abc' } }
  const [saved] = shortlist({ pipelines: [item] }, [item]).pipelines
  assert.equal(Object.hasOwn(saved, 'labReview'), false)
  assert.equal(saved.execution, 'disabled')
  assert.equal(item.labReview.approved, true)
})

test('try the synthetic pipeline without diverting research or manual instructions', () => {
  for (const text of [
    'can you run the nextflow pipeline differential abundance with some sample data so I can see how it works?',
    'Run nf-core/differentialabundance',
    'Test a Nextflow pipeline with some random/sample data',
    'Run a Nextflow workflow on synthetic data',
    'Please try the differential abundance workflow on test data',
  ])
    assert.ok(pipelineExampleIntent(text), text)
  for (const text of [
    'How do I run nf-core/differentialabundance?',
    'Find papers on the differential abundance pipeline',
    'Show me the Nextflow differentialabundance command',
    'Run differential abundance on my data',
    'Run the Nextflow differential abundance pipeline on the attached file',
    'Run another pipeline',
    'Run the Nextflow RNA-seq pipeline with sample data',
    'Run a Nextflow pipeline on my data',
  ])
    assert.ok(!pipelineExampleIntent(text), text)
})

test('requests identify the intended sample without substituting an unknown pipeline', () => {
  for (const prompt of [
    'Can you run a Nextflow pipeline with some sample data?',
    'Please run a small Nextflow demo.',
    'Run a Nextflow pipeline',
    'I’d like to test Nextflow with synthetic data',
    'Try a Nextflow workflow on random/sample data so I can see how it works',
  ])
    assert.equal(pipelineExampleIntent(prompt), 'sample', prompt)

  assert.equal(pipelineExampleIntent('Run the week 8 fatigue workflow'), 'week8')
  assert.equal(pipelineExampleIntent('Can you please run the Nextflow fatigue sample?'), 'week8')
  assert.equal(
    pipelineExampleIntent('Run nf-core/differentialabundance with synthetic data'),
    'differentialabundance',
  )
  for (const prompt of [
    'Run my RNA-seq Nextflow pipeline with sample data',
    'Run nf-core/rnaseq with differential abundance as a follow-up',
    'Run a Nextflow demo on our samples',
    'Run the differential abundance pipeline using the attached table',
    'Show me papers about the Nextflow fatigue workflow',
    'Run the Nextflow workflow on sample data.csv',
    'Run nf-core/differentialabundance v1.0.0',
    'Show me how to run nf-core/differentialabundance',
    'Do not start a Nextflow demo',
    'Run it',
  ])
    assert.equal(pipelineExampleIntent(prompt), undefined, prompt)
})

test('text follow-ups only point to the current decision controls', () => {
  assert.match(
    workflowFollowup('Run it', { action: 'preview', availability: 'ready' }),
    /Approve plan/,
  )
  assert.match(
    workflowFollowup('Go ahead', { action: 'approve', runner: {} }),
    /Run synthetic workflow/,
  )
  assert.match(
    workflowFollowup('Run it now', { action: 'propose', launchEnabled: true }),
    /Confirm proposal/,
  )
  assert.match(workflowFollowup('Proceed', { action: 'confirm' }), /Check runner readiness/)
  assert.match(workflowFollowup('Launch', { action: 'readiness' }), /unavailable/)
  assert.equal(workflowFollowup('Launch', { action: 'launch' }), undefined)
  assert.equal(
    workflowFollowup('Run it again with a larger dataset', { action: 'preview' }),
    undefined,
  )
  assert.equal(workflowFollowup('Run it'), undefined)
})

test('repeating a verified personal sample starts at review only', () => {
  const completed = { action: 'launch', result: { session: 'verified' } }
  assert.equal(repeatWorkflowRequest('Run it again', completed), true)
  assert.equal(repeatWorkflowRequest('Please repeat the run.', completed), true)
  assert.equal(repeatWorkflowRequest('Run it again with my own data', completed), false)
  assert.equal(repeatWorkflowRequest('Run it again', { action: 'launch' }), false)
  assert.equal(repeatWorkflowRequest('Run it again', { action: 'approve' }), false)
  assert.equal(repeatWorkflowRequest('Run it again', { action: 'execute', result: {} }), false)
})

test('chat opens options or the requested reference, never a substitute job', () => {
  assert.equal(pipelineDestination('Submit my Nextflow workflow via Slurm'), null)
  assert.equal(pipelineDestination('Run nf-core/ampliseq'), 'ampliseq')
  assert.equal(pipelineDestination('Run a Nextflow demo with sample data'), null)
  assert.equal(
    pipelineDestination('Run nf-core/differentialabundance on my data'),
    'differentialabundance',
  )
  assert.equal(
    pipelineDestination('Run the Nextflow differential abundance pipeline on synthetic data.'),
    'differentialabundance',
  )
  assert.equal(pipelineDestination('How do I run nf-core/ampliseq?'), undefined)
  assert.equal(pipelineDestination('Show me papers about Nextflow'), undefined)
  for (const availability of ['offline', 'disabled', 'paused', 'busy', undefined]) {
    assert.match(workflowFollowup('run it', { action: 'preview', availability }), /cannot launch/)
  }
  assert.match(
    workflowFollowup('go ahead', { action: 'propose', launchEnabled: false }),
    /unavailable/,
  )
})
