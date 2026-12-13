import { test } from 'node:test'
import assert from 'node:assert/strict'
import { addWeb, withoutWeb, WEB, labReview, searchOptions, trialMention } from '../src/prompts.ts'

test('search modes reflect enabled services', () => {
  const ncbi = searchOptions([{ name: 'PubMed', service: 'NCBI' }])
  assert.equal(ncbi.pubmed, 'NCBI')
  assert.equal(ncbi.fullText, false)
  assert.equal(ncbi.available('trials'), false)
  assert.ok(ncbi.available('papers'))
  assert.ok(ncbi.available('investigation'))
  assert.ok(ncbi.suggestions.every((p) => p.mode !== 'trials'))
  const manual = searchOptions([{ name: 'OpenAlex', service: 'OpenAlex' }])
  assert.ok(manual.available('deep'))
  assert.equal(manual.available('papers'), false)
  assert.equal(manual.available('investigation'), false)
  const offline = searchOptions([])
  assert.ok(offline.suggestions.length)
  assert.ok(offline.suggestions.every((p) => p.mode === 'chat'))
  assert.equal(offline.available('research'), false)
})

test('search history labels retain provider and ranking and accommodate old chats', async () => {
  globalThis.window = { location: { search: '' } }
  const { searchLabel } = await import('../src/api.ts')
  assert.equal(searchLabel({ kind: 'PubMed' }), 'PubMed')
  assert.equal(
    searchLabel({ focus: 'Survival', kind: 'PubMed', service: 'NCBI' }),
    'Survival · PubMed via NCBI',
  )
  assert.equal(searchLabel({ kind: 'PubMed', service: 'Europe PMC' }), 'PubMed via Europe PMC')
  assert.equal(
    searchLabel({ kind: 'PubMed', service: 'NCBI', sort: 'relevance' }),
    'PubMed via NCBI · sorted by relevance',
  )
  delete globalThis.window
})

test('recovery notes distinguish a restored plan from saved source responses', async () => {
  globalThis.window = { location: { search: '' } }
  const { recoveryLabel } = await import('../src/api.ts')
  assert.equal(recoveryLabel({}), '')
  assert.equal(recoveryLabel({ recovered: true }), '')
  assert.match(recoveryLabel({ recovered: true, retained: [] }), /saved search plan/)
  assert.match(
    recoveryLabel({ recovered: true, retained: ['OpenAlex', 'PubMed'] }),
    /OpenAlex, PubMed/,
  )
  delete globalThis.window
})

test('lab review hints follow automatic and explicit source choices', () => {
  const tools = [
    { name: 'PubMed', service: 'NCBI' },
    { name: 'PubMed Central', reviewRequired: true },
    { name: 'ClinicalTrials.gov', reviewRequired: true },
  ]
  assert.deepEqual(labReview(tools, 'research', []), { required: [], conditional: true })
  assert.deepEqual(labReview(tools, 'deep', []).required, ['PubMed Central'])
  assert.deepEqual(labReview(tools, 'deep', ['PubMed']), { required: [], conditional: false })
  assert.deepEqual(labReview(tools, 'trials', []).required, ['ClinicalTrials.gov'])
  assert.deepEqual(labReview(tools, 'chat', ['PubMed Central']), {
    required: [],
    conditional: false,
  })
  tools[0].reviewRequired = true
  assert.deepEqual(labReview(tools, 'papers', []).required, ['PubMed'])
})

test('distinguishes approved search limits from attempted requests and old chats', async () => {
  globalThis.window = { location: { search: '' } }
  const { searchPolicyLabel, requestLabel } = await import('../src/api.ts')
  const policy = {
    destination: 'eutils.ncbi.nlm.nih.gov',
    limit: 6,
    requestLimit: 2,
    identifiers: 'PubMed IDs',
  }
  assert.equal(
    searchPolicyLabel(policy),
    'Query and PubMed IDs to eutils.ncbi.nlm.nih.gov · Up to 6 records and 2 requests per attempt',
  )
  assert.equal(requestLabel({ ...policy, requests: 1 }), '1 request to eutils.ncbi.nlm.nih.gov')
  assert.equal(requestLabel({ ...policy, requests: 0 }), 'No request sent')
  assert.equal(requestLabel({}), '')
  assert.match(
    searchPolicyLabel({ ...policy, transientRetries: 1 }),
    /one retry on the same service/,
  )
  assert.match(
    requestLabel({ ...policy, requests: 3, retries: 1, elapsedMs: 1450 }),
    /Retried once · 1.45 s/,
  )
  assert.equal(searchPolicyLabel({}), '')
  delete globalThis.window
})

