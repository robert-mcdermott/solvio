import type { Run } from './LabCompute'

export function trialLabel(key: string, labels: string[]) {
  if (key.startsWith('omit')) return 'Omit ' + labels[Number(key.slice(4))]
  return (
    {
      adjusted: 'Adjusted',
      crude: 'Crude · same rows',
      available: 'Crude · all pairs',
      impute: 'Multiple imputation',
      interaction: 'Interaction',
      curve: 'Quadratic term',
      central: 'Central exposure range',
      joint: 'Interaction with curvature',
    } as Record<string, string>
  )[key]
}

const fmt = (x: number) => String(+x.toPrecision(4))

function status(row: number[], neutral: number) {
  return row[3] > neutral ? 1 : row[4] < neutral ? -1 : 0
}

function changed(before: number[], after: number[], binary: boolean) {
  const nullValue = +binary
  const a = before[2] - nullValue,
    b = after[2] - nullValue
  const sign =
    a * b < 0
      ? 'The point estimate crossed the null.'
      : !a || !b
        ? 'One estimate is at the null.'
        : 'The point estimate kept its direction.'
  const bounds =
    status(before, nullValue) && status(after, nullValue)
      ? 'Both intervals exclude the null.'
      : 'At least one interval includes the null.'
  return fmt(before[2]) + ' → ' + fmt(after[2]) + '. ' + sign + ' ' + bounds
}

// Do not attribute a difference in coefficients to a mechanism, or compare
// an interaction coefficient with the primary exposure coefficient.
export function modelEvidence(run: Run, parent: number) {
  const base = run.plan.steps[parent]
  const binary = base.selection.transforms![0] === 'category'
  const rows = run.results.flatMap(({ output }, i) => {
    const s = run.plan.steps[i]
    if (i !== parent && s.parent !== parent) return []
    const key = s.test ?? 'adjusted'
    return output.series.flatMap((values) => {
      const term = values[0]
      if (key === 'impute' ? term !== 6 : ['interaction', 'curve', 'joint'].includes(key) && !term)
        return []
      const label = trialLabel(key, base.labels)
      return [{ key, label, values, term, exposure: term === 0 || term === 6 }]
    })
  })
  const observations: string[] = []
  const initial = rows[0]?.values
  if (!initial) return { rows, observations }
  const find = (key: string, term = 0) => rows.find((r) => r.key === key && r.term === term)?.values
  const crude = find('crude')
  if (crude)
    observations.push(
      'Adjustment on the same ' + crude[1] + ' records. ' + changed(crude, initial, binary),
    )
  const missing = base.selection.included - initial[1]
  if (missing) {
    const pairs = find('available')
    if (crude && pairs)
      observations.push(
        'Excluding ' +
          missing +
          ' pairs with incomplete adjustments, before adjusting. ' +
          changed(pairs, crude, binary),
      )
    const pooled = find('impute', 6)
    if (pooled)
      observations.push(
        'Complete rows compared with 20 pooled imputations. ' + changed(initial, pooled, binary),
      )
    else if (run.state === 'complete')
      observations.push(
        'Missing adjustments affected ' +
          missing +
          ' records. A verified imputation estimate was unavailable. Selection bias remains unresolved.',
      )
  } else observations.push('All observed pairs had complete adjustments.')
  for (const { key, label, values, term } of rows) {
    if (key === 'central')
      observations.push(
        'Adjusted model within the central exposure range. ' +
          changed(initial, values, binary) +
          ' Restricting the range changes the population and cannot diagnose bias.',
      )
    if (key.startsWith('omit'))
      observations.push(label + ' on the same records. ' + changed(initial, values, binary))
    if (key === 'joint') {
      const prev = find('interaction', term)
      if (prev) {
        const old = status(prev, +binary),
          current = status(values, +binary)
        const revision =
          old && !current
            ? 'The earlier interaction signal is unresolved once curvature is included. Investigate the exposure shape before interpreting effect modification.'
            : !old && current
              ? 'A new interaction signal emerged only under the quadratic model. It needs independent confirmation.'
              : old && current === old
                ? 'The interaction interval stayed on the same side of the null after adding curvature.'
                : current
                  ? 'The interaction intervals favor opposite directions under the two specifications.'
                  : 'Neither specification resolves the interaction.'
        observations.push(
          'Interaction with ' +
            base.labels[term] +
            ' after allowing for curvature. ' +
            changed(prev, values, binary) +
            ' ' +
            revision,
        )
      }
    }
    if (key === 'interaction' || key === 'curve') {
      const subject = term === 1 ? 'curvature' : 'interaction with ' + base.labels[term]
      observations.push(
        status(values, +binary)
          ? 'The pointwise interval for ' +
              subject +
              ' excludes the null. This is an exploratory signal.'
          : 'The interval for ' +
              subject +
              ' includes the null. This check leaves the pattern unresolved.',
      )
    }
  }
  return { rows, observations }
}

