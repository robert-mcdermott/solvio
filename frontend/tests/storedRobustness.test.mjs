import test from 'node:test'
import assert from 'node:assert/strict'
import { robustness, refinementTerms } from '../src/storedRobustness.ts'
import { editModel } from '../src/storedRevision.ts'

const term = (value, low = value - 0.2, high = value + 0.2) => ({ label: 'x', value, low, high })
function example() {
  return {
    terms: [term(2)],
    used: 90,
    missing: 0,
    investigation: {
      common: term(2),
      pair: term(2),
      available: 90,
      scenarios: [{ kind: 'influence', slope: 1.9 }],
      omitted: [{ ...term(1.8), label: 'age' }],
      refinement: {
        kind: 'hc3',
        alternative: term(2),
        controls: ['age'],
        adjusted: term(1.9),
        shape: { lower: term(2), upper: term(2.1), difference: term(0.1), quartiles: [10, 15, 20] },
        skipped: null,
      },
    },
  }
}
const summary = (fit) => robustness(fit).conclusion.lines.join(' ')

test('stable direction is scoped to the evaluated checks and point estimates', () => {
  const fit = example()
  assert.match(summary(fit), /all lie above 0/)
  assert.match(summary(fit), /does not establish the size/)
  assert.match(robustness(fit).details.lines.join(' '), /10 to 15 .*15 to 20/)
  assert.equal(refinementTerms(fit.investigation.refinement).length, 4)
  fit.investigation.refinement.alternative = term(2, -0.1, 4.1)
  assert.match(summary(fit), /agree on direction.*include zero .*HC3/)
  fit.terms[0] = term(2, -0.2, 4)
  assert.match(summary(fit), /remains unresolved/)
})

test('warn about changes in direction, unsupported alternatives and curvature', () => {
  const fit = example(),
    r = fit.investigation.refinement
  r.shape.lower = { ...term(-2), label: 'Q1 to median' }
  r.shape.difference = term(4.1)
  assert.match(summary(fit), /quadratic fit.*reverse direction .*Q1/)
  r.shape = null
  r.skipped = 'support'
  r.adjusted = null
  fit.investigation.scenarios.push({ kind: 'high_outcome', slope: -0.6 })
  assert.match(summary(fit), /missing-data sensitivity.*could not be estimated/)
  assert.doesNotMatch(summary(fit), /agree on direction|all lie/)
})

test('hazard ratios use a null of one and an adverse diagnostic tempers agreement', () => {
  const fit = example(),
    d = fit.investigation
  d.diagnostics = { family: 'cox', events: 52, ph: 0.001 }
  d.refinement.kind = 'score'
  d.refinement.shape = null
  d.refinement.skipped = 'binary'
  assert.match(summary(fit), /above 1.*time trend/)
  d.refinement.adjusted = term(0.7)
  assert.match(summary(fit), /reverse direction .*Quadratic adjustments/)
  d.refinement.adjusted = term(1.1)
  assert.match(summary(fit), /include one/)
})

test('visit weighting and sparse subgroup checks stay visible on reopened results', () => {
  const fit = example(),
    d = fit.investigation
  d.diagnostics = { family: 'repeated', participants: 14 }
  d.refinement.kind = 'balanced'
  d.refinement.alternative = term(-1)
  d.withheld = 'sparse'
  assert.match(summary(fit), /Few participants.*Equal participant weight.*could not be estimated/)
  const q = 'Which conclusions remain robust?'
  assert.equal(editModel({ storedFit: fit }, q).kind, 'show')
  delete d.refinement
  assert.equal(robustness(fit), undefined)
  assert.equal(editModel({ storedFit: fit }, q), undefined)
})

test('a conflicting follow-up revises the conclusion without promoting a null primary', () => {
  const fit = example()
  const d = fit.investigation
  const estimate = (label, v) => ({ label, rows: 90, term: { ...term(v), label } })
  d.challenge = {
    kind: 'bend',
    field: 'age',
    pivot: 50,
    estimates: [estimate('Flexible adjustment', -1)],
  }
  assert.match(
    summary(fit),
    /bend in age reverses.*slope was 2 in the primary model and -1 with flexible adjustment/,
  )
  assert.doesNotMatch(summary(fit), /agree on direction/)
  d.challenge = {
    kind: 'periods',
    events: [26, 25],
    pivot: 21,
    estimates: [estimate('Early hazard', 1.8), estimate('Later hazard', 0.4)],
  }
  d.diagnostics = { family: 'cox', events: 51, ph: 0.01 }
  fit.terms[0] = term(1)
  assert.match(summary(fit), /opposite directions.*primary direction remains uncertain/)
  d.challenge.estimates[1].term = null
  assert.match(summary(fit), /could not support both periods/)
  d.diagnostics = { family: 'repeated', participants: 32 }
  d.challenge = {
    kind: 'participants',
    changing: 22,
    estimates: [estimate('Within participants', -1), estimate('Between participants', 1)],
  }
  assert.match(
    summary(fit),
    /Within-person and between-person estimates point in opposite directions/,
  )
  d.challenge.estimates[0].term = null
  assert.match(summary(fit), /Within-person change remains unresolved/)
})
