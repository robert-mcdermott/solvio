export const roles = ['donor', 'sample', 'condition', 'visit'] as const
type Role = (typeof roles)[number]
export type Mapping = Record<Role, string>
type Matrix = { storage: 'dense' | 'csr' | 'csc'; units: string | null }
export type Inspection = {
  schema: 'solvio.anndata.inventory.v1'
  image: string
  environment: { python: string; h5py: string; numpy: string; lock: string; script: string }
  candidates: Record<Role, string[]>
  inventory: {
    sha256: string
    observations: number
    variables: number
    X: Matrix | null
    layers: Record<string, Matrix>
    fields: Record<string, { missing: number; distinct: number; units: string | null }>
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
  const chosen = roles.map((r) => mapping[r]).filter(Boolean)
  if (chosen.some((name) => !Object.hasOwn(fields, name) || !fields[name].distinct))
    return 'Choose fields with recorded values.'
  if (new Set(chosen).size !== chosen.length)
    return 'Assign a different field to each role, or leave a role unmapped.'
  if (!chosen.length) return 'Choose at least one field to confirm a mapping.'
}

type Counts = { distinct: number; missing: number }
type Totals = { observations: number; donor: Counts; sample: Counts | null }
export type CoveragePlan = {
  operation: 'anndata.coverage.v1'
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
    visits: { visit: string | null; counts: Totals }[]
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

export function verifyCoverage(result: Coverage, report: Inspection, mapping: Mapping) {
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
    plan.operation !== 'anndata.coverage.v1' ||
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
