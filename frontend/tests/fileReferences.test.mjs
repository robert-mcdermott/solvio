import assert from 'node:assert/strict'
import test from 'node:test'
import { createServer } from 'vite'
import { reference, changedReference, referenceChoices } from '../src/fileReferences.ts'

const version = (n) => ({
  number: n,
  id: 'v' + n,
  sha256: 'sha' + n,
  size: n === 1 ? 100 : 2 ** 21,
})
const path = '@lab/Trial%20data.csv'
const file = {
  id: 'trial',
  name: 'Trial data.csv',
  mention: path,
  project: 'lab',
  versions: [version(2), version(1)],
}
const files = [file]

test('revision suggestions and refresh checks track the exact version and file', () => {
  const key = path + '#v1'
  assert.deepEqual(
    referenceChoices(files, path + '#').map((f) => f.mention),
    [path + '#v2', key],
  )
  assert.deepEqual(referenceChoices(files, key), [])
  const selected = reference(files, key)
  assert.equal(selected.versions[0].number, 1)
  assert.equal(reference(files, path).versions[0].number, 2)
  assert.equal(changedReference(files, selected), false)
  const updated = [{ ...file, versions: [version(3), ...file.versions] }]
  assert.equal(changedReference(files, reference(updated, key)), false)
  assert.equal(changedReference(files, reference(updated, path)), true)
  assert.equal(changedReference(files, { ...selected, id: 'replacement' }), true)
  assert.equal(
    changedReference(files, { ...selected, versions: [{ ...version(1), sha256: 'other' }] }),
    true,
  )
  assert.equal(reference([], key), undefined)
})

test('autocomplete finds filenames without guessing which project to insert', () => {
  const rows = Array.from({ length: 9 }, (_, i) => ({
    ...file,
    mention: '@lab/a' + i + '.csv',
    name: 'a' + i + '.csv',
  }))
  const other = { ...file, project: null, mention: '@me/Trial%20data.csv' }
  const exact = { ...file, mention: '@lab/data.csv', name: 'data.csv' }
  const all = [...rows, file, other, exact]
  assert.deepEqual(
    referenceChoices(all, '@DATA.csv').map((f) => f.mention),
    [exact.mention, path, other.mention],
  )
  assert.deepEqual(
    referenceChoices(all, '@tria').map((f) => f.mention),
    [path, other.mention],
  )
  assert.deepEqual(
    referenceChoices(all, '@me/tri').map((f) => f.mention),
    [other.mention],
  )
  assert.equal(reference(all, '@data.csv'), undefined)
  assert.deepEqual(
    referenceChoices(all, '@', (f) => f.name === exact.name),
    [exact],
  )
  assert.deepEqual(
    referenceChoices(all, path + '#', (f) => f.versions[0].size < 1024).map((f) => f.mention),
    [path + '#v1'],
  )
})

