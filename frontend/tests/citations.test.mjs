import test from 'node:test'
import assert from 'node:assert/strict'
import {
  auditMarkdown,
  linkCitations,
  citationCsv,
  claimMarkdown,
  claimFocus,
  claimOrigin,
  repeatedSources,
  hasReviewableClaims,
  previousVerdict,
} from '../src/citations.ts'

const row = {
  claim: '=Mean change after 8 months [2].',
  source: 2,
  verdict: 'unclear',
  quote: '',
  candidateQuote: 'Mean change at week 8 was 4 points.',
  quantityChecks: ['Check the units for 8.'],
}
test('flagged quotations remain distinct from support in transcripts and CSV', () => {
  const md = claimMarkdown(row)
  assert.match(md, /\[2\] Needs review/)
  assert.match(md, /Passage to check — Mean change at week 8/)
  assert.ok(md.includes(row.quantityChecks[0]))
  const csv = citationCsv({
    sources: [{ title: 'Skipped' }, { kind: 'PubMed', key: 'DEMO', title: 'Series, "B"' }],
    review: [row],
  })
  assert.match(csv, /"2","PubMed","DEMO","Series, ""B"""/)
  assert.ok(csv.includes("'=Mean change"))
  assert.ok(
    csv.includes(
      '"Needs review","","Mean change at week 8 was 4 points.","Check the units for 8."',
    ),
  )
  assert.doesNotMatch(csv, /Skipped|Possible support/)
})

test('exports handle legacy reviews and citations with no matching source', () => {
  const valid = { source: 1, claim: 'A claim [1]', verdict: 'support', quote: 'Source passage' }
  const missing = { source: 9, claim: 'Another [9]', verdict: 'unclear', quote: '' }
  assert.match(claimMarkdown(valid), /Possible support.*\nSource passage/)
  const csv = citationCsv({ sources: [{ kind: 'PubMed', key: 'DEMO' }], review: [valid, missing] })
  assert.match(csv, /"Possible support","Source passage","",""/)
  assert.match(csv, /"9","","","","","","","Another \[9\]"/)
  assert.doesNotMatch(csv, /undefined|null/)
})

test('interpretation flags appear beside quantitative questions and in a separate CSV column', () => {
  const overclaim = { ...row, interpretationChecks: ['Check causality.'] }
  const md = claimMarkdown(overclaim)
  assert.match(md, /Check the units for 8\.\n- Check causality\./)
  const csv = citationCsv({
    sources: [],
    review: [overclaim, { ...overclaim, quantityChecks: undefined }],
  })
  assert.match(csv, /"Quantitative checks","Interpretation checks"/)
  assert.match(csv, /"Check the units for 8\.","Check causality\."/)
  assert.match(csv, /"","Check causality\."/)
  assert.doesNotMatch(csv, /Possible support/)
})

test('a neighboring limitation remains separate from a model-selected quote', () => {
  const site = {
    ...row,
    candidateQuote: 'Several clinics returned surveys.',
    siteContext: '=Other clinics did not return surveys.',
    interpretationChecks: ['Check site coverage.'],
    quantityChecks: undefined,
  }
  const md = claimMarkdown(site)
  assert.match(md, /returned surveys\.\nAdjacent site context — =Other clinics/)
  const csv = citationCsv({ sources: [], review: [site] })
  assert.ok(csv.includes('"Adjacent site context"'))
  assert.ok(
    csv.includes(
      `"Needs review","","Several clinics returned surveys.","","Check site coverage.","'=Other clinics did not return surveys."`,
    ),
  )
})

test('citation CSV attributes review to the selected model and omits the endpoint version', () => {
  const reviewer = {
    route: 'reader',
    provider: 'openai',
    model: 'example',
    reasoning: 'high',
    version: 'endpoint-hash',
  }
  const csv = citationCsv({ sources: [], review: [row], reviewer })
  assert.ok(csv.includes('"reader","openai","example","high"'))
  assert.doesNotMatch(csv, /endpoint-hash/)
})

