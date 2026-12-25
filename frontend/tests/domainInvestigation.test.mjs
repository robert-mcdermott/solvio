import test from 'node:test'
import assert from 'node:assert/strict'
import { localMethodsRequest, methodsRequest, methodsTerms } from '../src/domainInvestigation.ts'

test('robustness checks stay local unless the researcher asks for literature', () => {
  for (const q of [
    'How robust are these results?',
    'Are my results robust?',
    'Check our conclusions for robustness',
    'Please check the robustness of this analysis',
    'Do these findings hold up?',
    'How reliable are my results, without searching?',
  ]) {
    assert.equal(localMethodsRequest(q), true)
    assert.equal(methodsRequest(q), false)
  }
  for (const q of [
    'How robust are these results? Check the literature for alternative explanations.',
    'Check the literature for alternative explanations.',
    'Check PubMed for evidence on informative dropout in our analysis',
    'Investigate competing explanations for these findings using published papers',
  ]) {
    assert.equal(localMethodsRequest(q), false)
    assert.equal(methodsRequest(q), true)
  }
  for (const q of [
    'Are these estimates consistent with published estimates?',
    'Check this effect against PMID 12345678 and investigate sensitivity.',
    'Check the reliability of my results without a literature search.',
    'Does this model predict well?',
    'Compare this fit with @me/validation.csv',
    'Run pathway enrichment and check sensitivity against published papers',
  ]) {
    assert.equal(methodsRequest(q), false)
    assert.equal(localMethodsRequest(q), false)
  }
})

test('methods searches require a saved real result and fixed public terms', () => {
  const source = {
    mode: 'chat',
    status: 'complete',
    project_origin: 'A',
    plan: { savedAnalysis: true },
    attachment: { figure: { kind: 'survival', endpoint: 'private' }, chart: { synthetic: false } },
  }
  assert.deepEqual(methodsTerms(source, 'A'), ['survival analysis', 'sensitivity analysis'])
  assert.equal(methodsTerms(source, 'B'), undefined)
  for (const plan of [
    { savedAnalysis: false },
    { savedAnalysis: true, analysisRef: 'abc' },
    { savedAnalysis: true, recoveredRef: {} },
  ]) {
    assert.equal(methodsTerms({ ...source, plan }, 'A'), undefined)
  }
  source.attachment.chart.synthetic = true
  assert.equal(methodsTerms(source, 'A'), undefined)
})
