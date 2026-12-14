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
