import assert from 'node:assert/strict'
import test from 'node:test'
import {
  afterSaving,
  cancerGenes,
  collectionOf,
  copyShare,
  factName,
  factText,
  genesIn,
  isStudy,
  measuredText,
  mentionsOf,
  repeatable,
  sharedText,
  stageText,
  studiesHeading,
  studiesIn,
  studiesNamed,
  studyFacts,
  studyGaps,
  studyLabel,
  studyNumber,
  studyPill,
  studyReason,
  tableText,
  valuesText,
} from '../src/geoStudies.ts'

const study = (more = {}) => ({
  source: 1, accession: 'GSE900001', title: 'Airway cells', state: 'ready', samples: 104,
  method: 'Gene chip', year: '2019', ...more,
})
const found = (...studies) => ({ step: 9, studies })

test('the heading says how many studies fit', () => {
  const yes = study({ fit: 'yes' }), no = study({ fit: 'no' }), partly = study({ fit: 'partly' })
  assert.equal(studiesHeading(found(yes, no, no, no)), 'Four studies looked close. One fits.')
  assert.equal(studiesHeading(found(yes, yes, no)), 'Three studies looked close. Two fit.')
  assert.equal(studiesHeading(found(partly, no)), 'Two studies looked close. One fits partly.')
  assert.equal(studiesHeading(found(no, no)), 'Two studies looked close. None fits.')
  assert.equal(studiesHeading(found(yes)), 'One study fits')
  assert.equal(studiesHeading(found(no)), 'One study looked close, but doesn’t fit')
  assert.equal(studiesHeading(found(study({ state: 'waiting' }), yes)), 'Reading 2 studies')
  assert.equal(studiesHeading(found(study({ state: 'waiting' }))), 'Reading 1 study')
})
test('a study that can’t be used never counts as fitting', () => {
  const cells = study({ fit: 'yes', problem: 'cells', said: 'These are single cells.' })
  assert.equal(studiesHeading(found(cells, cells)), 'Two studies looked close. None fits.')
  assert.deepEqual(studyPill(cells), { text: 'Can’t be used', look: 'plain' })
  assert.equal(studyReason(cells), 'These are single cells.')
})
test('studies without a judgment are only listed', () => {
  assert.equal(studiesHeading({ ...found(study(), study()), unjudged: true }), 'Two studies in GEO')
  assert.equal(studiesHeading(found(study())), 'One study in GEO')
  assert.equal(studyPill(study()), undefined)
})
test('each study has one label', () => {
  assert.equal(studyPill(study({ state: 'waiting' })), undefined)
  assert.equal(studyPill(study({ fit: 'yes' })).text, 'Fits')
  assert.equal(studyPill(study({ fit: 'yes' }), true).text, 'In Files')
  assert.equal(studyPill(study({ fit: 'yes', shares: [{ with: 'GSE2', samples: 3 }] })).text, 'Shares samples')
  assert.equal(studyPill(study({ fit: 'no', shares: [{ with: 'GSE2', samples: 3 }] })).text, 'Doesn’t fit')
  assert.equal(studyPill(study({ state: 'failed', problem: 'away' })).text, 'Not read')
})
test('the reason names every group with its size', () => {
  const s = study({
    groups: [{ name: 'current smokers', samples: 52 }, { name: 'never smokers', samples: 1021 }],
    why: 'With age and sex',
    shares: [{ with: 'GSE2', samples: 1 }, { with: 'GSE3', samples: 4, saved: true }],
  })
  assert.equal(
    studyReason(s),
    'Current smokers (52), never smokers (1,021). With age and sex. 1 sample is also in GSE2. Don’t count both. ' +
      '4 samples are also in GSE3, which is in Files.',
  )
  assert.equal(studyReason(study({ groups: [{ name: 'mRNA high' }, { name: 'b' }] })), 'mRNA high, b.')
  assert.equal(studyReason(study({ why: 'p53 is lost' })), 'p53 is lost.')
  assert.equal(studyReason(study()), '')
  assert.equal(sharedText(study()), '')
  assert.equal(studyFacts(s), 'GSE900001 · 104 samples · Gene chip · 2019')
  assert.equal(studyFacts({ accession: 'GSE1' }), 'GSE1')
})
test('facts keep the authors’ words and say what is blank', () => {
  assert.equal(
    factText({ name: 'smoking', known: 5, values: [['current', 3], ['never', 2]] }, 6),
    'current (3), never (2); blank for 1 sample',
  )
  assert.equal(factText({ name: 'age', known: 6, range: [21, 73.5], words: 2 }, 6), '21 to 73.5; 2 samples with words instead')
  assert.equal(factText({ name: 'Year of Diagnosis', known: 6, range: [2001, 2010] }, 6), '2001 to 2010')
  assert.equal(factText({ name: 'Days to last contact', known: 6, range: [0, 2861] }, 6), '0 to 2,861')
  assert.equal(factText({ name: 'id', known: 6, different: 6, example: 'P1' }, 6), '6 different values, such as “P1”')
  assert.equal(factText({ name: 'day', known: 6, values: [['1', 6]], more: 3 }, 6), '1 (6) and 3 more values')
  assert.equal(factText({ name: 'title', known: 6, pattern: true, values: [['# lesional', 6]] }, 6), '… lesional (6)')
  assert.equal(factText({ name: 'batch', known: 6, values: [['#2', 6]] }, 6), '#2 (6)')
  assert.equal(factName({ name: 'title' }), 'Sample titles')
  assert.equal(factName({ name: 'er: status' }), 'er: status')
})
test('a study says what it lacks before it is saved', () => {
  const table = (more) => ({ source: 'matrix', platform: 'GPL96', samples: 10, lacking: 0, size: 1, name: '', ...more })
  const one = { tables: [table()], without: 0 }
  assert.deepEqual(studyGaps(one), [])
  assert.equal(tableText(one), 'From the study record')
  const two = { tables: [table({ lacking: 2 }), table({ platform: 'GPL97', lacking: 1 })], without: 1 }
  assert.equal(studyGaps(two).length, 3)
  assert.match(studyGaps(two)[0], /^1 sample of this study has no values/)
  assert.match(studyGaps(two)[1], /^3 samples in the table have no values/)
  assert.equal(tableText(two), '2 tables, one for each kind of chip. From the study record')
  assert.equal(tableText({ tables: [] }), 'None that Solvio can use')
})
test('a GEO number is found in what a person pastes', () => {
  assert.equal(studyNumber(' gse18732 '), 'GSE18732')
  assert.equal(studyNumber('https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE18732'), 'GSE18732')
  assert.equal(studyNumber('18732'), 'GSE18732')
  assert.equal(studyNumber('GSM18732'), '')
  assert.equal(studyNumber('see 12 and 13'), '')
  assert.ok(isStudy('GSE1') && !isStudy('GDS1') && !isStudy())
})
test('progress has a share only while a known size is copied', () => {
  assert.equal(copyShare({ stage: 'copying', done: 5, size: 10 }), 50)
  assert.equal(copyShare({ stage: 'copying', done: 12, size: 10 }), 100)
  assert.equal(copyShare({ stage: 'copying', done: 5, size: 0 }), undefined)
  assert.equal(copyShare({ stage: 'checking', done: 5, size: 10 }), undefined)
  assert.equal(stageText({ stage: '' }), 'Waiting for its turn')
  assert.equal(stageText({ stage: 'later' }), stageText({ stage: 'checking' }))
})
test('a question gets the samples before the values', () => {
  const files = [{ id: 'v', name: 'GSE1_values.csv.gz' }, { id: 'x', name: 'other.csv' }, { id: 's', name: 'GSE1_samples.csv' }]
  const both = [{ file: 'v' }, { file: 's' }]
  assert.deepEqual(mentionsOf(both, { files }, true).map((f) => f.id), ['s', 'v'])
  // Without generated programs only the samples can answer.
  assert.deepEqual(mentionsOf(both, { files }, false).map((f) => f.id), ['s'])
})