test('chat resolves old versions before method selection and keeps project restrictions', async () => {
  const vite = await createServer({
    configFile: false,
    define: { 'window.location.search': JSON.stringify('') },
    server: { middlewareMode: true, watch: null, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
  })
  try {
    const { resolveFiles, tableFile, workflowChoices, hasMention, UnmatchedRequest } =
      await vite.ssrLoadModule('/src/libraryInput.ts')
    const books = ['outcomes.xlsx', 'design.xlsx'].map((name) => ({
      ...file,
      project: null,
      name,
      id: name,
      mention: '@me/' + name,
    }))
    const askBooks = (phrase) =>
      resolveFiles(
        'Is CRP associated with arm across ' +
          phrase +
          '@me/outcomes.xlsx and @me/design.xlsx? Include a report.',
        { files: books },
        undefined,
        false,
        true,
      )
    assert.equal(askBooks('').model.discover, 'association')
    assert.throws(() => askBooks('independent cohorts '), /CSV or TSV/)
    // The two tables of a public study have no shared ID: the samples of one are columns of the other.
    const study = ['GSE1_samples.csv', 'GSE1_values.csv.gz'].map((name) => ({
      ...file,
      project: null,
      name,
      id: name,
      mention: '@me/' + name,
      versions: [{ ...version(1), study: 'GSE1' }],
    }))
    assert.throws(
      () => resolveFiles('Is NQO1 higher in smokers? ' + study.map((f) => f.mention).join(' '), { files: study }),
      (e) => e instanceof UnmatchedRequest && /need a generated program/.test(e.message),
    )
    const shared = books.map((b) => ({ ...b, project: 'lab', mention: '@lab/' + b.name }))
    assert.equal(
      resolveFiles(
        'Is CRP associated with arm across @lab/outcomes.xlsx and @lab/design.xlsx?',
        { files: shared },
        'lab',
        false,
        true,
      ).model.discover,
      'association',
    )
    const resolve = (text, project = 'lab') => resolveFiles(text, { files }, project)
    // The chat can offer to write code when the files are known and nothing built in fits.
    const refused = (text) => {
      try {
        resolve(text)
      } catch (e) {
        return e
      }
    }
    const unmatched = refused('Use R to run a Fligner-Policello test of dose by arm in ' + path)
    assert.ok(unmatched instanceof UnmatchedRequest)
    assert.match(unmatched.message, /For an R check/)
    assert.deepEqual(unmatched.inputs.map((f) => f.versions[0].id), ['v2'])
    assert.ok(!unmatched.goal.includes('@'))
    for (const text of ['Fit a curve to @lab/absent.csv', 'Fit a curve to ' + path + ' local only'])
      assert.ok(!(refused(text) instanceof UnmatchedRequest), text)
    assert.equal(hasMention('Contact someone@example.csv'), false)
    assert.equal(hasMention('Please use @result'), false)
    for (const phrase of [
      'Inspect @new.csv.',
      'Compare @NEW.tsv#v1 to @lab/a.csv',
      'Summarize (@data.csv.gz)',
    ]) {
      assert.ok(hasMention(phrase))
      assert.throws(() => resolve(phrase), /full @folder/)
    }
    const adjusted = (size) =>
      resolveFiles(
        'Does dose predict score after adjusting for age and baseline in ' + path + '?',
        { files: [{ ...file, versions: [{ ...version(2), size }] }] },
        'lab',
      )
    const maxBytes = 64 * 1024 ** 2
    assert.equal(adjusted(maxBytes).inputs[0].versions[0].size, maxBytes)
    assert.equal(adjusted(maxBytes + 1).inputs[0].versions[0].size, maxBytes + 1)
    assert.throws(() => adjusted(256 * 1024 ** 2 + 1), /256 MiB/)
    const verify = 'Verify survival by group with R and Python using ' + path + '#v1'
    assert.equal(
      resolve('Check survival on the remote worker using ' + path).inputs[0].versions[0].id,
      'v2',
    )
    assert.equal(resolve(verify).inputs[0].versions[0].id, 'v1')
    assert.equal(resolve(verify.replace('#v1', '')).inputs[0].versions[0].id, 'v2')
    assert.throws(() => resolve(verify, 'other'), /project/)
    assert.throws(() => resolve('Do not share. ' + verify), /No file/)
    const robust =
      'Investigate CRP in ' + path + '#v1 and test alternative analyses with R and Python.'
    assert.equal(resolve(robust).inputs[0].versions[0].id, 'v1')
    assert.throws(() => resolve(robust, 'unrelated'), /project/)
    assert.throws(() => resolve(robust.replace('#v1', '')), /1 MiB/)
    const query = 'Plot CRP by arm in ' + path + '#v1.'
    const { goal, inputs, inspect } = resolve(query)
    assert.equal(inputs[0].versions[0].id, 'v1')
    assert.equal(inputs[0].id, file.id)
    assert.equal(goal, 'Plot CRP by arm in this table')
    assert.equal(tableFile(inputs[0]), true)
    assert.equal(tableFile(file), false)
    assert.ok(!inspect)
    const composed =
      'Summarize CRP, compare CRP by arm, then plot CRP versus age in ' +
      path +
      '. Verify in R and Python.'
    assert.equal(resolve(composed).inputs[0].versions[0].id, 'v2')
    assert.throws(() => resolve(composed, 'unrelated'), /project/)
    assert.throws(() => resolve('Do not share. ' + composed), /No file/)
    const workflow = 'Count arm and summarize CRP in ' + path + '#v1. Verify with Python.'
    assert.equal(
      resolve(workflow).goal,
      'Count arm and summarize CRP in this table Verify with Python.',
    )
    assert.throws(() => resolve(workflow.replace('#v1', '')), /1 MiB/)
    assert.throws(() => resolve(workflow, 'unrelated'), /project/)
    assert.throws(() => resolve(workflow.replace('Verify', 'Do not save. Verify')), /No file/)
    assert.throws(() => resolve(query, 'unrelated'), /project/)
    const follow = {
      ...file,
      id: 'again',
      name: 'other.csv',
      mention: '@lab/other.csv',
      versions: [version(1)],
    }
    const trend = resolveFiles(
      'Using ' +
        path +
        '#v1 and @lab/other.csv, how does score change over time after adjusting for age? Include a report.',
      { files: [file, follow] },
      'lab',
      false,
      true,
    )
    assert.equal(trend.inspect, true)
    assert.equal(trend.model.discover, 'resolve')
    const pick = (text) => workflowChoices(text, [file, follow], 'lab')
    const start = pick('Run it on @')
    assert.equal(start.accept(file), false)
    assert.equal(start.accept(follow), true)
    assert.equal(start.accept({ ...follow, project: null }), false)
    assert.equal(start.accept({ ...follow, name: 'README.json' }), false)
    assert.equal(pick('Run it on ' + path + '#v1 ').add, true)
    const next = pick('Run it on ' + path + '#v1 and @othe')
    assert.equal(next.accept(reference(files, path + '#v1')), false)
    assert.equal(next.accept(follow), true)
    assert.equal(pick('Run it on ' + path + '#v1 and ' + follow.mention), undefined)
    assert.equal(pick('Describe @'), undefined)
    assert.equal(pick('Run it on ' + path + '#v1 for cases only'), undefined)
    const pair = 'Count arm and summarize CRP across ' + path + '#v1 and ' + follow.mention
    const both = (b) => resolveFiles(pair, { files: [file, b] }, 'lab')
    assert.deepEqual(
      both(follow).inputs.map((f) => f.id),
      ['trial', 'again'],
    )
    for (const text of [
      'Count arm and summarize CRP ' + path + '#v1 @lab/other.csv#v1',
      path + '#v1 @lab/other.csv#v1 Count arm and summarize CRP',
    ]) {
      assert.equal(resolveFiles(text, { files: [file, follow] }, 'lab').inputs.length, 2)
    }
    assert.throws(() => both({ ...follow, id: file.id }), /distinct/)
    assert.throws(() => both({ ...follow, project: null }), /workspace/)
    assert.throws(() => both({ ...follow, versions: [version(2)] }), /1 MiB/)
    for (const tag of ['#', '#v0', '#v01', '#v3', '#v1#v2', '#v1/other']) {
      assert.throws(() => resolve('Inspect ' + path + tag), /version is unavailable/)
    }
    assert.throws(() => resolve('Explore ' + path + '#v1 and ' + path + '#v2 together'))
  } finally {
    await vite.close()
  }
})
