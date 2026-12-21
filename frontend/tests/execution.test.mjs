import { test } from 'node:test'
import assert from 'node:assert/strict'
import { intervalExecution, tableExecution } from '../src/execution.ts'
import { localVisitPlan } from '../src/measurementPlan.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { schema } from '../src/dataPlans.ts'
import { parseTable } from '../src/dataset.ts'

const fields = schema(
  parseTable('participant_id,arm,baseline,week_8\n14,A,15,17\n13,B,28,30\n', ','),
)
const goal = 'estimate the median baseline with a 95% bootstrap CI'

test('prefer browser Python and respect named execution locations and figure needs', () => {
  for (const [question, target, histogram] of [
    [goal, 'browser', false],
    ['Using my CSV, ' + goal + ' in the background', 'container', false],
    ['Use Podman to ' + goal, 'podman', false],
    ['Generate and run a Python script to ' + goal + ' in Docker.', 'docker', false],
    [goal + ' in my CSV and include a histogram', 'container', true],
    [goal + ' in a Podman container with a histogram', 'podman', true],
    [goal + ' with a histogram in this browser', 'browser', true],
  ]) {
    const selection = tableExecution(question, fields)
    assert.equal(selection.kind, 'python', question)
    assert.equal(selection.interval.x, 'c3')
    assert.deepEqual(selection.route, { target, histogram })
    assert.equal(suggestTool(question, []).id, 'plan_browser')
  }
  const paired = tableExecution('Bootstrap mean change from baseline to week 8 in Docker', fields)
  assert.equal(paired.interval.x, 'c3')
  assert.equal(paired.interval.y, 'c4')
  assert.equal(paired.route.target, 'docker')
  assert.equal(tableExecution('Bootstrap mean participant ID in Docker', fields).interval.x, '')
})

test('do not drop restrictions, accept arbitrary code or silently switch engines', () => {
  for (const q of [
    'Use Docker to ' + goal + ' in Podman',
    goal + ' for arm A only in Docker',
    'Do not use Podman to ' + goal,
    'Run my own script in Podman',
    'Submit this to Slurm',
    'Run the nf-core pipeline',
  ]) {
    assert.equal(intervalExecution(q), undefined, q)
    assert.equal(tableExecution(q, fields).kind, 'blocked', q)
  }
})

test('multi-step analysis requires a complete match', () => {
  assert.equal(tableExecution('Plot a histogram of baseline', fields), undefined)
  const q =
    'Using this table, summarize baseline, compare baseline by arm, then plot week 8 versus baseline'
  const selected = tableExecution(q, fields)
  assert.equal(selected.kind, 'workflow')
  assert.deepEqual(
    selected.workflow.plan.steps.map((s) => s.operation),
    ['summary', 'groups', 'scatter'],
  )
  assert.equal(tableExecution(q + ' in women only', fields), undefined)
})

test('project workflow requires an unambiguous endpoint, ID, schedule and complete pairs', () => {
  const q =
    'Track walk distance on days 0, 14, 28 (±2 days). Compare day 28 with baseline using Nextflow.'
  const rows = 'A,0,300\nA,28,320\nB,0,330\nB,29,340\nC,0,289\nC,14,301\n'
  const raw = 'participant_id,study_day,walk_distance\n' + rows
  const plan = (query, text) => {
    const data = parseTable(text, ',')
    return localVisitPlan(query, schema(data), data)
  }
  assert.equal(tableExecution(q, fields).kind, 'project')
  const mapped = plan(q, raw)
  assert.equal(mapped.second, 'walk_distance')
  assert.deepEqual(mapped.coverage, { included: 2, total: 3, outside: 0 })
  assert.deepEqual(mapped.schedule, { days: [0, 14, 28], tolerance: 2, target: 28 })
  assert.equal(plan(q.replace('walk distance', 'speed'), raw), undefined)
  assert.equal(plan(q.replace('±2', '±8'), raw), undefined)
  assert.equal(plan(q.replace('using Nextflow', 'in a subgroup'), raw), undefined)
  assert.equal(plan(q, raw.replace('B,29', 'B,32')), undefined)
  assert.equal(plan(q, raw.replace('study_day', 'participant identifier')), undefined)
  assert.equal(tableExecution(q.replace('Nextflow', 'Slurm'), fields).kind, 'blocked')
})
