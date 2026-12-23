import { investigateReplication, findings, type Replication } from './replication.ts'
import type { Snapshot } from './resultSummary.ts'
import { jsonFingerprint } from './chatReplay.ts'
import { reviewDictionaries } from './dictionaryReview.ts'
import { identities } from './factorValidation.ts'
import { applyMappings, type MappingRun } from './mappingRun.ts'
import { parseTable } from './dataset.ts'

type Pin = MappingRun['sources'][number]
type Inputs = Parameters<typeof applyMappings>[0]
type TestResult = {
  exploration?: Replication
  lockId: string
  copyHash: string
  complete: number
  total: number
  before: number
  after: number
  baseline: number
  wins: number
  change: number[]
  retained: string[]
}
export type MappingTest = Pick<
  MappingRun,
  'version' | 'sources' | 'copies' | 'reviewHash' | 'outcome' | 'factors' | 'metric'
> & {
  followup?: import('./explanationTest.ts').Followup
  runId: string
  minimum: number
  evaluation?: TestResult
}

export const lockIntent = (s: string) =>
  /^(?:(?:please|can you|could you|now) )?(?:lock|freeze|(?:pre-?)?register)\b/i.test(s.trim())
export const testIntent = (s: string, selectedLock = false) =>
  (selectedLock &&
    /^(?:please |now )?(?:run|start|execute) (?:it|the test|this test)[.!?]*$/i.test(s.trim())) ||
  /^(?:please |now |can you |could you )?(?:run|execute|start|perform|evaluate|test|validate) (?:the |this |our )?locked (?:test|validation|analysis|strategy|mappings?)[.!?]*$/i.test(
    s.trim(),
  )

export function threshold(goal: string, metric: MappingRun['metric']) {
  const q = goal
    .toLowerCase()
    .trim()
    .replace(/^(?:please|now|can you|could you) /, '')
    .replace(/[.?!]$/, '')
    .replace(
      /(?:an? )?(?:minimum |at least )?(\d*\.?\d+) (brier(?: score)?|rmse)(?: points?)? (?:improvement|reduction|drop)$/,
      '$2 improvement of $1',
    )
    .replace(
      /(?:a )?(?:minimum )?(?:improvement|reduction|drop) (?:of )?(?:at least )?(\d*\.?\d+) (?:in )?(brier(?: score)?|rmse)(?: points?)?$/,
      '$2 improvement of $1',
    )
  const match = q.match(
    /^(?:lock|freeze|pre-?register) (?:(?:these|the|this|our) )?(?:reviewed )?(?:harmoni[sz]ation )?(?:mappings?|strategy|plan|crosswalk) (?:for|on|against) this table[, ]+(?:(?:with|at|using|require|requiring) )?(?:a )?(?:minimum |at least )?(brier(?: score)?|rmse) (?:improvement|reduction|decrease|drop|threshold)(?: of| =|:)? (?:at least )?(\d*\.?\d+)$/,
  )
  if (!match || !metric.toLowerCase().startsWith(match[1]))
    throw Error(
      'Specify one untouched cohort and an absolute minimum in ' +
        metric +
        ' units. Ask “Lock these mappings for @me/test.csv with a minimum ' +
        metric +
        ' improvement of [value]”. No cohort was opened.',
    )
  const value = Number(match[2])
  if (!Number.isFinite(value) || value <= 0 || value > (metric === 'RMSE' ? 1e50 : 1))
    throw Error(
      'Choose a positive absolute threshold' +
        (metric === 'RMSE' ? ' in outcome units.' : ' of at most 1 Brier point.'),
    )
  return value
}