test('only eligible saved claims can be sent again', () => {
  const source = { kind: 'PubMed', excerpt: 'The fatigue survey was completed.' }
  const original = {
    plan: { policy: 'saved' },
    sources: [{}, source],
    status: 'complete',
    reviewer: { route: 'a' },
    review: [row],
  }
  assert.equal(hasReviewableClaims(original), true)
  for (const change of [
    { status: 'failed' },
    { reviewer: null },
    { plan: {} },
    { plan: { policy: 'saved', reviewOf: 'prior' } },
    { sources: [{}, { ...source, kind: 'Web search' }] },
    { sources: [{}, { ...source, publicationAlerts: ['update'] }] },
    { plan: { policy: 'saved', studyTable: { rows: [{ source: 2, quotes: {} }] } } },
  ])
    assert.equal(hasReviewableClaims({ ...original, ...change }), false)
})

test('only compare changed verdicts on the same claim and source', () => {
  const next = { ...row, verdict: 'conflict' }
  assert.equal(previousVerdict(next, row), 'Needs review')
  assert.equal(previousVerdict(row, row), '')
  assert.equal(previousVerdict(next, { ...row, claim: 'Different [2]' }), '')
  assert.equal(previousVerdict(next, { ...row, source: 1 }), '')
})

test('code indexes remain literal in the rendered answer', () => {
  const code = 'Use `x[3]` here.\n```r\nexpression(log[2](fc)~log[10](p))\n```'
  assert.equal(linkCitations(code + '\nResult [1]'), code + '\nResult [1](#record-1)')
})

test('claim exports preserve discordance, missing evidence, review limits and CSV safety', () => {
  const claim = 'Fatigue declined [1] [2].'
  const review = [
    { claim, source: 1, verdict: 'support', quote: 'Scores declined.' },
    { claim, source: 2, verdict: 'conflict', quote: 'Scores increased.' },
  ]
  const claimAudit = {
    omitted: 2,
    rows: [
      {
        claim,
        status: 'mixed',
        guidance: 'Compare the visits.',
        omitted: 0,
        citations: [
          { source: 1, review: 0, result: 'support' },
          { source: 2, review: 1, result: 'conflict' },
        ],
      },
      {
        claim: '=Uncited value',
        status: 'uncited',
        guidance: 'Find a source.',
        omitted: 0,
        citations: [],
      },
      {
        claim: 'Timing [3]',
        status: 'unchecked',
        guidance: '',
        omitted: 1,
        citations: [{ source: 3, result: 'unchecked' }],
      },
    ],
  }
  const report = auditMarkdown(claimAudit)
  assert.match(report, /Conflicting assessments/)
  assert.match(report, /Additional statements omitted · 2/)
  assert.match(report, /Additional citations omitted · 1/)
  assert.match(report, /No inline citation/)
  assert.match(report, /Compare the visits/)
  const csv = citationCsv({ review, claimAudit, sources: [{ key: 'A' }, { key: 'B' }] })
  assert.equal(csv.trim().split('\r\n').length, 5)
  assert.match(csv, /"Possible support","Scores declined\."/)
  assert.match(csv, /"Potential conflict","Scores increased\."/)
  assert.match(csv, /"1","Conflicting assessments","Compare the visits\."/)
  assert.ok(csv.includes("'=Uncited value"))
  assert.match(csv, /Outside the review sample/)
  assert.doesNotMatch(csv, /undefined|null/)
})

test('investigation questions seek counterevidence without embedding the old answer', () => {
  const mixed = claimFocus({ status: 'mixed', claim: 'Private text [1].' })
  assert.match(mixed, /comparable populations/)
  assert.match(mixed, /supports or challenges/)
  assert.doesNotMatch(mixed, /Private text/)
  assert.equal(mixed, claimFocus({ status: 'conflict' }))
  assert.match(claimFocus({ status: 'partial' }), /Which parts/)
  assert.match(claimFocus({ status: 'uncited' }), /published evidence/)
})