test('a saved table says where its values and gene names came from', () => {
  const files = 'https://ftp.ncbi.nlm.nih.gov/geo/'
  const say = (more) => valuesText({ rows: 22283, first: 'probe', named: 20000, source: 'matrix', from: files + 'x.gz', ...more })
  assert.equal(
    say({ genes: files + 'platforms/GPLnnn/GPL96/annot/GPL96.annot.gz' }),
    '22,283 probes, from the table in the GEO record. Solvio added gene names from NCBI’s list for this chip.',
  )
  assert.match(say({ genes: files + 'platforms/GPL9nnn/GPL9486/soft/GPL9486_family.soft.gz' }), /maker’s list/)
  assert.equal(
    say({ source: 'authors', first: 'gene_id', from: files + 'suppl/GSE1_normal%20counts.txt.gz' }),
    '22,283 genes, from the authors’ file GSE1_normal counts.txt.gz.',
  )
  assert.match(say({ source: 'counts', first: 'gene_id', genes: files + 'rnaseq_counts/annot/Human.GRCh38.p13.annot.tsv.gz' }), /counted by NCBI .* human genes/)
  assert.match(say({ named: 0, trouble: true }), /damaged, so there are none/)
  assert.match(say({ named: 0 }), /no list of gene names for this chip/)
  assert.match(say({ infinite: 1200 }), / 1,200 values are infinite, as R writes the logarithm of zero\.$/)
  assert.match(say({ infinite: 1, named: 0 }), /for this chip\. 1 value is infinite/)
})