// Curvature can masquerade as effect modification. Compare the same term and
// records before highlighting a signal from either exploratory model.
export function shapeSummary(run: Run, rows: ReturnType<typeof modelEvidence>['rows']) {
  const base = run.plan.steps[0]
  const neutral = Number(base.selection.transforms![0] === 'category')
  const curve = rows.find(r => r.key === 'curve')
  if (!curve) return
  const curved = status(curve.values, neutral) !== 0
  const unresolved = rows.filter(r => r.key === 'interaction' && status(r.values, neutral) &&
    rows.some(j => j.key === 'joint' && j.term === r.term && j.values[1] === r.values[1] &&
      !status(j.values, neutral)))
  if (!curved && !unresolved.length) return
  return [
    curved && 'The quadratic term suggests curvature. A single slope may miss how the association varies across the exposure range.',
    unresolved.length && 'After adding curvature, the interaction interval includes the null for ' +
      unresolved.map(r => base.labels[r.term]).join(', ') + '. Treat that pattern as unresolved.',
    'These checks are exploratory.',
  ].filter(Boolean).join(' ')
}

export function revisedModelConclusion(run: Run) {
  const binary = run.plan.steps[0].selection.transforms![0] === 'category'
  const neutral = +binary
  const byCohort = [0, 1].map((k) => modelEvidence(run, k).rows)
  if (byCohort.some((rows) => !rows.length)) return 'Waiting for both primary fits.'
  function summarize(rows: (typeof byCohort)[number]) {
    const primary = rows[0].values
    const exposure = rows.filter((r) => r.exposure)
    if (exposure.some((r) => (r.values[2] - neutral) * (primary[2] - neutral) < 0))
      return 'Direction depends on the analysis.'
    if (!status(primary, neutral)) return 'The adjusted interval includes the null.'
    if (exposure.some((r) => !status(r.values, neutral)))
      return 'At least one sensitivity interval includes the null.'
    if (exposure.length < 2) return 'No alternative exposure estimate has been verified.'
    return (
      'The exposure estimates and intervals stayed ' +
      (primary[2] > neutral ? 'above' : 'below') +
      ' ' +
      neutral +
      ' across the checked models.'
    )
  }
  const [first, second] = byCohort.map(summarize)
  const findings = first === second ? [first] : ['Cohort A · ' + first, 'Cohort B · ' + second]
  const a = byCohort[0][0].values,
    b = byCohort[1][0].values
  const opposite = (a[2] - neutral) * (b[2] - neutral) < 0
  const revisions = byCohort.map((rows, i) => {
    const primary = rows[0].values
    const labels = run.plan.steps[i].labels
    const omitted = rows
      .filter(
        (r) => r.key.startsWith('omit') && (r.values[2] - neutral) * (primary[2] - neutral) < 0,
      )
      .map((r) => labels[Number(r.key.slice(4))])
    const weakened = rows
      .filter(
        (r) =>
          r.key === 'joint' &&
          !status(r.values, neutral) &&
          rows.some(
            (o) => o.key === 'interaction' && o.term === r.term && status(o.values, neutral),
          ),
      )
      .map((r) => labels[r.term])
    return [
      omitted.length
        ? 'removing ' + omitted.join(' or ') + ' reversed the estimate on the same records.'
        : '',
      weakened.length
        ? 'the apparent interaction with ' +
          weakened.join(' or ') +
          ' is unresolved after accounting for curvature.'
        : '',
    ]
  })
  const describe = (r: number[]) => fmt(r[2]) + ' [' + fmt(r[3]) + ', ' + fmt(r[4]) + ']'
  const pattern = byCohort.some((rows) =>
    rows.some((r) => !r.exposure && status(r.values, neutral)),
  )
  return [
    (binary ? 'Adjusted odds ratios' : 'Adjusted slopes') +
      ' were ' +
      describe(a) +
      ' in A and ' +
      describe(b) +
      ' in B (95% intervals).',
    ...findings,
    ...revisions[0].flatMap((text, i) => {
      const other = revisions[1][i]
      return text === other
        ? text
          ? ['In both cohorts, ' + text]
          : []
        : [text && 'In A, ' + text, other && 'In B, ' + other].filter(Boolean)
    }),
    opposite
      ? 'The two adjusted estimates point in opposite directions. Keep the cohorts separate.'
      : '',
    pattern
      ? 'A single exposure estimate may conceal variation. Review the added terms before generalizing.'
      : '',
  ]
    .filter(Boolean)
    .join(' ')
}