test('a claim follow-up links to its origin and marks only current numbers for repeated records', () => {
  const prior = { id: 'original' }
  const next = {
    plan: {
      claimRef: { turn: prior.id, statement: 3, status: 'mixed', priorKeys: ['PMID 1', 'PMID 4'] },
    },
    sources: [{ key: 'PMID 10' }, { key: 'PMID 1' }],
  }
  assert.deepEqual(repeatedSources(next), [2])
  assert.equal(
    claimOrigin(next, [prior, next]),
    'Claim follow-up · Statement 3 from answer 1 · Conflicting assessments\n\nAlso retrieved in the original search · [2]',
  )
  assert.equal(
    claimOrigin({ ...next, sources: [] }, [next]),
    'Claim follow-up · Statement 3 · Conflicting assessments',
  )
  assert.equal(claimOrigin({ plan: {} }, []), '')
})

test('unverified text stays separate from matched quotations in both exports', () => {
  const match = {
    claim: 'Walking distance improved [1].',
    source: 1,
    verdict: 'unclear',
    quote: '',
    relatedPassages: ['Walking distance declined.', 'Walking distance was recorded at week 8.'],
  }
  const csv = citationCsv({ sources: [{ kind: 'PubMed', key: 'DEMO' }], review: [match] })
  for (const exported of [claimMarkdown(match), csv]) {
    assert.match(exported, /Unverified text matches for manual review/)
    assert.match(exported, /Walking distance declined\. \[…\] Walking distance was recorded/)
  }
})

test('a narrower result stays distinct from the broader claim in exports', () => {
  const result = 'The mean changed by 4 points.'
  const audit = {
    rows: [{
      claim: 'All groups improved [1].', status: 'unclear', guidance: 'Inspect the source.',
      citations: [{ source: 1, review: 0, result: 'unclear', resultPassages: [result] }],
    }],
  }
  assert.match(auditMarkdown(audit), /Result excerpt for review · The mean changed/)
  const csv = citationCsv({ review: [row], claimAudit: audit, sources: [{ key: 'A' }] })
  assert.match(csv, /Result excerpts for review/)
  assert.ok(csv.includes(result))
  assert.doesNotMatch(csv, /Possible support/)
})

test('a recovered estimate retains its source, statement and unresolved verdict in exports', () => {
  const text = 'The trial reported HR 0.83 (95% CI 0.66 to 1.01).'
  const audit = {
    rows: [{ claim: row.claim, status: 'unclear', guidance: '', omitted: 0,
      citations: [{ source: 2, review: 0, result: 'unclear', resultPassages: [text] }] }],
    omitted: 0,
    recoveredEstimates: [{ statement: 1, source: 2, text }],
  }
  assert.match(auditMarkdown(audit), /Recovered study estimate · Statement 1 \[2\]/)
  const csv = citationCsv({ sources: [{}, { kind: 'PubMed', key: 'PMID 3' }], review: [row], claimAudit: audit })
  assert.match(csv, /Recovered study estimate/)
  assert.equal(csv.split(text).length, 3)
  assert.match(csv, /Needs review/)
})

test('comparison exports retain each reported confidence level and support legacy rows', () => {
  const item = { source: 1, statement: 1, point: '0.74', low: '0.6', high: '0.9', text: 'Result.' }
  const audit = {
    rows: [], omitted: 0,
    ratioComparisons: [{
      endpoint: 'overall survival', measure: 'hazard ratio', summary: '', limits: '',
      items: [{ ...item, level: '96', range: 'below 1 throughout' }, { ...item, source: 2 }],
    }],
  }
  assert.match(auditMarkdown(audit), /96% CI .*below 1 throughout.*95% CI/s)
  assert.equal(auditMarkdown(audit).split('The reported interval').length, 2)
})
