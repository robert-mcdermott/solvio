import test from 'node:test'
import assert from 'node:assert/strict'
import {
  advice,
  limitsFrom,
  limitsLabel,
  loopback,
  machineLabel,
  runsLabel,
  settingUp,
  stateLabel,
} from '../src/workerFleet.ts'

const worker = {
  id: 1, name: 'lab-server', state: 'ready', managed: true, busy: false, code: true,
  builtin: false, seen: '2026-01-01T00:00:00Z', lastJob: null, step: '', connection: 'network',
}

test('each state has plain words', () => {
  assert.equal(stateLabel(worker), 'Ready')
  assert.equal(stateLabel({ ...worker, state: 'offline' }), 'Not connected')
  assert.equal(stateLabel({ ...worker, state: 'offline', seen: null }), 'Starting')
  assert.equal(stateLabel({ ...worker, state: 'paused', busy: true }), 'Pausing after this job')
})

test('the page checks often only while something is being set up', () => {
  assert.equal(settingUp(worker), false)
  assert.ok(settingUp({ ...worker, state: 'waiting' }))
  assert.ok(settingUp({ ...worker, step: 'Building solvio-code' }))
  assert.equal(settingUp({ ...worker, state: 'expired' }), false)
})

test('advice names the place to run a command', () => {
  assert.equal(advice(worker), '')
  assert.match(advice({ ...worker, state: 'waiting' }), /on the worker/)
  assert.match(advice({ ...worker, state: 'waiting', connection: 'ssh' }), /computer that runs Solvio/)
  const away = { ...worker, state: 'offline', connection: 'ssh' }
  assert.equal(advice(away), 'Connect it with: uv run manage.py connect_worker')
  assert.match(advice(away, '8440'), /--port 8440$/)
  assert.match(advice({ ...worker, update: 'Solvio has a newer version.' }), /finishes its current job/)
})

test('what a worker runs and has', () => {
  assert.equal(runsLabel(worker), 'Runs generated programs')
  assert.equal(runsLabel({ ...worker, builtin: true }), 'Runs generated programs and built-in lab analyses')
  assert.equal(
    machineLabel({ ...worker, machine: { engine: 'podman', arch: 'aarch64', cpus: 20, memoryMB: 124_500 } }),
    '20 CPUs · 122 GB memory · aarch64 · Podman',
  )
  assert.equal(
    limitsLabel({ cpus: 1, memoryMB: 1536, seconds: 600, filesGB: 1500 }),
    'Each program gets up to 1 CPU, 1.5 GB and 10 min · keeps up to 1,500 GB of files',
  )
  assert.match(limitsLabel({ cpus: 2, memoryMB: 1024, seconds: 60, filesGB: 0 }), /keeps no files$/)
})

test('form values become limits', () => {
  const form = new FormData()
  for (const [k, v] of Object.entries({ cpus: '8', memory: '1.5', minutes: '20', files: '200' })) form.set(k, v)
  assert.deepEqual(limitsFrom(form), { cpus: 8, memoryMB: 1536, seconds: 1200, filesGB: 200 })
})

test('a local address is recognized', () => {
  assert.ok(loopback('127.0.0.1') && loopback('localhost'))
  assert.equal(loopback('solvio.example.org'), false)
})
