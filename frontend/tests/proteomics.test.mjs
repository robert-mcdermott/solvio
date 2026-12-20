import { searchResults } from "../src/resultSearch.ts"
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { spawnSync } from 'node:child_process'
import { parseTable } from '../src/dataset.ts'
import {
  compareProteins,
  proteinPlan,
  proteinInterpretation,
  intensityColumns, intensityCoverage, samplePrefixes,
  proteinExample,
  proteinFigure,
  proteinCSV,
  sampleCSV,
} from '../src/proteomics.ts'
import { chatSkill } from '../src/skillCatalog.ts'
import { plotRequest, recallSource, savedResults } from '../src/chartRecall.ts'
import { fitsChat, selectedValue } from '../src/chatFigures.ts'

const table = parseTable(proteinExample, ',')
const report = compareProteins(table, 0, ['-', 'A', 'A', 'A', 'A', 'B', 'B', 'B', 'B'])
const small = (rows) =>
  compareProteins(parseTable('protein,a,b,c,d,extra\n' + rows, ','), 0, [
    '-',
    'A',
    'A',
    'B',
    'B',
    '-',
  ])
test('chat routes protein comparisons and reopens the saved MA plot', () => {
  assert.equal(chatSkill('/proteomics'), 'proteomics')
  assert.equal(chatSkill('Compare protein abundance between groups'), 'proteomics')
  assert.equal(chatSkill('How can I compare protein abundance?'), undefined)
  assert.equal(chatSkill('Analyze paired protein intensities'), undefined)
  assert.equal(plotRequest('Show my protein abundance plot again'), 'proteomics')
  const fig = proteinFigure(report, 3)
  assert.ok(fitsChat(fig))
  const saved = {
    id: 'p',
    status: 'complete',
    plan: { savedAnalysis: true },
    attachment: { figure: fig, chart: { title: 'Protein abundance' } },
  }
  const query = 'Show ' + fig.proteins[9].name + ' on the MA plot'
  assert.equal(recallSource([saved], undefined, query).index, 9)
  assert.equal(recallSource([saved], 'different-project', query), undefined)
  assert.equal(recallSource([saved], undefined, query.replace('MA', 'volcano')), undefined)
  assert.equal(selectedValue({}, fig, 3).label, report.proteins[3].name)
  assert.ok(!('labels' in fig || 'rows' in fig))
  assert.match(sampleCSV(report), /"A1","A"/)
  const big = {
    ...report,
    proteins: Array.from({ length: 510 }, (_, i) => ({ ...report.proteins[0], name: 'x' + i })),
  }
  const capped = proteinFigure(big, 508)
  assert.equal(capped.proteins.length, 500)
  assert.equal(capped.proteins[capped.initial].name, 'x508')
  assert.equal(capped.tested, 510)
})
test('zero is observed, incomplete or constant rows stay in QC and export, never in the BH family', () => {
  const r = small('=p,0,2,3,5,metadata\nq,1,NA,null,N/A,foo\nr,1,1,2,2,bar')
  assert.deepEqual(
    r.qc.map((q) => q.observed),
    [3, 2, 2, 2],
  )
  assert.equal(r.skipped.length, 2)
  assert.equal(r.proteins.length, 1)
  assert.equal(r.proteins[0].effect, 3)
  assert.equal(r.proteins[0].p, r.proteins[0].adjusted)
  assert.match(proteinCSV(r), /"'=p"/)
  assert.match(proteinCSV(r), /Insufficient variation/)
  assert.equal(small('p,,,,,extra').qc[0].quartiles, null)
  assert.throws(() => small('x,0,1,2,3,a\nx,2,3,4,5,b'), /unique/)
  assert.throws(() => small('x,NaN,1,2,3,a'), /normalized/)
  assert.throws(
    () =>
      compareProteins(
        table,
        0,
        table.columns.map(() => '-'),
      ),
    /at least two/,
  )
})
test('sample quartiles, observed denominators, Welch and BH agree with base R across the synthetic matrix', (t) => {
  const ref = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
 d=read.csv(file('stdin'),row.names=1,na.strings='')
 options(digits=16)
 for(x in d)cat(sum(!is.na(x)),quantile(x,c(.25,.5,.75),na.rm=TRUE),'\\n')
 z=t(apply(d,1,function(x){
   a=na.omit(x[1:4]); b=na.omit(x[5:8])
   if(min(length(a),length(b))<2)return(rep(NA_real_,5))
   c(length(a),length(b),(mean(a)+mean(b))/2,mean(b)-mean(a),t.test(b,a)$p.value)
 }))
 z=z[complete.cases(z),]
 write.table(cbind(z,p.adjust(z[,5],'BH')),quote=FALSE,col.names=FALSE)
 `,
    ],
    { input: proteinExample + '\n', encoding: 'utf8' },
  )
  if (ref.error?.code === 'ENOENT') return t.skip('R unavailable')
  assert.equal(ref.status, 0, ref.stderr)
  const lines = ref.stdout
    .trim()
    .split('\n')
    .map((line) => line.trim().split(/\s+/))
  function check(numbers, expected) {
    assert.equal(numbers.length, expected.length)
    numbers.forEach((v, i) =>
      assert.ok(
        Math.abs(v - expected[i]) < 1e-9 * Math.max(1e-20, Math.abs(v)),
        v + ' vs ' + expected[i],
      ),
    )
  }
  for (const q of report.qc) check([q.observed, ...q.quartiles], lines.shift())
  assert.equal(lines.length, report.proteins.length)
  for (const [name, ...values] of lines) {
    const r = report.proteins.find((p) => p.name === name)
    check([r.a, r.b, r.mean, r.effect, r.p, r.adjusted], values)
  }
})

test('protein assignments preview missingness before inference without treating zeros as missing', () => {
  const columns = intensityColumns(parseTable([
    'protein,A1,A2,B_1,B_2,note1,note2',
    'p1,0,1.2345678901234567,2,3,x,y',
    'p2,1,NA,,,x,y',
    'p3,,,2,3,x,y',
    'p4,null,,N/A,,x,y',
    'p5,1,,2,3,x,y',
  ].join('\n'), ','))
  assert.deepEqual(samplePrefixes(columns, 0), [['A', [1, 2]], ['B_', [3, 4]]])
  assert.deepEqual(samplePrefixes(columns, 2), [['B_', [3, 4]]])
  const map = ['-', 'A', 'A', 'B', 'B', '-', '-']
  assert.deepEqual(intensityCoverage(columns, map), {
    enough: 1, onlyA: 1, onlyB: 1, neither: 1, zeros: 1,
  })
  map[5] = 'A'
  assert.match(intensityCoverage(columns, map).error, /note1, data row 1/)
})

test('chat proposes direction from named sets independently of column order', () => {
  const columns = intensityColumns(parseTable('ID,Drug_2,Control1,Drug_1,Control2,Comment\nP1,3,2,4,5,x', ','))
  for (const question of [
    'Compare protein abundance in Drug vs Control.',
    'Compare protein intensities, use Control as reference and Drug as comparison',
    'Show protein abundance for drug compared with control',
  ]) {
    assert.equal(chatSkill(question), 'proteomics')
    assert.deepEqual(proteinPlan(question, columns, 0).groups, ['-', 'B', 'A', 'B', 'A', '-'])
  }
  assert.deepEqual(proteinPlan('Compare protein abundance: Control minus Drug', columns, 0).groups, ['-', 'A', 'B', 'A', 'B', '-'])
  for (const label of ['Control vs Unknown', 'Control vs Control', 'Drug vs Control vs Drug', 'Drug vs Control excluding Drug_1']) {
    assert.equal(proteinPlan('Compare protein abundance in ' + label, columns, 0).groups, undefined)
  }
  for (const [name, value] of [['Control3', 'NA'], ['Control3','bad'], ['LFQ.Control.1','4'], ['CONTROL.1','4']]) {
    const extra = intensityColumns(parseTable('ID,' + name + '\np,' + value, ','))[1]
    assert.equal(proteinPlan('Compare protein abundance in Drug vs Control', [...columns, extra], 0).groups, undefined)
  }
})

test('saved protein questions use exact identifiers and never infer absence from a plot', () => {
  const figure = proteinFigure(report, 0)
  const make = id => ({id, status:'complete', plan:{savedAnalysis:true},
    attachment:{figure, chart:{title:'Protein abundance'}}})
  const a = make('first'), b = make('second')
  const name = figure.proteins[2].name
  const q = 'Was protein ' + name + ' statistically significant?'
  assert.equal(recallSource([a], undefined, q).index, 2)
  assert.equal(recallSource([a], 'lab', q), undefined)
  assert.equal(recallSource([a], undefined, q + ' Explain the mechanism.'), undefined)
  assert.equal(recallSource([a], undefined, q.replace('?', ' at 1%?')), undefined)
  assert.equal(recallSource([a,b], undefined, q, 'first').turn.id, 'first')
  const missing = recallSource([a,b], undefined, 'Show results for protein PG-0')
  assert.deepEqual(missing.choices, ['second'])
  const entries = savedResults([a,b])
  assert.deepEqual(searchResults(entries, missing.query, missing.choices, true), [])
  assert.equal(searchResults(entries, name, missing.choices, true)[0].point.index, 2)
  assert.match(proteinInterpretation({effect: -1,adjusted: 0.05}), /lower in B than A.*met the BH/)
  assert.match(proteinInterpretation({effect: 0,adjusted: 1}), /did not meet.*does not establish equivalence/)
})