test('GEO numbers in a text can be opened', () => {
  assert.deepEqual(studiesIn('Data are in GSE994 and GSE7895.'), [
    { text: 'Data are in ' }, { text: 'GSE994', study: 'GSE994' }, { text: ' and ' },
    { text: 'GSE7895', study: 'GSE7895' }, { text: '.' },
  ])
  // Samples, series that are longer words and other numbers aren't studies.
  assert.deepEqual(studiesIn('GSM12 and XGSE99'), [{ text: 'GSM12 and XGSE99' }])
  assert.deepEqual(studiesNamed(['GSE994, GSE7895', '', 'again GSE994']), ['GSE994', 'GSE7895'])
})

test('the study behind a finding is never offered to check it', () => {
  const s = study({ first: true, fit: 'yes' })
  assert.equal(studyPill(s, true).text, 'The first data')
  assert.match(studyReason(s), /^The finding comes from this study/)
  assert.match(studiesHeading(found(s, study({ accession: 'GSE2', fit: 'yes' }))), /One fits\.$/)
})

test('a repeat can use studies of its project, of the lab and of the researcher', () => {
  const saved = (accession, project, ...names) => ({
    accession, title: 'Airways', project, folder: 'Public data/' + accession, count: 3,
    files: names.map((name) => ({ file: 'id-' + name, name })),
  })
  const both = (stem) => [stem + '_samples.csv', stem + '_values.csv.gz']
  const list = [
    saved('GSE1', null, ...both('GSE1')), saved('GSE2', 'p', ...both('GSE2')), saved('GSE3', 'lab', ...both('GSE3')),
    saved('GSE4', 'other', ...both('GSE4')), saved('GSE5', null, 'GSE5_samples.csv'),
    // Two kinds of chips are two tables of values.
    saved('GSE6', null, ...both('GSE6_GPL96'), ...both('GSE6_GPL570')),
  ]
  const offered = repeatable(list, 'p', ['GSE1'])
  assert.deepEqual(offered.map((s) => s.title), ['Airways', 'Airways', 'GSE6 GPL96 · Airways', 'GSE6 GPL570 · Airways'])
  assert.deepEqual(offered.map((s) => s.accession), ['GSE2', 'GSE3', 'GSE6', 'GSE6'])
  assert.ok(offered.every((s) => s.files.length === 2))
})

const cells = '0a1b2c3d-0000-4000-8000-00000000000a'

