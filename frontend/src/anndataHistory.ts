import { verifyInspection, verifyCoverage, type Inspection, type Coverage } from './anndata.ts'
import { intentFor, planIssue, stepNames, type Proposal } from './anndataPlan.ts'
import type { Artifact } from './artifacts.ts'

export type AnnDataItem = Omit<Artifact, 'operation'> & {
  operation: 'ad-summary' | 'ad-coverage' | 'ad-annotations'
}
export type Metric = 'Donors' | 'Observations' | 'Donor medians' | 'Paired change'
export type Summary = {
  report: Inspection
  coverage: Coverage | null
  proposal: Proposal
  metric: Metric | null
}
export const unmapped = { donor: '', sample: '', condition: '', visit: '' }

// Receipts stay out of downloads and disappear with the in-memory runner results.
const receipts = new WeakMap<Inspection | Coverage, string>()
export function received<T extends Inspection | Coverage>(data: T, response: Response) {
  const receipt = response.headers.get('X-Solvio-Inspection')
  if (receipt) receipts.set(data, receipt)
  return data
}

// Resuming a checkpoint reuses a stored inventory only after the server confirms
// project access and matches the paired calculation to the saved aggregates.
export function confirmInventory(report: Inspection, response: Response) {
  const receipt = response.headers.get('X-Solvio-Inventory')
  if (!receipt) throw Error('The saved inventory could not be verified. Reopen the checkpoint.')
  receipts.set(report, receipt)
}

export function summaryCheckpoint(
  report: Inspection,
  coverage: Coverage,
  proposal: Proposal,
): Summary {
  const { groupBy, steps } = proposal.intent
  return {
    report,
    coverage,
    metric: 'Donor medians',
    proposal: {
      ...proposal,
      edited: true,
      intent: intentFor(
        groupBy,
        steps.includes('complete_visits'),
        steps.includes('sample_ids'),
        'summary_plot',
        true,
      ),
    },
  }
}

export function resumePaired({ report, coverage, proposal }: Summary, fingerprint: string) {
  verifyInspection(report, fingerprint)
  if (!coverage?.plan.mapping.measurement || !coverage.plan.mapping.visit)
    throw Error('Choose a donor summary with a measurement grouped by visit.')
  const mapping = coverage.plan.mapping
  verifyCoverage(coverage, report, mapping)
  const { steps } = proposal.intent
  const intent = intentFor(
    mapping.condition ? 'both' : 'visit',
    steps.includes('complete_visits'),
    !!mapping.sample,
    'change_plot',
    true,
    true,
  )
  const issue = planIssue(report, mapping, intent)
  if (issue) throw Error(issue)
  return { report, preview: coverage, mapping, proposal: { ...proposal, edited: true, intent } }
}

export function saveRequest(title: string, review: Summary) {
  const { report, coverage } = review
  const inspectionReceipt = receipts.get(report)
  const coverageReceipt = coverage ? receipts.get(coverage) : undefined
  if (!inspectionReceipt || (coverage && !coverageReceipt))
    throw Error('Inspect the file again while signed in before saving.')
  return {
    title: title.trim(),
    inspectionReceipt,
    coverageReceipt,
    snapshot: publicSummary(review),
  }
}

export function publicSummary({ report, coverage, metric, proposal }: Summary): Summary {
  const { source, edited, intent, reusedWorkflowSha256 } = proposal
  return {
    report,
    coverage,
    metric,
    proposal: {
      intent,
      edited: !!edited,
      reusedWorkflowSha256,
      source: ['Browser rules', 'Manual mapping', 'Saved workflow'].includes(source)
        ? source
        : 'Model proposal',
    },
  }
}

export function manualPlan(data: Coverage): Proposal {
  const { condition, visit, sample } = data.plan.mapping
  return {
    source: 'Manual mapping',
    intent: intentFor(
      condition ? (visit ? 'both' : 'condition') : 'visit',
      data.groups[0].at_all_visits !== null,
      !!sample,
      'donor_plot',
    ),
  }
}

export function compareRuns(a: Summary, b: Summary) {
  const sameInput = a.report.inventory.sha256 === b.report.inventory.sha256
  const sameImage = a.report.image === b.report.image
  const sameSteps =
    a.proposal.intent.groupBy === b.proposal.intent.groupBy &&
    a.proposal.intent.steps.join(',') === b.proposal.intent.steps.join(',')
  function describe({ report, coverage, proposal }: Summary) {
    const { fields, observations, variables } = report.inventory
    const mapping = coverage?.plan.mapping ?? unmapped
    function label(role: keyof typeof mapping) {
      const field = mapping[role]
      if (!field) return '—'
      const units = fields[field].units
      return field + (units ? ' (' + units + ')' : '')
    }
    return {
      Observations: observations,
      Variables: variables,
      'Fields with gaps':
        Object.values(fields).filter((f) => f.missing).length + ' of ' + Object.keys(fields).length,
      'Distinct donors': coverage?.counts.donor.distinct ?? '—',
      'Missing donor IDs': coverage?.counts.donor.missing ?? '—',
      'Baseline → follow-up': coverage?.plan.pair
        ? coverage.plan.pair.baseline + ' → ' + coverage.plan.pair.followup
        : '—',
      'Paired donors': coverage?.plan.pair
        ? coverage.groups
            .filter((g) => g.change)
            .map((g) => (g.condition ? g.condition + ' · ' : '') + g.change!.donors)
            .join(' / ')
        : '—',
      'Visit field': label('visit'),
      'Recorded visits':
        coverage && mapping.visit
          ? coverage.groups[0].visits
              .map((v) => v.visit)
              .filter((v) => v !== null)
              .join(', ')
          : '—',
      'Donors at every visit':
        coverage && proposal.intent.steps.includes('complete_visits')
          ? coverage.groups
              .map(
                (g) =>
                  (mapping.condition ? (g.condition ?? '[Missing]') + ' · ' : '') + g.at_all_visits,
              )
              .join(' / ')
          : '—',
      'Measurement field': coverage?.plan.mapping.measurement
        ? coverage.plan.mapping.measurement +
          ' (' +
          (fields[coverage.plan.mapping.measurement].units ?? 'units unspecified') +
          ')'
        : '—',
      'Donor field': label('donor'),
      'Condition field': label('condition'),
      'Distinct samples': coverage?.counts.sample?.distinct ?? '—',
      'Conflicting sample IDs': coverage && mapping.sample ? coverage.conflicting_samples : '—',
      'Sample field': label('sample'),
      'Planned steps': proposal.intent.steps.map((s) => stepNames[s]).join(' → '),
      'Input SHA-256': report.inventory.sha256.slice(0, 12),
      'Image ID': report.image.slice(0, 12),
    }
  }
  const left = describe(a),
    right = describe(b)
  const fieldLabels = new Set([
    'Baseline → follow-up',
    'Measurement field',
    'Visit field',
    'Condition field',
    'Donor field',
    'Sample field',
  ])
  const rows = (Object.keys(left) as (keyof typeof left)[]).map((label) => ({
    label,
    left: left[label],
    right: right[label],
    mappingChanged: fieldLabels.has(label) && left[label] !== right[label],
  }))
  const sameMapping = !rows.some((row) => row.mappingChanged)
  return { sameInput, sameImage, sameSteps, sameMapping, rows }
}