test('versions travel with reviews and requests, while health checks are dated', async () => {
  globalThis.window = { location: { search: '' } }
  const { searchPolicyLabel, requestLabel, healthLabel, transferLabel } =
    await import('../src/api.ts')
  delete globalThis.window
  const policy = {
    destination: 'example.org',
    limit: 3,
    requestLimit: 1,
    timeoutSeconds: 25,
    toolId: 'search_example',
    toolVersion: 2,
  }
  assert.match(transferLabel({ ...policy, transfer: 'first term' }), /^First term to example.org/)
  assert.match(searchPolicyLabel(policy), /25 s timeout · search_example v2/)
  assert.match(requestLabel({ ...policy, requests: 1 }), /search_example v2/)
  assert.equal(healthLabel(null), '')
  const health = {
    status: 'rate_limited',
    checkedAt: '2026-12-12T08:45:00Z',
    lastSuccess: '2026-12-11T08:45:00Z',
    elapsedMs: 87,
  }
  assert.match(healthLabel(health), /rate limited .*87 ms · Last passed/)
})

test('trial review highlights only the exact mention in the original excerpt', () => {
  const before = 'Maß. NCT012345678 and αNCT01234567 are different. See '
  const after = ' for registration.'
  assert.deepEqual(trialMention(before + 'nct01234567' + after, 'NCT01234567'), {
    before,
    id: 'nct01234567',
    after,
  })
  assert.equal(trialMention(before, 'NCT01234567'), undefined)
})

test('web is a one-question addition to literature or explicitly selected sources', () => {
  const tools = [
    { name: 'PubMed', service: 'NCBI' },
    { name: 'PubMed Central' },
    { name: WEB, reviewRequired: true },
  ]
  assert.deepEqual(addWeb(tools, 'research', []), ['PubMed', WEB])
  assert.deepEqual(addWeb(tools, 'deep', []), ['PubMed Central', 'PubMed', WEB])
  const chosen = addWeb(tools, 'research', ['GEO'])
  assert.deepEqual(chosen, ['GEO', WEB])
  assert.deepEqual(withoutWeb(chosen), ['GEO'])
  assert.deepEqual(labReview(tools, 'research', chosen).required, [WEB])
  assert.deepEqual(labReview(tools, 'research', []).required, [])
  assert.deepEqual(addWeb(tools.slice(0, 2), 'research', []), [])
  assert.deepEqual(addWeb(tools, 'chat', []), [])
  assert.deepEqual(addWeb(tools, 'deep', ['a', 'b', 'c', 'd', 'e']), ['a', 'b', 'c', 'd', 'e'])
})
test('citation labels and copied references identify provenance without implying verification', async () => {
  const { referenceLine, sourceLabel } = await import('../src/publications.ts')
  assert.equal(sourceLabel({ kind: 'ClinicalTrials.gov' }), 'Trial registry')
  assert.equal(sourceLabel({ kind: 'PubMed' }), 'PubMed')
  const line = referenceLine(
    {
      kind: WEB,
      service: 'DuckDuckGo',
      title: 'Update',
      detail: 'sample.org',
      url: 'https://sample.org/',
    },
    1,
  )
  assert.match(line, /\[2\] Unverified web snippet · DuckDuckGo · sample.org/)
})

test('web discovery never turns the retrieval date into a publication year', async () => {
  globalThis.window = { location: { search: '' } }
  const { formatReferences } = await import('../src/references.ts')
  const record = {
    kind: WEB,
    authors: '',
    title: 'News',
    key: 'Web demo',
    detail: 'example.org · Retrieved 2026-02-14 UTC',
    url: 'https://example.org/',
  }
  const ris = formatReferences([record], 'ris')
  assert.match(ris, /Unverified web snippet/)
  assert.doesNotMatch(ris, /PY  - 2026/)
  assert.doesNotMatch(formatReferences([record], 'bib'), /year = /)
})
