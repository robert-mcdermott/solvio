export const roles = ['donor', 'sample', 'condition', 'visit'] as const
type Role = (typeof roles)[number]
export type Mapping = Record<Role, string> & { measurement?: string }
type Matrix = { storage: 'dense' | 'csr' | 'csc'; units: string | null }
export type Inspection = {
  schema: 'solvio.anndata.inventory.v1'
  image: string
  environment: {
    python: string
    h5py: string
    numpy: string
    lock: string
    script: string
  }
  candidates: Record<Role, string[]>
  inventory: {
    sha256: string
    observations: number
    variables: number
    X: Matrix | null
    layers: Record<string, Matrix>
    fields: Record<
      string,
      {
        missing: number
        distinct: number
        units: string | null
        numeric?: boolean
      }
    >
  }
}

export function isAnnData(file: File) {
  return /\.h5ad$/i.test(file.name)
}

export function fileIssue(file: File, enabled?: boolean) {
  if (!enabled)
    return 'AnnData inspection needs the local Podman pilot in a personal workspace. Check the runner and refresh.'
  if (!file.size || file.size > 32 * 1024 ** 2)
    return 'Choose a nonempty AnnData file up to 32 MiB.'
}

export function verifyInspection(result: Inspection, expected: string) {
  if (result?.schema !== 'solvio.anndata.inventory.v1' || result.inventory?.sha256 !== expected)
    throw Error('This inspection does not match the selected file. Choose it again.')
  return result
}

export function suggestions(report: Inspection) {
  const { fields } = report.inventory
  return Object.fromEntries(
    roles.map((role) => {
      const matches = report.candidates[role]
      return [role, matches.length === 1 && fields[matches[0]]?.distinct ? matches[0] : '']
    }),
  ) as Mapping
}

export function mappingIssue(report: Inspection, mapping: Mapping) {
  const fields = report.inventory.fields
  const chosen = Object.values(mapping).filter(Boolean)
  if (mapping.measurement && !fields[mapping.measurement]?.numeric)
    return 'Choose a numeric observation annotation for the measurement.'
  if (chosen.some((name) => !Object.hasOwn(fields, name) || !fields[name].distinct))
    return 'Choose fields with recorded values.'
  if (new Set(chosen).size !== chosen.length)
    return 'Assign a different field to each role, or leave a role unmapped.'
  if (!chosen.length) return 'Choose at least one field to confirm a mapping.'
}

type Counts = { distinct: number; missing: number }
type Totals = { observations: number; donor: Counts; sample: Counts | null }
export type DonorSummary = {
  donors: number
  used: number
  missing: number
  statistics: {
    mean: number
    sd: number
    q1: number
    median: number
    q3: number
  } | null
}
export type VisitPair = { baseline: string; followup: string }
export type PairedChange = Pick<DonorSummary, 'donors' | 'statistics'> & { both_visits: number }
export type CoveragePlan = {
  operation: 'anndata.coverage.v1' | 'anndata.donor_summary.v1' | 'anndata.paired_change.v1'
  pair?: VisitPair
  image: string
  sha256: string
  mapping: Mapping
}
export type Coverage = {
  plan: CoveragePlan
  counts: Totals
  shared_donors: number
  conflicting_samples: number
  groups: {
    condition: string | null
    counts: Totals
    at_all_visits: number | null
    change?: PairedChange
    visits: { visit: string | null; counts: Totals; summary?: DonorSummary }[]
  }[]
}

export function coverageIssue(report: Inspection, mapping: Mapping) {
  const issue = mappingIssue(report, mapping)
  if (issue) return issue
  if (!mapping.donor || (!mapping.visit && !mapping.condition))
    return 'Map a donor field and at least one condition or visit field to run coverage checks.'
  if (
    [mapping.visit, mapping.condition].some(
      (name) => name && report.inventory.fields[name].distinct > 8,
    )
  )
    return 'Use at most eight distinct values for each grouping field. Leave high-cardinality fields unmapped.'
}

function validStatistics(donors: number, stats: DonorSummary['statistics']) {
  if (donors < 2) return stats === null
  return (
    !!stats &&
    [stats.q1, stats.median, stats.q3, stats.mean, stats.sd].every(Number.isFinite) &&
    stats.q1 <= stats.median &&
    stats.median <= stats.q3 &&
    stats.sd >= 0
  )
}

