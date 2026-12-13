import test from 'node:test'
import assert from 'node:assert/strict'
import { readDataset } from '../src/dataset.ts'
import { snapshot, reopen } from '../src/artifacts.ts'
import { calculate } from '../src/dataPlans.ts'

const text = '\ufeffScore\tFollow-up\tGroup\r\n1\t3\tA\r\n2\t4\tB\r\nNA\t6\tA\r\n'
const file = new File([text], 'never-store-the-name.tsv')
const table = await readDataset(file)
const figure = { width: 85, palette: 'mono' }
const item = { id: 'saved', version: 2, title: 'Survey' }
for (const [operation, x, y] of [
  ['scatter', 'c1', 'c2'],
  ['groups', 'c1', 'c3'],
  ['summary', 'c1', null],
  ['counts', 'c3', null],
]) {
  test(
    'Save and reopen ' + operation + ' with an exact input and a fresh calculation',
    async () => {
      const plan = {
        operation,
        x,
        y,
        missing: 'common',
        unit: operation === 'counts' ? '' : 'points',
        yUnit: y === 'c2' ? 'months' : '',
      }
      const result = calculate(table, plan)
      const form = snapshot(file, result, figure, { title: item.title })
      assert.deepEqual([...form.keys()], ['title', 'table', 'report'])
      assert.equal(form.get('table').name, 'table.tsv')
      assert.deepEqual(await form.get('table').arrayBuffer(), await file.arrayBuffer())
      const report = await form.get('report').text()
      assert.ok(!report.includes(file.name))
      const saved = { item, project: 'study' }
      const {
        reopened: { replay },
      } = await reopen({ report, table: text }, saved)
      assert.equal(replay.verification.matched, true)
      assert.deepEqual(replay.plan, plan)
      assert.deepEqual(replay.result, result)
      assert.deepEqual(replay.figure, y ? figure : undefined)
      const next = snapshot(file, result, figure, { parent: item.id })
      assert.deepEqual([...next.keys()], ['parent', 'report'])
      await assert.rejects(reopen({ report, table: text.trim() }, saved), /fingerprint/)
      const edited = JSON.stringify({ ...JSON.parse(report), observed: 999 })
      const changed = await reopen({ report: edited, table: text }, saved)
      assert.equal(changed.reopened.replay.verification.matched, false)
      assert.deepEqual(changed.reopened.replay.result, result)
    },
  )
}