export function lockMapping(runId: string, run: MappingRun, pin: Pin, minimum: number): Snapshot {
  if (!run.before)
    throw Error(
      'A locked comparison requires a comparable outcome and scorable uncorrected predictors.',
    )
  const { version, reviewHash, copies, outcome, factors, metric } = run
  if (
    run.sources.some((s) => s.id === pin.id || s.sha256 === pin.sha256) ||
    copies.includes(pin.sha256)
  )
    throw Error('Choose a new cohort. That file contributed to the earlier analysis.')
  const mappingTest: MappingTest = {
    version,
    runId,
    reviewHash,
    copies,
    sources: [...run.sources, pin],
    outcome,
    factors,
    metric,
    minimum,
  }
  return {
    name: 'locked-mappings.txt',
    mappingTest,
    chart: {
      synthetic: false,
      title: 'Locked harmonization of ' + outcome,
      axis: metric + ' reduction',
      rows: [{ label: 'Minimum improvement', value: minimum }],
    },
    text: [
      'Locked harmonization of ' + outcome + ' using ' + factors.join(', ') + '.',
      'Test cohort C · ' + pin.name + ' v' + pin.number + '. No rows read during registration.',
      'Use the reviewed B dictionary and conversions on C. Fit on A alone. Compare uncorrected minus harmonized ' +
        metric +
        ' on the same complete cases.',
      'Required absolute improvement · ' +
        minimum +
        '. Both the estimate and lower paired 95% bootstrap bound must reach that value. Check performance against the training mean separately.',
      'Run only if C is independent and follows the same units, coding, methods and timing as B.',
    ].join('\n'),
  }
}

const fmt = (v: number) => String(+v.toPrecision(5))
export function testVerdict(test: MappingTest) {
  const { minimum, metric, evaluation: e } = test
  if (!e) throw Error('Run the registered test first.')
  const [gain, lo, hi] = e.change
  const margin =
    lo >= minimum && gain >= minimum
      ? 'The improvement met the locked threshold.'
      : hi < 0
        ? 'Harmonization increased prediction error.'
        : hi < minimum
          ? 'The 95% interval fell short of the locked threshold.'
          : 'The test was inconclusive about the locked threshold.'
  const model =
    e.after < e.baseline && e.wins >= 488
      ? 'The harmonized model beat the training mean reliably.'
      : e.after < e.baseline
        ? 'The observed error was lower than the training mean, but the advantage was uncertain.'
        : 'The harmonized model did not beat the training mean.'
  return [
    margin,
    metric +
      ' reduction ' +
      fmt(gain) +
      ' (paired 95% interval ' +
      fmt(lo) +
      ' to ' +
      fmt(hi) +
      '). Required ' +
      minimum +
      '.' +
      (lo <= 0 && hi >= 0 && gain !== 0
        ? ' The interval includes zero, so the direction is uncertain.'
        : ''),
    model + ' Lower error in ' + e.wins + '/500 resamples.',
    e.retained.length
      ? 'Predictors supported in training and C · ' + e.retained.join(', ') + '.'
      : 'No individual predictor passed both training and cohort C checks.',
  ]
}

// Reject a copy even if the rows were reordered and the participants relabeled.
export function signature(csv: string) {
  const data = parseTable(csv, ',')
  return data.rows
    .map((row) => row.slice(1))
    .filter((row) => row.every(Boolean))
    .map((row) => JSON.stringify(row))
    .sort()
    .join('\n')
}

// Apply the registered specification without running a new discovery analysis on D.
export async function scoreHeldOut(
  test: MappingTest,
  lockId: string,
  original: Inputs,
  prior: Awaited<ReturnType<typeof applyMappings>>,
  third: Inputs[number],
  pin: Pin,
  cohort: 'C' | 'D',
) {
  const { copies, outcome, factors, metric } = test
  if (third.pin.id !== pin.id || third.table.sha256 !== pin.sha256)
    throw Error('The test file does not match the registered version.')
  const ids = new Set<string>()
  for (const source of [...original.slice(2), third]) identities(source.table, ids)
  const files = [...original.slice(0, 3), third]
  const checked = reviewDictionaries(files).dictionaryReview!
  for (const name of [outcome, ...factors]) {
    const pair = prior.review.rows.find((r) => r.a === name)!
    const match = checked.rows.find((r) => r.a === name)
    if (!match || match.b !== pair.b || match.decision !== pair.decision)
      throw Error(
        cohort +
          ' does not satisfy the locked mapping for ' +
          name +
          '. Check the original field definitions and codes. No alternative was fitted.',
      )
  }
  const result = await applyMappings(files, lockId, await jsonFingerprint(checked), test)
  if (
    !result.rawCsv ||
    !result.pairedScores ||
    signature(result.validation) === signature(prior.validation)
  )
    throw Error(
      'Use a distinct cohort with comparable predictor coding. The same analysis rows cannot be reused.',
    )
  const measured = result.snapshot.mappingRun!
  if (measured.copies[0] !== copies[0] || measured.metric !== metric)
    throw Error('The training specification changed.')
  return result
}

