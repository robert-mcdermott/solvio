import type { Coverage, DonorSummary, Inspection } from './anndata.ts'
import type { Metric } from './anndataHistory.ts'
import { missingness } from './anndataPlan.ts'
import { snapshot } from './resultSummary.ts'

type Group = {
  label: string
  used: number
  total: number
  quartiles: [number, number, number] | null
}

export type AnnDataFigure = {
  kind: 'anndata'
  metric: Metric
  axis: string
  visits: string | null
  rows: Group[]
}

const format = (value: number) => String(+value.toPrecision(6))
const quartiles = (s: DonorSummary['statistics']): Group['quartiles'] =>
  s ? [s.q1, s.median, s.q3] : null

export function distribution(metric: Metric) {
  return metric === 'Donor medians' || metric === 'Paired change'
}

// Project the displayed metric only. The original inventory, mapping, hashes and
// all other results belong to the local review and never enter this figure.
export function groupFigure(data: Coverage, report: Inspection, metric: Metric): AnnDataFigure {
  const { mapping: m, pair } = data.plan
  const fields = report.inventory.fields
  const visitUnit = fields[m.visit]?.units
  const name = m.measurement
  const axis =
    distribution(metric) && name
      ? name + ' (' + (fields[name].units ?? 'units unspecified') + ')'
      : metric === 'Donors'
        ? 'Distinct donor IDs'
        : 'Observations'
  const numericVisits =
    pair && /^\d+(?:\.\d+)?$/.test(pair.baseline) && /^\d+(?:\.\d+)?$/.test(pair.followup)
  const timeUnit =
    numericVisits && visitUnit && /^(week|day|hour|month|year)s?$/i.test(visitUnit)
      ? visitUnit.toLowerCase().replace(/s$/, '')
      : ''
  const visits =
    metric === 'Paired change' && pair
      ? timeUnit
        ? timeUnit[0].toUpperCase() +
          timeUnit.slice(1) +
          ' ' +
          pair.followup +
          ' minus ' +
          timeUnit +
          ' ' +
          pair.baseline
        : pair.followup + ' minus ' + pair.baseline + (visitUnit ? ' (' + visitUnit + ')' : '')
      : null
  const rows = data.groups.flatMap<Group>((group) => {
    const cohort = m.condition ? (group.condition ?? '[Missing condition]') : ''
    if (metric === 'Paired change') {
      const c = group.change
      return c
        ? [
            {
              label: cohort || 'All donors',
              used: c.donors,
              total: c.both_visits,
              quartiles: quartiles(c.statistics),
            },
          ]
        : []
    }
    return group.visits.map((v) => {
      const label = [cohort, m.visit && (v.visit === null ? '[Missing visit]' : 'Visit ' + v.visit)]
        .filter(Boolean)
        .join(' · ')
      if (metric === 'Donor medians')
        return {
          label,
          used: v.summary!.donors,
          total: v.counts.donor.distinct,
          quartiles: quartiles(v.summary!.statistics),
        }
      return {
        label,
        used: metric === 'Donors' ? v.counts.donor.distinct : v.counts.observations,
        total: v.counts.observations,
        quartiles: null,
      }
    })
  })
  return { kind: 'anndata', metric, axis, visits, rows }
}

export function groupDetail(fig: AnnDataFigure, row: Group) {
  if (fig.metric === 'Observations') return row.used + ' observations'
  if (fig.metric === 'Donors')
    return row.used + ' distinct donor IDs across ' + row.total + ' observations'
  const n = row.used + ' of ' + row.total + (fig.visits ? ' paired donors used' : ' donors used')
  const q = row.quartiles
  const values = q
    ? 'median ' + format(q[1]) + ', Q1 ' + format(q[0]) + ', Q3 ' + format(q[2])
    : row.used
      ? 'estimate withheld'
      : 'no usable donors'
  return [fig.metric, fig.axis, fig.visits, n, values].filter(Boolean).join(' · ')
}

export function groupSummary(fig: AnnDataFigure, data: Coverage, report: Inspection) {
  const { metric, axis, rows, visits } = fig
  const stats = distribution(metric)
  const estimates = rows.flatMap((r) =>
    r.quartiles
      ? [{ label: r.label + ' (n=' + r.used + '/' + r.total + ')', value: r.quartiles[1] }]
      : stats
        ? []
        : [{ label: r.label, value: r.used }],
  )
  const totals = data.counts
  const visitUnit = report.inventory.fields[data.plan.mapping.visit]?.units
  const notes = [
    totals.donor.distinct +
      ' distinct donor IDs across ' +
      totals.observations +
      ' observations · ' +
      totals.donor.missing +
      (totals.donor.missing === 1
        ? ' observation without donor ID.'
        : ' observations without donor ID.'),
    visits
      ? 'Within-donor change in medians · ' +
        visits +
        '. Only usable pairs contribute. Denominator counts IDs at both visits.'
      : metric === 'Donor medians'
        ? 'Median across donor medians per group. Denominator counts all recorded donor IDs. Contributors can vary between visits.'
        : metric === 'Donors'
          ? 'Distinct recorded IDs per group. A donor can contribute to multiple groups.'
          : 'Includes observations without donor IDs. Observations may come from the same donor.',
    !visits && visitUnit ? 'Visit unit · ' + visitUnit : '',
    stats && rows.length > estimates.length
      ? rows.length -
        estimates.length +
        ' of ' +
        rows.length +
        ' groups with fewer than two contributors. Estimates withheld.'
      : '',
    data.shared_donors ? data.shared_donors + ' donor IDs occur across conditions.' : '',
    data.conflicting_samples
      ? data.conflicting_samples + ' sample IDs map to multiple donors.'
      : '',
    'Descriptive only. No inference about treatment effects.',
  ].filter(Boolean)
  return snapshot(
    'AnnData · ' + metric,
    estimates.length ? axis : 'Usable donor counts only',
    estimates.length ? estimates : rows.map((r) => ({ label: r.label, value: r.used })),
    notes,
    false,
  )
}

export function annotationSummary(report: Inspection) {
  const fields = missingness(report)
  return snapshot(
    'AnnData · Annotation completeness',
    'Observations missing each field',
    fields.map((f) => ({ label: f.field, value: f.missing })),
    [
      fields.filter((f) => f.missing).length +
        ' of ' +
        fields.length +
        ' fields with missing values across ' +
        report.inventory.observations +
        ' observations.',
      'Ranked by missing count. An observation can lack several annotations.',
    ],
    false,
  )
}
