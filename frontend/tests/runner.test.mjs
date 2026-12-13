import assert from 'node:assert/strict'
import test from 'node:test'
import { engineName } from '../src/runner.ts'

test('Display the approved engine and preserve old Podman profiles', () => {
  assert.equal(engineName({ engine: 'docker' }), 'Docker')
  assert.equal(engineName({ engine: 'podman' }), 'Podman')
  assert.equal(engineName({}), 'Podman')
  assert.equal(engineName({ engine: 'another' }), 'unknown engine')
  assert.equal(engineName(), 'local runner')
})