function validChanges(result: Coverage, pair?: VisitPair) {
  const { plan, groups } = result
  if (!pair) return !plan.pair && groups.every((g) => !g.change)
  if (
    !plan.mapping.measurement ||
    !plan.mapping.visit ||
    pair.baseline === pair.followup ||
    plan.pair?.baseline !== pair.baseline ||
    plan.pair.followup !== pair.followup
  )
    return false
  return groups.every((group) => {
    const { change, visits } = group
    if (plan.mapping.condition && group.condition === null) return !change
    const before = visits.find((v) => v.visit === pair.baseline)
    const after = visits.find((v) => v.visit === pair.followup)
    if (!before?.summary || !after?.summary || !change) return false
    const a = before.counts.donor.distinct,
      b = after.counts.donor.distinct
    const { donors, both_visits: both, statistics } = change
    const missing = a - before.summary.donors + (b - after.summary.donors)
    return (
      Number.isInteger(both) &&
      Number.isInteger(donors) &&
      both >= Math.max(group.at_all_visits ?? 0, a + b - group.counts.donor.distinct) &&
      both <= Math.min(a, b) &&
      (visits.filter((v) => v.visit !== null).length !== 2 || both === group.at_all_visits) &&
      donors >= Math.max(0, both - missing) &&
      donors <= Math.min(both, before.summary.donors, after.summary.donors) &&
      validStatistics(donors, statistics)
    )
  })
}

function validSummaries(result: Coverage, report: Inspection) {
  const name = result.plan.mapping.measurement
  const visits = result.groups.flatMap((group) => group.visits)
  if (!name) return visits.every((v) => !v.summary)
  const field = report.inventory.fields[name]
  if (!field?.numeric || !field.distinct) return false
  let missing = 0
  for (const { counts, summary } of visits) {
    if (!summary) return false
    const { donors, used, statistics: stats } = summary
    const known = counts.observations - counts.donor.missing
    if (
      ![donors, used, summary.missing].every((x) => Number.isInteger(x) && x >= 0) ||
      used > known ||
      used + summary.missing < known ||
      used + summary.missing > counts.observations ||
      donors > Math.min(used, counts.donor.distinct) ||
      !!donors !== !!used ||
      counts.donor.distinct - donors > known - used ||
      !validStatistics(donors, stats)
    )
      return false
    missing += summary.missing
  }
  return missing === field.missing
}

export function verifyCoverage(
  result: Coverage,
  report: Inspection,
  mapping: Mapping,
  pair: VisitPair | undefined = result.plan.pair,
) {
  const { fields, sha256, observations } = report.inventory
  const plan = result.plan
  const matches = (role: 'donor' | 'sample') => {
    const counts = result.counts[role]
    const expected = fields[mapping[role]]
    return mapping[role]
      ? counts?.distinct === expected.distinct && counts?.missing === expected.missing
      : counts === null
  }
  const dimensions = (role: 'condition' | 'visit', labels: (string | null)[], missing: number) => {
    if (!mapping[role]) return labels.length === 1 && labels[0] === null
    const expected = fields[mapping[role]]
    return (
      labels.filter((x) => x !== null).length === expected.distinct && missing === expected.missing
    )
  }
  const groups = result.groups
  if (
    !validChanges(result, pair) ||
    plan.operation !==
      (pair
        ? 'anndata.paired_change.v1'
        : mapping.measurement
          ? 'anndata.donor_summary.v1'
          : 'anndata.coverage.v1') ||
    plan.mapping.measurement !== mapping.measurement ||
    !validSummaries(result, report) ||
    plan.sha256 !== sha256 ||
    plan.image !== report.image ||
    roles.some((role) => plan.mapping[role] !== mapping[role]) ||
    result.counts.observations !== observations ||
    !matches('donor') ||
    !matches('sample') ||
    !groups.length ||
    !dimensions(
      'condition',
      groups.map((g) => g.condition),
      groups.find((g) => g.condition === null)?.counts.observations ?? 0,
    ) ||
    !dimensions(
      'visit',
      groups[0].visits.map((v) => v.visit),
      groups.reduce(
        (n, g) => n + (g.visits.find((v) => v.visit === null)?.counts.observations ?? 0),
        0,
      ),
    )
  )
    throw Error('Coverage does not match the reviewed inventory. Inspect the original file again.')
  return result
}