test('a number says which collection it is from', () => {
  assert.equal(collectionOf('GSE1'), 'GEO')
  assert.equal(collectionOf('brca_metabric'), 'cBioPortal')
  assert.equal(collectionOf(cells), 'CELLxGENE')
  assert.equal(collectionOf('metabric'), undefined)
  assert.equal(studyNumber(' BRCA_metabric '), 'brca_metabric')
  assert.equal(studyNumber('https://www.cbioportal.org/study/summary?id=brca_metabric'), 'brca_metabric')
  assert.equal(studyNumber('https://www.cbioportal.org/results?cancer_study_list=ov_tcga&tab=x'), 'ov_tcga')
  assert.equal(studyNumber(`https://cellxgene.cziscience.com/e/${cells}.cxg/`), cells)
  assert.equal(studyNumber('https://example.org/some_page'), '')
  assert.equal(studyLabel(cells, 'Kidney atlas'), 'Kidney atlas')
  assert.equal(studyLabel('GSE1', 'Kidney atlas'), 'GSE1')
})
test('donors and tumors are counted in their own words', () => {
  const donors = study({ accession: cells, donors: 45, samples: undefined, cells: 300123, paper: 'Doe et al. (2021) Cell' })
  assert.equal(studyFacts(donors), 'CELLxGENE · 45 donors · 300,123 cells · Doe et al. (2021) Cell')
  assert.equal(
    studyReason({ ...donors, groups: [{ name: 'disease', samples: 20 }, { name: 'healthy', samples: 1 }] }),
    'Disease (20 donors), healthy (1 donor).',
  )
  const tumors = study({ accession: 'brca_x', genes: [['TP53', 864, 2433], ['PTEN', 3, 90]], why: 'Survival for each patient' })
  assert.equal(
    studyReason(tumors),
    'Survival for each patient. TP53 is mutated in 864 of 2,433 tested samples. PTEN is mutated in 3 of 90 tested samples.',
  )
  const shares = [{ with: cells, name: 'Kidney atlas', unit: 'donor', samples: 3 }]
  assert.equal(sharedText(study({ shares })), '3 donors are also in “Kidney atlas”. Don’t count both.')
  assert.equal(factText({ name: 'sex', known: 5, values: [['male', 5]] }, 6, 'donor'), 'male (5); blank for 1 donor')
})
test('the heading names the collections that were read', () => {
  const list = [study(), study({ accession: 'brca_x' }), study({ accession: cells })]
  assert.equal(studiesHeading({ ...found(...list), unjudged: true }), 'Three studies in GEO, cBioPortal and CELLxGENE')
  assert.equal(studiesHeading({ ...found(list[1]), unjudged: true }), 'One study in cBioPortal')
})
test('genes are read from what a person types', () => {
  assert.deepEqual(genesIn('tp53, PIK3CA;\nHLA-A TP53'), { genes: ['TP53', 'PIK3CA', 'HLA-A'], wrong: [] })
  assert.deepEqual(genesIn('TP53 (p53) 123'), { genes: ['TP53'], wrong: ['(p53)', '123'] })
  assert.deepEqual(genesIn(''), { genes: [], wrong: [] })
  assert.ok(genesIn(cancerGenes.join(' ')).wrong.length === 0 && new Set(cancerGenes).size === 50)
})
test('what a tumor study measured is listed', () => {
  const m = { name: '', about: '', scaled: false }
  assert.equal(measuredText({ measured: { mutations: m, copies: m, expression: m } }), 'mutations, copy number and expression')
  assert.equal(measuredText({ measured: { mutations: m, expression: { ...m, scaled: true } } }), 'mutations and expression (listed as z-scores)')
  assert.equal(measuredText({}), '')
})
test('progress names the service that is asked', () => {
  assert.equal(stageText({ stage: 'copying', accession: cells }), 'Copying from CELLxGENE')
  assert.equal(stageText({ stage: 'genes', accession: 'brca_x' }), 'Asking cBioPortal for the genes')
  assert.equal(stageText({ stage: 'away', accession: 'GSE1' }), 'NCBI doesn’t answer. Solvio tries again by itself.')
})
test('saved tables of the other collections say what they hold', () => {
  assert.equal(valuesText({ source: 'h5ad', cells: 1200, donors: 9 }), '1,200 cells of 9 donors, the original file from CELLxGENE.')
  assert.equal(
    valuesText({ source: 'portal', rows: 2, measured: { expression: 'mRNA expression' }, scaled: false }),
    '2 genes from cBioPortal: mRNA expression.',
  )
  const dataset = { ...cellsStudy() }
  assert.deepEqual(repeatable([dataset], null), [])
})
function cellsStudy() {
  return {
    accession: 'brca_x', title: 'Tumors', project: null, folder: 'Public data/brca_x', count: 3,
    files: [{ file: 'a', name: 'brca_x_samples.csv' }, { file: 'b', name: 'brca_x_values.csv.gz' }],
  }
}

test('only studies from GEO are offered for a repeat', () => {
  assert.equal(afterSaving(['GSE1', 'GSE2']), 'You can then repeat the finding on it from the study record.')
  assert.equal(afterSaving(['brca_tcga']), 'You can then ask the same question about it.')
  assert.match(afterSaving(['brca_tcga', 'GSE1']), /same question about it\. On a study from GEO, you can also repeat/)
})