export async function evaluateMapping(
  test: MappingTest,
  lockId: string,
  load: (pins: Pin[]) => Promise<Inputs>,
) {
  if (test.followup) throw Error('Use the registered explanation test.')
  const { sources, reviewHash, copies, outcome, factors, metric } = test
  const original = await load(sources.slice(0, 4))
  const prior = await applyMappings(original, test.runId, reviewHash, test)
  const run = prior.snapshot.mappingRun!
  if (!run.before || run.metric !== metric || copies.some((hash, i) => hash !== run.copies[i]))
    throw Error('The locked analysis could not be reproduced. No test data opened.')
  if (
    !prior.review.rows.some(
      (r) => factors.includes(r.a) && ['Convert', 'Recode'].includes(r.decision),
    )
  )
    throw Error('The selected predictors have no unit or coding changes to test.')
  const [third] = await load([sources[4]])
  const result = await scoreHeldOut(test, lockId, original, prior, third, sources[4], 'C')
  const measured = result.snapshot.mappingRun!
  const evaluation: TestResult = {
    lockId,
    copyHash: measured.copies[1],
    complete: measured.complete[1],
    total: measured.totals[1],
    before: measured.before!.score,
    after: measured.after.score,
    baseline: measured.baseline,
    wins: measured.after.wins,
    change: result.pairedScores!(),
    retained: measured.after.retained,
  }
  // Freeze the verdict first. A replay of a pre-investigation test keeps
  // the original snapshot and never adds a post-hoc interpretation to it.
  const uncertain =
    Math.min(...evaluation.change.slice(0, 2)) < test.minimum || !measured.after.supported
  const follow =
    uncertain && (!test.evaluation || test.evaluation.exploration)
      ? investigateReplication(
          prior.comparisonRows!(),
          result.comparisonRows!(),
          third.table,
          metric === 'Brier score',
        )
      : undefined
  if (follow) evaluation.exploration = follow.report
  const mappingTest = { ...test, evaluation }
  const { before, after, baseline } = evaluation
  const exploratory = run.before.score - run.after.score
  const comparison =
    'In B, harmonization ' +
    (exploratory === 0
      ? 'left the score unchanged.'
      : (exploratory > 0 ? 'lowered' : 'raised') +
        ' the score from ' +
        fmt(run.before.score) +
        ' to ' +
        fmt(run.after.score) +
        '.') +
    (exploratory * evaluation.change[0] < 0 ? ' The observed direction reversed in C.' : '') +
    (evaluation.change[0] < 0
      ? ' Check measurement definitions and case mix before interpreting the error increase. A lower score with miscoded predictors cannot validate those codes.'
      : '')
  const snapshot: Snapshot = {
    name: 'harmonization-test.txt',
    mappingTest,
    chart: {
      title: 'Locked test of ' + outcome,
      axis: metric,
      synthetic: false,
      rows: [
        { label: 'Training mean', value: baseline },
        { label: 'Uncorrected', value: before },
        { label: 'Harmonized', value: after },
      ],
    },
    text: [
      'Locked test of ' + outcome + ' using ' + factors.join(', ') + '.',
      ...testVerdict(mappingTest),
      'C · ' +
        sources[4].name +
        ' v' +
        sources[4].number +
        ' · ' +
        evaluation.complete +
        '/' +
        evaluation.total +
        ' complete.',
      metric +
        ' · training mean ' +
        fmt(baseline) +
        ', uncorrected ' +
        fmt(before) +
        ', harmonized ' +
        fmt(after) +
        '.',
      comparison,
      'Fit on A alone. The uncorrected sensitivity check uses the same participants with original predictor units and codes. The interval measures test composition with fixed predictions. Verify cohort independence and protocol equivalence. This cannot establish clinical utility or causation.',
      ...(follow
        ? [
            'Exploratory checks only. The locked verdict stands. These comparisons cannot establish why results differed.',
            ...findings(follow.report, [outcome, ...factors], metric === 'Brier score'),
          ]
        : []),
    ].join('\n'),
  }
  const extra = follow
    ? { earlier: prior.validation, diagnostic: prior.rawCsv!, groups: follow.groups }
    : undefined
  return { snapshot, result, extra, prior }
}
